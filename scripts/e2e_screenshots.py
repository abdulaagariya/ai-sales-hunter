"""End-to-end browser check + screenshots (Playwright, headless Chromium).

Usage:
    .venv\\Scripts\\python scripts\\e2e_screenshots.py --base http://127.0.0.1:5174 \\
        --user admin --password <password> --business 1 --out docs/screenshots

For every page it: logs in through the real login form, waits for the page heading,
records JavaScript console errors and failed API calls (HTTP 5xx), checks that the
page does not scroll sideways on a phone, and saves a screenshot.
Use a DEMO environment: screenshots are meant to be shared.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

PAGES = [
    ("01-dashboard-overview", "/", "Dashboard Overview"),
    ("02-business-hunter", "/hunter", "Business Hunter"),
    ("03-business-discovery", "/discovery", "Business Discovery"),
    ("04-contact-intelligence", "/contacts", "Contact Intelligence"),
    ("05-lead-management", "/leads", "Lead Management"),
    ("06-hot-leads", "/hot-leads", "Hot Leads"),
    ("07-business-profiles", "/profiles", "Business Profiles"),
    ("08-business-profile-detail", "/businesses/{id}", None),
    ("09-ai-sales-agents", "/agents", "AI Sales Agents"),
    ("10-whatsapp-outreach", "/outreach", "WhatsApp Outreach"),
    ("11-whatsapp-composer", "/outreach/{id}", None),
    ("12-message-templates", "/templates", "Message Templates"),
    ("13-follow-up-manager", "/followups", "Follow-up Manager"),
    ("14-sales-analytics", "/analytics", "Sales Analytics"),
    ("15-product-catalog", "/products", "Product Catalog"),
    ("16-data-sources", "/sources", "Data Sources"),
    ("17-system-logs", "/logs", "System Logs"),
    ("18-settings", "/settings", "Settings"),
    ("19-settings-backups-demo", "/settings?tab=backups", "Settings"),
]
MOBILE = {"01-dashboard-overview", "05-lead-management", "08-business-profile-detail",
          "11-whatsapp-composer", "15-product-catalog", "18-settings"}


def login(page, base, user, password):
    page.goto(base + "/")
    page.get_by_label("Username").fill(user)
    page.get_by_label("Password").fill(password)
    page.get_by_role("button", name="Sign in").click()
    page.get_by_role("heading", name="Dashboard Overview").wait_for(timeout=20000)


def run(base, user, password, business_id, out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    report = {"pages": [], "problems": []}
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        for device, viewport, is_mobile in (("desktop", {"width": 1440, "height": 900}, False),
                                            ("mobile", {"width": 390, "height": 844}, True)):
            ctx = browser.new_context(viewport=viewport, is_mobile=is_mobile, has_touch=is_mobile,
                                      device_scale_factor=2 if is_mobile else 1, locale="en-GB",
                                      timezone_id="Asia/Dubai")
            page = ctx.new_page()
            errors: list[str] = []
            page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            page.on("pageerror", lambda e: errors.append(f"page error: {e}"))
            page.on("response", lambda r: errors.append(f"HTTP {r.status} {r.url}")
                    if r.status >= 500 else None)
            if device == "desktop":
                page.goto(base + "/")
                page.get_by_role("button", name="Sign in").wait_for(timeout=20000)
                page.screenshot(path=str(out / "00-login.png"))
            login(page, base, user, password)
            for name, path, heading in PAGES:
                if device == "mobile" and name not in MOBILE:
                    continue
                errors.clear()
                page.goto(base + path.format(id=business_id))
                if heading:
                    page.get_by_role("heading", name=heading, exact=True).first.wait_for(timeout=20000)
                else:
                    page.locator("h1").first.wait_for(timeout=20000)
                page.wait_for_load_state("networkidle")
                page.wait_for_timeout(900)  # chart animations
                overflow = page.evaluate(
                    "document.documentElement.scrollWidth - document.documentElement.clientWidth")
                file = out / f"{name}{'-mobile' if is_mobile else ''}.png"
                page.screenshot(path=str(file), full_page=True)
                entry = {"page": name, "device": device, "path": path, "screenshot": file.name,
                         "horizontal_overflow_px": overflow, "errors": list(errors)}
                report["pages"].append(entry)
                if errors:
                    report["problems"].append(f"{device} {name}: {errors[:3]}")
                if is_mobile and overflow > 1:
                    report["problems"].append(f"mobile {name}: page is {overflow}px wider than the screen")
            if is_mobile:  # the slide-out menu
                page.goto(base + "/")
                page.get_by_role("button", name="Open menu").click()
                page.wait_for_timeout(400)
                page.screenshot(path=str(out / "20-mobile-menu-mobile.png"))
            ctx.close()
        browser.close()
    (out / "e2e-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:5174")
    ap.add_argument("--user", default="admin")
    ap.add_argument("--password", required=True)
    ap.add_argument("--business", type=int, default=1)
    ap.add_argument("--out", default="docs/screenshots")
    a = ap.parse_args()
    report = run(a.base.rstrip("/"), a.user, a.password, a.business, Path(a.out))
    print(f"{len(report['pages'])} page checks, {len(report['problems'])} problems")
    for prob in report["problems"]:
        print("  -", prob)
    return 1 if report["problems"] else 0


if __name__ == "__main__":
    sys.exit(main())
