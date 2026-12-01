import { describe, expect, it } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App";
import { session } from "../lib/api";
import { BUSINESS, IZ, installFetch, signedInRoutes } from "./fakeApi";

const MB = {
  ...IZ, id: 2, slug: "multibrand-demo", name: "Demo Multi-Brand Distribution",
  targeting: { ...IZ.targeting, categories: [
    { key: "marine_yacht", label: "Marine & yacht dealer", keywords: [], osm_filters: [] },
    { key: "salon", label: "Salon", keywords: [], osm_filters: [] }] },
  brands: [
    { key: "exampleair", name: "ExampleAir", categories: ["salon"], keywords: ["hair"], authorized_dealer: false, dealer_statement: null, approved_claims: null },
    { key: "examplesat", name: "ExampleSat", categories: ["marine_yacht"], keywords: ["yacht"], authorized_dealer: false, dealer_statement: null, approved_claims: null },
  ],
};

describe("multi-brand client", () => {
  it("shows the best brand in the lead table and the brand fit on the profile", async () => {
    session.token = "t";
    session.clientId = 2;
    window.history.pushState({}, "", "/leads");
    const yacht = { ...BUSINESS, name: "Marina Yacht Charters", category: "marine_yacht", best_brand: "ExampleSat" };
    installFetch(signedInRoutes({
      "GET /api/clients": [MB],
      "GET /api/businesses": { items: [yacht], total: 1, page: 1, page_size: 25 },
      "GET /api/businesses/7": { ...yacht, contacts: [], consent_records: [], consent_status: {},
        brand_fit: [{ key: "examplesat", name: "ExampleSat", score: 60, reasons: ["marine & yacht dealer is a target customer for ExampleSat", "signals: yacht"], authorized_dealer: false }] },
      "GET /api/intelligence/businesses/7/scores": [], "GET /api/products/matches/7": [],
      "GET /api/followups": [], "GET /api/opportunities": [], "GET /api/businesses/7/timeline": [],
    }));
    render(<App />);
    expect(await screen.findByRole("columnheader", { name: "Brand" })).toBeInTheDocument();
    expect(screen.getByText("ExampleSat")).toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole("link", { name: "Marina Yacht Charters" }));
    expect(await screen.findByText("Recommended")).toBeInTheDocument();
    expect(screen.getByText(/signals: yacht/)).toBeInTheDocument();
  });

  it("sets a brand as authorised dealer only with exact wording", async () => {
    session.token = "t";
    session.clientId = 2;
    window.history.pushState({}, "", "/settings?tab=brands");
    let saved = null;
    installFetch(signedInRoutes({
      "GET /api/clients": [MB],
      "PATCH /api/clients/2": (c) => { saved = JSON.parse(c.body); return MB; },
    }));
    render(<App />);
    const user = userEvent.setup();
    const examplesat = (await screen.findAllByText("ExampleSat")).find((el) => el.tagName === "H2").closest("section");
    await user.click(within(examplesat).getByRole("checkbox", { name: /We are an authorised dealer for ExampleSat/ }));
    await user.type(within(examplesat).getByLabelText("Exact wording allowed in messages"), "We are an authorised ExampleSat reseller in the UAE.");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(saved).not.toBeNull());
    const s = saved.brands.find((b) => b.key === "examplesat");
    expect(s).toMatchObject({ authorized_dealer: true, dealer_statement: "We are an authorised ExampleSat reseller in the UAE." });
    expect(saved.brands.find((b) => b.key === "exampleair").authorized_dealer).toBe(false);
  });
});
