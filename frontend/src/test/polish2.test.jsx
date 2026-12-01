import { describe, expect, it } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App";
import { session } from "../lib/api";
import { IZ, installFetch, signedInRoutes } from "./fakeApi";

describe("branded login", () => {
  it("shows the active client's logo and name before sign-in", async () => {
    window.history.pushState({}, "", "/");
    installFetch({
      "GET /api/auth/status": { setup_required: false },
      "GET /api/auth/branding": { id: 1, name: "Demo Electronics", tagline: "AI Sales Hunter", has_logo: true,
        branding: { primary_color: "#B8902C", secondary_color: "#C9CED6", background_color: "#0A0A0A" } },
    });
    render(<App />);
    expect(await screen.findByTestId("brand-name")).toHaveTextContent("Demo Electronics");
    expect(screen.getByAltText("Demo Electronics logo")).toHaveAttribute("src", "/api/clients/1/logo");
    await waitFor(() => expect(document.documentElement.style.getPropertyValue("--c-brand")).toBe("184 144 44"));
  });

  it("falls back to AI Sales Hunter when no client is configured", async () => {
    window.history.pushState({}, "", "/");
    installFetch({ "GET /api/auth/status": { setup_required: true }, "GET /api/auth/branding": null });
    render(<App />);
    expect(await screen.findByText(/First run/)).toBeInTheDocument();
    expect(screen.getByTestId("brand-name")).toHaveTextContent("AI Sales Hunter");
  });
});

describe("accent presets", () => {
  it("switches the accent to the logo gold and saves it", async () => {
    session.token = "t";
    window.history.pushState({}, "", "/settings");
    let saved = null;
    installFetch(signedInRoutes({
      "PATCH /api/clients/1": (c) => { saved = JSON.parse(c.body); return IZ; },
    }));
    render(<App />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("radio", { name: "Gold (logo)" }));
    expect(screen.getByRole("radio", { name: "Gold (logo)" })).toHaveAttribute("aria-checked", "true");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(saved.branding.primary_color).toBe("#B8902C"));
  });
});

describe("recommended templates", () => {
  it("fills empty Hindi fields with the recommended templates", async () => {
    session.token = "t";
    window.history.pushState({}, "", "/templates");
    installFetch(signedInRoutes({
      "GET /api/templates/recommended": { en: {}, ar: {}, hi: {
        sales_intro: "नमस्ते {business_name} टीम … STOP लिखें।", followup: "नमस्ते {business_name} … STOP लिखें।",
        permission_request: "नमस्ते {business_name} … STOP" } },
    }));
    render(<App />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("tab", { name: "Hindi" }));
    await user.click(await screen.findByRole("button", { name: /Fill 3 empty fields/ }));
    expect(screen.getByDisplayValue("नमस्ते {business_name} टीम … STOP लिखें।")).toBeInTheDocument();
  });
});
