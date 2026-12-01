import { describe, expect, it } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App";
import { session } from "../lib/api";
import { BUSINESS, installFetch, json, signedInRoutes } from "./fakeApi";

describe("forced password change", () => {
  it("blocks the app until a default password is changed", async () => {
    session.token = "t";
    window.history.pushState({}, "", "/");
    let changed = false;
    let changeBody = null;
    const calls = installFetch(signedInRoutes({
      "GET /api/auth/me": () => ({ id: 1, username: "admin", last_login_at: null, must_change_password: !changed }),
      "POST /api/auth/change-password": (c) => { changeBody = JSON.parse(c.body); changed = true; return new Response(null, { status: 204 }); },
    }));
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Change your password" })).toBeInTheDocument();
    expect(calls.some((c) => c.path === "/api/clients")).toBe(false);   // nothing else loaded
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Current password"), "Str0ngPassw0rd");
    await user.type(screen.getByLabelText("New password"), "Gulf-Falcon-2026!");
    await user.type(screen.getByLabelText("Repeat new password"), "Gulf-Falcon-2026!");
    await user.click(screen.getByRole("button", { name: "Save new password" }));
    expect(await screen.findByRole("heading", { name: "Dashboard Overview" })).toBeInTheDocument();
    expect(changeBody).toEqual({ current_password: "Str0ngPassw0rd", new_password: "Gulf-Falcon-2026!" });
  });

  it("shows the server's reason when the new password is refused", async () => {
    session.token = "t";
    window.history.pushState({}, "", "/");
    installFetch(signedInRoutes({
      "GET /api/auth/me": { id: 1, username: "admin", must_change_password: true },
      "POST /api/auth/change-password": json({ detail: "This password is a known default or contains the username; choose another" }, 422),
    }));
    render(<App />);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Current password"), "Str0ngPassw0rd");
    await user.type(screen.getByLabelText("New password"), "password123");
    await user.type(screen.getByLabelText("Repeat new password"), "password123");
    await user.click(screen.getByRole("button", { name: "Save new password" }));
    expect(await screen.findByText(/known default/)).toBeInTheDocument();
  });
});

describe("demo data", () => {
  it("shows a banner and DEMO badges, and deletes demo data after confirmation", async () => {
    session.token = "t";
    window.history.pushState({}, "", "/leads");
    let demo = 12;
    let deleted = false;
    installFetch(signedInRoutes({
      "GET /api/demo": () => ({ demo_businesses: demo }),
      "DELETE /api/demo": () => { deleted = true; demo = 0; return { deleted: 12 }; },
      "GET /api/businesses": { items: [{ ...BUSINESS, name: "Al Noor Electronics wholesaler (Demo)", is_demo: true }], total: 1, page: 1, page_size: 25 },
      "GET /api/backups": [], "GET /api/backups-info": { folder: "C:\\Demo Electronics\\data\\backups", count: 0, latest: null, keep_automatic: 30 },
    }));
    render(<App />);
    expect(await screen.findByText(/12 DEMO businesses/)).toBeInTheDocument();
    expect(await screen.findByTitle("Fictional demo data")).toHaveTextContent("Demo");

    const user = userEvent.setup();
    await user.click(screen.getByRole("link", { name: "Delete demo data before real use" }));
    expect(await screen.findByText("C:\\Demo Electronics\\data\\backups")).toBeInTheDocument();
    await user.click(await screen.findByRole("button", { name: "Delete all demo data" }));
    expect(deleted).toBe(false);                              // needs a second, explicit click
    await user.click(screen.getByRole("button", { name: "Yes, delete all 12 demo businesses" }));
    await waitFor(() => expect(deleted).toBe(true));
    expect(await screen.findByText("No demo data is loaded.")).toBeInTheDocument();
  });
});
