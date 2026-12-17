# QuantLoom v2.0 — Brand & UI Specification

Status: **Phase 1.5 contract (frozen)**  
Scope: design tokens, typography/numeric rules, provenance badges, and logo usage for the QuantLoom v2.0 Decision OS.  
Canonical token implementation: `web/src/index.css`.  
Canonical mark: `web/public/logo.svg`.

## 1. Visual Direction

QuantLoom is a high-information-density decision surface, not a marketing dashboard. The interface pairs compact, scannable data tables with generous outer whitespace and clear panel boundaries.

Principles:

1. **Calm black glass / crisp daylight.** Dark mode uses deep obsidian/navy surfaces with crisp slate borders; light mode uses clean slate-white surfaces with slate ink.
2. **Data first, chrome second.** Accent color marks primary actions and focus; semantic color is reserved for market direction, alerts, and provenance.
3. **Whitespace frames density.** Use 16–24px panel padding and 24–32px section gaps around dense 32–40px data rows. Do not add decorative gradients, illustrations, or heavy glass blur behind data.
4. **No color-only meaning.** Bullish/bearish and provenance states must combine color with text, sign, icon, or badge label.
5. **Predictable alignment.** Numeric cells right-align and use tabular figures; labels and units stay left-aligned.

## 2. Logo Mark

`web/public/logo.svg` is an original geometric QuantLoom mark:

- Obsidian rounded-square field (`#070b14`) with crisp `#1e293b` border.
- Indigo-to-violet ring representing a **Q** for QuantLoom.
- Amber geometric warp/weft cross inside the ring (the “loom”) and an amber diagonal Q tail.
- Gradient stops: `#818cf8` (indigo) → `#8b5cf6` (violet); highlight: `#fbbf24` (amber).

Usage rules:

- Minimum display size: **24px** (favicon/app icon) or **32px** (in-app header).
- Maintain clear space equal to at least 25% of the mark’s width on all sides.
- Do not rotate, outline, recolor, add drop shadows, or place the mark on low-contrast backgrounds without the embedded obsidian field.
- Pair the mark with the wordmark text “QuantLoom” in the UI sans stack.

## 3. Color Tokens

All tokens below map 1:1 to CSS custom properties in `web/src/index.css`. Light theme is the `:root` default; dark theme is activated by `.dark` on `<html>`.

### 3.1 Daylight Light Theme

Surfaces: `#f8fafc` canvas and `#ffffff` panels. Primary ink: `#0f172a`.

| Token | Value | Role |
|---|---|---|
| `--ql-bg` | `#f8fafc` | App canvas |
| `--ql-surface` | `#ffffff` | Primary panels/cards |
| `--ql-surface-muted` | `#f1f5f9` | Inset rows, subtle controls |
| `--ql-surface-elevated` | `#ffffff` | Popovers/modals |
| `--ql-border` | `#cbd5e1` | Crisp panel/row dividers |
| `--ql-border-strong` | `#94a3b8` | Emphasized borders/inputs |
| `--ql-fg` | `#0f172a` | Primary slate ink (17.85:1 on white) |
| `--ql-muted` | `#475569` | Secondary text (7.58:1 on white) |
| `--ql-subtle` | `#64748b` | Tertiary metadata only (4.76:1 on white) |
| `--ql-accent` | `#4338ca` | Primary indigo actions/links (7.90:1 on white) |
| `--ql-accent-strong` | `#3730a3` | Hover/pressed accent |
| `--ql-accent-soft` | `#eef2ff` | Accent-tinted surface |
| `--ql-accent-violet` | `#6d28d9` | Secondary violet highlight (7.10:1 on white) |
| `--ql-focus-ring` | `#4338ca` | Keyboard focus ring |
| `--ql-amber` | `#b45309` | Amber highlight/warning text (5.02:1 on white) |
| `--ql-amber-soft` | `#fffbeb` | Amber badge/notice background |
| `--ql-amber-border` | `#fcd34d` | Amber badge/notice border |
| `--ql-success` | `#047857` | Bullish/positive text (5.48:1 on white) |
| `--ql-success-soft` | `#ecfdf5` | Bullish/positive background |
| `--ql-success-border` | `#6ee7b7` | Bullish/positive border |
| `--ql-danger` | `#be123c` | Bearish/negative text (6.29:1 on white) |
| `--ql-danger-soft` | `#fff1f2` | Bearish/negative background |
| `--ql-danger-border` | `#fda4af` | Bearish/negative border |

### 3.2 Black-Glass Dark Theme

Surfaces: `#070b14` obsidian canvas and `#0f172a` navy panels, with `#1e293b` crisp borders.

| Token | Value | Role |
|---|---|---|
| `--ql-bg` | `#070b14` | App canvas (obsidian) |
| `--ql-surface` | `#0f172a` | Primary panels/cards (navy) |
| `--ql-surface-muted` | `#131c2e` | Inset rows, subtle controls |
| `--ql-surface-elevated` | `#0f172a` | Popovers/modals |
| `--ql-border` | `#1e293b` | Crisp panel/row dividers |
| `--ql-border-strong` | `#334155` | Emphasized borders/inputs |
| `--ql-fg` | `#f8fafc` | Primary ink (17.06:1 on navy) |
| `--ql-muted` | `#94a3b8` | Secondary text (6.96:1 on navy) |
| `--ql-subtle` | `#7c8ba1` | Tertiary metadata only |
| `--ql-accent` | `#818cf8` | Primary indigo accent (5.98:1 on navy) |
| `--ql-accent-strong` | `#6366f1` | Hover/pressed accent |
| `--ql-accent-soft` | `#1e1b4b` | Accent-tinted surface |
| `--ql-accent-violet` | `#a78bfa` | Secondary violet highlight (7.23:1 on canvas) |
| `--ql-focus-ring` | `#818cf8` | Keyboard focus ring |
| `--ql-amber` | `#fbbf24` | Dark amber highlight/warning text (11.79:1 on canvas) |
| `--ql-amber-soft` | `#2a1c05` | Amber badge/notice background |
| `--ql-amber-border` | `#92400e` | Amber badge/notice border |
| `--ql-success` | `#34d399` | Emerald bullish/positive text (10.24:1 on canvas) |
| `--ql-success-soft` | `#052e24` | Bullish/positive background |
| `--ql-success-border` | `#065f46` | Bullish/positive border |
| `--ql-danger` | `#fb7185` | Rose bearish/negative text (7.31:1 on canvas) |
| `--ql-danger-soft` | `#3b1220` | Bearish/negative background |
| `--ql-danger-border` | `#9f1239` | Bearish/negative border |

Accessibility rule: body and UI text tokens must maintain **> 4.5:1** contrast against their paired surface in both themes. Verify any new token pair before adoption.

## 4. Typography & Numeric Alignment

- UI/body stack: `ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif`.
- Use compact, high-legibility sizes: 12–13px for table metadata, 13–14px for dense cells, 16–24px for panel headings.
- Uppercase section labels use `letter-spacing: 0.12em–0.18em` and `--ql-muted`.
- **Mandatory tabular figures:** every price, Greeks, open-interest (OI), quantity, and P&L cell MUST include one of the utilities below (defined in `web/src/index.css` with `font-variant-numeric: tabular-nums lining-nums`).

| Utility class | Apply to |
|---|---|
| `.ql-price` | LTP, OHLC, bid/ask, strike, spread |
| `.ql-greek` | Delta, gamma, vega, theta, rho, IV |
| `.ql-oi` | Open interest, change in OI, volume, PCR OI |
| `.ql-pnl` | Realized/unrealized P&L, MTM, returns |
| `.ql-num` | Other aligned numeric cells |
| `.tabular-nums` | Tailwind-compatible generic numeric utility |

Rules:

- Right-align numeric columns and headers.
- Never use proportional figures for live-updating data; columns must not jitter on tick updates.
- Pair directional numeric changes with `+`/`−` signs and semantic bullish/bearish tokens.

## 5. Data Provenance Badge Tokens

Every data panel must expose exactly one provenance badge using these fixed labels and tokens. Badge classes extend `.ql-badge` (pill shape, uppercase, 11px bold, 1px border).

| Badge token | Class | Dark bg / fg / border | Light bg / fg / border | Meaning |
|---|---|---|---|---|
| `LIVE_WS` | `.ql-badge-live-ws` | `#052e24` / `#34d399` / `#065f46` | `#ecfdf5` / `#047857` / `#6ee7b7` | Streaming live WebSocket data |
| `DELAYED` | `.ql-badge-delayed` | `#2a1c05` / `#fbbf24` / `#92400e` | `#fffbeb` / `#92400e` / `#fcd34d` | Provider-delayed quote/feed |
| `CACHED` | `.ql-badge-cached` | `#1e1b4b` / `#a5b4fc` / `#4338ca` | `#eef2ff` / `#4338ca` / `#a5b4fc` | Served from local/edge cache |
| `STALE` | `.ql-badge-stale` | `#3b1220` / `#fb7185` / `#9f1239` | `#fff1f2` / `#be123c` / `#fda4af` | Data breached freshness SLA |

Mapping from API provenance (`docs/API_CONTRACTS.md`):

| API `freshness` / source context | UI badge |
|---|---|
| `live` over WebSocket stream | `LIVE_WS` |
| `delayed` | `DELAYED` |
| `cached` | `CACHED` |
| `stale` | `STALE` |

## 6. Spacing, Shape & Focus

- Spacing base: 4px scale (`4, 8, 12, 16, 24, 32, 48`).
- Panel/card radius: 12–16px; input/button radius: 8px; badges: full pill.
- Borders: 1px `--ql-border`; active/focus border uses `--ql-accent`.
- Focus visible: 2px ring using `--ql-focus-ring` with 2px offset; never remove focus indicators.
- Shadows are minimal and reserved for elevated overlays; flat bordered panels are the default in both themes.
- Keyboard and screen-reader labels are mandatory for icon-only buttons.
