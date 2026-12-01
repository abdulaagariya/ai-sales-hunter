"""Lead Qualifier: transparent 0-100 scoring from the client's scoring rules.

The score is rule-based (not AI) so it is reproducible and every point is explained.
HOT / WARM / COLD use the client's thresholds (default 75 / 40).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..enums import AgentName, LeadStatus, Temperature
from ..models import Business, Client, LeadScore
from .clients import ScoringRules, client_targeting
from .logs import agent_log

SCORER_NAME = "rules-v1"
# Statuses the qualifier may advance to QUALIFIED. Later stages are never moved back.
_ADVANCEABLE = {LeadStatus.NEW, LeadStatus.RESEARCHING, LeadStatus.VERIFIED}


@dataclass
class Factor:
    factor: str
    points: int
    max_points: int
    detail: str


@dataclass
class ScoreResult:
    score: int
    temperature: str
    factors: list[Factor] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def explanation(self) -> str:
        gained = [f"{f.points:+d} {f.detail}" for f in self.factors if f.points != 0]
        missing = [f"{f.detail} (0/{f.max_points})" for f in self.factors
                   if f.points == 0 and f.max_points > 0]
        text = f"Score {self.score}/100 ({self.temperature})."
        if gained:
            text += " Earned: " + "; ".join(gained) + "."
        if missing:
            text += " Missing: " + "; ".join(missing) + "."
        if self.notes:
            text += " " + " ".join(self.notes)
        return text

    brand_fit: list = field(default_factory=list)

    def breakdown(self) -> dict:
        return {"factors": [f.__dict__ for f in self.factors], "notes": self.notes,
                "scorer": SCORER_NAME, "brand_fit": self.brand_fit}


def _matches(values: list[str], keywords: list[str], text: str = "") -> list[str]:
    hay = " ".join(values).lower() + " " + text.lower()
    return [k for k in keywords
            if k.strip() and re.search(r"(?<!\w)" + re.escape(k.strip().lower()) +
                                       r"(?:s|es)?(?!\w)", hay)]


def _scaled(points: int, n_matches: int) -> int:
    """1 match = 60 %, 2 = 80 %, 3+ = 100 % of the available points."""
    if n_matches <= 0:
        return 0
    return round(points * min(1.0, 0.4 + 0.2 * n_matches))


def temperature_for(score: int, rules: ScoringRules) -> str:
    if score >= rules.hot_threshold:
        return Temperature.HOT
    if score >= rules.warm_threshold:
        return Temperature.WARM
    return Temperature.COLD


def score_business(biz: Business, client: Client) -> ScoreResult:
    rules = ScoringRules(**client.scoring_rules)
    targeting = client_targeting(client)
    labels = {c.key: c.label for c in targeting.categories}
    factors: list[Factor] = []

    cat_max = max(rules.category_points.values(), default=0)
    cat_pts = rules.category_points.get(biz.category, 0)
    factors.append(Factor("category", cat_pts, cat_max,
                          f"category: {labels.get(biz.category, biz.category)}"))

    loc_max = max(rules.location_points.values(), default=0)
    loc_pts, loc_name = 0, None
    for name in (biz.area, biz.emirate):  # most specific first
        if name and name in rules.location_points:
            loc_pts, loc_name = rules.location_points[name], name
            break
    factors.append(Factor("location", loc_pts, loc_max,
                          f"located in {loc_name}" if loc_name else
                          f"location {biz.area or biz.emirate or 'unknown'} is not a target area"))

    types = {c.contact_type for c in biz.contacts}
    for ctype, attr, label in [("website", "has_website", "website"),
                               ("phone", "has_phone", "public business phone"),
                               ("whatsapp", "has_whatsapp", "published WhatsApp"),
                               ("email", "has_email", "business email")]:
        present = bool(biz.website) if ctype == "website" else ctype in types
        pts = getattr(rules, attr)
        factors.append(Factor(attr, pts if present else 0, pts,
                              label if present else f"no {label}"))

    verified = biz.verified_at is not None or any(c.verified_at for c in biz.contacts)
    factors.append(Factor("verified_source", rules.verified_source if verified else 0,
                          rules.verified_source,
                          "details confirmed on an official source" if verified
                          else "details not yet confirmed on an official source"))

    brand_hits = _matches(biz.brands or [], rules.brand_keywords, biz.description or "")
    factors.append(Factor("brand_match", _scaled(rules.brand_match_points, len(brand_hits)),
                          rules.brand_match_points,
                          f"relevant brands: {', '.join(brand_hits[:5])}" if brand_hits
                          else "no relevant brands found"))
    prod_hits = _matches(biz.product_categories or [], rules.product_keywords,
                         " ".join([biz.description or "", biz.name]))
    factors.append(Factor("product_match", _scaled(rules.product_match_points, len(prod_hits)),
                          rules.product_match_points,
                          f"relevant products: {', '.join(prod_hits[:5])}" if prod_hits
                          else "no relevant products found"))

    from .brand_fit import brand_fit
    fits = brand_fit(biz, client)
    if client.brands:
        best = fits[0] if fits else None
        if rules.brand_fit_points:
            pts = rules.brand_fit_points if best and best["strong"] else (
                round(rules.brand_fit_points / 2) if best else 0)
            factors.append(Factor("brand_fit", pts, rules.brand_fit_points,
                                  f"best brand: {best['name']} ({best['reasons'][0]})" if best
                                  else "none of our brands clearly fits"))
        if rules.priority_bonus_points and any(b.get("priority") == "high" for b in client.brands):
            top = next((f for f in fits if f["strong"] and f["priority"] == "high"), None)
            factors.append(Factor(
                "brand_priority", rules.priority_bonus_points if top else 0,
                rules.priority_bonus_points,
                f"good fit for {top['name']} (high-priority brand)" if top
                else "no clear fit for a high-priority brand"))

    excluded = _matches([biz.name], rules.exclude_keywords, biz.description or "")
    if excluded:
        factors.append(Factor("poor_fit", -rules.exclude_penalty, 0,
                              f"poor-fit words: {', '.join(excluded[:3])}"))

    raw = max(0, sum(f.points for f in factors))
    score = min(100, raw)
    notes = []
    if raw > 100:
        notes.append(f"Capped at 100 (raw {raw}).")
    contactable = bool(types & {"phone", "whatsapp", "email"})
    if not contactable and score >= rules.warm_threshold:
        score = rules.warm_threshold - 1
        notes.append("Capped below WARM because there is no way to contact this business yet.")
    result = ScoreResult(score=score, temperature=temperature_for(score, rules), factors=factors,
                         notes=notes)
    result.brand_fit = fits
    return result


def apply_score(db: Session, biz: Business, client: Client) -> ScoreResult | None:
    """Score, store history, update the lead, and advance status when appropriate."""
    lead = biz.lead
    if lead is None or lead.status == LeadStatus.OPTED_OUT:
        return None
    result = score_business(biz, client)
    db.add(LeadScore(lead_id=lead.id, score=result.score, temperature=result.temperature,
                     breakdown=result.breakdown(), explanation=result.explanation,
                     scored_by=SCORER_NAME))
    lead.score, lead.temperature = result.score, result.temperature
    lead.best_brand = result.brand_fit[0]["key"] if result.brand_fit else None
    lead.brand_fits = [f["key"] for f in result.brand_fit if f["strong"]] or None
    contactable = any(c.contact_type in ("phone", "whatsapp", "email") for c in biz.contacts)
    if (result.temperature in (Temperature.HOT, Temperature.WARM) and contactable
            and lead.status in _ADVANCEABLE):
        lead.status = LeadStatus.QUALIFIED
    return result


def score_all(db: Session, client: Client, only_unscored: bool = False) -> dict:
    stmt = (select(Business).where(Business.client_id == client.id)
            .options(selectinload(Business.contacts), selectinload(Business.lead)))
    counts = {"scored": 0, "skipped": 0, "HOT": 0, "WARM": 0, "COLD": 0, "qualified": 0}
    for biz in db.scalars(stmt).all():
        if only_unscored and biz.lead and biz.lead.score is not None:
            counts["skipped"] += 1
            continue
        before = biz.lead.status if biz.lead else None
        res = apply_score(db, biz, client)
        if res is None:
            counts["skipped"] += 1
            continue
        counts["scored"] += 1
        counts[res.temperature] += 1
        if before != LeadStatus.QUALIFIED and biz.lead.status == LeadStatus.QUALIFIED:
            counts["qualified"] += 1
    agent_log(db, client.id, AgentName.LEAD_QUALIFIER, "score_all",
              f"Scored {counts['scored']} leads: {counts['HOT']} HOT, {counts['WARM']} WARM, "
              f"{counts['COLD']} COLD; {counts['qualified']} newly qualified", details=counts)
    return counts


