"""Businesses (scoped to the active client): list/search/filter/sort, create, update, contacts,
consent, opt-out, export and delete."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import String, cast, asc, desc, func, or_, select
from sqlalchemy.orm import Session, selectinload

from ..database import get_db, utcnow
from ..enums import LeadStatus, Temperature
from ..models import Business, BusinessContact, BusinessNote, Client, ConsentRecord, Lead, User
from ..schemas import (
    BusinessCreate, BusinessDetail, BusinessUpdate, ConsentIn, ConsentOut, ContactIn, ContactOut,
    OptOutIn, Page,
)
from ..security import get_current_user
from ..services import businesses as svc
from ..services.clients import get_current_client
from ..services.compliance import opt_out_business
from ..services.csv_export import to_csv
from ..services.logs import audit
from ..services.timeline import build_timeline
from .auth import client_ip

router = APIRouter(prefix="/api/businesses", tags=["businesses"])

SORT_FIELDS = {
    "name": Business.name,
    "created_at": Business.created_at,
    "updated_at": Business.updated_at,
    "score": Lead.score,
    "status": Lead.status,
    "last_contact_at": Lead.last_contact_at,
    "next_followup_at": Lead.next_followup_at,
}
_SORT_PATTERN = "^(" + "|".join(SORT_FIELDS) + ")$"


def get_business_or_404(db: Session, client: Client, business_id: int) -> Business:
    biz = db.scalar(select(Business).where(
        Business.id == business_id, Business.client_id == client.id).options(
        selectinload(Business.contacts), selectinload(Business.lead),
        selectinload(Business.consent_records)).execution_options(populate_existing=True))
    if not biz:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Business not found")
    return biz


class ListFilters:
    def __init__(
        self,
        q: str | None = Query(None, max_length=100),
        category: str | None = Query(None, max_length=48),
        emirate: str | None = Query(None, max_length=40),
        status_: LeadStatus | None = Query(None, alias="status"),
        temperature: Temperature | None = None,
        min_score: int | None = Query(None, ge=0, le=100),
        contact: str | None = Query(None, pattern="^(whatsapp|email|phone|any|none)$"),
        followup: str | None = Query(None, pattern="^(overdue|scheduled|none)$"),
        brand: str | None = Query(None, pattern=r"^[a-z0-9][a-z0-9_]{1,47}$"),
        sort: str = Query("created_at", pattern=_SORT_PATTERN),
        order: str = Query("desc", pattern="^(asc|desc)$"),
    ):
        self.q, self.category, self.emirate = q, category, emirate
        self.status, self.temperature, self.min_score = status_, temperature, min_score
        self.contact, self.followup, self.brand = contact, followup, brand
        self.sort, self.order = sort, order

    def query(self, client_id: int):
        stmt = (select(Business).outerjoin(Lead, Lead.business_id == Business.id)
                .where(Business.client_id == client_id))
        if self.q:
            like = f"%{self.q.strip()}%"
            contact_match = select(BusinessContact.business_id).where(
                or_(BusinessContact.value.ilike(like), BusinessContact.normalized_value.ilike(like)))
            stmt = stmt.where(or_(
                Business.name.ilike(like), Business.area.ilike(like), Business.address.ilike(like),
                Business.website.ilike(like), Business.notes.ilike(like),
                Business.id.in_(contact_match)))
        if self.category:
            stmt = stmt.where(Business.category == self.category)
        if self.emirate:
            stmt = stmt.where(Business.emirate == self.emirate)
        if self.status:
            stmt = stmt.where(Lead.status == self.status)
        if self.temperature:
            stmt = stmt.where(Lead.temperature == self.temperature)
        if self.min_score is not None:
            stmt = stmt.where(Lead.score >= self.min_score)
        if self.contact:
            has = select(BusinessContact.business_id)
            if self.contact in ("whatsapp", "email", "phone"):
                has = has.where(BusinessContact.contact_type == self.contact)
            stmt = stmt.where(Business.id.not_in(has) if self.contact == "none"
                              else Business.id.in_(has))
        if self.brand:  # leads that clearly fit the brand (set when scored)
            stmt = stmt.where(or_(Lead.best_brand == self.brand,
                                  cast(Lead.brand_fits, String).like(f'%"{self.brand}"%')))
        if self.followup == "overdue":
            stmt = stmt.where(Lead.next_followup_at < utcnow())
        elif self.followup == "scheduled":
            stmt = stmt.where(Lead.next_followup_at.is_not(None))
        elif self.followup == "none":
            stmt = stmt.where(Lead.next_followup_at.is_(None))
        return stmt

    def sorted_query(self, client_id: int):
        direction = desc if self.order == "desc" else asc
        return self.query(client_id).order_by(
            direction(SORT_FIELDS[self.sort]).nulls_last(), Business.id)


@router.get("", response_model=Page)
def list_businesses(
    filters: ListFilters = Depends(),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
    client: Client = Depends(get_current_client),
):
    base = filters.query(client.id)
    total = db.scalar(select(func.count()).select_from(base.with_only_columns(Business.id).subquery()))
    rows = db.scalars(filters.sorted_query(client.id)
                      .options(selectinload(Business.contacts), selectinload(Business.lead))
                      .offset((page - 1) * page_size).limit(page_size)).all()
    items = [svc.to_summary(b) for b in rows]
    if client.brands:
        from ..services.brand_fit import best_brand
        for item, b in zip(items, rows):
            fit = best_brand(b, client)
            item.best_brand = fit["name"] if fit else None
    return Page(items=items, total=total or 0, page=page, page_size=page_size)


@router.get("/export.csv")
def export_csv(request: Request, filters: ListFilters = Depends(), db: Session = Depends(get_db),
               user: User = Depends(get_current_user),
               client: Client = Depends(get_current_client)):
    rows = db.scalars(filters.sorted_query(client.id).options(
        selectinload(Business.contacts), selectinload(Business.lead),
        selectinload(Business.consent_records))).all()
    headers = ["id", "business_name", "category", "phone", "whatsapp", "email", "website",
               "address", "area", "emirate", "source_url", "verified_at", "lead_status", "lead_score",
               "temperature", "product_interests", "consent_whatsapp", "last_contact_at",
               "next_followup_at", "notes"]
    out = []
    for b in rows:
        s = svc.to_summary(b)
        lead = b.lead
        wa_consent = next((c.status for c in b.consent_records if c.channel == "whatsapp"), "unknown")
        out.append([b.id, b.name, b.category, s.primary_phone, s.primary_whatsapp, s.primary_email,
                    b.website, b.address, b.area, b.emirate, b.source_url, b.verified_at,
                    lead.status if lead else "", lead.score if lead else "",
                    lead.temperature if lead else "", lead.product_interests if lead else "",
                    wa_consent, lead.last_contact_at if lead else "",
                    lead.next_followup_at if lead else "", b.notes])
    audit(db, user.username, "export_csv", "businesses", details={"rows": len(out)},
          ip=client_ip(request), client_id=client.id)
    db.commit()
    filename = f"{client.slug}-leads.csv"
    return Response(to_csv(headers, out), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.post("", response_model=BusinessDetail, status_code=201)
def create_business(body: BusinessCreate, request: Request, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user),
                    client: Client = Depends(get_current_client)):
    if body.source_id is not None:
        from ..models import ResearchSource
        src = db.get(ResearchSource, body.source_id)
        if not src or src.client_id != client.id:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown source_id")
    try:
        biz = svc.create_business(db, client, body)
    except svc.DuplicateBusiness as dup:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, {
            "message": f"Possible duplicate: {dup.reason}",
            "existing_id": dup.existing.id, "existing_name": dup.existing.name}) from None
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    audit(db, user.username, "create", "business", biz.id, {"name": biz.name},
          client_ip(request), client.id)
    db.commit()
    return svc.to_detail(db, get_business_or_404(db, client, biz.id))


@router.get("/{business_id}", response_model=BusinessDetail)
def get_business(business_id: int, db: Session = Depends(get_db),
                 _: User = Depends(get_current_user),
                 client: Client = Depends(get_current_client)):
    return svc.to_detail(db, get_business_or_404(db, client, business_id))


@router.patch("/{business_id}", response_model=BusinessDetail)
def update_business(business_id: int, body: BusinessUpdate, request: Request,
                    db: Session = Depends(get_db), user: User = Depends(get_current_user),
                    client: Client = Depends(get_current_client)):
    biz = get_business_or_404(db, client, business_id)
    data = body.model_dump(exclude_unset=True, exclude={"mark_verified"})
    try:
        if data.get("category"):
            svc.validate_category(client, data["category"])
        if "website" in data:
            svc.set_website(biz, data.pop("website"))
        if "name" in data:
            biz.normalized_name = svc.normalize_business_name(data["name"])
        dup = svc.find_duplicate(db, client.id, data.get("name", biz.name), biz.website,
                                 data.get("emirate", biz.emirate), [], exclude_id=biz.id)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    if dup:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, {
            "message": f"Update would duplicate: {dup[1]}", "existing_id": dup[0].id,
            "existing_name": dup[0].name})
    for k, v in data.items():
        setattr(biz, k, v)
    if body.mark_verified:
        svc.mark_verified(biz)
    audit(db, user.username, "update", "business", biz.id,
          {"fields": sorted(body.model_dump(exclude_unset=True))}, client_ip(request), client.id)
    db.commit()
    return svc.to_detail(db, get_business_or_404(db, client, biz.id))


@router.delete("/{business_id}", status_code=204)
def delete_business(business_id: int, request: Request, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user),
                    client: Client = Depends(get_current_client)):
    """Permanently delete a business and all related records (data-deletion requests).

    Suppression entries are kept (unlinked) so the business is never contacted again.
    """
    biz = get_business_or_404(db, client, business_id)
    audit(db, user.username, "delete", "business", biz.id, {"name": biz.name},
          client_ip(request), client.id)
    db.delete(biz)
    db.commit()


@router.get("/{business_id}/export")
def export_business(business_id: int, request: Request, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user),
                    client: Client = Depends(get_current_client)):
    """Full JSON export of everything stored about one business (data-access requests)."""
    biz = get_business_or_404(db, client, business_id)
    lead = biz.lead
    payload = {
        "client": client.name,
        "business": svc.to_detail(db, biz).model_dump(mode="json"),
        "lead_scores": [{"score": s.score, "temperature": s.temperature, "explanation": s.explanation,
                         "breakdown": s.breakdown, "created_at": s.created_at.isoformat()}
                        for s in (lead.scores if lead else [])],
        "drafts": [{"id": d.id, "channel": d.channel, "language": d.language, "purpose": d.purpose,
                    "body": d.body, "status": d.status, "created_at": d.created_at.isoformat()}
                   for d in (lead.drafts if lead else [])],
        "messages": [{"id": m.id, "channel": m.channel, "recipient": m.recipient, "body": m.body,
                      "status": m.status, "created_at": m.created_at.isoformat()}
                     for m in (lead.messages if lead else [])],
        "followups": [{"id": f.id, "due_at": f.due_at.isoformat(), "status": f.status, "note": f.note}
                      for f in (lead.followups if lead else [])],
    }
    audit(db, user.username, "export_json", "business", biz.id, ip=client_ip(request),
          client_id=client.id)
    db.commit()
    return payload


# ---------------------------------------------------------------- contacts

@router.post("/{business_id}/contacts", response_model=ContactOut, status_code=201)
def add_contact(business_id: int, body: ContactIn, request: Request, db: Session = Depends(get_db),
                user: User = Depends(get_current_user),
                client: Client = Depends(get_current_client)):
    biz = get_business_or_404(db, client, business_id)
    try:
        contact = svc.add_contact(db, biz, body)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    audit(db, user.username, "add_contact", "business", biz.id, {"type": body.contact_type},
          client_ip(request), client.id)
    db.commit()
    detail = svc.to_detail(db, get_business_or_404(db, client, business_id))
    return next(c for c in detail.contacts if c.id == contact.id)


def _contact_or_404(db: Session, client: Client, business_id: int, contact_id: int) -> BusinessContact:
    biz = get_business_or_404(db, client, business_id)
    contact = db.get(BusinessContact, contact_id)
    if not contact or contact.business_id != biz.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Contact not found")
    return contact


@router.delete("/{business_id}/contacts/{contact_id}", status_code=204)
def delete_contact(business_id: int, contact_id: int, request: Request,
                   db: Session = Depends(get_db), user: User = Depends(get_current_user),
                   client: Client = Depends(get_current_client)):
    contact = _contact_or_404(db, client, business_id, contact_id)
    db.delete(contact)
    audit(db, user.username, "delete_contact", "business", business_id, {"contact_id": contact_id},
          client_ip(request), client.id)
    db.commit()


@router.post("/{business_id}/contacts/{contact_id}/verify", response_model=ContactOut)
def verify_contact(business_id: int, contact_id: int, request: Request,
                   db: Session = Depends(get_db), user: User = Depends(get_current_user),
                   client: Client = Depends(get_current_client)):
    contact = _contact_or_404(db, client, business_id, contact_id)
    contact.is_verified = True
    contact.verified_at = svc.utcnow()
    audit(db, user.username, "verify_contact", "business", business_id, {"contact_id": contact_id},
          client_ip(request), client.id)
    db.commit()
    detail = svc.to_detail(db, get_business_or_404(db, client, business_id))
    return next(c for c in detail.contacts if c.id == contact_id)


# ---------------------------------------------------------------- consent / opt-out

@router.post("/{business_id}/consent", response_model=ConsentOut, status_code=201)
def record_consent(business_id: int, body: ConsentIn, request: Request,
                   db: Session = Depends(get_db), user: User = Depends(get_current_user),
                   client: Client = Depends(get_current_client)):
    biz = get_business_or_404(db, client, business_id)
    rec = ConsentRecord(business_id=biz.id, channel=body.channel, status=body.status,
                        basis=body.basis, evidence=body.evidence, recorded_by=user.username)
    db.add(rec)
    audit(db, user.username, "record_consent", "business", biz.id,
          {"channel": body.channel, "status": body.status}, client_ip(request), client.id)
    db.commit()
    return rec


@router.post("/{business_id}/opt-out")
def opt_out(business_id: int, body: OptOutIn, request: Request, db: Session = Depends(get_db),
            user: User = Depends(get_current_user),
            client: Client = Depends(get_current_client)):
    biz = get_business_or_404(db, client, business_id)
    result = opt_out_business(db, biz, body.reason, user.username)
    audit(db, user.username, "opt_out", "business", biz.id, {"reason": body.reason, **result},
          client_ip(request), client.id)
    db.commit()
    return result


# ---------------------------------------------------------------- timeline / notes

@router.get("/{business_id}/timeline")
def timeline(business_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user),
             client: Client = Depends(get_current_client)):
    return build_timeline(db, get_business_or_404(db, client, business_id))


class NoteIn(BaseModel):
    body: str = Field(min_length=1, max_length=5000)


@router.post("/{business_id}/notes", status_code=201)
def add_note(business_id: int, body: NoteIn, request: Request, db: Session = Depends(get_db),
             user: User = Depends(get_current_user), client: Client = Depends(get_current_client)):
    biz = get_business_or_404(db, client, business_id)
    note = BusinessNote(business_id=biz.id, author=user.username, body=body.body.strip())
    db.add(note)
    db.flush()
    audit(db, user.username, "add_note", "business", biz.id, {"note_id": note.id},
          client_ip(request), client.id)
    db.commit()
    return {"id": note.id, "body": note.body, "author": note.author,
            "created_at": note.created_at.isoformat(timespec="seconds")}


@router.delete("/{business_id}/notes/{note_id}", status_code=204)
def delete_note(business_id: int, note_id: int, request: Request, db: Session = Depends(get_db),
                user: User = Depends(get_current_user),
                client: Client = Depends(get_current_client)):
    biz = get_business_or_404(db, client, business_id)
    note = db.get(BusinessNote, note_id)
    if not note or note.business_id != biz.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Note not found")
    db.delete(note)
    audit(db, user.username, "delete_note", "business", biz.id, {"note_id": note_id},
          client_ip(request), client.id)
    db.commit()
