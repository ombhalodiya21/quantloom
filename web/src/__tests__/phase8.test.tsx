/**
 * Phase 8 — India F&O Command Center & cash-market flow UI.
 *
 * Deterministic Vitest suite: fetch, WebSocket, ResizeObserver, and
 * Lightweight Charts are mocked. No network or real storage is touched.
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
import { OptionChainWorkspace } from "../components/OptionChainWorkspace";
import { fetchOptionSnapshots } from "../services/apiClient";
import type {
  BuildupLabel,
  DeliveryFlowItem,
  FiiDiiDay,
  OptionChainPayload,
  OptionChainRow,
  OptionLegView,
  OptionType,
} from "../types/workspace";

// ---------------------------------------------------------------------------
// Fixtures
// ---------------------------------------------------------------------------

const NSE_PROVENANCE = {
  source: "nse",
  tier: "free",
  freshness: "delayed",
  fetched_at: "2026-12-18T06:00:00Z",
  latency_ms: 42.5,
};

const STALE_PROVENANCE = {
  source: "parquet-snapshot",
  tier: "cache",
  freshness: "stale",
  fetched_at: "2026-12-18T06:00:00Z",
  latency_ms: 8.2,
};

const FLOW_PROVENANCE = {
  source: "nse-bhavcopy",
  tier: "cache",
  freshness: "cached",
  fetched_at: "2026-12-18T06:00:00Z",
  latency_ms: 3.1,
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

function makeLeg(
  strike: number,
  optionType: OptionType,
  overrides: Partial<OptionLegView> & { buildup?: BuildupLabel } = {},
): OptionLegView {
  return {
    canonical_id: `NFO:NIFTY-20261224-${strike}-${optionType}`,
    strike,
    option_type: optionType,
    ltp: 10,
    bid: 9.5,
    ask: 10.5,
    volume: 100,
    open_interest: 500,
    oi_change: 10,
    price_change: 0,
    iv: 0.18,
    delta: optionType === "CE" ? 0.5 : -0.5,
    gamma: 0.0004,
    theta: -5.2,
    vega: 8.4,
    buildup: "Neutral",
    ...overrides,
  };
}

function makeRow(
  strike: number,
  isAtm: boolean,
  ceOverrides: Partial<OptionLegView>,
  peOverrides: Partial<OptionLegView>,
): OptionChainRow {
  const ce = makeLeg(strike, "CE", ceOverrides);
  const pe = makeLeg(strike, "PE", peOverrides);
  return {
    strike,
    is_atm: isAtm,
    ce,
    pe,
    call_buildup: ce.buildup,
    put_buildup: pe.buildup,
  };
}

const CHAIN_PAYLOAD: OptionChainPayload = {
  underlying: "NFO:NIFTY",
  expiry_date: "2026-12-24",
  spot: 25_000,
  lot_size: 65,
  atm_strike: 25_000,
  atm_straddle_price: 120,
  expected_move_pct: 0.48,
  pcr_oi: 0.97,
  pcr_volume: 0.95,
  max_pain: 25_000,
  iv_skew_25d: 0.012,
  total_ce_oi: 3_700,
  total_pe_oi: 3_600,
  total_ce_volume: 2_000,
  total_pe_volume: 1_900,
  call_wall_strike: 25_000,
  put_wall_strike: 25_000,
  zero_gamma_flip: 24_960,
  total_net_gex: 123_456.78,
  rows: [
    makeRow(
      24_900,
      false,
      {
        ltp: 160,
        open_interest: 1_000,
        oi_change: 100,
        price_change: 5,
        delta: 0.62,
        gamma: 0.0005,
        buildup: "Long Buildup",
      },
      {
        ltp: 25,
        open_interest: 900,
        oi_change: 40,
        price_change: -1,
        delta: -0.12,
        buildup: "Short Buildup",
      },
    ),
    makeRow(
      25_000,
      true,
      {
        ltp: 60,
        open_interest: 1_500,
        oi_change: 80,
        price_change: -2,
        delta: 0.38,
        buildup: "Short Buildup",
      },
      {
        ltp: 60,
        open_interest: 1_600,
        oi_change: 90,
        price_change: 2,
        delta: -0.4,
        buildup: "Long Buildup",
      },
    ),
    makeRow(
      25_100,
      false,
      {
        ltp: 20,
        open_interest: 1_200,
        oi_change: -70,
        price_change: -3,
        delta: 0.18,
        buildup: "Long Unwinding",
      },
      {
        ltp: 140,
        open_interest: 1_100,
        oi_change: -50,
        price_change: 4,
        delta: -0.63,
        buildup: "Short Covering",
      },
    ),
  ],
  available_expiries: ["2026-12-24", "2026-12-31"],
  gex_points: [
    {
      strike: 24_900,
      call_oi: 1_000,
      put_oi: 900,
      call_gex: 800,
      put_gex: -300,
      net_gex: 500,
    },
    {
      strike: 25_000,
      call_oi: 1_500,
      put_oi: 1_600,
      call_gex: 1_200,
      put_gex: -900,
      net_gex: 300,
    },
    {
      strike: 25_100,
      call_oi: 1_200,
      put_oi: 1_100,
      call_gex: 300,
      put_gex: -1_100,
      net_gex: -800,
    },
  ],
  source: "nse",
  delayed: true,
  snapshot_ts: null,
};

const DELIVERY_ROWS: DeliveryFlowItem[] = [
  {
    canonical_id: "NSE:RELIANCE",
    symbol: "RELIANCE",
    trade_date: "2026-12-18",
    close: 2_950.25,
    traded_qty: 150_000,
    deliverable_qty: 90_000,
    delivery_pct: 60,
    avg_20d_delivery_pct: 20,
    spike_ratio: 3,
    turnover_cr: 150.5,
    is_spike: true,
  },
  {
    canonical_id: "NSE:TCS",
    symbol: "TCS",
    trade_date: "2026-12-18",
    close: 4_100,
    traded_qty: 80_000,
    deliverable_qty: 32_000,
    delivery_pct: 40,
    avg_20d_delivery_pct: 25,
    spike_ratio: 1.6,
    turnover_cr: 98.4,
    is_spike: true,
  },
];

const FII_DII_ROWS: FiiDiiDay[] = [
  {
    trade_date: "2026-12-17",
    fii_net_cr: -320.5,
    dii_net_cr: 250.25,
    fii_buy_cr: 8_000,
    fii_sell_cr: 8_320.5,
    dii_buy_cr: 6_000,
    dii_sell_cr: 5_749.75,
    source: "nse",
  },
  {
    trade_date: "2026-12-18",
    fii_net_cr: 200,
    dii_net_cr: -150,
    fii_buy_cr: 1_000,
    fii_sell_cr: 800,
    dii_buy_cr: 500,
    dii_sell_cr: 650,
    source: "nse",
  },
];

// ---------------------------------------------------------------------------
// Browser mocks
// ---------------------------------------------------------------------------

class FakeWebSocket {
  readyState = 0;
  onopen: ((event: Event) => void) | null = null;
  onmessage: ((event: MessageEvent) => void) | null = null;
  onclose: ((event: CloseEvent) => void) | null = null;
  onerror: ((event: Event) => void) | null = null;
  constructor(public url: string) {}
  send() {}
  close() {
    this.readyState = 3;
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

function jsonResponse(payload: unknown, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => payload,
  } as unknown as Response;
}

function envelope(
  data: unknown,
  provenance: typeof NSE_PROVENANCE = NSE_PROVENANCE,
  warnings: string[] = [],
) {
  return { data, provenance, warnings };
}

let fetchMock: ReturnType<typeof vi.fn>;
let chainRequests: string[];
let deliveryRequests: string[];
let fiiDiiRequests: string[];
let chainFailure: { status: number; code: string; message: string } | null;
let chainOverride: { envelope: ReturnType<typeof envelope> } | null;
let emptyFlow: boolean;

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
      return jsonResponse(envelope({ mode: "free" }));
    }
    if (url.startsWith("/api/calendar/status")) {
      return jsonResponse(
        envelope({
          india_equity: true,
          india_fno: true,
          global_index: false,
          commodity: false,
          forex: true,
          us_equity: false,
          crypto: true,
        }),
      );
    }
    if (url.startsWith("/api/state/watchlists")) {
      if (method === "GET") return jsonResponse(envelope([]));
      return jsonResponse(envelope({ canonical_id: "NFO:NIFTY", deleted: true }));
    }
    if (url.startsWith("/api/market/instruments")) return jsonResponse(envelope([]));
    if (url.startsWith("/api/market/bars")) return jsonResponse(envelope([]));

    if (url.startsWith("/api/fno/chain")) {
      chainRequests.push(url);
      if (chainFailure) {
        return jsonResponse(
          {
            error: {
              code: chainFailure.code,
              message: chainFailure.message,
              retryable: true,
            },
          },
          chainFailure.status,
        );
      }
      if (chainOverride) return jsonResponse(chainOverride.envelope);
      return jsonResponse(envelope(CHAIN_PAYLOAD, NSE_PROVENANCE, []));
    }

    if (url.startsWith("/api/india/flow/delivery")) {
      deliveryRequests.push(url);
      return jsonResponse(
        envelope(emptyFlow ? [] : DELIVERY_ROWS, FLOW_PROVENANCE, emptyFlow ? ["No delivery data."] : []),
      );
    }
    if (url.startsWith("/api/india/flow/fii-dii")) {
      fiiDiiRequests.push(url);
      return jsonResponse(
        envelope(emptyFlow ? [] : FII_DII_ROWS, FLOW_PROVENANCE, emptyFlow ? ["No FII/DII data."] : []),
      );
    }

    return jsonResponse(
      {
        error: {
          code: "NOT_FOUND",
          message: `Unhandled request ${method} ${url}`,
          retryable: false,
        },
      },
      404,
    );
  });
}

function installChartMock() {
  const series = () => ({
    setData: vi.fn(),
    update: vi.fn(),
    applyOptions: vi.fn(),
    priceScale: vi.fn(() => ({ applyOptions: vi.fn(), width: vi.fn(() => 0) })),
  });
  const timeScale = { fitContent: vi.fn(), applyOptions: vi.fn() };
  const chart = {
    addSeries: vi.fn(() => series()),
    applyOptions: vi.fn(),
    remove: vi.fn(),
    timeScale: vi.fn(() => timeScale),
    subscribeCrosshairMove: vi.fn(),
    priceScale: vi.fn(() => ({ applyOptions: vi.fn(), width: vi.fn(() => 0) })),
  };
  lwcMock.createChart.mockReset();
  lwcMock.createChart.mockReturnValue(chart);
  return chart;
}

beforeEach(() => {
  document.documentElement.className = "dark";
  window.localStorage.clear();
  chainRequests = [];
  deliveryRequests = [];
  fiiDiiRequests = [];
  chainFailure = null;
  chainOverride = null;
  emptyFlow = false;

  installFetchMock();
  installChartMock();
  vi.stubGlobal("fetch", fetchMock);
  vi.stubGlobal("WebSocket", FakeWebSocket);
  vi.stubGlobal("ResizeObserver", ResizeObserverStub);
  vi.stubGlobal("requestAnimationFrame", (callback: FrameRequestCallback) => {
    callback(0);
    return 1;
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

// ---------------------------------------------------------------------------
// 1. Option-chain workspace
// ---------------------------------------------------------------------------

describe("Phase 8 · OptionChainWorkspace", () => {
  it("renders chain analytics, GEX profile, buildup labels, and the strike selection hook", async () => {
    const user = userEvent.setup();
    const onSelectStrike = vi.fn();
    render(<OptionChainWorkspace onSelectStrike={onSelectStrike} />);

    expect(await screen.findByTestId("option-chain-workspace")).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByTestId("chain-spot")).toHaveTextContent(/25[,.]000/);
    });

    // Initial fetch targets the default underlying and encodes the canonical id.
    expect(chainRequests[0]).toBe("/api/fno/chain?underlying=NFO%3ANIFTY");

    // Provenance badge: exactly one per data panel, showing source + latency.
    const badges = screen.getAllByTestId("provenance-badge");
    expect(badges).toHaveLength(1);
    expect(badges[0]).toHaveTextContent(/DELAYED/i);
    expect(badges[0]).toHaveTextContent(/nse/i);
    expect(badges[0]).toHaveTextContent(/42\.5 ms/i);

    // Summary metrics with tabular numerals.
    expect(screen.getByTestId("chain-atm-strike")).toHaveTextContent(/25[,.]000/);
    expect(screen.getByTestId("chain-straddle")).toHaveTextContent(/120[.,]00/);
    expect(screen.getByTestId("chain-expected-move")).toHaveTextContent("0.48%");
    expect(screen.getByTestId("chain-pcr-oi")).toHaveTextContent("0.97");
    expect(screen.getByTestId("chain-pcr-volume")).toHaveTextContent("0.95");
    expect(screen.getByTestId("chain-max-pain")).toHaveTextContent(/25[,.]000/);
    expect(screen.getByTestId("chain-call-wall")).toHaveTextContent(/25[,.]000/);
    expect(screen.getByTestId("chain-put-wall")).toHaveTextContent(/25[,.]000/);
    expect(screen.getByTestId("chain-zero-gamma")).toHaveTextContent(/24[,.]960/);
    expect(screen.getByTestId("chain-net-gex")).toHaveTextContent(/123[,.]456/);
    expect(screen.getByTestId("chain-iv-skew")).toHaveTextContent("1.20%");
    expect(screen.getByTestId("chain-spot")).toHaveClass("tabular-nums");

    // GEX/OI chart: SVG accessible chart with one bar group per strike.
    expect(screen.getByTestId("gex-oi-chart")).toBeInTheDocument();
    expect(
      screen.getByRole("img", {
        name: /gamma exposure and call \/ put open interest by strike/i,
      }),
    ).toBeInTheDocument();
    for (const strike of [24_900, 25_000, 25_100]) {
      expect(screen.getByTestId(`gex-bar-${strike}`)).toBeInTheDocument();
    }

    // Deep chain table: ATM marker and all four buildup quadrants.
    const atmRow = screen.getByTestId("chain-row-25000");
    expect(within(atmRow).getByText("ATM")).toBeInTheDocument();
    expect(within(screen.getByTestId("chain-row-24900")).getByText("Long Buildup")).toBeInTheDocument();
    expect(within(screen.getByTestId("chain-row-24900")).getByText("Short Buildup")).toBeInTheDocument();
    expect(within(screen.getByTestId("chain-row-25100")).getByText("Long Unwinding")).toBeInTheDocument();
    expect(within(screen.getByTestId("chain-row-25100")).getByText("Short Covering")).toBeInTheDocument();

    // Row click fires the Phase 9 hook without rendering a payoff builder.
    const selectedRow = screen.getByTestId("chain-row-25100");
    await user.click(selectedRow);
    expect(onSelectStrike).toHaveBeenCalledTimes(1);
    expect(onSelectStrike).toHaveBeenCalledWith(25_100, CHAIN_PAYLOAD.rows[2]);
    expect(selectedRow).toHaveAttribute("data-selected", "true");
    expect(screen.queryByText(/payoff builder/i)).not.toBeInTheDocument();

    // Expiry switch refetches with the chosen expiry.
    await user.selectOptions(screen.getByLabelText("Expiry"), "2026-12-31");
    await waitFor(() => {
      expect(
        chainRequests.some((url) => url.includes("expiry=2026-12-31")),
      ).toBe(true);
    });

    // Underlying switch resets the expiry and queries the new canonical id.
    await user.selectOptions(screen.getByLabelText("Underlying"), "NFO:BANKNIFTY");
    await waitFor(() => {
      expect(
        chainRequests.some(
          (url) => url === "/api/fno/chain?underlying=NFO%3ABANKNIFTY",
        ),
      ).toBe(true);
    });
  });

  it("shows stale-snapshot warnings with a STALE evidence badge", async () => {
    chainOverride = {
      envelope: envelope(
        { ...CHAIN_PAYLOAD, source: "parquet-snapshot", snapshot_ts: "2026-12-18T06:00:00Z" },
        STALE_PROVENANCE,
        ["NSE option chain unavailable (HTTP 403); serving the latest archived snapshot."],
      ),
    };

    render(<OptionChainWorkspace />);
    const warning = await screen.findByRole("status");
    expect(warning).toHaveTextContent(/serving the latest archived snapshot/i);
    const badge = screen.getByTestId("provenance-badge");
    expect(badge).toHaveTextContent(/STALE/i);
    expect(badge).toHaveTextContent(/parquet-snapshot/i);
  });

  it("renders a graceful 503 error state instead of crashing", async () => {
    chainFailure = {
      status: 503,
      code: "OPTION_CHAIN_UNAVAILABLE",
      message: "No option chain is available for NFO:NIFTY.",
    };

    render(<OptionChainWorkspace />);
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/Option chain unavailable/i);
    expect(alert).toHaveTextContent(/No option chain is available/);
    expect(screen.queryByTestId("option-chain-table")).not.toBeInTheDocument();
    expect(screen.queryByTestId("provenance-badge")).not.toBeInTheDocument();
  });
});

// ---------------------------------------------------------------------------
// 2. App integration: F&O scope + Flow tab
// ---------------------------------------------------------------------------

describe("Phase 8 · Decision OS integration", () => {
  it("routes the F&O scope to the chain workspace and Flow & Map to India flow panels", async () => {
    const user = userEvent.setup();
    render(<App />);

    // Default Command Center still loads the India equity chart first.
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(([url]) => String(url).includes("/api/market/bars")),
      ).toBe(true);
    });

    // Selecting the F&O scope swaps the chart for the Option Chain workspace.
    await user.click(screen.getByRole("button", { name: "F&O" }));
    expect(await screen.findByTestId("option-chain-workspace")).toBeInTheDocument();
    await waitFor(() => {
      expect(chainRequests.length).toBeGreaterThan(0);
    });
    expect(chainRequests[0]).toContain("underlying=NFO%3ANIFTY");
    expect(await screen.findByTestId("chain-max-pain")).toHaveTextContent(/25[,.]000/);
    expect(screen.getByTestId("intelligence-dock")).toBeInTheDocument();

    // Flow & Map tab now serves the live delivery + FII/DII panels.
    await user.click(screen.getByRole("tab", { name: /flow & map/i }));
    expect(await screen.findByTestId("india-flow-panel")).toBeInTheDocument();

    const deliveryRow = await screen.findByTestId("delivery-row-RELIANCE");
    expect(deliveryRow).toHaveTextContent("RELIANCE");
    expect(deliveryRow).toHaveTextContent("60.00%");
    expect(deliveryRow).toHaveTextContent("3.00×");
    expect(screen.getByTestId("delivery-row-TCS")).toBeInTheDocument();

    const fiiRow = await screen.findByTestId("fii-dii-row-2026-12-18");
    expect(fiiRow).toHaveTextContent(/\+₹200[.,]00 Cr/);
    expect(fiiRow).toHaveTextContent(/−₹150[.,]00 Cr/);

    // One provenance badge per panel (two data panels total).
    const panel = screen.getByTestId("india-flow-panel");
    expect(within(panel).getAllByTestId("provenance-badge")).toHaveLength(2);

    // Request query contracts.
    expect(deliveryRequests[0]).toBe("/api/india/flow/delivery?min_spike=1.5&limit=30");
    expect(fiiDiiRequests[0]).toBe("/api/india/flow/fii-dii?days=20");
  });

  it("shows empty-state copy and API warnings when flow history is unavailable", async () => {
    emptyFlow = true;
    const user = userEvent.setup();
    render(<App />);
    await user.click(screen.getByRole("tab", { name: /flow & map/i }));

    await waitFor(() => {
      expect(screen.getByTestId("india-flow-panel")).toBeInTheDocument();
    });
    expect(
      await screen.findByText(/No delivery spikes at or above 1\.5×/i),
    ).toBeInTheDocument();
    expect(
      await screen.findByText(/No FII \/ DII activity history is available yet/i),
    ).toBeInTheDocument();
    expect(screen.getByText(/No delivery data\./i)).toBeInTheDocument();
    expect(screen.getByText(/No FII\/DII data\./i)).toBeInTheDocument();
  });
});

// ---------------------------------------------------------------------------
// 3. Typed API client helper
// ---------------------------------------------------------------------------

describe("Phase 8 · apiClient helpers", () => {
  it("builds the snapshot query and unwraps the provenance envelope", async () => {
    fetchMock.mockImplementationOnce(async () =>
      jsonResponse(
        envelope(
          [{ canonical_id: "NFO:NIFTY", snapshot_ts: "2026-12-18T06:00:00Z" }],
          FLOW_PROVENANCE,
          [],
        ),
      ),
    );

    const response = await fetchOptionSnapshots("NFO:NIFTY", "2026-12-18");
    expect(fetchMock).toHaveBeenLastCalledWith(
      "/api/fno/snapshots?underlying=NFO%3ANIFTY&trade_date=2026-12-18",
      expect.objectContaining({ headers: expect.any(Headers) }),
    );
    expect(response.data).toEqual([
      { canonical_id: "NFO:NIFTY", snapshot_ts: "2026-12-18T06:00:00Z" },
    ]);
    expect(response.provenance.freshness).toBe("cached");
  });
});
