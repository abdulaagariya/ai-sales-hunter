"""Business Analyst: evidence-based business summaries.

The AI receives ONLY the stored facts about a business and the client's own value
proposition. Its output is checked: brands/products/numbers that are not in the facts are
flagged and the summary is marked "needs review". Without a running AI, a rule-based summary
is produced instead (and labelled as such).
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..database import SessionLocal, utcnow
from ..enums import AgentName, LeadStatus, LogLevel
from ..models import Business, Client
from .ai import AIError, AIModelMissing, AIUnavailable, OllamaClient
from .app_settings import load_system_settings
from .clients import Messaging, ScoringRules, client_targeting
from .logs import agent_log

POTENTIALS = ("high", "medium", "low", "unknown")

SYSTEM_PROMPT = (
    "You are a careful B2B market analyst working for {company}. {offer}\n"
    "If 'warning_words_in_name_or_description' is not empty, the business is probably NOT a "
    "good fit: say so and rate the potential low.\n"
    "Use ONLY the facts given in the JSON. Do not add brands, products, prices, revenue, "
    "staff numbers, opening years or any other detail that is not in the facts. If something "
    "is unknown, say it is unknown. Write plain, professional English."
)
USER_PROMPT = (
    "Facts about a potential customer:\n{facts}\n\n"
    "Return a JSON object with exactly these keys:\n"
    '  "summary": 2-3 sentences describing the business and why it may (or may not) be a '
    "good partner for {company},\n"
    '  "wholesale_potential": one of "high", "medium", "low", "unknown",\n'
    '  "partnership_angle": one sentence suggesting how {company} could approach them,\n'
    '  "evidence": a list of the facts (copied from the JSON) that support your assessment.'
)


def _poor_fit_words(biz: Business, client: Client) -> list[str]:
    from .qualifier import _matches
    rules = ScoringRules(**client.scoring_rules)
    return _matches([biz.name], rules.exclude_keywords, biz.description or "")


def business_facts(biz: Business, client: Client) -> dict:
    labels = {c.key: c.label for c in client_targeting(client).categories}
    return {
        "name": biz.name,
        "category": labels.get(biz.category, biz.category),
        "area": biz.area, "emirate": biz.emirate,
        "has_website": bool(biz.website),
        "description_from_their_website": biz.description,
        "brands_mentioned": biz.brands or [],
        "products_mentioned": biz.product_categories or [],
        "published_contact_channels": sorted({c.contact_type for c in biz.contacts}),
        "warning_words_in_name_or_description": _poor_fit_words(biz, client),
    }
    # The lead score is our own ranking, not the business's interest; it is deliberately
    # NOT given to the AI (it misread it as "the lead is interested").


def check_output(text: str, facts: dict, rules: ScoringRules) -> list[str]:
    """Flag brands/products/numbers in the AI text that are not supported by the facts."""
    fact_text = json.dumps(facts, ensure_ascii=False).lower()
    low = text.lower()
    warnings = []
    for kw in rules.brand_keywords + rules.product_keywords:
        k = kw.strip().lower()
        pattern = r"(?<!\w)" + re.escape(k) + r"(?:s|es)?(?!\w)"
        if k and re.search(pattern, low) and not re.search(pattern, fact_text):
            warnings.append(f"mentions '{kw}', which is not in the collected facts")
    for num in set(re.findall(r"\b\d[\d,.]*\b", text)):
        if num not in fact_text:
            warnings.append(f"contains the number '{num}', which is not in the facts")
    return warnings


def rule_based_analysis(facts: dict, temperature: str | None = None) -> dict:
    where = ", ".join(p for p in [facts["area"], facts["emirate"]] if p) or "an unknown location"
    label = facts["category"].lower()
    article = "an" if label[:1] in "aeiou" else "a"
    parts = [f"{facts['name']} is {article} {label} in {where}."]
    if facts["brands_mentioned"]:
        parts.append("Brands mentioned: " + ", ".join(facts["brands_mentioned"][:6]) + ".")
    if facts["products_mentioned"]:
        parts.append("Products mentioned: " + ", ".join(facts["products_mentioned"][:6]) + ".")
    channels = facts["published_contact_channels"]
    parts.append("Published contact channels: " + (", ".join(channels) if channels else "none") + ".")
    potential = {"HOT": "high", "WARM": "medium", "COLD": "low"}.get(
        temperature or "", "unknown")
    return {"summary": " ".join(parts), "wholesale_potential": potential,
            "partnership_angle": None,
            "evidence": [k for k, v in facts.items() if v not in (None, [], False)]}


def analyze_business(db: Session, client: Client, biz: Business,
                     ai_factory: Callable[[], OllamaClient] = OllamaClient) -> dict:
    facts = business_facts(biz, client)
    messaging = Messaging(**client.messaging)
    rules = ScoringRules(**client.scoring_rules)
    settings = load_system_settings(db)
    analysis: dict
    try:
        with ai_factory() as ai:
            res = ai.chat(
                USER_PROMPT.format(facts=json.dumps(facts, ensure_ascii=False, indent=1),
                                   company=client.name),
                system=SYSTEM_PROMPT.format(company=client.name,
                                            offer=messaging.value_proposition or ""),
                model=settings.ollama_model, temperature=0.2, json_mode=True, max_tokens=400)
        data = res.as_json()
        if not isinstance(data, dict) or not str(data.get("summary", "")).strip():
            raise AIError("AI returned no summary")
        potential = str(data.get("wholesale_potential", "unknown")).lower().strip()
        evidence = data.get("evidence") if isinstance(data.get("evidence"), list) else []
        analysis = {
            "summary": str(data["summary"]).strip()[:1200],
            "wholesale_potential": potential if potential in POTENTIALS else "unknown",
            "partnership_angle": (str(data.get("partnership_angle") or "").strip()[:400] or None),
            "evidence": [str(e)[:200] for e in evidence][:10],
            "generated_by": res.model, "duration_ms": res.duration_ms,
            "warnings": res.warnings,
        }
        analysis["warnings"] += check_output(
            " ".join([analysis["summary"], analysis["partnership_angle"] or ""]), facts, rules)
    except (AIUnavailable, AIModelMissing, AIError) as exc:
        analysis = rule_based_analysis(facts, biz.lead.temperature if biz.lead else None)
        analysis.update(generated_by="rules (AI unavailable)", warnings=[str(exc)])
    analysis["needs_review"] = bool(analysis["warnings"]) and \
        not analysis["generated_by"].startswith("rules")
    analysis["generated_at"] = utcnow().isoformat(timespec="seconds")
    analysis["facts"] = facts
    biz.ai_summary = analysis["summary"]
    biz.ai_analysis = analysis
    agent_log(db, client.id, AgentName.BUSINESS_ANALYST, "analyze",
              f"{biz.name}: potential {analysis['wholesale_potential']} "
              f"({analysis['generated_by']})" + (" - needs review" if analysis["needs_review"]
                                                 else ""),
              LogLevel.WARNING if analysis["needs_review"] else LogLevel.INFO,
              {"warnings": analysis["warnings"]}, business_id=biz.id)
    return analysis


def run_analyze_batch(client_id: int, limit: int, min_score: int, job=None,
                      ai_factory: Callable[[], OllamaClient] = OllamaClient) -> dict:
    """Analyse the best-scoring leads that have no summary yet."""
    from ..models import Lead
    with SessionLocal() as db:
        client = db.get(Client, client_id)
        stmt = (select(Business).join(Lead).where(
            Business.client_id == client_id, Business.ai_analysis.is_(None),
            Lead.status != LeadStatus.OPTED_OUT, Lead.score >= min_score)
            .options(selectinload(Business.contacts), selectinload(Business.lead))
            .order_by(Lead.score.desc()).limit(limit))
        targets = db.scalars(stmt).all()
        counts = {"analyzed": 0, "needs_review": 0, "rule_based": 0}
        for n, biz in enumerate(targets, start=1):
            if job:
                job.progress = f"Analysing {biz.name} ({n}/{len(targets)})"
            a = analyze_business(db, client, biz, ai_factory)
            counts["analyzed"] += 1
            counts["needs_review"] += int(a["needs_review"])
            counts["rule_based"] += int(a["generated_by"].startswith("rules"))
            db.commit()
        return {"counts": counts, "targets": len(targets)}
