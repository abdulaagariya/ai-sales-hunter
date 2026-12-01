import { vi } from "vitest";

export const IZ = {
  id: 1, slug: "demo-electronics", name: "Demo Electronics", tagline: "AI Sales Hunter",
  website: "https://store.example.com", is_active: true, has_logo: false,
  branding: { primary_color: "#10B981", secondary_color: "#C9CED6", background_color: "#0A0A0A" },
  messaging: {
    business_whatsapp_number: "", country_code: "971", display_name: "Demo Electronics",
    sender_name: "Demo Sales Team", default_language: "en", languages: ["en", "ar", "hi"],
    proposal_tone: "Professional.", value_proposition: "Electronics supplier.",
    sales_intro_template: "Hello {business_name}, this is {sender_name} from {company_name}.",
    followup_template: "Hello {business_name}, following up. Reply STOP to opt out.",
    followup_interval_days: 3, max_followups: 2,
  },
  targeting: {
    categories: [
      { key: "electronics_wholesaler", label: "Electronics wholesaler", keywords: [], osm_filters: [] },
      { key: "mobile_phone_shop", label: "Mobile phone shop", keywords: [], osm_filters: ["shop=mobile_phone"] },
    ],
    locations: [{ name: "Deira", emirate: "Dubai", bbox: [25.25, 55.29, 25.29, 55.34] }],
    general_category: null,
  },
  scoring_rules: {
    category_points: {}, location_points: {}, has_website: 10, has_phone: 5, has_whatsapp: 10,
    has_email: 5, verified_source: 10, brand_match_points: 15, product_match_points: 15,
    brand_keywords: [], product_keywords: [], exclude_keywords: [], exclude_penalty: 30,
    hot_threshold: 75, warm_threshold: 40,
  },
  catalog: { type: "none", url: null },
};

export const EXAMPLEAIR = {
  ...IZ, id: 2, slug: "exampleair", name: "ExampleAir B2B Partner", tagline: "Premium",
  branding: { primary_color: "#7C3AED", secondary_color: "#E5E7EB", background_color: "#111111" },
};

export const EMPTY_STATS = {
  client: { id: 1, name: IZ.name }, businesses_total: 0, businesses_added_7d: 0, verified_businesses: 0,
  leads_by_status: { NEW: 0, QUALIFIED: 0 }, leads_by_temperature: { HOT: 0, WARM: 0, COLD: 0 },
  leads_unscored: 0, businesses_by_category: {}, businesses_by_emirate: {},
  contacts_by_type: { phone: 0, whatsapp: 0, email: 0 }, followups_pending: 0, followups_overdue: 0,
  messages_by_status: {}, opportunities_by_stage: {}, opportunity_value_aed_by_stage: {},
  businesses_added_by_day: [], score_histogram: [], average_score: null, suppressed_contacts: 0, products_total: 0,
};

export const BUSINESS = {
  id: 7, name: "Al Noor Electronics", category: "electronics_wholesaler", website: "https://alnoor.example.com",
  area: "Deira", emirate: "Dubai", source_url: null, verified_at: null, created_at: "2026-11-20T10:00:00",
  updated_at: "2026-11-20T10:00:00", primary_phone: "+971 4 222 3333", primary_whatsapp: null, primary_email: null,
  lead: { id: 3, status: "QUALIFIED", score: 70, temperature: "WARM", product_interests: null, last_contact_at: null,
    next_followup_at: null, notes: null, created_at: "2026-11-20T10:00:00", updated_at: "2026-11-20T10:00:00" },
};

const json = (body, status = 200) => new Response(JSON.stringify(body), {
  status, headers: { "content-type": "application/json" } });

/**
 * Install a fake fetch. `routes` maps "METHOD /path" (no query) to a body,
 * a function (request info) => body | Response, or a Response.
 */
export function installFetch(routes) {
  const calls = [];
  const fn = vi.fn(async (url, init = {}) => {
    const u = new URL(url, "http://localhost");
    const method = (init.method || "GET").toUpperCase();
    const key = `${method} ${u.pathname}`;
    const call = { method, path: u.pathname, query: Object.fromEntries(u.searchParams), headers: init.headers || {}, body: init.body };
    calls.push(call);
    let handler = routes[key];
    if (handler === undefined) return json({ detail: `No fake for ${key}` }, 404);
    if (typeof handler === "function") handler = await handler(call);
    if (handler instanceof Response) return handler;
    return json(handler);
  });
  globalThis.fetch = fn;
  return calls;
}

export function signedInRoutes(extra = {}) {
  return {
    "GET /api/auth/me": { id: 1, username: "admin", last_login_at: null },
    "GET /api/clients": [IZ, EXAMPLEAIR],
    "GET /api/stats": EMPTY_STATS,
    "GET /api/businesses": { items: [], total: 0, page: 1, page_size: 25 },
    "GET /api/logs/agents": { items: [], total: 0, page: 1, page_size: 8 },
    ...extra,
  };
}

export { json };
