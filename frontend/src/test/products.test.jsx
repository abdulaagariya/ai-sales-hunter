import { describe, expect, it } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App";
import { session } from "../lib/api";
import { IZ, installFetch, signedInRoutes } from "./fakeApi";

const WOO = { ...IZ, catalog: { type: "woocommerce", url: "https://store.example.com" } };
const PRODUCT = {
  id: 1, source: "woocommerce", external_id: "7079", name: "ExampleAir HS08 Airwrap i.d.", model: "HS08", model_source: "name",
  sku: null, brand: "ExampleAir", category: "Styling Tools", categories: ["Hair Care", "Styling Tools"], price_aed: "1299.00",
  regular_price_aed: "1599.00", on_sale: true, price_note: null, product_url: "https://store.example.com/product/hs08/",
  image_url: "https://store.example.com/img.jpg", availability: "in_stock", last_synced_at: "2026-11-20T10:00:00", description: null,
};

describe("product catalog", () => {
  it("lists products with AED prices, sale price and availability, and runs a sync", async () => {
    session.token = "t";
    window.history.pushState({}, "", "/products");
    let synced = false;
    installFetch(signedInRoutes({
      "GET /api/clients": [WOO],
      "GET /api/products/summary": () => ({ total: 1, listed: 1, brands: [{ name: "ExampleAir", count: 1 }],
        categories: [{ name: "Styling Tools", count: 1 }], availability: { in_stock: 1 },
        last_synced_at: synced ? "2026-11-20T11:00:00" : null, catalog: WOO.catalog }),
      "GET /api/products": { items: [PRODUCT], total: 1, page: 1, page_size: 25 },
      "POST /api/products/sync": () => { synced = true; return { id: "job1", status: "queued" }; },
      "GET /api/discovery/jobs/job1": { id: "job1", status: "done", result: { products: 77, counts: { created: 77, updated: 0, not_listed: 0 } } },
    }));
    render(<App />);
    const link = await screen.findByRole("link", { name: "ExampleAir HS08 Airwrap i.d." });
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    expect(screen.getByText("AED 1,299")).toBeInTheDocument();
    expect(screen.getByText("AED 1,599").className).toMatch(/line-through/);
    expect(screen.getByText("Model HS08")).toBeInTheDocument();
    expect(screen.getByText("Last sync: never")).toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole("button", { name: /Sync now/ }));
    expect(await screen.findByText(/Synced 77 products/)).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByText("Last sync: never")).toBeNull());
  });
});
