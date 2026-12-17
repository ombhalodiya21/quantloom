/**
 * Phase 5 — Unified Decision OS shell & dual-theme chart workspace.
 *
 * Deterministic Vitest suite: fetch, WebSocket, ResizeObserver and
 * Lightweight Charts are mocked; Dexie runs against fake-indexeddb.
 */

import "fake-indexeddb/auto";

import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const lwcMock = vi.hoisted(() => {
  const CandlestickSeries = { type: "Candlestick" };
  const HistogramSeries = { type: "Histogram" };
  return {
    CandlestickSeries,
    HistogramSeries,
    ColorType: { Solid: "solid", VerticalGradient: "gradient" },
    createChart: vi.fn(),
  };
});

vi.mock("lightweight-charts", () => ({
  createChart: lwcMock.createChart,
  CandlestickSeries: lwcMock.CandlestickSeries,
  HistogramSeries: lwcMock.HistogramSeries,
  ColorType: lwcMock.ColorType,
}));

import App from "../App";
import { MarketChart } from "../components/MarketChart";
import { localDb } from "../services/localDb";
import { createUserStateAdapter } from "../services/userStateAdapter";
import type { WatchlistItem } from "../types/workspace";

// ---------------------------------------------------------------------------
// Fixtures
// ---------------------------------------------------------------------------

const PROVENANCE = {
  source: "yfinance",
  tier: "free",
  freshness: "delayed",
  fetched_at: "2026-12-17T12:00:00Z",
  latency_ms: 12.4,
};

const HEALTH = {
  status: "ok",
  version: "2.0.0-alpha.1",
  mode: "local",
  auth_required: false,
  broker_execution_enabled: false,
  user_db_enabled: true,
  r2_enabled: false,
  duckdb_version: "2.0.1",
  active_ws_channels: [],
  active_ws_connections: 0,
};

const INSTRUMENTS = [
  {
    canonical_id: "NSE:RELIANCE",
    symbol: "RELIANCE",
    venue: "NSE",
    asset_class: "india_equity",
    name: "Reliance Industries Limited",
    currency: "INR",
    timezone: "Asia/Kolkata",
    tick_size: null,
    lot_size: null,
    isin: null,
    active: true,
  },
  {
    canonical_id: "NFO:NIFTY",
    symbol: "NIFTY",
    venue: "NFO",
    asset_class: "india_fno",
    name: "NIFTY 50 Index",
    currency: "INR",
    timezone: "Asia/Kolkata",
    tick_size: null,
    lot_size: null,
    isin: null,
    active: true,
  },
  {
    canonical_id: "IDX:SPX",
    symbol: "SPX",
    venue: "IDX",
    asset_class: "global_index",
    name: "S&P 500 Index",
    currency: "USD",
    timezone: "America/New_York",
    tick_size: null,
    lot_size: null,
    isin: null,
    active: true,
  },
  {
    canonical_id: "COMEX:GC",
    symbol: "GC",
    venue: "COMEX",
    asset_class: "commodity",
    name: "Gold Futures",
    currency: "USD",
    timezone: "America/New_York",
    tick_size: null,
    lot_size: null,
    isin: null,
    active: true,
  },
  {
    canonical_id: "FX:USDINR",
    symbol: "USDINR",
    venue: "FX",
    asset_class: "forex",
    name: "US Dollar / Indian Rupee",
    currency: "INR",
    timezone: "Asia/Kolkata",
    tick_size: null,
    lot_size: null,
    isin: null,
    active: true,
  },
  {
    canonical_id: "US:NVDA",
    symbol: "NVDA",
    venue: "US",
    asset_class: "us_equity",
    name: "NVIDIA Corporation",
    currency: "USD",
    timezone: "America/New_York",
    tick_size: null,
    lot_size: null,
    isin: null,
    active: true,
  },
  {
    canonical_id: "CRYPTO:BTCUSDT",
    symbol: "BTCUSDT",
    venue: "CRYPTO",
    asset_class: "crypto",
    name: "Bitcoin / TetherUS",
    currency: "USD",
    timezone: "UTC",
    tick_size: null,
    lot_size: null,
    isin: null,
    active: true,
  },
];

const BARS = [
  {
    canonical_id: "NSE:RELIANCE",
    timeframe: "1d",
    timestamp: "2026-12-16T00:00:00Z",
    open: 2890.0,
    high: 2920.0,
    low: 2875.0,
    close: 2905.5,
    volume: 1_234_567,
    vwap: null,
    open_interest: null,
    turnover: null,
    source: "yfinance",
  },
  {
    canonical_id: "NSE:RELIANCE",
    timeframe: "1d",
    timestamp: "2026-12-17T00:00:00Z",
    open: 2906.0,
    high: 2950.0,
    low: 2899.0,
    close: 2942.25,
    volume: 2_345_678,
    vwap: null,
    open_interest: null,
    turnover: null,
    source: "yfinance",
  },
];

const CALENDAR = {
  india_equity: true,
  india_fno: true,
  global_index: false,
  commodity: false,
  forex: true,
  us_equity: false,
  crypto: true,
};

function envelope(data: unknown) {
  return { data, provenance: PROVENANCE, warnings: [] as string[] };
}

function jsonResponse(payload: unknown, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => payload,
  } as unknown as Response;
}

// ---------------------------------------------------------------------------
// Browser API mocks
// ---------------------------------------------------------------------------

class FakeWebSocket {
  static instances: FakeWebSocket[] = [];
  url: string;
  readyState = 0;
  onopen: ((event: Event) => void) | null = null;
  onmessage: ((event: MessageEvent) => void) | null = null;
  onclose: ((event: CloseEvent) => void) | null = null;
  onerror: ((event: Event) => void) | null = null;
  sent: string[] = [];

  constructor(url: string | URL) {
    this.url = String(url);
    FakeWebSocket.instances.push(this);
  }

  send(data: string) {
    this.sent.push(data);
  }

  close() {
    this.readyState = 3;
    this.onclose?.(new CloseEvent("close"));
  }

  addEventListener() {}

  removeEventListener() {}

  dispatchEvent() {
    return true;
  }
}

class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}

function createSeriesMock() {
  return {
    setData: vi.fn(),
    update: vi.fn(),
    applyOptions: vi.fn(),
    priceScale: vi.fn(() => ({ applyOptions: vi.fn(), width: vi.fn(() => 0) })),
  };
}

function createChartMock() {
  const candle = createSeriesMock();
  const volume = createSeriesMock();
  const timeScale = { fitContent: vi.fn(), applyOptions: vi.fn() };
  const addSeries = vi.fn((definition: unknown) =>
    definition === lwcMock.CandlestickSeries ? candle : volume,
  );
  const chart = {
    addSeries,
    applyOptions: vi.fn(),
    remove: vi.fn(),
    timeScale: vi.fn(() => timeScale),
    subscribeCrosshairMove: vi.fn(),
    priceScale: vi.fn(() => ({ applyOptions: vi.fn(), width: vi.fn(() => 0) })),
  };
  return { chart, candle, volume, timeScale, addSeries };
}

type ChartMocks = ReturnType<typeof createChartMock>;

let chartMocks: ChartMocks;
let fetchMock: ReturnType<typeof vi.fn>;
let watchlistRows: WatchlistItem[];

function installFetchMock() {
  fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url =
      typeof input === "string"
        ? input
        : input instanceof URL
          ? input.toString()
          : input.url;
    const method = (init?.method ?? "GET").toUpperCase();

    if (url === "/api/health") return jsonResponse(HEALTH);

    if (url.startsWith("/api/system/feed-mode")) {
      if (method === "POST") {
        const body = JSON.parse(String(init?.body ?? "{}")) as { mode?: string };
        return jsonResponse(envelope({ mode: body.mode ?? "free" }));
      }
      return jsonResponse(envelope({ mode: "free" }));
    }

    if (url.startsWith("/api/market/instruments")) {
      const parsed = new URL(url, "http://localhost");
      const q = parsed.searchParams.get("q")?.toLowerCase() ?? "";
      const assetClass = parsed.searchParams.get("asset_class");
      let items = INSTRUMENTS;
      if (assetClass) items = items.filter((item) => item.asset_class === assetClass);
      if (q) {
        items = items.filter((item) =>
          `${item.canonical_id} ${item.symbol} ${item.name}`.toLowerCase().includes(q),
        );
      }
      return jsonResponse(envelope(items));
    }

    if (url.startsWith("/api/market/bars")) return jsonResponse(envelope(BARS));
    if (url.startsWith("/api/calendar/status")) return jsonResponse(envelope(CALENDAR));

    if (url.startsWith("/api/state/watchlists")) {
      if (method === "GET") return jsonResponse(envelope(watchlistRows));
      if (method === "POST") {
        const item = JSON.parse(String(init?.body ?? "{}")) as WatchlistItem;
        watchlistRows = [...watchlistRows.filter((row) => row.canonical_id !== item.canonical_id), item];
        return jsonResponse(envelope(item));
      }
      if (method === "DELETE") {
        const canonicalId = decodeURIComponent(url.split("/api/state/watchlists/")[1] ?? "");
        watchlistRows = watchlistRows.filter((row) => row.canonical_id !== canonicalId);
        return jsonResponse(envelope({ canonical_id: canonicalId, deleted: true }));
      }
    }

    return jsonResponse(
      { error: { code: "NOT_FOUND", message: `Unhandled request ${method} ${url}`, retryable: false } },
      404,
    );
  });
}

beforeEach(() => {
  document.documentElement.className = "dark";
  delete document.documentElement.dataset.theme;
  window.localStorage.clear();

  watchlistRows = [];
  FakeWebSocket.instances = [];
  installFetchMock();

  vi.stubGlobal("fetch", fetchMock);
  vi.stubGlobal("WebSocket", FakeWebSocket);
  vi.stubGlobal("ResizeObserver", ResizeObserverStub);

  chartMocks = createChartMock();
  lwcMock.createChart.mockReset();
  lwcMock.createChart.mockReturnValue(chartMocks.chart);
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

// ---------------------------------------------------------------------------
// 1. Theme toggle & .dark class persistence
// ---------------------------------------------------------------------------

describe("Phase 5 · Theme toggle", () => {
  it("flips the .dark class on <html> and persists the choice to localStorage", async () => {
    const user = userEvent.setup();
    render(<App />);

    expect(document.documentElement).toHaveClass("dark");

    await user.click(screen.getByRole("button", { name: /switch to light mode/i }));
    expect(document.documentElement).not.toHaveClass("dark");
    expect(window.localStorage.getItem("quantloom-theme")).toBe("light");

    await user.click(screen.getByRole("button", { name: /switch to dark mode/i }));
    expect(document.documentElement).toHaveClass("dark");
    expect(window.localStorage.getItem("quantloom-theme")).toBe("dark");
  });
});

// ---------------------------------------------------------------------------
// 2. Eight-scope switcher & zero login wall
// ---------------------------------------------------------------------------

describe("Phase 5 · Command Center shell", () => {
  it("opens straight into Command Center with zero login wall and switches scopes", async () => {
    const user = userEvent.setup();
    render(<App />);

    // Command Center is the default workspace tab.
    expect(screen.getByRole("tab", { name: /command center/i })).toHaveAttribute(
      "aria-selected",
      "true",
    );

    // Zero login wall: no auth inputs, no password field, no sign-in copy.
    expect(document.querySelector('input[type="password"]')).toBeNull();
    expect(screen.queryByRole("textbox", { name: /password/i })).not.toBeInTheDocument();
    expect(screen.queryByText(/sign in/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/log in/i)).not.toBeInTheDocument();

    // All eight TopBar scopes are present.
    for (const label of [
      "India",
      "F&O",
      "Indices",
      "Commodities",
      "Forex",
      "US",
      "Crypto",
      "Macro/News",
    ]) {
      expect(screen.getByRole("button", { name: label })).toBeInTheDocument();
    }

    // Default India scope loads NSE:RELIANCE bars.
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(
          ([url]) =>
            String(url).includes("/api/market/bars") &&
            String(url).includes("canonical_id=NSE%3ARELIANCE"),
        ),
      ).toBe(true);
    });
    expect(await screen.findByTestId("active-symbol")).toHaveTextContent("NSE:RELIANCE");

    // Clicking Crypto switches the active symbol and refetches bars.
    await user.click(screen.getByRole("button", { name: "Crypto" }));
    await waitFor(() => {
      expect(screen.getByTestId("active-symbol")).toHaveTextContent("CRYPTO:BTCUSDT");
    });
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(
          ([url]) =>
            String(url).includes("/api/market/bars") &&
            String(url).includes("canonical_id=CRYPTO%3ABTCUSDT"),
        ),
      ).toBe(true);
    });

    // Macro/News opens the Macro Pulse placeholder tab (no Phase 6 scraper yet).
    await user.click(screen.getByRole("button", { name: "Macro/News" }));
    expect(screen.getByRole("tab", { name: /macro pulse/i })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(screen.getByRole("heading", { name: /macro pulse/i })).toBeInTheDocument();
  });
});

// ---------------------------------------------------------------------------
// 3. Command palette (Ctrl+K)
// ---------------------------------------------------------------------------

describe("Phase 5 · Command palette", () => {
  it("opens on Ctrl+K, filters instruments for BTC, and selects CRYPTO:BTCUSDT", async () => {
    const user = userEvent.setup();
    render(<App />);
    await screen.findByTestId("active-symbol");

    await user.keyboard("{Control>}k{/Control}");
    const dialog = await screen.findByRole("dialog", { name: /search instruments/i });
    const input = within(dialog).getByRole("textbox", { name: /search symbols/i });
    expect(input).toHaveFocus();

    await user.type(input, "BTC");

    const option = await within(dialog).findByRole("option", { name: /BTCUSDT/i });
    expect(within(dialog).queryByRole("option", { name: /RELIANCE/i })).not.toBeInTheDocument();

    await user.click(option);

    await waitFor(() => {
      expect(screen.getByTestId("active-symbol")).toHaveTextContent("CRYPTO:BTCUSDT");
    });
    expect(screen.queryByRole("dialog", { name: /search instruments/i })).not.toBeInTheDocument();

    // Palette queries the backend search endpoint with the typed term.
    expect(fetchMock.mock.calls.some(([url]) => String(url).includes("/api/market/instruments") && String(url).includes("q=BTC"))).toBe(true);
  });
});

// ---------------------------------------------------------------------------
// 4. Dual-mode user-state adapter
// ---------------------------------------------------------------------------

describe("Phase 5 · Dual-mode user state adapter", () => {
  it("public mode persists the watchlist in Dexie with zero server mutation calls", async () => {
    await localDb.watchlists.clear();
    const adapter = createUserStateAdapter("public");

    await adapter.addToWatchlist({
      canonical_id: "CRYPTO:BTCUSDT",
      symbol: "BTCUSDT",
      asset_class: "crypto",
      added_at: "2026-12-17T12:00:00Z",
      notes: null,
    });

    const listed = await adapter.listWatchlist();
    expect(listed).toHaveLength(1);
    expect(listed[0]).toMatchObject({
      canonical_id: "CRYPTO:BTCUSDT",
      symbol: "BTCUSDT",
      asset_class: "crypto",
    });

    // Zero server mutations in public mode.
    expect(fetchMock).not.toHaveBeenCalled();
    expect(
      fetchMock.mock.calls.some(([url]) => String(url).includes("/api/state/watchlists")),
    ).toBe(false);

    await adapter.removeFromWatchlist("CRYPTO:BTCUSDT");
    expect(await adapter.listWatchlist()).toHaveLength(0);
    await localDb.watchlists.clear();
  });

  it("local mode writes the watchlist through POST /api/state/watchlists", async () => {
    const adapter = createUserStateAdapter("local");

    const saved = await adapter.addToWatchlist({
      canonical_id: "NSE:RELIANCE",
      symbol: "RELIANCE",
      asset_class: "india_equity",
      added_at: "2026-12-17T12:00:00Z",
      notes: null,
    });
    expect(saved.canonical_id).toBe("NSE:RELIANCE");

    expect(fetchMock).toHaveBeenCalledWith(
      "/api/state/watchlists",
      expect.objectContaining({ method: "POST" }),
    );

    const listed = await adapter.listWatchlist();
    expect(listed).toHaveLength(1);
    expect(listed[0].canonical_id).toBe("NSE:RELIANCE");

    await adapter.removeFromWatchlist("NSE:RELIANCE");
    expect(
      fetchMock.mock.calls.some(
        ([url, init]) =>
          String(url).includes("/api/state/watchlists/NSE%3ARELIANCE") &&
          (init as RequestInit | undefined)?.method === "DELETE",
      ),
    ).toBe(true);
  });
});

// ---------------------------------------------------------------------------
// 5. Lightweight Charts v5, timestamps in seconds, provenance, re-theme
// ---------------------------------------------------------------------------

describe("Phase 5 · MarketChart", () => {
  it("uses the v5 addSeries API, Unix-second timestamps, and re-themes without recreating the chart", async () => {
    const { rerender, unmount } = render(
      <MarketChart
        canonicalId="NSE:RELIANCE"
        symbol="RELIANCE"
        timeframe="1d"
        onTimeframeChange={() => {}}
        adjusted={false}
        onAdjustedChange={() => {}}
        theme="dark"
      />,
    );

    await waitFor(() => {
      const loaded = chartMocks.candle.setData.mock.calls.some(
        ([data]) => Array.isArray(data) && data.length === 2,
      );
      expect(loaded).toBe(true);
    });

    // Chart created once with autoSize + attribution logo.
    expect(lwcMock.createChart).toHaveBeenCalledTimes(1);
    const createArgs = lwcMock.createChart.mock.calls[0] as [
      HTMLElement,
      { autoSize: boolean; layout: { attributionLogo: boolean } },
    ];
    expect(createArgs[1].autoSize).toBe(true);
    expect(createArgs[1].layout.attributionLogo).toBe(true);

    // v5 addSeries API (never v4 addCandlestickSeries).
    expect(chartMocks.addSeries).toHaveBeenCalledTimes(2);
    expect(chartMocks.addSeries.mock.calls[0][0]).toBe(lwcMock.CandlestickSeries);
    expect(chartMocks.addSeries.mock.calls[1][0]).toBe(lwcMock.HistogramSeries);
    expect(chartMocks.chart.addSeries).toBeDefined();
    expect((chartMocks.chart as Record<string, unknown>).addCandlestickSeries).toBeUndefined();

    // ISO timestamps converted to Unix seconds, strictly ascending.
    const candleCall = chartMocks.candle.setData.mock.calls.find(
      ([data]) => Array.isArray(data) && data.length === 2,
    );
    const candleData = candleCall?.[0] as Array<{ time: number }>;
    expect(candleData).toHaveLength(2);
    const expectedFirst = Math.floor(Date.parse("2026-12-16T00:00:00Z") / 1000);
    const expectedSecond = Math.floor(Date.parse("2026-12-17T00:00:00Z") / 1000);
    expect(candleData[0].time).toBe(expectedFirst);
    expect(candleData[1].time).toBe(expectedSecond);
    expect(candleData[0].time).toBeLessThan(10_000_000_000); // seconds, not milliseconds
    expect(candleData[1].time).toBeGreaterThan(candleData[0].time);

    const volumeCall = chartMocks.volume.setData.mock.calls.find(
      ([data]) => Array.isArray(data) && data.length === 2,
    );
    const volumeData = volumeCall?.[0] as Array<{ time: number; value: number }>;
    expect(volumeData.map((point) => point.time)).toEqual(candleData.map((point) => point.time));

    // Provenance badge reflects the REST envelope.
    const badge = await screen.findByTestId("provenance-badge");
    expect(badge).toHaveTextContent(/DELAYED/i);
    expect(badge).toHaveTextContent(/yfinance/i);
    expect(badge).toHaveTextContent(/12\.4 ms/i);

    // Theme change calls applyOptions on the existing chart only.
    chartMocks.chart.applyOptions.mockClear();
    rerender(
      <MarketChart
        canonicalId="NSE:RELIANCE"
        symbol="RELIANCE"
        timeframe="1d"
        onTimeframeChange={() => {}}
        adjusted={false}
        onAdjustedChange={() => {}}
        theme="light"
      />,
    );

    await waitFor(() => expect(chartMocks.chart.applyOptions).toHaveBeenCalled());
    expect(lwcMock.createChart).toHaveBeenCalledTimes(1);

    const lightOptions = chartMocks.chart.applyOptions.mock.calls.at(-1)?.[0] as {
      layout: { background: { color: string } };
    };
    expect(lightOptions.layout.background.color).toBe("#ffffff");

    unmount();
    expect(chartMocks.chart.remove).toHaveBeenCalledTimes(1);
  });
});
