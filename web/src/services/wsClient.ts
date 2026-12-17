/**
 * Resilient `/ws/market` WebSocket manager.
 *
 * - Derives `ws://` or `wss://` from `window.location` so the same bundle works
 *   behind the Vite dev proxy and on an HTTPS deployment.
 * - `subscribe(channel, listener)` / `unsubscribe(channel, listener)` ref-count
 *   per channel: the server only sees subscribe/unsubscribe frames when the
 *   first listener arrives or the last listener leaves.
 * - Heartbeat `ping` frames keep proxies from closing an idle socket.
 * - Exponential backoff reconnects after an unexpected drop and replays all
 *   active subscriptions once the socket reopens.
 */

import type { WsClientMessage, WsServerMessage } from "../types/workspace";

export type MarketListener = (message: WsServerMessage) => void;

const HEARTBEAT_INTERVAL_MS = 20_000;
const BASE_RECONNECT_MS = 1_000;
const MAX_RECONNECT_MS = 15_000;

/** Derive the market socket URL from the current page origin. */
export function resolveMarketSocketUrl(): string {
  if (typeof window === "undefined" || !window.location) {
    return "ws://127.0.0.1:8000/ws/market";
  }
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${window.location.host}/ws/market`;
}

export class MarketSocket {
  private readonly url: string;
  private socket: WebSocket | null = null;
  private readonly listeners = new Map<string, Set<MarketListener>>();
  private reconnectAttempts = 0;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private heartbeatTimer: ReturnType<typeof setInterval> | null = null;
  private closedByClient = false;

  constructor(url?: string) {
    this.url = url ?? resolveMarketSocketUrl();
  }

  /** Subscribe to one `VENUE:SYMBOL` channel. Returns an unsubscribe callback. */
  subscribe(channel: string, listener: MarketListener): () => void {
    const existing = this.listeners.get(channel);
    if (existing) {
      existing.add(listener);
    } else {
      this.listeners.set(channel, new Set([listener]));
      this.send({ op: "subscribe", channels: [channel] });
    }
    this.ensureConnection();
    return () => this.unsubscribe(channel, listener);
  }

  /** Remove one listener; drops the channel and socket when nothing remains. */
  unsubscribe(channel: string, listener: MarketListener): void {
    const existing = this.listeners.get(channel);
    if (!existing) return;
    existing.delete(listener);
    if (existing.size > 0) return;

    this.listeners.delete(channel);
    this.send({ op: "unsubscribe", channels: [channel] });
    if (this.listeners.size === 0) {
      this.disconnect();
    }
  }

  /** True when the underlying socket is open. */
  isOpen(): boolean {
    return this.socket !== null && this.socket.readyState === 1;
  }

  /** Channels that currently have at least one listener. */
  activeChannels(): string[] {
    return [...this.listeners.keys()];
  }

  /** Close the socket and cancel every pending timer (used on unmount / tests). */
  disconnect(): void {
    this.closedByClient = true;
    this.clearReconnectTimer();
    this.stopHeartbeat();
    const socket = this.socket;
    this.socket = null;
    if (socket) {
      socket.onopen = null;
      socket.onmessage = null;
      socket.onclose = null;
      socket.onerror = null;
      try {
        socket.close();
      } catch {
        // ignore teardown races
      }
    }
  }

  private ensureConnection(): void {
    if (this.socket || this.listeners.size === 0) return;
    if (typeof WebSocket === "undefined") return;

    this.closedByClient = false;
    const socket = new WebSocket(this.url);
    this.socket = socket;

    socket.onopen = () => {
      this.reconnectAttempts = 0;
      const channels = [...this.listeners.keys()];
      if (channels.length > 0) this.send({ op: "subscribe", channels });
      this.startHeartbeat();
    };

    socket.onmessage = (event: MessageEvent) => {
      this.handleMessage(event.data);
    };

    socket.onclose = () => {
      this.stopHeartbeat();
      this.socket = null;
      if (!this.closedByClient && this.listeners.size > 0) {
        this.scheduleReconnect();
      }
    };

    socket.onerror = () => {
      // `onclose` always follows a transport error; reconnect is handled there.
    };
  }

  private scheduleReconnect(): void {
    if (this.reconnectTimer !== null) return;
    const delay = Math.min(
      BASE_RECONNECT_MS * 2 ** this.reconnectAttempts,
      MAX_RECONNECT_MS,
    );
    this.reconnectAttempts += 1;
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null;
      this.ensureConnection();
    }, delay);
  }

  private startHeartbeat(): void {
    this.stopHeartbeat();
    this.heartbeatTimer = setInterval(() => {
      this.send({ op: "ping", channels: [] });
    }, HEARTBEAT_INTERVAL_MS);
  }

  private stopHeartbeat(): void {
    if (this.heartbeatTimer !== null) {
      clearInterval(this.heartbeatTimer);
      this.heartbeatTimer = null;
    }
  }

  private clearReconnectTimer(): void {
    if (this.reconnectTimer !== null) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
  }

  private send(frame: WsClientMessage): void {
    const socket = this.socket;
    if (!socket || socket.readyState !== 1) return;
    try {
      socket.send(JSON.stringify(frame));
    } catch {
      // A send failure is followed by onclose, which drives the reconnect.
    }
  }

  private handleMessage(raw: unknown): void {
    if (typeof raw !== "string") return;
    let decoded: WsServerMessage;
    try {
      decoded = JSON.parse(raw) as WsServerMessage;
    } catch {
      return;
    }
    if (!decoded || typeof decoded.op !== "string") return;
    const channelListeners = this.listeners.get(decoded.channel);
    if (!channelListeners) return;
    for (const listener of channelListeners) {
      listener(decoded);
    }
  }
}

/** Shared singleton used by the React hooks. */
export const marketSocket = new MarketSocket();
