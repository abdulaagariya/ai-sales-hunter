"""WhatsApp / email outreach API (scoped to the active client). Version 1 = manual sending."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..database import get_db
from ..enums import Channel, DraftPurpose, Language
from ..models import Business, Client, Lead, OutreachDraft, OutreachMessage, User
from ..security import get_current_user
from ..services import outreach as svc
from ..services.clients import Messaging, get_current_client
from ..services.csv_export import to_csv
from ..services.logs import audit
from .auth import client_ip
from .businesses import get_business_or_404
from .intelligence import get_ai_factory

router = APIRouter(prefix="/api/outreach", tags=["outreach"])


def _blocked(exc: svc.OutreachBlocked) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT,
                         {"message": exc.reasons[0] if exc.reasons else "Not allowed",
                          "reasons": exc.reasons, "suggestion": exc.suggestion})


def _draft_or_404(db: Session, client: Client, draft_id: int) -> OutreachDraft:
    d = db.scalar(select(OutreachDraft).join(Lead).join(Business).where(
        OutreachDraft.id == draft_id, Business.client_id == client.id))
    if not d:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Draft not found")
    return d


def _message_or_404(db: Session, client: Client, message_id: int) -> OutreachMessage:
    m = db.scalar(select(OutreachMessage).join(Lead).join(Business).where(
        OutreachMessage.id == message_id, Business.client_id == client.id))
    if not m:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found")
    return m


def draft_out(d: OutreachDraft) -> dict:
    meta = d.meta or {}
    return {"id": d.id, "lead_id": d.lead_id, "business_id": d.lead.business_id,
            "business_name": d.lead.business.name, "channel": d.channel, "language": d.language,
            "purpose": d.purpose, "subject": d.subject, "body": d.body, "recipient": d.recipient,
            "generated_by": d.generated_by, "status": d.status,
            "needs_review": bool(meta.get("needs_review")), "warnings": meta.get("warnings", []),
            "edited": bool(meta.get("edited_by")), "approved_at": d.approved_at,
            "brand": meta.get("brand"), "brand_name": meta.get("brand_name"),
            "brand_reason": meta.get("brand_reason"), "also_brands": meta.get("also_brands", []),
            "approved_by": d.approved_by, "created_at": d.created_at}


def message_out(m: OutreachMessage) -> dict:
    return {"id": m.id, "lead_id": m.lead_id, "business_id": m.lead.business_id,
            "business_name": m.lead.business.name, "draft_id": m.draft_id, "channel": m.channel,
            "recipient": m.recipient, "body": m.body, "url": m.whatsapp_url, "status": m.status,
            "purpose": m.purpose, "language": m.language, "opened_at": m.opened_at,
            "sent_confirmed_at": m.sent_confirmed_at, "replied_at": m.replied_at,
            "reply_summary": m.reply_summary, "outcome": m.interest_level,
            "created_by": m.created_by, "created_at": m.created_at}


# ---------------------------------------------------------------- overview

@router.get("/summary")
def summary(db: Session = Depends(get_db), _: User = Depends(get_current_user),
            client: Client = Depends(get_current_client)):
    m = Messaging(**client.messaging)
    sent_today = svc.whatsapp_sent_today(db, client.id)
    return {"business_whatsapp_number": m.business_whatsapp_number,
            "whatsapp_number_confirmed": m.whatsapp_number_confirmed,
            "whatsapp_ready": bool(m.business_whatsapp_number and m.whatsapp_number_confirmed),
            "daily_limit": m.daily_whatsapp_limit, "prepared_today": sent_today,
            "remaining_today": max(0, m.daily_whatsapp_limit - sent_today),
            "default_language": m.default_language}


@router.get("/businesses/{business_id}/check")
def check(business_id: int, channel: Channel = Channel.WHATSAPP, db: Session = Depends(get_db),
          _: User = Depends(get_current_user), client: Client = Depends(get_current_client)):
    biz = get_business_or_404(db, client, business_id)
    return svc.outreach_check(db, client, biz, channel)


# ---------------------------------------------------------------- drafts

class DraftRequest(BaseModel):
    channel: Channel = Channel.WHATSAPP
    language: Language = Language.EN
    purpose: DraftPurpose = DraftPurpose.WHOLESALE
    mode: str = Field(default="template", pattern="^(template|ai)$")
    brand: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9_]{1,47}$",
                              description="Multi-brand clients: brand key (default: best fit)")


@router.post("/businesses/{business_id}/drafts", status_code=201)
def create_draft(business_id: int, body: DraftRequest, request: Request,
                 db: Session = Depends(get_db), user: User = Depends(get_current_user),
                 client: Client = Depends(get_current_client),
                 ai_factory=Depends(get_ai_factory)):
    if body.channel == Channel.PHONE:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            "Drafts are for WhatsApp or email; phone calls are logged as notes")
    biz = get_business_or_404(db, client, business_id)
    try:
        draft = svc.generate_draft(db, client, biz, channel=body.channel, language=body.language,
                                   purpose=body.purpose, mode=body.mode, username=user.username,
                                   ai_factory=ai_factory, brand_key=body.brand)
    except svc.OutreachBlocked as exc:
        db.rollback()
        raise _blocked(exc) from None
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    audit(db, user.username, "create_draft", "outreach_draft", draft.id, body.model_dump(),
          client_ip(request), client.id)
    db.commit()
    return draft_out(draft)


@router.get("/drafts")
def list_drafts(lead_id: int | None = None, status_: str | None = Query(None, alias="status"),
                limit: int = Query(100, ge=1, le=500), db: Session = Depends(get_db),
                _: User = Depends(get_current_user), client: Client = Depends(get_current_client)):
    stmt = (select(OutreachDraft).join(Lead).join(Business).where(Business.client_id == client.id)
            .options(selectinload(OutreachDraft.lead).selectinload(Lead.business)))
    if lead_id:
        stmt = stmt.where(OutreachDraft.lead_id == lead_id)
    if status_:
        stmt = stmt.where(OutreachDraft.status == status_)
    rows = db.scalars(stmt.order_by(OutreachDraft.created_at.desc(), OutreachDraft.id.desc())
                      .limit(limit)).all()
    return [draft_out(d) for d in rows]


class DraftEdit(BaseModel):
    body: str = Field(min_length=5, max_length=4000)
    subject: str | None = Field(default=None, max_length=200)


@router.patch("/drafts/{draft_id}")
def edit_draft(draft_id: int, body: DraftEdit, db: Session = Depends(get_db),
               user: User = Depends(get_current_user),
               client: Client = Depends(get_current_client)):
    d = _draft_or_404(db, client, draft_id)
    try:
        svc.edit_draft(d, body.body, body.subject, user.username)
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    db.commit()
    return draft_out(d)


@router.post("/drafts/{draft_id}/approve")
def approve(draft_id: int, request: Request, db: Session = Depends(get_db),
            user: User = Depends(get_current_user), client: Client = Depends(get_current_client)):
    d = _draft_or_404(db, client, draft_id)
    try:
        svc.approve_draft(d, user.username)
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    audit(db, user.username, "approve_draft", "outreach_draft", d.id, ip=client_ip(request),
          client_id=client.id)
    db.commit()
    return draft_out(d)


@router.post("/drafts/{draft_id}/discard")
def discard(draft_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user),
            client: Client = Depends(get_current_client)):
    d = _draft_or_404(db, client, draft_id)
    d.status = "discarded"
    db.commit()
    return draft_out(d)


@router.post("/drafts/{draft_id}/prepare")
def prepare(draft_id: int, request: Request, db: Session = Depends(get_db),
            user: User = Depends(get_current_user), client: Client = Depends(get_current_client)):
    """Re-check consent and limits, then return the click-to-chat (or mailto) link to open."""
    d = _draft_or_404(db, client, draft_id)
    try:
        msg = svc.prepare_message(db, client, d, user.username)
    except svc.OutreachBlocked as exc:
        db.rollback()
        raise _blocked(exc) from None
    audit(db, user.username, "prepare_message", "outreach_message", msg.id,
          {"channel": msg.channel}, client_ip(request), client.id)
    db.commit()
    return message_out(msg)


# ---------------------------------------------------------------- messages

@router.get("/messages")
def list_messages(lead_id: int | None = None, status_: str | None = Query(None, alias="status"),
                  limit: int = Query(200, ge=1, le=1000), db: Session = Depends(get_db),
                  _: User = Depends(get_current_user), client: Client = Depends(get_current_client)):
    stmt = (select(OutreachMessage).join(Lead).join(Business)
            .where(Business.client_id == client.id)
            .options(selectinload(OutreachMessage.lead).selectinload(Lead.business)))
    if lead_id:
        stmt = stmt.where(OutreachMessage.lead_id == lead_id)
    if status_:
        stmt = stmt.where(OutreachMessage.status.in_(status_.split(",")))
    rows = db.scalars(stmt.order_by(OutreachMessage.created_at.desc(), OutreachMessage.id.desc())
                      .limit(limit)).all()
    return [message_out(m) for m in rows]


@router.get("/messages/export.csv")
def export_messages(request: Request, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user),
                    client: Client = Depends(get_current_client)):
    rows = db.scalars(select(OutreachMessage).join(Lead).join(Business)
                      .where(Business.client_id == client.id)
                      .options(selectinload(OutreachMessage.lead).selectinload(Lead.business))
                      .order_by(OutreachMessage.created_at.desc())).all()
    headers = ["message_id", "business", "channel", "recipient", "purpose", "language", "status",
               "opened_at", "sent_confirmed_at", "replied_at", "reply_outcome", "reply_summary",
               "prepared_by", "message"]
    data = [[m.id, m.lead.business.name, m.channel, m.recipient, m.purpose, m.language, m.status,
             m.opened_at, m.sent_confirmed_at, m.replied_at, m.interest_level, m.reply_summary,
             m.created_by, m.body] for m in rows]
    audit(db, user.username, "export_csv", "outreach_messages", details={"rows": len(data)},
          ip=client_ip(request), client_id=client.id)
    db.commit()
    return Response(to_csv(headers, data), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition":
                             f'attachment; filename="{client.slug}-outreach-history.csv"'})


@router.post("/messages/{message_id}/sent")
def mark_sent(message_id: int, request: Request, db: Session = Depends(get_db),
              user: User = Depends(get_current_user), client: Client = Depends(get_current_client)):
    """The user confirms they pressed Send in WhatsApp (or their email app)."""
    m = _message_or_404(db, client, message_id)
    try:
        result = svc.confirm_sent(db, client, m, user.username)
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    audit(db, user.username, "confirm_sent", "outreach_message", m.id, ip=client_ip(request),
          client_id=client.id)
    db.commit()
    return {**message_out(m), **result}


@router.post("/messages/{message_id}/cancel")
def cancel(message_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user),
           client: Client = Depends(get_current_client)):
    m = _message_or_404(db, client, message_id)
    try:
        svc.cancel_message(db, m)
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    db.commit()
    return message_out(m)


class ReplyRequest(BaseModel):
    outcome: str = Field(pattern="^(" + "|".join(svc.REPLY_OUTCOMES) + ")$")
    summary: str | None = Field(default=None, max_length=2000)


@router.post("/messages/{message_id}/reply")
def reply(message_id: int, body: ReplyRequest, request: Request, db: Session = Depends(get_db),
          user: User = Depends(get_current_user), client: Client = Depends(get_current_client)):
    m = _message_or_404(db, client, message_id)
    try:
        result = svc.record_reply(db, client, m, body.outcome, body.summary, user.username)
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    audit(db, user.username, "record_reply", "outreach_message", m.id, {"outcome": body.outcome},
          client_ip(request), client.id)
    db.commit()
    return {**message_out(m), **result}


