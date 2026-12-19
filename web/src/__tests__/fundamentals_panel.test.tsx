/**
 * Equity Fundamentals, Forensic Quality and Valuation panel tests.
 *
 * Deterministic Vitest suite: network calls are mocked with QuantLoom
 * `{ data, provenance, warnings }` envelopes; no live backend is contacted.
 */

import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { FundamentalsPanel } from "../components/FundamentalsPanel";
import { IntelligenceDock } from "../components/IntelligenceDock";

const DELAYED = {
  source: "Yahoo Finance",
  tier: "free",
  freshness: "delayed",
  fetched_at: "2026-12-17T12:00:00Z",
  latency_ms: 14.2,
};

const CACHED = {
  source: "duckdb-cache",
  tier: "cache",
  freshness: "cached",
  fetched_at: "2026-12-17T12:00:00Z",
  latency_ms: 1.1,
};

const PROVENANCE = DELAYED;

function period(periodEnd: string, periodType: "annual" | "quarterly", revenue: number) {
  return {
    period_end: periodEnd,
    period_type: periodType,
    currency: "INR",
    revenue,
    ebit: revenue * 0.15,
    ebitda: revenue * 0.2,
    net_income: revenue * 0.1,
    eps: 10,
    operating_cash_flow: revenue * 0.12,
    capex: revenue * 0.03,
    free_cash_flow: revenue * 0.09,
    total_assets: revenue * 2,
    current_liabilities: revenue * 0.4,
    total_debt: revenue * 0.5,
    cash_and_equivalents: revenue * 0.2,
    shareholders_equity: revenue,
    accounts_receivable: revenue * 0.15,
    interest_expense: revenue * 0.02,
    shares_outstanding: 100,
  };
}

function fundamentalsPayload(canonicalId: string, overrides: Record<string, unknown> = {}) {
  const currency = canonicalId.startsWith("US:") ? "USD" : "INR";
  return {
    canonical_id: canonicalId,
    sector: "India IT",
    currency,
    supported: true,
    note: null,
    annual_periods: [
      period("2020-03-31", "annual", 900),
      period("2021-03-31", "annual", 950),
      period("2022-03-31", "annual", 1000),
      period("2023-03-31", "annual", 1050),
      period("2024-03-31", "annual", 1100),
    ],
    quarterly_periods: Array.from({ length: 8 }, (_, index) =>
      period(`2024-${String(index + 1).padStart(2, "0")}-28`, "quarterly", 280 + index),
    ),
    key_ratios: {
      roe_pct: 12.0,
      roce_pct: 16.5,
      debt_to_equity: 0.2,
      interest_coverage: 12.0,
      fcf_conversion_pct: 80.0,
      cfo_to_pat_pct: 91.2,
      revenue_cagr_3y_pct: 10.0,
      pat_cagr_3y_pct: 11.0,
    },
    forensic_flags: [
      {
        code: "CASH_QUALITY",
        label: "Cash Quality (CFO/PAT)",
        severity: "pass",
        value_display: "91.2%",
        explanation: "3Y cumulative operating cash flow is at least 85% of reported profit.",
      },
      {
        code: "RECEIVABLES_DIVERGENCE",
        label: "Receivables Divergence",
        severity: "pass",
        value_display: "Recv +5.0% vs Rev +5.0% (Δ +0.0pp)",
        explanation: "Receivables growth is in line with revenue growth YoY.",
      },
      {
        code: "LEVERAGE_SOLVENCY",
        label: "Leverage & Solvency",
        severity: "pass",
        value_display: "D/E 0.20x · Coverage 12.00x",
        explanation: "Leverage and interest coverage sit within conservative bounds.",
      },
      {
        code: "CAPITAL_EFFICIENCY",
        label: "Capital Efficiency (ROCE)",
        severity: "pass",
        value_display: "16.5%",
        explanation: "ROCE of 15% or higher indicates efficient capital deployment.",
      },
      {
        code: "INSIDER_ACTIVITY",
        label: "Insider & Ownership Filings",
        severity: "pass",
        value_display: "No recent filings",
        explanation: "No recent Form 4 or corporate ownership catalysts in the catalyst wire.",
      },
    ],
    valuation_bands: [
      {
        metric: "PE",
        current: 24.0,
        min_val: 14.0,
        median: 20.0,
        max_val: 30.0,
        minus_1sd: 16.0,
        plus_1sd: 24.0,
        percentile_rank: 80.0,
        zone: "fair",
      },
      {
        metric: "EV_EBITDA",
        current: 15.0,
        min_val: 9.0,
        median: 12.0,
        max_val: 18.0,
        minus_1sd: 10.0,
        plus_1sd: 14.0,
        percentile_rank: 75.0,
        zone: "fair",
      },
    ],
    ownership_summary: {
      promoter_or_insider_pct: 72.0,
      institutional_pct: 18.0,
      recent_insider_filings_count: 0,
      note: "Statements, price, and ownership from Yahoo Finance metadata.",
    },
    ...overrides,
  };
}

const TCS_PEERS = [
  {
    canonical_id: "NSE:TCS",
    symbol: "TCS",
    name: "Tata Consultancy Services Limited",
    sector: "India IT",
    currency: "INR",
    is_active: true,
    supported: true,
    as_of: "2026-12-17T12:00:00+00:00",
    cached: true,
    roe_pct: 12.0,
    roce_pct: 16.5,
    debt_to_equity: 0.2,
    cfo_to_pat_pct: 91.2,
    revenue_cagr_3y_pct: 10.0,
    pat_cagr_3y_pct: 11.0,
    pe: 24.0,
    ev_ebitda: 15.0,
    pe_zone: "fair",
    ev_ebitda_zone: "fair",
  },
  {
    canonical_id: "NSE:INFY",
    symbol: "INFY",
    name: "Infosys Limited",
    sector: "India IT",
    currency: "INR",
    is_active: false,
    supported: true,
    as_of: null,
    cached: false,
    roe_pct: null,
    roce_pct: null,
    debt_to_equity: null,
    cfo_to_pat_pct: null,
    revenue_cagr_3y_pct: null,
    pat_cagr_3y_pct: null,
    pe: null,
    ev_ebitda: null,
    pe_zone: "na",
    ev_ebitda_zone: "na",
  },
];

const peersBySymbol: Record<string, unknown[]> = {
  "NSE:TCS": TCS_PEERS,
  "NSE:HDFCBANK": [
    {
      canonical_id: "NSE:HDFCBANK",
      symbol: "HDFCBANK",
      name: "HDFC Bank Limited",
      sector: "India Banking",
      currency: "INR",
      is_active: true,
      supported: true,
      as_of: "2026-12-17T12:00:00+00:00",
      cached: true,
      roe_pct: 14.0,
      roce_pct: null,
      debt_to_equity: null,
      cfo_to_pat_pct: null,
      revenue_cagr_3y_pct: null,
      pat_cagr_3y_pct: null,
      pe: 18.0,
      ev_ebitda: null,
      pe_zone: "fair",
      ev_ebitda_zone: "na",
    },
  ],
};

const fundamentalsBySymbol: Record<string, unknown> = {
  "NSE:TCS": fundamentalsPayload("NSE:TCS"),
  "NSE:HDFCBANK": fundamentalsPayload("NSE:HDFCBANK", {
    sector: "India Banking",
    key_ratios: {
      roe_pct: 14.0,
      roce_pct: null,
      debt_to_equity: 6.5,
      interest_coverage: 1.4,
      fcf_conversion_pct: null,
      cfo_to_pat_pct: null,
      revenue_cagr_3y_pct: 12.0,
      pat_cagr_3y_pct: 13.0,
    },
    forensic_flags: [
      {
        code: "CASH_QUALITY",
        label: "Cash Quality (CFO/PAT)",
        severity: "na",
        value_display: "n/a",
        explanation: "Operating cash flow or profit is unavailable for a 3-year comparison.",
      },
      {
        code: "RECEIVABLES_DIVERGENCE",
        label: "Receivables Divergence",
        severity: "na",
        value_display: "n/a",
        explanation: "Two comparable annual periods of receivables and revenue are unavailable.",
      },
      {
        code: "LEVERAGE_SOLVENCY",
        label: "Leverage & Solvency",
        severity: "na",
        value_display: "Banking/Financial",
        explanation:
          "Debt-to-equity and interest coverage are not meaningful quality flags for Banking and Financial sector lenders.",
      },
      {
        code: "CAPITAL_EFFICIENCY",
        label: "Capital Efficiency (ROCE)",
        severity: "na",
        value_display: "n/a",
        explanation: "EBIT, total assets, or current liabilities are unavailable.",
      },
      {
        code: "INSIDER_ACTIVITY",
        label: "Insider & Ownership Filings",
        severity: "pass",
        value_display: "No recent filings",
        explanation: "No recent Form 4 or corporate ownership catalysts in the catalyst wire.",
      },
    ],
  }),
  "US:NVDA": fundamentalsPayload("US:NVDA", {
    sector: "US Tech",
    valuation_bands: [
      {
        metric: "PE",
        current: 40.0,
        min_val: 20.0,
        median: 30.0,
        max_val: 50.0,
        minus_1sd: 24.0,
        plus_1sd: 42.0,
        percentile_rank: 90.0,
        zone: "fair",
      },
      {
        metric: "EV_EBITDA",
        current: 25.0,
        min_val: 12.0,
        median: 18.0,
        max_val: 30.0,
        minus_1sd: 14.0,
        plus_1sd: 24.0,
        percentile_rank: 95.0,
        zone: "stretched",
      },
    ],
  }),
  "CRYPTO:BTCUSDT": {
    canonical_id: "CRYPTO:BTCUSDT",
    sector: null,
    currency: "USD",
    supported: false,
    note:
      "Fundamentals & Forensic Quality apply to Indian and US Equities. Switch the active instrument to an NSE or US listed equity to view statements, forensic flags, and historical valuation bands.",
    annual_periods: [],
    quarterly_periods: [],
    key_ratios: {
      roe_pct: null,
      roce_pct: null,
      debt_to_equity: null,
      interest_coverage: null,
      fcf_conversion_pct: null,
      cfo_to_pat_pct: null,
      revenue_cagr_3y_pct: null,
      pat_cagr_3y_pct: null,
    },
    forensic_flags: [],
    valuation_bands: [],
    ownership_summary: {
      promoter_or_insider_pct: null,
      institutional_pct: null,
      recent_insider_filings_count: 0,
      note:
        "Fundamentals & Forensic Quality apply to Indian and US Equities. Switch the active instrument to an NSE or US listed equity to view statements, forensic flags, and historical valuation bands.",
    },
  },
};

function envelope(data: unknown, provenance: unknown = PROVENANCE, warnings: string[] = []) {
  return { data, provenance, warnings };
}

function jsonResponse(payload: unknown, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => payload,
  } as unknown as Response;
}

let fetchMock: ReturnType<typeof vi.fn>;
let nvdaCalls = 0;

function installFetchMock() {
  nvdaCalls = 0;
  fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url =
      typeof input === "string"
        ? input
        : input instanceof URL
          ? input.toString()
          : input.url;
    const method = (init?.method ?? "GET").toUpperCase();
    const parsed = new URL(url, "http://localhost");
    const pathname = parsed.pathname;

    if (method === "GET" && pathname.startsWith("/api/fundamentals/")) {
      const rest = pathname.slice("/api/fundamentals/".length);
      const isPeers = rest.endsWith("/peers");
      const canonicalId = decodeURIComponent(
        isPeers ? rest.slice(0, -"/peers".length) : rest,
      );
      if (isPeers) {
        const peers = peersBySymbol[canonicalId] ?? [];
        const warnings = peers.some((row) => (row as { cached?: boolean }).cached === false)
          ? ["1 peer has no cached fundamentals yet; open each symbol to populate the 24h DuckDB cache."]
          : [];
        return jsonResponse(envelope(peers, CACHED, warnings));
      }
      const data = fundamentalsBySymbol[canonicalId];
      if (!data) {
        return jsonResponse(
          {
            error: {
              code: "INSTRUMENT_NOT_FOUND",
              message: `Instrument '${canonicalId}' was not found.`,
              retryable: false,
            },
          },
          404,
        );
      }
      if (canonicalId === "US:NVDA") {
        nvdaCalls += 1;
        return jsonResponse(
          envelope(data, nvdaCalls > 1 ? CACHED : DELAYED),
        );
      }
      if (canonicalId === "CRYPTO:BTCUSDT") {
        return jsonResponse(
          envelope(data, CACHED, [String((data as { note: string }).note)]),
        );
      }
      return jsonResponse(envelope(data));
    }

    if (pathname === "/api/macro/news") return jsonResponse(envelope([]));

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

beforeEach(() => {
  installFetchMock();
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("Fundamentals · FundamentalsPanel", () => {
  it("renders TCS statements, ratios, forensic flags, valuation bands, and INFY peer row", async () => {
    render(<FundamentalsPanel canonicalId="NSE:TCS" symbol="TCS" />);

    expect(await screen.findByTestId("fundamentals-panel")).toBeInTheDocument();
    expect(await screen.findByTestId("fundamentals-annual-table")).toBeInTheDocument();
    expect(screen.getByTestId("fundamentals-quarterly-table")).toBeInTheDocument();

    expect(within(screen.getByTestId("fundamentals-annual-table")).getByText("2024-03-31")).toBeInTheDocument();
    expect(within(screen.getByTestId("fundamentals-annual-table")).getAllByRole("row")).toHaveLength(6);
    expect(within(screen.getByTestId("fundamentals-quarterly-table")).getAllByRole("row")).toHaveLength(9);

    expect(screen.getByTestId("ratio-roe_pct")).toHaveTextContent("12.0%");
    expect(screen.getByTestId("ratio-roce_pct")).toHaveTextContent("16.5%");
    expect(screen.getByTestId("ratio-cfo_to_pat_pct")).toHaveTextContent("91.2%");

    expect(screen.getByTestId("forensic-flag-CASH_QUALITY")).toHaveTextContent("PASS");
    expect(screen.getByTestId("forensic-flag-LEVERAGE_SOLVENCY")).toHaveTextContent("D/E 0.20x");

    expect(screen.getByTestId("valuation-band-PE")).toHaveTextContent("FAIR");
    expect(screen.getByTestId("valuation-band-PE")).toHaveTextContent("24.00x");
    expect(screen.getByTestId("valuation-band-EV_EBITDA")).toHaveTextContent("15.00x");

    expect(screen.getByTestId("peer-row-NSE:TCS")).toHaveTextContent("TCS");
    expect(screen.getByTestId("peer-row-NSE:INFY")).toHaveTextContent("INFY");
    expect(screen.getByTestId("peer-warnings")).toHaveTextContent(/no cached fundamentals/i);

    const badge = screen.getByTestId("provenance-badge");
    expect(badge).toHaveTextContent(/DELAYED/i);
    expect(badge).toHaveTextContent(/Yahoo Finance/i);
  });

  it("loads NVDA via SEC EDGAR and flips to CACHED on revisit", async () => {
    const { unmount } = render(
      <IntelligenceDock activeSymbol="US:NVDA" activeName="NVIDIA Corporation" defaultTab="fundamentals" />,
    );

    const badge = await screen.findByTestId("provenance-badge");
    expect(badge).toHaveTextContent(/DELAYED/i);
    expect(await screen.findByTestId("valuation-band-PE")).toBeInTheDocument();

    unmount();
    render(
      <IntelligenceDock activeSymbol="US:NVDA" activeName="NVIDIA Corporation" defaultTab="fundamentals" />,
    );

    await waitFor(() => {
      expect(screen.getByTestId("provenance-badge")).toHaveTextContent(/CACHED/i);
    });
    expect(nvdaCalls).toBeGreaterThanOrEqual(2);
  });

  it("skips banking Debt/Equity false alarms with an N/A banking note", async () => {
    render(<FundamentalsPanel canonicalId="NSE:HDFCBANK" symbol="HDFCBANK" />);

    expect(await screen.findByTestId("banking-leverage-note")).toHaveTextContent(/N\/A \(banking\)/i);
    expect(screen.getByTestId("ratio-debt_to_equity")).toHaveTextContent("N/A (banking)");
    expect(screen.getByTestId("ratio-interest_coverage")).toHaveTextContent("N/A (banking)");
    const leverage = screen.getByTestId("forensic-flag-LEVERAGE_SOLVENCY");
    expect(leverage).toHaveTextContent("N/A");
    expect(leverage).toHaveTextContent(/Banking/);
    expect(leverage).not.toHaveTextContent(/RED FLAG/i);
  });

  it("renders a clean non-equity message for crypto without errors", async () => {
    render(<FundamentalsPanel canonicalId="CRYPTO:BTCUSDT" symbol="BTCUSDT" />);

    const note = await screen.findByTestId("fundamentals-non-equity");
    expect(note).toHaveTextContent(/Indian and US Equities/i);
    expect(screen.queryByTestId("fundamentals-error")).not.toBeInTheDocument();
    expect(screen.queryByTestId("fundamentals-annual-table")).not.toBeInTheDocument();
  });
});

describe("Fundamentals · IntelligenceDock", () => {
  it("switches between Catalysts and Fundamentals tabs beside the chart", async () => {
    const user = userEvent.setup();
    render(
      <IntelligenceDock activeSymbol="NSE:TCS" activeName="Tata Consultancy Services Limited" />,
    );

    expect(screen.getByTestId("intelligence-dock")).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Catalysts" })).toHaveAttribute(
      "aria-selected",
      "true",
    );

    await user.click(screen.getByRole("tab", { name: "Fundamentals" }));
    expect(screen.getByRole("tab", { name: "Fundamentals" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(await screen.findByTestId("fundamentals-panel")).toBeInTheDocument();
    expect(
      fetchMock.mock.calls.some(([url]) =>
        String(url).includes("/api/fundamentals/NSE%3ATCS"),
      ),
    ).toBe(true);
  });
});
