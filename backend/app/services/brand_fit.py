"""Brand fit for multi-brand clients: which of the client's brands suits a business best.

Score per brand (0-100):
  +50  the business's category is one of the brand's target categories
  +10  per brand signal keyword found in the business's name, description, products or brands
       (max +30)
  +20  the business already mentions the brand itself (e.g. a shop that sells ExampleAir)
Fits below 20 points are not shown.
"""
from __future__ import annotations

import re

from ..models import Business, Client
from .clients import BrandProfile, client_brands, client_targeting

MIN_FIT = 20
STRONG_FIT = 50          # the business's category is one of the brand's target customers
PRIORITY_RANK = {"high": 0, "normal": 1, "low": 2}


def _has(text: str, phrase: str) -> bool:
    return re.search(r"(?<!\w)" + re.escape(phrase.lower()) + r"(?:s|es)?(?!\w)", text) is not None


def brand_fit(biz: Business, client: Client) -> list[dict]:
    brands = client_brands(client)
    if not brands:
        return []
    labels = {c.key: c.label for c in client_targeting(client).categories}
    text = " ".join([biz.name or "", biz.description or "", " ".join(biz.product_categories or []),
                     " ".join(biz.brands or [])]).lower()
    mentioned = {b.lower() for b in (biz.brands or [])}
    out = []
    for b in brands:
        score, reasons = 0, []
        if biz.category in b.categories:
            score += 50
            reasons.append(f"{labels.get(biz.category, biz.category).lower()} is a target customer for {b.name}")
        hits = [k for k in b.keywords if k.strip() and _has(text, k.strip())]
        if hits:
            score += min(30, 10 * len(hits))
            reasons.append("signals: " + ", ".join(hits[:4]))
        if b.name.lower() in mentioned or _has(text, b.name):
            score += 20
            reasons.append(f"already mentions {b.name}")
        if score >= MIN_FIT:
            out.append({"key": b.key, "name": b.name, "score": min(100, score), "reasons": reasons,
                        "authorized_dealer": b.authorized_dealer, "priority": b.priority,
                        "strong": score >= STRONG_FIT})
    # Strong fits first; among them the higher-priority brand wins; then the higher score.
    out.sort(key=lambda x: (not x["strong"], PRIORITY_RANK.get(x["priority"], 1), -x["score"], x["name"]))
    return out


def other_strong_fits(fits: list[dict], chosen_key: str | None) -> list[dict]:
    """Other brands that also clearly fit, in priority order (for one short mention)."""
    return [f for f in fits if f["strong"] and f["key"] != chosen_key]


def best_brand(biz: Business, client: Client) -> dict | None:
    fits = brand_fit(biz, client)
    return fits[0] if fits else None


def brand_by_key(client: Client, key: str | None) -> BrandProfile | None:
    return next((b for b in client_brands(client) if b.key == key), None) if key else None
