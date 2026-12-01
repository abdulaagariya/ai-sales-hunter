import { describe, expect, it } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App";
import { session } from "../lib/api";
import { BUSINESS, EMPTY_STATS, installFetch, json, signedInRoutes } from "./fakeApi";

const go = (path) => window.history.pushState({}, "", path);

describe("login and first-run setup", () => {
  it("creates the admin account on first run and opens the dashboard", async () => {
    go("/");
    const calls = installFetch({
      "GET /api/auth/status": { setup_required: true },
      "POST /api/auth/setup": { access_token: "new-token", token_type: "bearer", username: "admin" },
      ...signedInRoutes(),
    });
    render(<App />);
    expect(await screen.findByText(/First run: create the administrator account/)).toBeInTheDocument();
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Password"), "Unit-Test-Pass-42");
    await user.type(screen.getByLabelText("Repeat password"), "Different123");
    await user.click(screen.getByRole("button", { name: "Create account" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Passwords do not match");
    expect(calls.some((c) => c.path === "/api/auth/setup")).toBe(false);

    await user.clear(screen.getByLabelText("Repeat password"));
    await user.type(screen.getByLabelText("Repeat password"), "Unit-Test-Pass-42");
    await user.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByRole("heading", { name: "Dashboard Overview" })).toBeInTheDocument();
    expect(session.token).toBe("new-token");
  });

  it("shows the backend's error for a wrong password", async () => {
    go("/");
    installFetch({
      "GET /api/auth/status": { setup_required: false },
      "POST /api/auth/token": json({ detail: "Incorrect username or password" }, 401),
    });
    render(<App />);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Password"), "wrong");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Incorrect username or password")).toBeInTheDocument();
  });
});

describe("dashboard", () => {
  it("shows an empty state with next steps when there is no data", async () => {
    session.token = "t";
    go("/");
    installFetch(signedInRoutes());
    render(<App />);
    expect(await screen.findByText("No businesses yet")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Open Business Hunter/ })).toBeInTheDocument();
  });

  it("shows real figures from the API", async () => {
    session.token = "t";
    go("/");
    installFetch(signedInRoutes({
      "GET /api/stats": { ...EMPTY_STATS, businesses_total: 295, businesses_added_7d: 295,
        leads_by_temperature: { HOT: 1, WARM: 2, COLD: 292 }, leads_by_status: { NEW: 292, QUALIFIED: 3 },
        average_score: 22.4, businesses_by_category: { electronics_wholesaler: 5 } },
    }));
    render(<App />);
    expect(await screen.findByText("+295 in the last 7 days")).toBeInTheDocument();
    expect(screen.getAllByText("295").length).toBeGreaterThan(0);
    expect(screen.getByText("Average score 22.4")).toBeInTheDocument();
    expect(screen.getByText("2 warm · 0 unscored")).toBeInTheDocument();
  });

  it("shows an error with a retry button when the API fails", async () => {
    session.token = "t";
    go("/");
    let fail = true;
    installFetch(signedInRoutes({
      "GET /api/stats": () => (fail ? json({ detail: "Database locked" }, 500) : EMPTY_STATS),
    }));
    render(<App />);
    expect(await screen.findByText("Database locked")).toBeInTheDocument();
    fail = false;
    await userEvent.setup().click(screen.getByRole("button", { name: /Try again/ }));
    expect(await screen.findByText("No businesses yet")).toBeInTheDocument();
  });

  it("has every page in the navigation", async () => {
    session.token = "t";
    go("/");
    installFetch(signedInRoutes());
    render(<App />);
    const nav = await screen.findAllByRole("navigation", { name: "Main" });
    const labels = within(nav[0]).getAllByRole("link").map((a) => a.textContent.trim());
    expect(labels).toEqual([
      "Dashboard Overview", "Business Hunter", "Business Discovery", "Contact Intelligence",
      "Lead Management", "Hot Leads", "Business Profiles", "AI Sales Agents", "WhatsApp Outreach", "Message Templates",
      "Follow-up Manager", "Sales Analytics", "Product Catalog", "Data Sources", "System Logs", "Settings",
    ]);
  });
});

describe("multi-client", () => {
  it("switching client changes the header sent and the brand colours", async () => {
    session.token = "t";
    session.clientId = 1;
    go("/");
    const calls = installFetch(signedInRoutes());
    render(<App />);
    await screen.findByText("No businesses yet");
    expect(document.documentElement.style.getPropertyValue("--c-brand")).toBe("16 185 129");
    await userEvent.setup().selectOptions(screen.getByLabelText("Client"), "2");
    await waitFor(() => expect(document.documentElement.style.getPropertyValue("--c-brand")).toBe("124 58 237"));
    await waitFor(() => expect(calls.filter((c) => c.path === "/api/stats").at(-1).headers["X-Client-Id"]).toBe("2"));
  });
});

describe("lead management", () => {
  it("lists leads and sends search filters to the API", async () => {
    session.token = "t";
    go("/leads");
    const calls = installFetch(signedInRoutes({
      "GET /api/businesses": (c) => (c.query.q === "zzz"
        ? { items: [], total: 0, page: 1, page_size: 25 }
        : { items: [BUSINESS], total: 1, page: 1, page_size: 25 }),
    }));
    render(<App />);
    expect(await screen.findByRole("link", { name: "Al Noor Electronics" })).toHaveAttribute("href", "/businesses/7");
    expect(screen.getByRole("cell", { name: "Electronics wholesaler" })).toBeInTheDocument();
    await userEvent.setup().type(screen.getByLabelText("Search"), "zzz");
    expect(await screen.findByText("No leads match")).toBeInTheDocument();
    expect(calls.at(-1).query.q).toBe("zzz");
  });
});
