import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "./App";

const HEALTHY_API = {
  status: "ok",
  version: "2.0.0-alpha.1",
  mode: "local",
  auth_required: false,
  broker_execution_enabled: true,
};

describe("App", () => {
  beforeEach(() => {
    document.documentElement.className = "dark";
    delete document.documentElement.dataset.theme;
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: async () => HEALTHY_API,
      }),
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("renders the Phase 1 status card and live health badge without crashing", async () => {
    render(<App />);

    expect(
      screen.getByRole("heading", { name: /quantloom v2\.0/i }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: /clean-room platform shell is online/i }),
    ).toBeInTheDocument();

    const badge = screen.getByTestId("health-badge");
    expect(await screen.findByText(/API Online · 2\.0\.0-alpha\.1 · local/i)).toBeInTheDocument();
    expect(badge).toHaveTextContent(/broker execution enabled/i);

    const attribution = screen.getByRole("link", { name: /tradingview lightweight charts/i });
    expect(attribution).toHaveAttribute("href", "https://www.tradingview.com");
  });

  it("toggles dark and light mode cleanly", async () => {
    const user = userEvent.setup();
    render(<App />);

    expect(document.documentElement).toHaveClass("dark");
    expect(document.documentElement.dataset.theme).toBe("dark");

    await user.click(screen.getByRole("button", { name: /switch to light mode/i }));
    expect(document.documentElement).not.toHaveClass("dark");
    expect(document.documentElement.dataset.theme).toBe("light");

    await user.click(screen.getByRole("button", { name: /switch to dark mode/i }));
    expect(document.documentElement).toHaveClass("dark");
    expect(document.documentElement.dataset.theme).toBe("dark");
  });
});
