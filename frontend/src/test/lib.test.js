import { describe, expect, it, vi } from "vitest";
import { api, ApiError, onUnauthorized, session } from "../lib/api";
import { applyBranding, paletteFor } from "../lib/theme";
import { fmtAED, humanize, localInputToIso, toDate } from "../lib/format";
import { fillTemplate } from "../pages/Templates";
import { installFetch, json } from "./fakeApi";

describe("api client", () => {
  it("sends the token and the active client header, and skips empty query values", async () => {
    session.token = "tok";
    session.clientId = 2;
    const calls = installFetch({ "GET /api/businesses": { ok: true } });
    await api("/api/businesses", { query: { q: "noor", status: "", page: 1, x: null } });
    expect(calls[0].headers.Authorization).toBe("Bearer tok");
    expect(calls[0].headers["X-Client-Id"]).toBe("2");
    expect(calls[0].query).toEqual({ q: "noor", page: "1" });
  });

  it("omits the client header for machine-wide calls", async () => {
    session.clientId = 2;
    const calls = installFetch({ "GET /api/system/settings": {} });
    await api("/api/system/settings", { client: false });
    expect(calls[0].headers["X-Client-Id"]).toBeUndefined();
  });

  it("turns API errors into readable messages", async () => {
    installFetch({
      "POST /a": json({ detail: "Business not found" }, 404),
      "POST /b": json({ detail: [{ loc: ["body", "name"], msg: "too short" }] }, 422),
      "POST /c": json({ detail: { message: "Possible duplicate", existing_id: 9 } }, 409),
    });
    await expect(api("/a", { method: "POST" })).rejects.toThrow("Business not found");
    await expect(api("/b", { method: "POST" })).rejects.toThrow("name: too short");
    const err = await api("/c", { method: "POST" }).catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(409);
    expect(err.detail.existing_id).toBe(9);
  });

  it("reports an unreachable backend clearly", async () => {
    globalThis.fetch = vi.fn().mockRejectedValue(new TypeError("Failed to fetch"));
    await expect(api("/api/stats")).rejects.toThrow(/Cannot reach the backend/);
  });

  it("signals expired sessions", async () => {
    session.token = "old";
    installFetch({ "GET /api/stats": json({ detail: "Not authenticated" }, 401) });
    const spy = vi.fn();
    const off = onUnauthorized(spy);
    await api("/api/stats").catch(() => {});
    off();
    expect(spy).toHaveBeenCalledTimes(1);
  });
});

describe("white-label theme", () => {
  it("derives a dark palette and applies it as CSS variables", () => {
    const p = applyBranding({ primary_color: "#7C3AED", secondary_color: "#E5E7EB", background_color: "#111111" });
    expect(p.scheme).toBe("dark");
    expect(document.documentElement.style.getPropertyValue("--c-brand")).toBe("124 58 237");
    expect(document.documentElement.style.getPropertyValue("--c-bg")).toBe("17 17 17");
  });

  it("supports light backgrounds and bad input", () => {
    expect(paletteFor({ background_color: "#FFFFFF" }).scheme).toBe("light");
    expect(paletteFor({ primary_color: "nope" }).brand).toBe("16 185 129");
  });
});

describe("formatting", () => {
  it("treats API timestamps as UTC", () => {
    expect(toDate("2026-11-20T10:00:00").toISOString()).toBe("2026-11-20T10:00:00.000Z");
    expect(toDate(null)).toBeNull();
  });
  it("formats money, labels and datetime inputs", () => {
    expect(fmtAED(25000)).toMatch(/AED 25[,.]?000/);
    expect(fmtAED(null)).toBe("—");
    expect(humanize("PERMISSION_PENDING")).toBe("Permission pending");
    expect(localInputToIso("2030-01-01T09:00")).toMatch(/^2030-01-01T\d\d:\d\d:00$/);
  });
  it("fills message templates and leaves unknown placeholders visible", () => {
    expect(fillTemplate("Hi {business_name} from {company_name} {x}", { business_name: "A", company_name: "B" }))
      .toBe("Hi A from B {x}");
  });
});
