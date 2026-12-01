"""Business creation, duplicate detection, contacts and serialization."""
from __future__ import annotations

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..database import utcnow
from ..enums import Channel, LeadStatus
from ..models import Business, BusinessContact, Client, Lead, SuppressionEntry
from ..schemas import (
    BusinessCreate, BusinessDetail, BusinessSummary, ContactIn, ContactOut, LeadOut,
)
from .clients import client_targeting
from .compliance import current_consent
from .normalize import (
    InvalidContact, format_phone_international, normalize_business_name, normalize_contact,
    normalize_website,
)


class DuplicateBusiness(Exception):
    def __init__(self, existing: Business, reason: str):
        super().__init__(reason)
        self.existing = existing
        self.reason = reason


def find_duplicate(db: Session, client_id: int, name: str, website: str | None,
                   emirate: str | None, contact_values: list[tuple[str, str]],
                   exclude_id: int | None = None) -> tuple[Business, str] | None:
    """Return (existing_business, reason) if this business already exists for the client."""
    def _excl(stmt):
        stmt = stmt.where(Business.client_id == client_id)
        return stmt.where(Business.id != exclude_id) if exclude_id else stmt

    if website:
        try:
            _, domain = normalize_website(website)
        except InvalidContact:
            domain = None
        if domain:
            hit = db.scalar(_excl(select(Business).where(Business.website_domain == domain)))
            if hit:
                return hit, f"same website domain ({domain})"

    for ctype, norm in contact_values:
        kinds = ["phone", "whatsapp"] if ctype in ("phone", "whatsapp") else [ctype]
        stmt = (select(Business).join(BusinessContact)
                .where(BusinessContact.contact_type.in_(kinds),
                       BusinessContact.normalized_value == norm))
        hit = db.scalar(_excl(stmt))
        if hit:
            return hit, f"shares {ctype} {norm}"

    norm_name = normalize_business_name(name)
    if norm_name:
        stmt = select(Business).where(Business.normalized_name == norm_name)
        stmt = stmt.where(or_(Business.emirate == emirate, Business.emirate.is_(None))) if emirate \
            else stmt
        hit = db.scalar(_excl(stmt))
        if hit:
            return hit, f"same name '{hit.name}'" + (f" in {emirate}" if emirate else "")
    return None


def _normalized_contacts(contacts: list[ContactIn]) -> list[tuple[ContactIn, str]]:
    out = []
    for c in contacts:
        try:
            out.append((c, normalize_contact(c.contact_type, c.value)))
        except InvalidContact as exc:
            raise ValueError(str(exc)) from exc
    return out


def validate_category(client: Client, category: str) -> str:
    keys = client_targeting(client).category_keys()
    if category not in keys:
        raise ValueError(f"Unknown category '{category}' for {client.name}. "
                         f"Allowed: {sorted(keys)}")
    return category


def create_business(db: Session, client: Client, data: BusinessCreate) -> Business:
    validate_category(client, data.category)
    contacts = _normalized_contacts(data.contacts)
    website, domain = (None, None)
    if data.website:
        try:
            website, domain = normalize_website(data.website)
        except InvalidContact as exc:
            raise ValueError(str(exc)) from exc

    dup = find_duplicate(db, client.id, data.name, data.website, data.emirate,
                         [(c.contact_type, n) for c, n in contacts])
    if dup:
        raise DuplicateBusiness(*dup)

    fields = data.model_dump(exclude={"contacts", "website"})
    biz = Business(**fields, client_id=client.id, website=website, website_domain=domain,
                   normalized_name=normalize_business_name(data.name))
    db.add(biz)
    db.flush()
    seen = set()
    for c, norm in contacts:
        key = (c.contact_type, norm)
        if key in seen:
            continue
        seen.add(key)
        db.add(BusinessContact(business_id=biz.id, contact_type=c.contact_type, value=c.value.strip(),
                               normalized_value=norm, label=c.label, is_primary=c.is_primary,
                               source_url=c.source_url or data.source_url))
    db.add(Lead(business_id=biz.id, status=LeadStatus.NEW))
    db.flush()
    db.refresh(biz)
    return biz


def add_contact(db: Session, biz: Business, c: ContactIn) -> BusinessContact:
    try:
        norm = normalize_contact(c.contact_type, c.value)
    except InvalidContact as exc:
        raise ValueError(str(exc)) from exc
    exists = db.scalar(select(BusinessContact).where(
        BusinessContact.business_id == biz.id, BusinessContact.contact_type == c.contact_type,
        BusinessContact.normalized_value == norm))
    if exists:
        raise ValueError("This contact already exists for the business")
    if c.is_primary:
        for other in biz.contacts:
            if other.contact_type == c.contact_type:
                other.is_primary = False
    contact = BusinessContact(business_id=biz.id, contact_type=c.contact_type, value=c.value.strip(),
                              normalized_value=norm, label=c.label, is_primary=c.is_primary,
                              source_url=c.source_url)
    biz.contacts.append(contact)
    db.flush()
    return contact


def set_website(biz: Business, website: str | None) -> None:
    if not website:
        biz.website, biz.website_domain = None, None
        return
    try:
        biz.website, biz.website_domain = normalize_website(website)
    except InvalidContact as exc:
        raise ValueError(str(exc)) from exc


def mark_verified(biz: Business) -> None:
    biz.verified_at = utcnow()


# ---------------------------------------------------------------- serialization

def _display(c: BusinessContact) -> str:
    if c.contact_type in ("phone", "whatsapp"):
        return format_phone_international(c.normalized_value)
    return c.normalized_value


def _primary(contacts: list[BusinessContact], ctype: str) -> str | None:
    matching = [c for c in contacts if c.contact_type == ctype]
    if not matching:
        return None
    chosen = next((c for c in matching if c.is_primary), matching[0])
    return _display(chosen)


def to_summary(biz: Business) -> BusinessSummary:
    s = BusinessSummary.model_validate(biz)
    s.primary_phone = _primary(biz.contacts, "phone")
    s.primary_whatsapp = _primary(biz.contacts, "whatsapp")
    s.primary_email = _primary(biz.contacts, "email")
    s.lead = LeadOut.model_validate(biz.lead) if biz.lead else None
    return s


def to_detail(db: Session, biz: Business) -> BusinessDetail:
    d = BusinessDetail.model_validate(biz)
    base = to_summary(biz)
    d.primary_phone, d.primary_whatsapp, d.primary_email = (
        base.primary_phone, base.primary_whatsapp, base.primary_email)
    norms = [c.normalized_value for c in biz.contacts]
    suppressed = set(db.scalars(select(SuppressionEntry.normalized_value).where(
        SuppressionEntry.client_id == biz.client_id,
        SuppressionEntry.normalized_value.in_(norms))).all()) if norms else set()
    d.contacts = []
    for c in biz.contacts:
        co = ContactOut.model_validate(c)
        co.display_value = _display(c)
        co.is_suppressed = c.normalized_value in suppressed
        d.contacts.append(co)
    d.consent_status = {ch.value: current_consent(db, biz.id, ch) for ch in Channel}
    client = db.get(Client, biz.client_id)
    if client and client.brands:
        from .brand_fit import brand_fit
        d.brand_fit = brand_fit(biz, client)
        d.best_brand = d.brand_fit[0]["name"] if d.brand_fit else None
    return d


