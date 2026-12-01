import { describe, expect, it } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App";
import { session } from "../lib/api";
import { BUSINESS, EMPTY_STATS, IZ, installFetch, signedInRoutes } from "./fakeApi";

const brand = (key, name, priority, categories) => ({ key, name, priority, categories, keywords: [],
  authorized_dealer: false, dealer_statement: null, approved_claims: null });
const MB = {
  ...IZ, id: 2, slug: "multibrand-demo", name: "Demo Multi-Brand Distribution",
  targeting: { ...IZ.targeting, categories: [
    { key: "hotel", label: "Hotel", keywords: [], osm_filters: ["tourism=hotel"] },
    { key: "marine_yacht", label: "Marine & yacht dealer", keywords: [], osm_filters: ["shop=boat"] },
    { key: "gym", label: "Gym / fitness centre", keywords: [], osm_filters: ["leisure=fitness_centre"] }] },
  brands: [brand("exampleair", "ExampleAir", "high", ["hotel"]), brand("examplesat", "ExampleSat", "high", ["marine_yacht"]),
    brand("acme_examplefit", "Acme ExampleFit", "normal", ["gym"])],
};
const routes = (extra) => signedInRoutes({ "GET /api/clients": [MB], ...extra });

describe("brand priority", () => {
  it("filters leads by brand and shows a starred badge for high-priority brands", async () => {
    session.token = "t"; session.clientId = 2;
    window.history.pushState({}, "", "/leads");
    const calls = installFetch(routes({
      "GET /api/businesses": { items: [{ ...BUSINESS, name: "Palm Hotel", best_brand: "ExampleAir" }], total: 1, page: 1, page_size: 25 },
    }));
    render(<App />);
    expect(await screen.findByTitle("ExampleAir (high-priority brand)")).toHaveTextContent("★ExampleAir");
    const sel = screen.getByLabelText("Brand");
    expect(within(sel).getByRole("option", { name: "★ Fits ExampleSat" })).toBeInTheDocument();
    expect(within(sel).getByRole("option", { name: "Fits Acme ExampleFit" })).toBeInTheDocument();
    await userEvent.setup().selectOptions(sel, "examplesat");
    await waitFor(() => expect(calls.filter((c) => c.path === "/api/businesses").at(-1).query.brand).toBe("examplesat"));
  });

  it("shows leads by brand on the dashboard", async () => {
    session.token = "t"; session.clientId = 2;
    window.history.pushState({}, "", "/");
    installFetch(routes({
      "GET /api/stats": { ...EMPTY_STATS, businesses_total: 5, leads_by_brand: [
        { key: "exampleair", name: "ExampleAir", priority: "high", recommended: 3, fits: 4 },
        { key: "acme_examplefit", name: "Acme ExampleFit", priority: "normal", recommended: 1, fits: 2 }] },
    }));
    render(<App />);
    const card = (await screen.findByText("Leads by brand")).closest("section");
    expect(within(card).getByTitle("ExampleAir (high-priority brand)")).toBeInTheDocument();
    expect(within(card).getByTitle("Acme ExampleFit")).toBeInTheDocument();
  });

  it("changes a brand's priority in settings", async () => {
    session.token = "t"; session.clientId = 2;
    window.history.pushState({}, "", "/settings?tab=brands");
    let saved = null;
    installFetch(routes({ "PATCH /api/clients/2": (c) => { saved = JSON.parse(c.body); return MB; } }));
    render(<App />);
    const user = userEvent.setup();
    const examplefit = (await screen.findAllByText("Acme ExampleFit")).find((el) => el.tagName === "H2").closest("section");
    await user.selectOptions(within(examplefit).getByLabelText("Brand priority"), "high");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(saved.brands.map((b) => [b.key, b.priority])).toEqual(
      [["exampleair", "high"], ["examplesat", "high"], ["acme_examplefit", "high"]]));
  });

  it("pre-selects the high-priority brands' categories in Business Hunter", async () => {
    session.token = "t"; session.clientId = 2;
    window.history.pushState({}, "", "/hunter");
    installFetch(routes({
      "GET /api/discovery/options": { categories: MB.targeting.categories.map((c) => ({ key: c.key, label: c.label, osm_ready: true, keywords: [] })),
        locations: [{ name: "Dubai Marina", emirate: "Dubai", map_ready: true }], osm_attribution: "© OpenStreetMap contributors",
        preselected_categories: ["hotel", "marine_yacht"], priority_brands: ["ExampleAir", "ExampleSat"] },
      "GET /api/discovery/jobs": [],
    }));
    render(<App />);
    expect(await screen.findByText(/Pre-selected: target customers of the high-priority brands \(ExampleAir, ExampleSat\)/)).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: "Hotel" })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Marine & yacht dealer" })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Gym / fitness centre" })).not.toBeChecked();
  });
});
