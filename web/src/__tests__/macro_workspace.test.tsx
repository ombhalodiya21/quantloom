/**
 * Deep Macro Pulse, exchange filings and deduplicated news wire tests.
 *
 * Deterministic Vitest suite: all network calls go through a mocked `fetch`
 * returning QuantLoom `{ data, provenance, warnings }` envelopes. No live
 * backend, RSS, SEC, or FRED access occurs.
 */

import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { CatalystDrawer } from "../components/CatalystDrawer";
import { MacroPulseStrip } from "../components/MacroPulseStrip";
import { MacroWorkspace } from "../components/MacroWorkspace";

// ---------------------------------------------------------------------------
// Fixtures
// ---------------------------------------------------------------------------

const PROVENANCE = {
  source: "macro-pulse",
  tier: "cache",
  freshness: "cached",
  fetched_at: "2026-12-17T12:00:00Z",
  latency_ms: 8.4,
};

const PULSE_ITEMS = [
  {
    canonical_id: "IDX:DXY",
    symbol: "DXY",
    label: "DXY",
    name: "US Dollar Index",
    value: 103.5,
    change_pct: 0.42,
    delta: 0.43,
    unit: "index",
    asset_class: "global_index",
    tradable: true,
    freshness: "cached",
    source: "duckdb-cache",
    as_of: "2026-12-17T00:00:00Z",
    provenance: PROVENANCE,
  },
  {
    canonical_id: "FRED:DGS10",
    symbol: "US 10Y",
    label: "US 10Y",
    name: "US 10-Year Treasury Yield",
    value: 4.3,
    change_pct: 1.18,
    delta: 0.05,
    unit: "%",
    asset_class: null,
    tradable: false,
    freshness: "cached",
    source: "FRED",
    as_of: "2026-12-17",
    provenance: PROVENANCE,
  },
];

const NEWS_ITEMS = [
  {
    id: "reliance-filing-1",
    canonical_ids: ["NSE:RELIANCE"],
    category: "filing",
    title: "Reliance Industries Limited Q3 results filing",
    summary: "Quarterly results and board update filed with NSE.",
    occurred_at: "2026-12-17T08:30:00Z",
    source: "NSE Official Announcements",
    source_url: "https://www.nseindia.com/reliance-q3",
    impact: "high",
    region: "INDIA",
    feed_id: "nse-financial-results",
    attachment_url: "https://www.nseindia.com/reliance-q3.pdf",
  },
  {
    id: "rbi-policy-1",
    canonical_ids: ["NFO:NIFTY", "FX:USDINR"],
    category: "macro",
    title: "RBI holds repo rate steady at 5.50%",
    summary: "Monetary Policy Committee keeps stance neutral.",
    occurred_at: "2026-12-19T04:15:00Z",
    source: "RBI Press Releases",
    source_url: "https://www.rbi.org.in/rbi-mpc",
    impact: "high",
    region: "INDIA",
    feed_id: "rbi-press",
    attachment_url: null,
  },
  {
    id: "global-markets-1",
    canonical_ids: ["IDX:SPX"],
    category: "news",
    title: "Fed officials signal patience on rate cuts",
    summary: "US equities close mixed after FOMC minutes.",
    occurred_at: "2026-12-16T21:00:00Z",
    source: "CNBC Markets",
    source_url: "https://www.cnbc.com/fed-patience",
    impact: "medium",
    region: "US",
    feed_id: "cnbc-markets",
    attachment_url: null,
  },
];

const CALENDAR_EVENTS = [
  {
    event_id: "rbi-mpc-2026-12",
    date_utc: "2026-12-19T04:00:00Z",
    region: "INDIA",
    title: "RBI Monetary Policy Committee Decision",
    category: "central_bank",
    impact: "high",
    previous: "5.50%",
    forecast: "5.50%",
    actual: null,
    countdown_hours: 40.0,
    countdown_days: 1.67,
  },
  {
    event_id: "us-cpi-2026-12",
    date_utc: "2026-12-23T13:30:00Z",
    region: "US",
    title: "US CPI Inflation (Nov 2026)",
    category: "inflation",
    impact: "high",
    previous: "2.9%",
    forecast: "2.8%",
    actual: null,
    countdown_hours: 145.5,
    countdown_days: 6.06,
  },
  {
    event_id: "opec-jmmc-2026-12",
    date_utc: "2026-12-22T11:00:00Z",
    region: "GLOBAL",
    title: "OPEC+ Joint Ministerial Monitoring Committee",
    category: "commodity",
    impact: "medium",
    previous: "2.2 mb/d cuts",
    forecast: "Hold",
    actual: null,
    countdown_hours: 119.0,
    countdown_days: 4.96,
  },
];

const REFRESH_RESULT = {
  ingested_count: 12,
  sources_ok: 4,
  warnings: ["RSS feed 'broken-feed' timed out."],
};

function envelope(data: unknown, warnings: string[] = []) {
  return { data, provenance: PROVENANCE, warnings };
}

function jsonResponse(payload: unknown, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => payload,
  } as unknown as Response;
}

let fetchMock: ReturnType<typeof vi.fn>;

function installFetchMock() {
  fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url =
      typeof input === "string"
        ? input
        : input instanceof URL
          ? input.toString()
          : input.url;
    const method = (init?.method ?? "GET").toUpperCase();

    const pathname = new URL(url, "http://localhost").pathname;

    if (pathname === "/api/macro/pulse") return jsonResponse(envelope(PULSE_ITEMS));
    if (pathname === "/api/macro/news") return jsonResponse(envelope(NEWS_ITEMS));
    if (pathname === "/api/macro/calendar") return jsonResponse(envelope(CALENDAR_EVENTS));

    if (pathname === "/api/macro/refresh" && method === "POST") {
      return jsonResponse(envelope(REFRESH_RESULT, REFRESH_RESULT.warnings));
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

beforeEach(() => {
  installFetchMock();
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

// ---------------------------------------------------------------------------
// 1. MacroPulseStrip
// ---------------------------------------------------------------------------

describe("Macro · MacroPulseStrip", () => {
  it("renders macro drivers with values, signed changes, and chart navigation", async () => {
    const onSelectSymbol = vi.fn();
    render(<MacroPulseStrip onSelectSymbol={onSelectSymbol} />);

    const dxy = await screen.findByTestId("macro-driver-IDX:DXY");
    expect(dxy).toHaveTextContent("DXY");
    expect(dxy).toHaveTextContent("103.50");
    expect(dxy).toHaveTextContent("+0.42%");
    expect(dxy.tagName).toBe("BUTTON");

    const us10y = screen.getByTestId("macro-driver-FRED:DGS10");
    expect(us10y).toHaveTextContent("US 10Y");
    expect(us10y).toHaveTextContent("4.30%");
    // Non-tradable FRED series are rendered as static cells, not jump buttons.
    expect(us10y.tagName).toBe("DIV");

    await userEvent.setup().click(dxy);
    expect(onSelectSymbol).toHaveBeenCalledTimes(1);
    expect(onSelectSymbol).toHaveBeenCalledWith("IDX:DXY");

    expect(
      fetchMock.mock.calls.some(([url]) => String(url).startsWith("/api/macro/pulse")),
    ).toBe(true);
  });
});

// ---------------------------------------------------------------------------
// 2. CatalystDrawer
// ---------------------------------------------------------------------------

describe("Macro · CatalystDrawer", () => {
  it("loads catalysts for the active symbol, filters by category, and collapses", async () => {
    const user = userEvent.setup();
    render(
      <CatalystDrawer activeSymbol="NSE:RELIANCE" activeName="Reliance Industries Limited" />,
    );

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(
          ([url]) =>
            String(url).includes("/api/macro/news") &&
            String(url).includes("canonical_id=NSE%3ARELIANCE"),
        ),
      ).toBe(true);
    });

    expect(await screen.findByText(/Reliance Industries Limited Q3 results filing/i)).toBeInTheDocument();
    expect(await screen.findAllByTestId("catalyst-item")).toHaveLength(NEWS_ITEMS.length);

    const categoryFilter = screen.getByRole("group", { name: /catalyst category filter/i });
    await user.click(within(categoryFilter).getByRole("button", { name: "Macro" }));

    expect(screen.getByText(/RBI holds repo rate steady/i)).toBeInTheDocument();
    expect(
      screen.queryByText(/Reliance Industries Limited Q3 results filing/i),
    ).not.toBeInTheDocument();

    // Source/attachment links are hardened against tab-nabbing.
    const links = screen.getAllByRole("link");
    for (const link of links) {
      expect(link).toHaveAttribute("target", "_blank");
      expect(link).toHaveAttribute("rel", "noopener noreferrer");
    }

    await user.click(screen.getByRole("button", { name: /collapse catalyst drawer/i }));
    expect(screen.getByRole("button", { name: /expand catalyst drawer/i })).toBeInTheDocument();
    expect(screen.queryByTestId("catalyst-item")).not.toBeInTheDocument();
  });
});

// ---------------------------------------------------------------------------
// 3. MacroWorkspace
// ---------------------------------------------------------------------------

describe("Macro · MacroWorkspace", () => {
  it("renders pulse, news, calendar with provenance and filters", async () => {
    const onSelectSymbol = vi.fn();
    const user = userEvent.setup();
    render(<MacroWorkspace onSelectSymbol={onSelectSymbol} />);

    expect(screen.getByRole("heading", { name: /macro pulse/i })).toBeInTheDocument();

    // All three panels load and show their provenance badges.
    await waitFor(() => expect(screen.getAllByTestId("provenance-badge")).toHaveLength(3));
    expect(await screen.findAllByTestId("macro-news-item")).toHaveLength(NEWS_ITEMS.length);
    expect(screen.getAllByTestId("macro-calendar-item")).toHaveLength(CALENDAR_EVENTS.length);

    // Driver cards are rendered; FRED card is static, DXY jumps to Command Center.
    expect(screen.getByTestId("workspace-driver-FRED:DGS10").tagName).toBe("DIV");
    const dxyCard = screen.getByTestId("workspace-driver-IDX:DXY");
    expect(dxyCard.tagName).toBe("BUTTON");
    await user.click(dxyCard);
    expect(onSelectSymbol).toHaveBeenCalledWith("IDX:DXY");

    // Category filter pills narrow the news wire.
    const categoryFilter = screen.getByRole("group", { name: /news category filter/i });
    await user.click(within(categoryFilter).getByRole("button", { name: "Filings" }));
    expect(screen.getAllByTestId("macro-news-item")).toHaveLength(1);
    expect(screen.getByText(/Reliance Industries Limited Q3 results filing/i)).toBeInTheDocument();
    expect(screen.queryByText(/RBI holds repo rate steady/i)).not.toBeInTheDocument();

    await user.click(within(categoryFilter).getByRole("button", { name: "Macro" }));
    expect(screen.getAllByTestId("macro-news-item")).toHaveLength(1);
    expect(screen.getByText(/RBI holds repo rate steady/i)).toBeInTheDocument();

    await user.click(within(categoryFilter).getByRole("button", { name: "All" }));
    expect(screen.getAllByTestId("macro-news-item")).toHaveLength(NEWS_ITEMS.length);

    // Impact filter pills narrow the news wire.
    const impactFilter = screen.getByRole("group", { name: /news impact filter/i });
    await user.click(within(impactFilter).getByRole("button", { name: "Medium" }));
    expect(screen.getAllByTestId("macro-news-item")).toHaveLength(1);
    expect(screen.getByText(/Fed officials signal patience on rate cuts/i)).toBeInTheDocument();
    await user.click(within(impactFilter).getByRole("button", { name: "All" }));

    // Search input narrows by headline text.
    const search = screen.getByRole("searchbox", { name: /search news/i });
    await user.type(search, "RBI");
    expect(screen.getAllByTestId("macro-news-item")).toHaveLength(1);
    expect(screen.getByText(/RBI holds repo rate steady/i)).toBeInTheDocument();
    await user.clear(search);

    // Ticker pills navigate to the Command Center symbol.
    onSelectSymbol.mockClear();
    await user.click(screen.getByTestId("macro-ticker-pill-NFO:NIFTY"));
    expect(onSelectSymbol).toHaveBeenCalledWith("NFO:NIFTY");

    // Calendar region filter pills narrow upcoming events.
    const regionFilter = screen.getByRole("group", { name: /calendar region filter/i });
    await user.click(within(regionFilter).getByRole("button", { name: "US" }));
    expect(screen.getAllByTestId("macro-calendar-item")).toHaveLength(1);
    expect(screen.getByText(/US CPI Inflation/i)).toBeInTheDocument();
    await user.click(within(regionFilter).getByRole("button", { name: "All" }));
    expect(screen.getAllByTestId("macro-calendar-item")).toHaveLength(CALENDAR_EVENTS.length);
  });

  it("Refresh Feeds triggers POST /api/macro/refresh and reloads panels", async () => {
    const user = userEvent.setup();
    render(<MacroWorkspace />);

    await screen.findAllByTestId("macro-news-item");
    const fetchCountBeforeRefresh = fetchMock.mock.calls.length;

    const refreshButton = screen.getByRole("button", { name: /refresh feeds/i });
    await user.click(refreshButton);

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(
          ([url, init]) =>
            String(url) === "/api/macro/refresh" &&
            ((init as RequestInit | undefined)?.method ?? "GET").toUpperCase() === "POST",
        ),
      ).toBe(true);
    });

    const summary = await screen.findByTestId("macro-refresh-summary");
    expect(summary).toHaveTextContent("12");
    expect(summary).toHaveTextContent("4");

    expect(screen.getByTestId("macro-refresh-warnings")).toHaveTextContent(/1 feed warning/i);

    // Refresh re-fetches pulse, news, and calendar (>= 3 additional GET calls).
    await waitFor(() => {
      expect(fetchMock.mock.calls.length).toBeGreaterThanOrEqual(
        fetchCountBeforeRefresh + 1 + 3,
      );
    });
  });
});
