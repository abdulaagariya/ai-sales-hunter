"""Import a client's logo from its own public website.

Preference order (a square mark suits the sidebar best):
1. the largest square site icon (apple-touch-icon / icon with sizes >= 64)
2. the logo declared in schema.org structured data
3. the theme's <img class="custom-logo">
Only PNG / JPEG / WebP images are accepted (SVG can carry scripts).
"""
from __future__ import annotations

import json
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .fetcher import FetchBlocked, FetchFailed, SafeFetcher


def logo_candidates(html: str, base_url: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    icons = []
    for link in soup.find_all("link", rel=True, href=True):
        rels = [r.lower() for r in link["rel"]]
        if not any(r in ("icon", "apple-touch-icon") for r in rels):
            continue
        m = re.match(r"(\d+)x(\d+)", link.get("sizes") or "")
        size = int(m.group(1)) if m and m.group(1) == m.group(2) else (180 if "apple-touch-icon" in rels else 0)
        if size >= 64:
            icons.append((size, urljoin(base_url, link["href"])))
    out = [u for _, u in sorted(icons, reverse=True)]
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or tag.get_text() or "")
        except (json.JSONDecodeError, TypeError):
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            obj = stack.pop()
            if isinstance(obj, dict):
                stack.extend(obj.get("@graph", []) if isinstance(obj.get("@graph"), list) else [])
                logo = obj.get("logo")
                url = logo.get("url") or logo.get("contentUrl") if isinstance(logo, dict) else logo
                if isinstance(url, str):
                    out.append(urljoin(base_url, url))
    for img in soup.find_all("img", src=True):
        if "custom-logo" in (img.get("class") or []):
            out.append(urljoin(base_url, img["src"]))
    seen, unique = set(), []
    for u in out:
        if u not in seen and not u.lower().split("?")[0].endswith(".svg"):
            seen.add(u)
            unique.append(u)
    return unique


def import_logo(fetcher: SafeFetcher, website: str) -> tuple[bytes, str]:
    """Return (image bytes, source URL) of the best logo, or raise FetchFailed/FetchBlocked."""
    page = fetcher.fetch(website)
    candidates = logo_candidates(page.text, page.url)
    if not candidates:
        raise FetchFailed("No logo found on the website")
    errors = []
    for url in candidates[:5]:
        try:
            return fetcher.fetch_image(url)
        except (FetchBlocked, FetchFailed) as exc:
            errors.append(f"{url}: {exc}")
    raise FetchFailed("Could not download a usable logo. " + " | ".join(errors[:3]))
