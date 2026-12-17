# QuantLoom v2.0 — API Contracts (Phase 1.5 Frozen)

Status: **Phase 1.5 contract freeze**  
Scope: REST response envelope, REST error shape, and WebSocket `/ws/market` JSON protocol.  
Implementation arrives in later phases; this document is the source of truth for backend routes and frontend clients.

## 1. REST Response Envelope (Mandatory)

Every successful JSON REST response under `/api/*` MUST return this top-level envelope:

```json
{
  "data": {},
  "provenance": {
    "source": "string",
    "tier": "free",
    "freshness": "live",
    "fetched_at": "2026-12-17T12:00:00Z",
    "latency_ms": 12.4
  },
  "warnings": []
}
```

### Field contract

| Field | Type | Required | Constraints |
|---|---|---|---|
| `data` | any JSON value | Yes | Endpoint payload (object, array, or primitive as defined by the endpoint). `null` only when the endpoint semantics explicitly allow no data. |
| `provenance` | object | Yes | Metadata describing origin and freshness of `data`. |
| `provenance.source` | string | Yes | Non-empty provider/source identifier, e.g. `nse`, `binance`, `cache`. |
| `provenance.tier` | string enum | Yes | Exactly one of `free`, `byo_api`, `cache`. |
| `provenance.freshness` | string enum | Yes | Exactly one of `live`, `delayed`, `cached`, `stale`. |
| `provenance.fetched_at` | string (ISO 8601) | Yes | UTC timestamp with timezone, e.g. `2026-12-17T12:00:00Z`. |
| `provenance.latency_ms` | number (float) | Yes | Non-negative fetch/compute latency in milliseconds. |
| `warnings` | array of strings | Yes | Always present; use `[]` when there are no warnings. |

### Rules

- Do not place extra fields beside `data`, `provenance`, and `warnings` in the top-level success envelope.
- Cached responses still return the full envelope with `tier: "cache"` and an appropriate `freshness` value (`cached` or `stale`).
- `/api/health` remains the Phase 1 infrastructure liveness endpoint; all data-bearing REST endpoints from Phase 2 onward use this envelope.
- `warnings` entries are human-readable strings for partial degradation, fallback providers, or freshness issues; they never replace proper HTTP status codes.

## 2. REST Error Shape (Mandatory)

Every non-2xx JSON error response MUST use this exact top-level shape:

```json
{
  "error": {
    "code": "MARKET_DATA_UNAVAILABLE",
    "message": "Human-readable explanation of the failure.",
    "retryable": true
  }
}
```

### Field contract

| Field | Type | Required | Constraints |
|---|---|---|---|
| `error` | object | Yes | Sole top-level key. |
| `error.code` | string | Yes | Stable machine-readable code, `UPPER_SNAKE_CASE`. |
| `error.message` | string | Yes | Safe human-readable message; never includes secrets, stack traces, or raw credentials. |
| `error.retryable` | boolean | Yes | `true` only when retrying the same request may succeed without user correction. |

### Rules

- Errors never use the success envelope and never include `data`, `provenance`, or `warnings`.
- Use standard HTTP status codes (e.g. 400 validation, 403 forbidden in public-mode broker routes, 404 not found, 422 schema validation, 429 rate limited, 503 upstream unavailable).
- Public mode (`QUANTLOOM_MODE=public`) returns HTTP **403** with this shape for every broker vault/execution route.
- Rate-limit and transient upstream errors set `retryable: true`; validation, auth-policy, and not-found errors set `retryable: false`.

## 3. WebSocket `/ws/market` Protocol

Endpoint path: `/ws/market`  
Transport: JSON text frames over WebSocket (UTF-8). All timestamps are ISO 8601 UTC strings. All server frames contain all four keys: `op`, `channel`, `payload`, `ts`.

### 3.1 Client → Server

Shape:

```json
{
  "op": "subscribe",
  "channels": ["NSE:RELIANCE", "CRYPTO:BTCUSDT"]
}
```

Allowed operations:

| `op` | `channels` | Behavior |
|---|---|---|
| `subscribe` | Required, non-empty array of channel strings | Subscribe the connection to each listed channel; duplicate subscriptions are idempotent. |
| `unsubscribe` | Required, non-empty array of channel strings | Remove the connection from each listed channel; unknown channels are ignored. |
| `ping` | Required field; use `[]` | Liveness check; server replies with a `pong` frame. |

Rules:

- `channels` entries use `VENUE:SYMBOL` uppercase form, e.g. `NSE:RELIANCE`, `CRYPTO:BTCUSDT`.
- Client frames contain only `op` and `channels`; for `ping`, send `"channels": []`.
- Unknown `op`, malformed JSON, or a missing/invalid `channels` array triggers a server `error` frame without closing the socket unless the protocol violation repeats.

### 3.2 Server → Client

Shape:

```json
{
  "op": "tick",
  "channel": "NSE:RELIANCE",
  "payload": {},
  "ts": "2026-12-17T12:00:00Z"
}
```

Allowed operations:

| `op` | `channel` | `payload` | Meaning |
|---|---|---|---|
| `tick` | Subscribed channel | JSON object with normalized tick/quote data | Market update for the channel. |
| `alert` | Channel that triggered the alert (or `""` for global alert) | JSON object with alert metadata | User/rule alert notification. |
| `pong` | `""` | `{}` or optional echo object | Response to client `ping`. |
| `error` | Affected channel, or `""` if not channel-specific | `{ "code": "UPPER_SNAKE_CASE", "message": "string", "retryable": true }` | Protocol or subscription error. |

### Examples

Subscribe:

```json
{"op":"subscribe","channels":["NSE:RELIANCE","CRYPTO:BTCUSDT"]}
```

Unsubscribe:

```json
{"op":"unsubscribe","channels":["NSE:RELIANCE"]}
```

Ping:

```json
{"op":"ping","channels":[]}
```

Tick frame:

```json
{
  "op": "tick",
  "channel": "CRYPTO:BTCUSDT",
  "payload": {
    "price": 94500.0,
    "change_pct": 1.25,
    "timestamp": 1797518400,
    "source": "binance"
  },
  "ts": "2026-12-17T12:00:00Z"
}
```

Alert frame:

```json
{
  "op": "alert",
  "channel": "NSE:RELIANCE",
  "payload": {
    "id": "alert-001",
    "severity": "warning",
    "message": "Price crossed upper threshold"
  },
  "ts": "2026-12-17T12:00:01Z"
}
```

Pong frame:

```json
{"op":"pong","channel":"","payload":{},"ts":"2026-12-17T12:00:02Z"}
```

Error frame:

```json
{
  "op": "error",
  "channel": "NSE:UNKNOWN",
  "payload": {
    "code": "INVALID_CHANNEL",
    "message": "Channel is not recognized.",
    "retryable": false
  },
  "ts": "2026-12-17T12:00:03Z"
}
```

### 3.3 Semantics

- Server sends frames only for channels the connection is subscribed to (plus connection-level `pong`/`error`).
- Subscriptions are per WebSocket connection and are discarded on disconnect.
- `ts` reflects the server emission timestamp in UTC ISO 8601 format.
- Phase 2+ may extend provider-specific `tick`/`alert` payload fields, but must not rename or remove the envelope keys `op`, `channel`, `payload`, `ts`.
- No authentication/login handshake is part of this protocol; public mode is read-only and local mode may enable broker execution only through REST under its own guardrails.
