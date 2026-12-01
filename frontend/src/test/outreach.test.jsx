import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App";
import { session } from "../lib/api";
import { BUSINESS, installFetch, json, signedInRoutes } from "./fakeApi";

const DETAIL = { ...BUSINESS, address: null, product_categories: null, brands: null, description: null,
  ai_summary: null, ai_analysis: null, enriched_at: null, notes: null, source_id: null,
  contacts: [], consent_records: [], consent_status: { whatsapp: "unknown", email: "unknown", phone: "unknown" } };

const DRAFT = {
  id: 11, lead_id: 3, business_id: 7, business_name: "Al Noor Electronics", channel: "whatsapp", language: "en",
  purpose: "permission_request", subject: null, recipient: "+971 50 111 2222", generated_by: "template",
  status: "draft", needs_review: false, warnings: [], edited: false, approved_at: null, approved_by: null,
  created_at: "2026-11-20T10:00:00",
  body: "Hello Al Noor Electronics team, may we send you information on WhatsApp? Reply YES, or STOP.",
};

function routes(state) {
  return signedInRoutes({
    "GET /api/businesses/7": DETAIL,
    "GET /api/outreach/summary": { business_whatsapp_number: "+971509990000", whatsapp_number_confirmed: true,
      whatsapp_ready: true, daily_limit: 30, prepared_today: 0, remaining_today: 30, default_language: "en" },
    "GET /api/outreach/businesses/7/check": { allowed: false, permission_request_only: true, recipient: "+971 50 111 2222",
      reasons: ["WhatsApp opt-in not recorded."], whatsapp_ready: true,
      templates: { en: { sales_intro: true, followup: true, permission_request: true } } },
    "GET /api/outreach/drafts": () => state.drafts,
    "GET /api/outreach/messages": () => state.messages,
    "POST /api/outreach/businesses/7/drafts": (c) => {
      state.lastDraftRequest = JSON.parse(c.body);
      state.drafts = [DRAFT];
      return DRAFT;
    },
    "POST /api/outreach/drafts/11/prepare": () => {
      const msg = { id: 21, lead_id: 3, business_id: 7, business_name: "Al Noor Electronics", channel: "whatsapp",
        recipient: "+971 50 111 2222", body: DRAFT.body, status: "opened", purpose: "permission_request", language: "en",
        url: "https://wa.me/971501112222?text=Hello", opened_at: "2026-11-20T10:01:00", created_at: "2026-11-20T10:01:00" };
      state.messages = [msg];
      return msg;
    },
  });
}

describe("WhatsApp composer", () => {
  it("forces a permission request without opt-in, then opens WhatsApp for manual sending", async () => {
    session.token = "t";
    window.history.pushState({}, "", "/outreach/7");
    const state = { drafts: [], messages: [] };
    installFetch(routes(state));
    const tab = { opener: "x", location: { href: "" }, close: vi.fn() };
    const openSpy = vi.spyOn(window, "open").mockReturnValue(tab);
    render(<App />);

    expect(await screen.findByText("Permission request only")).toBeInTheDocument();
    const purpose = screen.getByLabelText("Purpose");
    await waitFor(() => expect(purpose).toHaveValue("permission_request"));
    expect(purpose.querySelectorAll("option")).toHaveLength(1);

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /Write new draft/ }));
    expect(await screen.findByDisplayValue(/may we send you information/)).toBeInTheDocument();
    expect(state.lastDraftRequest).toEqual({ channel: "whatsapp", language: "en", purpose: "permission_request", mode: "template" });

    await user.click(screen.getByRole("button", { name: /Open WhatsApp chat/ }));
    expect(openSpy).toHaveBeenCalledWith("about:blank", "_blank");
    await waitFor(() => expect(tab.location.href).toBe("https://wa.me/971501112222?text=Hello"));
    expect(tab.opener).toBeNull();
    expect(await screen.findByRole("button", { name: "I pressed Send" })).toBeInTheDocument();
  });

  it("closes the blank tab and shows the reason when preparing is refused", async () => {
    session.token = "t";
    window.history.pushState({}, "", "/outreach/7");
    const state = { drafts: [DRAFT], messages: [] };
    installFetch({
      ...routes(state),
      "POST /api/outreach/drafts/11/prepare": json({ detail: { message: "Daily limit of 30 WhatsApp chats reached." } }, 409),
    });
    const tab = { opener: "x", location: { href: "" }, close: vi.fn() };
    vi.spyOn(window, "open").mockReturnValue(tab);
    render(<App />);
    await userEvent.setup().click(await screen.findByRole("button", { name: /Open WhatsApp chat/ }));
    expect(await screen.findByText("Daily limit of 30 WhatsApp chats reached.")).toBeInTheDocument();
    expect(tab.close).toHaveBeenCalled();
  });
});
