"""Demo data: clearly marked sample businesses for presentations and training.

Safety rules:
- Every demo business has is_demo=True, a "(Demo)" name suffix and a reserved `.example`
  website (RFC 2606) - it can never be confused with a real company.
- Demo phone numbers use the obviously fake 000 0xxx pattern, and chat/email links can
  never be opened for demo businesses (prepare_message refuses them).
- One call deletes all demo data of a client, including everything linked to it.
"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..database import utcnow
from ..enums import AgentName, ConsentStatus, LeadStatus
from ..models import (
    AgentLog, Business, BusinessContact, Client, ConsentRecord, Followup, SalesOpportunity,
    SuppressionEntry,
)
from ..schemas import BusinessCreate, ContactIn
from . import businesses as biz_svc
from .clients import ScoringRules, client_targeting
from .logs import agent_log
from .qualifier import apply_score

DEMO_SUFFIX = " (Demo)"
_NAMES = ["Al Noor", "Star Line", "Golden Gate", "Blue Ocean", "Silver Palm", "Desert Rose",
          "Crescent", "Falcon", "Oasis", "Pearl Coast", "Royal Gulf", "Sunrise"]


def demo_count(db: Session, client_id: int) -> int:
    from sqlalchemy import func
    return db.scalar(select(func.count()).select_from(Business).where(
        Business.client_id == client_id, Business.is_demo.is_(True))) or 0


def load_demo(db: Session, client: Client, username: str | None) -> dict:
    """Create ~12 demo businesses spread over the client's categories and locations."""
    if demo_count(db, client.id):
        raise ValueError("Demo data is already loaded. Delete it first to reload.")
    targeting = client_targeting(client)
    rules = ScoringRules(**client.scoring_rules)
    cats = [c for c in targeting.categories if c.key != "other"] or targeting.categories
    locs = targeting.locations or []
    brands = [b.title() for b in rules.brand_keywords[:6]]
    products = [p.title() for p in rules.product_keywords[:6]]
    created = []
    for i, name in enumerate(_NAMES):
        cat = cats[i % len(cats)]
        loc = locs[i % len(locs)] if locs else None
        slug = name.lower().replace(" ", "-")
        contacts = []
        if i % 4 != 3:  # a few demo businesses have no contact details at all
            contacts.append(ContactIn(contact_type="phone", value=f"04 000 {i:04d}"))
        if i % 2 == 0:
            contacts.append(ContactIn(contact_type="whatsapp", value=f"050 000 {i:04d}"))
        data = BusinessCreate(
            name=f"{name} {cat.label}{DEMO_SUFFIX}"[:200], category=cat.key,
            website=f"https://{slug}.example" if i % 3 != 2 else None,
            area=loc.name if loc else None, emirate=loc.emirate if loc else None,
            brands=brands[i % 3: i % 3 + 2] or None,
            product_categories=products[i % 4: i % 4 + 2] or None,
            description=f"Fictional sample business for demonstrations ({cat.label}).",
            notes="DEMO DATA - fictional business, not a real company.", contacts=contacts)
        biz = biz_svc.create_business(db, client, data)
        biz.is_demo = True
        if i % 3 == 0:
            # Reserved .example domain: added directly (real emails are strictly validated).
            email = f"info@{slug}.example"
            db.add(BusinessContact(business_id=biz.id, contact_type="email", value=email,
                                   normalized_value=email, is_primary=True))
        created.append(biz)
    db.flush()
    statuses = [LeadStatus.QUALIFIED, LeadStatus.SENT, LeadStatus.INTERESTED,
                LeadStatus.PERMISSION_PENDING, LeadStatus.REPLIED, LeadStatus.NOT_INTERESTED]
    now = utcnow()
    for i, biz in enumerate(created):
        db.refresh(biz)
        apply_score(db, biz, client)
        lead = biz.lead
        if i < len(statuses) and lead.status not in (LeadStatus.OPTED_OUT,):
            lead.status = statuses[i]
        if i in (1, 3):
            db.add(Followup(lead_id=lead.id, due_at=now + timedelta(days=i - 2),
                            note="Demo follow-up"))
            lead.next_followup_at = now + timedelta(days=i - 2)
        if i == 2:
            db.add(SalesOpportunity(lead_id=lead.id, title="Demo: wholesale trial order",
                                    stage="proposal", notes="Demo opportunity"))
            db.add(ConsentRecord(business_id=biz.id, channel="whatsapp",
                                 status=ConsentStatus.GRANTED, basis="Demo consent record",
                                 recorded_by=username))
    agent_log(db, client.id, AgentName.SYSTEM, "demo_loaded",
              f"Loaded {len(created)} demo businesses (marked DEMO)", details={"by": username})
    db.flush()
    return {"created": len(created)}


def delete_demo(db: Session, client: Client, username: str | None) -> dict:
    ids = list(db.scalars(select(Business.id).where(
        Business.client_id == client.id, Business.is_demo.is_(True))))
    if not ids:
        return {"deleted": 0}
    # Records that only reference a business (SET NULL) are removed too.
    db.execute(delete(SuppressionEntry).where(SuppressionEntry.business_id.in_(ids)))
    db.execute(delete(AgentLog).where(AgentLog.business_id.in_(ids)))
    for biz in db.scalars(select(Business).where(Business.id.in_(ids))):
        db.delete(biz)  # cascades: contacts, lead, scores, drafts, messages, consent, follow-ups...
    agent_log(db, client.id, AgentName.SYSTEM, "demo_deleted",
              f"Deleted {len(ids)} demo businesses and all their records", details={"by": username})
    db.flush()
    return {"deleted": len(ids)}
