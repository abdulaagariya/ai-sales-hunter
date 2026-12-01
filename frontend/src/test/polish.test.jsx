import { describe, expect, it } from "vitest";
import { render, screen, within } from "@testing-library/react";
import App from "../App";
import { session } from "../lib/api";
import { paletteFor } from "../lib/theme";
import { BUSINESS, EMPTY_STATS, IZ, installFetch, signedInRoutes } from "./fakeApi";

describe("UI polish", () => {
  it("shows the full client name in the sidebar without truncation", async () => {
    session.token = "t";
    window.history.pushState({}, "", "/");
    installFetch(signedInRoutes({ "GET /api/clients": [{ ...IZ, name: "DEMO ELECTRONICS", has_logo: true }] }));
    render(<App />);
    const names = await screen.findAllByTestId("client-name");
    expect(names[0]).toHaveTextContent("DEMO ELECTRONICS");
    expect(names[0].className).not.toMatch(/truncate/);
    expect(names[0].className).toMatch(/break-words/);
    expect(screen.getAllByAltText("DEMO ELECTRONICS logo")[0]).toHaveAttribute("src", "/api/clients/1/logo");
  });

  it("renders KPI numbers in white and keeps colour on the status chips", async () => {
    session.token = "t";
    window.history.pushState({}, "", "/");
    installFetch(signedInRoutes({
      "GET /api/stats": { ...EMPTY_STATS, businesses_total: 10, leads_by_temperature: { HOT: 3, WARM: 2, COLD: 5 },
        leads_by_status: { NEW: 5, QUALIFIED: 4 }, followups_pending: 2, followups_overdue: 1 },
    }));
    render(<App />);
    const label = await screen.findByText("Hot leads");
    const card = label.closest(".card");
    const value = within(card).getByText("3");
    expect(value.className).toMatch(/text-strong/);
    expect(value.className).not.toMatch(/text-(hot|brand|warm)/);
    expect(within(card).getByText("HOT").className).toMatch(/text-hot/);
    expect(screen.getByText("1 overdue")).toBeInTheDocument();
  });

  it("shows websites in lead tables as safe new-tab links with a globe icon", async () => {
    session.token = "t";
    window.history.pushState({}, "", "/leads");
    installFetch(signedInRoutes({
      "GET /api/businesses": { items: [{ ...BUSINESS, website: "https://www.alnoor.example.com/" }], total: 1, page: 1, page_size: 25 },
    }));
    render(<App />);
    const link = await screen.findByRole("link", { name: "alnoor.example.com" });
    expect(link).toHaveAttribute("href", "https://www.alnoor.example.com/");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    expect(link.querySelector("svg")).not.toBeNull();
  });

  it("uses silver text and near-white numbers for the Demo Electronics palette", () => {
    const p = paletteFor(IZ.branding);
    expect(p.ink).toBe("201 206 214");
    const [r, g, b] = p.strong.split(" ").map(Number);
    expect(Math.min(r, g, b)).toBeGreaterThanOrEqual(240);
  });
});
