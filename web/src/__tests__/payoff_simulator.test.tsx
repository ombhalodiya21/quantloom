/**
 * Multi-leg payoff, What-If, presets, 2026 margin and STT UI tests.
 *
 * Deterministic Vitest suite with a mocked REST layer. No network touched.
 */

import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { OptionChainWorkspace } from "../components/OptionChainWorkspace";
import type {
  OptionChainPayload,
  OptionChainRow,
  OptionLegView,
  OptionType,
  PayoffSimulationResult,
  Provenance,
  StrategyPresetMeta,
} from "../types/workspace";

const PROVENANCE = {
  source: "nse",
  tier: "free" as const,
  freshness: "delayed" as const,
  fetched_at: "2026-12-18T06:00:00Z",
  latency_ms: 38.1,
};

const PAYOFF_PROVENANCE = {
  source: "payoff-engine",
  tier: "free" as const,
  freshness: "live" as const,
  fetched_at: "2026-12-18T06:00:01Z",
  latency_ms: 4.2,
};

function makeLeg(
  strike: number,
  optionType: OptionType,
  ltp: number,
): OptionLegView {
  return {
    canonical_id: `NFO:NIFTY-20261224-${strike}-${optionType}`,
    strike,
    option_type: optionType,
    ltp,
    bid: ltp - 0.5,
    ask: ltp + 0.5,
    volume: 1_000,
    open_interest: 5_000,
    oi_change: 50,
    price_change: 1,
    iv: optionType === "CE" ? 0.18 : 0.19,
    delta: optionType === "CE" ? 0.4 : -0.4,
    gamma: 0.0004,
    theta: -5,
    vega: 8,
    buildup: "Neutral",
  };
}

function makeRow(strike: number, isAtm: boolean, ceLtp: number, peLtp: number): OptionChainRow {
  const ce = makeLeg(strike, "CE", ceLtp);
  const pe = makeLeg(strike, "PE", peLtp);
  return {
    strike,
    is_atm: isAtm,
    ce,
    pe,
    call_buildup: ce.buildup,
    put_buildup: pe.buildup,
  };
}

const STRIKES = Array.from({ length: 9 }, (_, index) => 24_600 + index * 100);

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
  total_ce_oi: 45_000,
  total_pe_oi: 44_000,
  total_ce_volume: 9_000,
  total_pe_volume: 8_500,
  call_wall_strike: 25_300,
  put_wall_strike: 24_700,
  zero_gamma_flip: 24_960,
  total_net_gex: 250_000,
  rows: STRIKES.map((strike) => {
    const distance = Math.abs(strike - 25_000);
    const ceLtp = Math.max(240 - distance * 0.7, 5);
    const peLtp = Math.max(240 - distance * 0.7, 5);
    return makeRow(strike, strike === 25_000, ceLtp, peLtp);
  }),
  available_expiries: ["2026-12-24", "2026-12-31"],
  gex_points: STRIKES.map((strike) => ({
    strike,
    call_oi: 5_000,
    put_oi: 4_800,
    call_gex: 1_000,
    put_gex: -800,
    net_gex: 200,
  })),
  source: "nse",
  delayed: true,
  snapshot_ts: null,
};

const PRESETS: StrategyPresetMeta[] = [
  {
    id: "iron_condor",
    name: "Iron Condor",
    bias: "Neutral / Range-bound",
    risk_profile: "Defined risk, capped reward",
    description: "Sell OTM CE/PE and buy wings.",
  },
  {
    id: "short_strangle",
    name: "Short Strangle",
    bias: "Neutral / Low volatility",
    risk_profile: "Undefined risk, premium collection",
    description: "Sell OTM call and put.",
  },
  {
    id: "iron_fly",
    name: "Iron Fly",
    bias: "Neutral / Pin risk",
    risk_profile: "Defined risk, high theta",
    description: "Sell ATM CE/PE and buy wings.",
  },
  {
    id: "bull_call_spread",
    name: "Bull Call Spread",
    bias: "Bullish",
    risk_profile: "Defined risk, limited reward",
    description: "Buy ATM call, sell OTM call.",
  },
  {
    id: "bear_put_spread",
    name: "Bear Put Spread",
    bias: "Bearish",
    risk_profile: "Defined risk, limited reward",
    description: "Buy ATM put, sell OTM put.",
  },
  {
    id: "call_calendar_spread",
    name: "Call Calendar Spread",
    bias: "Neutral / Term-structure",
    risk_profile: "Defined risk, multi-expiry",
    description: "Sell near expiry, buy far expiry.",
  },
];

const SIM_RESULT: PayoffSimulationResult = {
  underlying: "NFO:NIFTY",
  spot: 25_000,
  shifted_spot: 25_000,
  nearest_expiry: "2026-12-24",
  grid: [
    { spot: 24_000, expiry_pnl: -10_000, t_plus_pnl: -8_500 },
    { spot: 24_725, expiry_pnl: 0, t_plus_pnl: 1_200 },
    { spot: 25_000, expiry_pnl: 4_500, t_plus_pnl: 5_100 },
    { spot: 25_275, expiry_pnl: 0, t_plus_pnl: -900 },
    { spot: 26_000, expiry_pnl: -10_000, t_plus_pnl: -7_400 },
  ],
  breakevens: [24_725, 25_275],
  max_profit: 4_500,
  max_loss: -10_000,
  unlimited_profit: false,
  unlimited_loss: false,
  max_profit_display: "4500.00",
  max_loss_display: "-10000.00",
  risk_reward_ratio: 0.45,
  net_cost_adjusted_max_profit: 4_360,
  net_cost_adjusted_max_loss: -10_140,
  total_charges: 140,
  net_greeks: {
    delta: 12.4,
    gamma: -0.0021,
    theta_daily: 185.5,
    vega: -42.3,
  },
  pop_pct: 62.5,
  pop_net_pct: 58.2,
  margin: {
    upfront_premium_required: 0,
    net_credit_received: 4_875,
    estimated_base_span_elm: 16_250,
    expiry_day_extra_elm: 32_500,
    calendar_benefit_lost_on_expiry: true,
    total_estimated_margin: 48_750,
    margin_warnings: [
      "Expiry-day +2% ELM applies to short index options expiring on 2026-12-24.",
      "Calendar spread margin benefit removed on expiry day.",
    ],
    is_estimate: true,
    disclaimer: "Educational estimate only — not a broker margin requirement.",
  },
  costs: {
    brokerage: 160,
    stt: 24.4,
    exchange_charges: 5.7,
    sebi_charges: 0.2,
    stamp_duty: 0.1,
    gst: 29.9,
    total_charges: 220.3,
    assume_square_off: true,
    notes: ["Budget 2026 STT: 0.15% option sale premium."],
    disclaimer: "Educational 2026 charge estimate.",
  },
  warnings: [
    "Expiry-day +2% ELM applies to short index options expiring on 2026-12-24.",
    "Calendar spread margin benefit removed on expiry day.",
  ],
  call_wall: 25_300,
  put_wall: 24_700,
  resolved_legs: [],
  is_estimate: true,
};

function jsonResponse(payload: unknown, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => payload,
  } as unknown as Response;
}

function envelope(
  data: unknown,
  provenance: Provenance = PROVENANCE,
  warnings: string[] = [],
) {
  return { data, provenance, warnings };
}

let fetchMock: ReturnType<typeof vi.fn>;
let simulateRequests: Array<Record<string, unknown>>;
let presetRequests: number;
let simulateResponseData: PayoffSimulationResult;

beforeEach(() => {
  document.documentElement.className = "dark";
  simulateRequests = [];
  presetRequests = 0;
  simulateResponseData = SIM_RESULT;

  fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url =
      typeof input === "string"
        ? input
        : input instanceof URL
          ? input.toString()
          : input.url;
    const method = (init?.method ?? "GET").toUpperCase();

    if (url.startsWith("/api/fno/chain")) {
      return jsonResponse(envelope(CHAIN_PAYLOAD));
    }
    if (url === "/api/fno/payoff/presets") {
      presetRequests += 1;
      return jsonResponse(envelope(PRESETS, PAYOFF_PROVENANCE, []));
    }
    if (url === "/api/fno/payoff/simulate" && method === "POST") {
      const body = JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>;
      simulateRequests.push(body);
      const result: PayoffSimulationResult = {
        ...simulateResponseData,
        shifted_spot:
          25_000 * (1 + Number(body.spot_shift_pct ?? 0) / 100),
      };
      return jsonResponse(envelope(result, PAYOFF_PROVENANCE, result.warnings));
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
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("Payoff · Strategy Builder and payoff simulator", () => {
  it("quick-adds a leg from the chain, opens the drawer, and renders KPIs, warnings, margin & STT", async () => {
    const user = userEvent.setup();
    render(<OptionChainWorkspace />);

    await waitFor(() => {
      expect(screen.getByTestId("chain-spot")).toHaveTextContent(/25[,.]000/);
    });

    // Drawer stays closed until the user adds a leg or opens it explicitly.
    expect(screen.queryByTestId("strategy-builder-drawer")).not.toBeInTheDocument();

    const buyCall = screen.getByTestId("quick-buy-CE-25000");
    expect(buyCall).toHaveAccessibleName(/buy ce 25000/i);
    await user.click(buyCall);

    expect(await screen.findByTestId("strategy-builder-drawer")).toBeInTheDocument();
    expect(screen.getByTestId("strategy-leg-0")).toBeInTheDocument();
    expect(screen.getByTestId("leg-action-0")).toHaveTextContent("BUY");
    expect(screen.getByTestId("leg-strike-0")).toHaveValue(25_000);

    await waitFor(() => {
      expect(simulateRequests.length).toBeGreaterThan(0);
    });
    const request = simulateRequests[simulateRequests.length - 1];
    expect(request.underlying).toBe("NFO:NIFTY");
    expect(request.spot).toBe(25_000);
    const requestLegs = request.legs as Array<Record<string, unknown>>;
    expect(requestLegs).toHaveLength(1);
    expect(requestLegs[0]).toMatchObject({
      instrument_type: "CE",
      action: "BUY",
      strike: 25_000,
      expiry: "2026-12-24",
      lot_size: 65,
    });
    expect(presetRequests).toBeGreaterThanOrEqual(1);

    // Custom SVG payoff chart and legend render without external chart libs.
    expect(await screen.findByTestId("payoff-chart")).toBeInTheDocument();
    expect(
      screen.getByRole("img", { name: /multi-leg strategy payoff chart/i }),
    ).toBeInTheDocument();

    // Payoff KPIs, breakevens, PoP and net Greeks.
    expect(screen.getByTestId("payoff-max-profit")).toHaveTextContent(/\+₹4,500\.00/);
    expect(screen.getByTestId("payoff-max-loss")).toHaveTextContent(/−₹10,000\.00/);
    expect(screen.getByTestId("payoff-breakevens")).toHaveTextContent("24,725 / 25,275");
    expect(screen.getByTestId("payoff-pop")).toHaveTextContent("62.5% / net 58.2%");
    const greeks = screen.getByTestId("payoff-greeks");
    expect(greeks).toHaveTextContent(/\+12\.400/);
    expect(greeks).toHaveTextContent(/\+185\.50/);

    // Mandatory 2026 SEBI expiry-day ELM and calendar-spread warnings.
    expect(screen.getByTestId("payoff-expiry-elm-banner")).toHaveTextContent(
      /\+2% Expiry-Day ELM/i,
    );
    expect(screen.getByTestId("payoff-calendar-banner")).toHaveTextContent(
      /Calendar Spread Margin Benefit Removed on Expiry Day/i,
    );
    expect(screen.getByTestId("payoff-margin-total")).toHaveTextContent(/₹48,750\.00/);

    // 2026 Budget STT & charges card.
    const costsCard = screen.getByTestId("payoff-costs-card");
    expect(costsCard).toHaveTextContent(/Budget 2026/i);
    expect(costsCard).toHaveTextContent(/0\.15% \/ 0\.05%/);
    expect(screen.getByTestId("payoff-total-charges")).toHaveTextContent(/₹220\.30/);

    // Removing the only leg clears the result and restores the empty state.
    await user.click(screen.getByTestId("leg-remove-0"));
    expect(screen.getByTestId("legs-empty")).toBeInTheDocument();
    expect(screen.queryByTestId("payoff-chart")).not.toBeInTheDocument();
  });

  it("applies the Iron Condor preset with four snapped legs and re-simulates", async () => {
    const user = userEvent.setup();
    render(<OptionChainWorkspace />);
    await waitFor(() => {
      expect(screen.getByTestId("chain-spot")).toBeInTheDocument();
    });

    await user.click(screen.getByTestId("toggle-strategy-builder"));
    expect(await screen.findByTestId("strategy-builder-drawer")).toBeInTheDocument();
    expect(screen.getByTestId("legs-empty")).toBeInTheDocument();

    await user.click(screen.getByTestId("preset-iron_condor"));

    expect(screen.getByTestId("strategy-leg-0")).toBeInTheDocument();
    expect(screen.getByTestId("strategy-leg-3")).toBeInTheDocument();

    await waitFor(() => {
      expect(simulateRequests.length).toBeGreaterThan(0);
    });
    const legs = simulateRequests[simulateRequests.length - 1].legs as Array<
      Record<string, unknown>
    >;
    expect(legs).toHaveLength(4);
    expect(
      legs.map((leg) => [leg.action, leg.instrument_type, leg.strike]),
    ).toEqual([
      ["SELL", "CE", 25_200],
      ["BUY", "CE", 25_400],
      ["SELL", "PE", 24_800],
      ["BUY", "PE", 24_600],
    ]);
    expect(legs.every((leg) => leg.lot_size === 65)).toBe(true);

    // Flipping a leg updates the ticket and triggers a fresh simulation.
    const initialCount = simulateRequests.length;
    await user.click(screen.getByTestId("leg-action-0"));
    expect(screen.getByTestId("leg-action-0")).toHaveTextContent("BUY");
    await waitFor(() => {
      expect(simulateRequests.length).toBeGreaterThan(initialCount);
    });
    const flipped = simulateRequests[simulateRequests.length - 1].legs as Array<
      Record<string, unknown>
    >;
    expect(flipped[0].action).toBe("BUY");

    // Closing the drawer leaves the chain intact.
    await user.click(screen.getByTestId("close-strategy-builder"));
    expect(screen.queryByTestId("strategy-builder-drawer")).not.toBeInTheDocument();
    expect(screen.getByTestId("option-chain-table")).toBeInTheDocument();
  });

  it("sends What-If spot/IV/days shifts and resets them", async () => {
    const user = userEvent.setup();
    render(<OptionChainWorkspace />);
    await waitFor(() => {
      expect(screen.getByTestId("quick-buy-CE-25000")).toBeInTheDocument();
    });

    await user.click(screen.getByTestId("quick-buy-CE-25000"));
    await waitFor(() => {
      expect(simulateRequests.length).toBeGreaterThan(0);
    });
    const initialCount = simulateRequests.length;

    fireEvent.change(screen.getByTestId("what-if-spot"), {
      target: { value: "5" },
    });
    fireEvent.change(screen.getByTestId("what-if-iv"), {
      target: { value: "-2" },
    });

    await waitFor(() => {
      expect(simulateRequests.length).toBeGreaterThan(initialCount);
    });
    const shifted = simulateRequests[simulateRequests.length - 1];
    expect(shifted.spot_shift_pct).toBe(5);
    expect(shifted.iv_shift_pct).toBe(-2);
    expect(screen.getByTestId("what-if-spot-value")).toHaveTextContent("+5.0%");
    expect(screen.getByTestId("what-if-iv-value")).toHaveTextContent("-2.0 pts");

    const beforeReset = simulateRequests.length;
    await user.click(screen.getByTestId("reset-what-if"));
    expect(screen.getByTestId("what-if-spot-value")).toHaveTextContent("+0.0%");
    expect(screen.getByTestId("what-if-iv-value")).toHaveTextContent("+0.0 pts");
    await waitFor(() => {
      expect(simulateRequests.length).toBeGreaterThan(beforeReset);
    });
    const resetRequest = simulateRequests[simulateRequests.length - 1];
    expect(resetRequest.spot_shift_pct).toBe(0);
    expect(resetRequest.iv_shift_pct).toBe(0);
    expect(resetRequest.days_forward).toBe(0);
  });

  it("supports quick S on PE rows and shows the call calendar preset", async () => {
    const user = userEvent.setup();
    render(<OptionChainWorkspace />);
    await waitFor(() => {
      expect(screen.getByTestId("quick-sell-PE-24900")).toBeInTheDocument();
    });

    await user.click(screen.getByTestId("quick-sell-PE-24900"));
    await waitFor(() => {
      expect(simulateRequests.length).toBeGreaterThan(0);
    });
    const legs = simulateRequests[simulateRequests.length - 1].legs as Array<
      Record<string, unknown>
    >;
    expect(legs[0]).toMatchObject({
      action: "SELL",
      instrument_type: "PE",
      strike: 24_900,
    });

    await user.click(screen.getByTestId("preset-call_calendar_spread"));
    await waitFor(() => {
      const lastLegs = simulateRequests[simulateRequests.length - 1].legs as Array<
        Record<string, unknown>
      >;
      expect(lastLegs).toHaveLength(2);
    });
    const calendarLegs = simulateRequests[simulateRequests.length - 1]
      .legs as Array<Record<string, unknown>>;
    expect(calendarLegs[0]).toMatchObject({
      action: "SELL",
      expiry: "2026-12-24",
      strike: 25_000,
    });
    expect(calendarLegs[1]).toMatchObject({
      action: "BUY",
      expiry: "2026-12-31",
      strike: 25_000,
    });

    // The calendar simulation renders its margin warnings.
    const drawer = screen.getByTestId("strategy-builder-drawer");
    expect(within(drawer).getByTestId("payoff-calendar-banner")).toBeInTheDocument();
  });
});
