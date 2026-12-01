"""Contact Intelligence: validate stored contacts and enrich businesses from their own
official website (robots.txt respected). No other sources are searched and nothing is guessed:
a business without a website keeps only the details it already has."""
from __future__ import annotations

from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..database import SessionLocal, utcnow
from ..enums import AgentName, LeadStatus, LogLevel
from ..models import Business, BusinessContact, Client, SuppressionEntry
from ..schemas import ContactIn
from . import businesses as biz_svc
from .clients import ScoringRules, client_targeting
from .fetcher import FetchBlocked, FetchFailed, SafeFetcher
from .logs import agent_log
from .normalize import InvalidContact, is_uae_mobile, normalize_contact
from .qualifier import apply_score
from .website_intel import analyze_website, plausible_address


# ---------------------------------------------------------------- validation

def validate_contacts(db: Session, client: Client) -> dict:
    """Re-check every stored contact for this client. Nothing is deleted; problems are listed."""
    suppressed = set(db.scalars(select(SuppressionEntry.normalized_value).where(
        SuppressionEntry.client_id == client.id)).all())
    rows = db.execute(select(BusinessContact, Business.name).join(Business)
                      .where(Business.client_id == client.id)).all()
    report = {"checked": 0, "valid": 0, "invalid": [], "suppressed": [],
              "unverified": 0, "mobile_without_published_whatsapp": 0}
    for contact, biz_name in rows:
        report["checked"] += 1
        try:
            norm = normalize_contact(contact.contact_type, contact.value)
        except InvalidContact as exc:
            report["invalid"].append({"business_id": contact.business_id, "business": biz_name,
                                      "contact_id": contact.id, "value": contact.value,
                                      "reason": str(exc)})
            continue
        report["valid"] += 1
        if norm != contact.normalized_value:
            contact.normalized_value = norm  # keep the stored form consistent
        if norm in suppressed:
            report["suppressed"].append({"business_id": contact.business_id,
                                         "business": biz_name, "value": contact.value})
        if contact.verified_at is None:
            report["unverified"] += 1
        if contact.contact_type == "phone" and is_uae_mobile(norm):
            report["mobile_without_published_whatsapp"] += 1
    report["note"] = ("Mobile numbers are NOT treated as WhatsApp contacts unless the business "
                      "published them as WhatsApp.")
    agent_log(db, client.id, AgentName.CONTACT_INTELLIGENCE, "validate_contacts",
              f"Checked {report['checked']} contacts: {len(report['invalid'])} invalid, "
              f"{len(report['suppressed'])} suppressed", details={
                  k: (len(v) if isinstance(v, list) else v) for k, v in report.items()
                  if k != "note"})
    return report


# ---------------------------------------------------------------- enrichment

def enrich_business(db: Session, client: Client, biz: Business, fetcher: SafeFetcher) -> dict:
    if not biz.website:
        return {"business_id": biz.id, "status": "no_website",
                "message": "No official website on record; nothing to check."}
    lead = biz.lead
    previous_status = lead.status if lead else None
    if lead and lead.status == LeadStatus.NEW:
        lead.status = LeadStatus.RESEARCHING
    try:
        report = analyze_website(fetcher, biz.website, client_targeting(client),
                                 ScoringRules(**client.scoring_rules))
    except (FetchBlocked, FetchFailed) as exc:
        if lead:
            lead.status = previous_status
        status = "blocked" if isinstance(exc, FetchBlocked) else "failed"
        agent_log(db, client.id, AgentName.CONTACT_INTELLIGENCE, f"enrich_{status}",
                  f"{biz.name}: {exc}", LogLevel.WARNING, {"website": biz.website},
                  business_id=biz.id)
        return {"business_id": biz.id, "status": status, "message": str(exc)}

    now = utcnow()
    existing = {(c.contact_type, c.normalized_value): c for c in biz.contacts}
    added, confirmed = 0, 0
    for found in report.contacts:
        key = (found.contact_type, found.normalized)
        if key in existing:
            c = existing[key]
            c.verified_at = now
            c.source_url = c.source_url or found.source_url
            confirmed += 1
            continue
        try:
            new = biz_svc.add_contact(db, biz, ContactIn(contact_type=found.contact_type,
                                                         value=found.value,
                                                         source_url=found.source_url))
            new.verified_at = now
            existing[key] = new
            added += 1
        except ValueError:
            continue

    filled = []
    if not biz.address and plausible_address(report.address):
        biz.address, filled = report.address, filled + ["address"]
    if not biz.description and report.description:
        biz.description, filled = report.description, filled + ["description"]
    if not biz.area and report.area:
        biz.area, filled = report.area, filled + ["area"]
    if not biz.emirate and report.emirate:
        biz.emirate, filled = report.emirate, filled + ["emirate"]
    for attr, values in (("brands", report.brands), ("product_categories", report.product_keywords)):
        current = list(getattr(biz, attr) or [])
        lower = {x.lower() for x in current}
        extra = [v for v in values if v.lower() not in lower]
        if extra:
            setattr(biz, attr, current + extra)
            filled.append(attr)
    biz.enriched_at = now
    if lead and lead.status in (LeadStatus.NEW, LeadStatus.RESEARCHING) and \
            any(c.verified_at for c in biz.contacts):
        lead.status = LeadStatus.VERIFIED
    db.flush()
    score = apply_score(db, biz, client)
    agent_log(db, client.id, AgentName.CONTACT_INTELLIGENCE, "enrich",
              f"{biz.name}: {added} new contacts, {confirmed} confirmed from "
              f"{len(report.pages_fetched)} official pages", details={
                  "pages": report.pages_fetched, "filled": filled,
                  "personal_emails_skipped": report.personal_emails_skipped},
              business_id=biz.id)
    return {"business_id": biz.id, "status": "enriched", "contacts_added": added,
            "contacts_confirmed": confirmed, "fields_filled": filled,
            "pages": report.pages_fetched, "personal_emails_skipped":
            report.personal_emails_skipped,
            "score": score.score if score else None,
            "temperature": score.temperature if score else None,
            "lead_status": lead.status if lead else None}


def run_enrich_batch(client_id: int, limit: int, force: bool, job=None,
                     fetcher_factory: Callable[[], SafeFetcher] = SafeFetcher) -> dict:
    """Enrich businesses that have a website (not yet enriched unless force=True)."""
    with SessionLocal() as db:
        client = db.get(Client, client_id)
        stmt = (select(Business).where(Business.client_id == client_id,
                                       Business.website.is_not(None))
                .options(selectinload(Business.contacts), selectinload(Business.lead))
                .order_by(Business.created_at))
        if not force:
            stmt = stmt.where(Business.enriched_at.is_(None))
        targets = [b for b in db.scalars(stmt).all()
                   if not (b.lead and b.lead.status == LeadStatus.OPTED_OUT)][:limit]
        counts = {"enriched": 0, "blocked": 0, "failed": 0, "contacts_added": 0}
        results = []
        with fetcher_factory() as fetcher:
            for n, biz in enumerate(targets, start=1):
                if job:
                    job.progress = f"Checking {biz.website} ({n}/{len(targets)})"
                res = enrich_business(db, client, biz, fetcher)
                counts[res["status"]] = counts.get(res["status"], 0) + 1
                counts["contacts_added"] += res.get("contacts_added", 0)
                results.append({"business_id": biz.id, "name": biz.name, **res})
                db.commit()
        agent_log(db, client_id, AgentName.CONTACT_INTELLIGENCE, "enrich_batch",
                  f"Checked {len(targets)} official websites: {counts['enriched']} enriched, "
                  f"{counts['blocked']} blocked by robots/access rules, {counts['failed']} failed",
                  details=counts)
        db.commit()
        return {"counts": counts, "targets": len(targets), "results": results[:200]}
