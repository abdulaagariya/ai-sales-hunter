import { describe, expect, it } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App";
import { session } from "../lib/api";
import { BUSINESS, installFetch, signedInRoutes } from "./fakeApi";

const SECOND = { ...BUSINESS, id: 8, name: "Gamer Hub", lead: { ...BUSINESS.lead, id: 4 } };

describe("lead management bulk actions", () => {
  it("applies a status to the selected leads only", async () => {
    session.token = "t";
    window.history.pushState({}, "", "/leads");
    let bulkBody = null;
    installFetch(signedInRoutes({
      "GET /api/businesses": { items: [BUSINESS, SECOND], total: 2, page: 1, page_size: 25 },
      "POST /api/leads/bulk": (c) => { bulkBody = JSON.parse(c.body); return { updated: 1, skipped: 0, results: [] }; },
    }));
    render(<App />);
    const user = userEvent.setup();
    await user.click(await screen.findByLabelText("Select Gamer Hub"));
    expect(screen.getByText("1 selected")).toBeInTheDocument();
    expect(within(screen.getByLabelText("New status")).queryByRole("option", { name: "Opted out" })).toBeNull();
    await user.selectOptions(screen.getByLabelText("New status"), "VERIFIED");
    await user.click(screen.getByRole("button", { name: "Apply" }));
    await waitFor(() => expect(bulkBody).toEqual({ lead_ids: [4], action: "set_status", status: "VERIFIED" }));
    await waitFor(() => expect(screen.queryByText("1 selected")).toBeNull()); // selection cleared
  });

  it("sends the new contact and follow-up filters", async () => {
    session.token = "t";
    window.history.pushState({}, "", "/leads");
    const calls = installFetch(signedInRoutes());
    render(<App />);
    const user = userEvent.setup();
    await user.selectOptions(await screen.findByLabelText("Contact details"), "whatsapp");
    await user.selectOptions(screen.getByLabelText("Follow-up"), "overdue");
    await waitFor(() => {
      const last = calls.filter((c) => c.path === "/api/businesses").at(-1);
      expect(last.query).toMatchObject({ contact: "whatsapp", followup: "overdue" });
    });
  });
});

describe("follow-up manager", () => {
  it("prepares a follow-up draft and opens the composer", async () => {
    session.token = "t";
    window.history.pushState({}, "", "/followups");
    let drafted = false;
    const calls = installFetch(signedInRoutes({
      "GET /api/followups": [{ id: 5, lead_id: 3, business_id: 7, business_name: "Al Noor Electronics",
        due_at: "2020-01-01T09:00:00", status: "pending", note: "No reply yet", draft_id: null,
        completed_at: null, cancel_reason: null, created_at: "2019-12-29T09:00:00" }],
      "POST /api/followups/5/draft": () => { drafted = true; return { id: 9, channel: "whatsapp", purpose: "followup" }; },
      "GET /api/businesses/7": { ...BUSINESS, contacts: [], consent_records: [], consent_status: {} },
      "GET /api/outreach/summary": { whatsapp_ready: false, daily_limit: 30, remaining_today: 30 },
      "GET /api/outreach/businesses/7/check": { allowed: true, permission_request_only: false, recipient: "+971 50 111 2222", reasons: [], templates: {} },
      "GET /api/outreach/drafts": [],
      "GET /api/outreach/messages": [],
    }));
    render(<App />);
    expect(await screen.findByText("overdue")).toBeInTheDocument();
    const due = calls.find((c) => c.path === "/api/followups");
    expect(due.query.status).toBe("pending");
    expect(due.query.due_before).toMatch(/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d$/);
    await userEvent.setup().click(screen.getByRole("button", { name: /Prepare message/ }));
    await waitFor(() => expect(drafted).toBe(true));
    expect(await screen.findByRole("heading", { name: "Outreach: Al Noor Electronics" })).toBeInTheDocument();
  });
});
