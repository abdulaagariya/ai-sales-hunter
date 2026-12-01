"""CRM (scoped to the active client): lead status/notes, follow-ups, sales opportunities."""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..database import get_db, utcnow
from ..enums import FollowupStatus, LeadStatus, OpportunityStage, TERMINAL_NO_CONTACT
from ..models import Business, Client, ConsentRecord, Followup, Lead, SalesOpportunity, User
from ..schemas import (
    FollowupIn, FollowupOut, FollowupUpdate, LeadOut, LeadUpdate, OpportunityIn, OpportunityOut,
    OpportunityUpdate,
)
from ..security import get_current_user
from ..services.clients import get_current_client
from ..services.compliance import cancel_pending_followups, opt_out_business
from ..services.logs import audit
from .auth import client_ip

router = APIRouter(prefix="/api", tags=["crm"])


def get_lead_or_404(db: Session, client: Client, lead_id: int) -> Lead:
    lead = db.scalar(select(Lead).join(Business).where(
        Lead.id == lead_id, Business.client_id == client.id))
    if not lead:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lead not found")
    return lead


def _has_reconsent(db: Session, lead: Lead) -> bool:
    """True if consent was granted again after the most recent withdrawal."""
    records = db.scalars(select(ConsentRecord).where(ConsentRecord.business_id == lead.business_id)
                         .order_by(ConsentRecord.recorded_at.desc(), ConsentRecord.id.desc())).all()
    for r in records:
        if r.status == "granted":
            return True
        if r.status == "withdrawn":
            return False
    return False


def _sync_next_followup(db: Session, lead: Lead) -> None:
    db.flush()
    nxt = db.scalar(select(Followup.due_at).where(
        Followup.lead_id == lead.id, Followup.status == FollowupStatus.PENDING)
        .order_by(Followup.due_at).limit(1))
    lead.next_followup_at = nxt


# ---------------------------------------------------------------- leads

@router.patch("/leads/{lead_id}", response_model=LeadOut)
def update_lead(lead_id: int, body: LeadUpdate, request: Request, db: Session = Depends(get_db),
                user: User = Depends(get_current_user),
                client: Client = Depends(get_current_client)):
    lead = get_lead_or_404(db, client, lead_id)
    data = body.model_dump(exclude_unset=True)
    new_status = data.pop("status", None)
    if "next_followup_at" in data and lead.status in TERMINAL_NO_CONTACT:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"Cannot schedule follow-ups for a {lead.status} lead")
    if new_status and new_status != lead.status:
        if lead.status == LeadStatus.OPTED_OUT and not _has_reconsent(db, lead):
            raise HTTPException(status.HTTP_409_CONFLICT,
                                "This business opted out. Record newly granted consent before "
                                "changing its status.")
        if new_status == LeadStatus.OPTED_OUT:
            opt_out_business(db, lead.business, "Status set to OPTED_OUT", user.username)
        else:
            if new_status == LeadStatus.NOT_INTERESTED:
                cancel_pending_followups(db, lead, "Lead marked not interested")
                lead.next_followup_at = None
            lead.status = new_status
    for k, v in data.items():
        setattr(lead, k, v)
    audit(db, user.username, "update", "lead", lead.id,
          {"fields": sorted(body.model_dump(exclude_unset=True)), "status": lead.status},
          client_ip(request), client.id)
    db.commit()
    db.refresh(lead)
    return lead


# ---------------------------------------------------------------- follow-ups

def _followup_out(f: Followup) -> FollowupOut:
    out = FollowupOut.model_validate(f)
    out.business_id = f.lead.business_id
    out.business_name = f.lead.business.name
    return out


@router.get("/followups", response_model=list[FollowupOut])
def list_followups(status_: FollowupStatus | None = Query(None, alias="status"),
                   due_before: str | None = None, due_after: str | None = None,
                   lead_id: int | None = None, limit: int = Query(200, ge=1, le=1000),
                   db: Session = Depends(get_db), _: User = Depends(get_current_user),
                client: Client = Depends(get_current_client)):
    stmt = (select(Followup).join(Lead).join(Business).where(Business.client_id == client.id)
            .options(selectinload(Followup.lead).selectinload(Lead.business)))
    if status_:
        stmt = stmt.where(Followup.status == status_)
    if lead_id:
        stmt = stmt.where(Followup.lead_id == lead_id)
    try:
        if due_before:
            stmt = stmt.where(Followup.due_at <= datetime.fromisoformat(due_before).replace(tzinfo=None))
        if due_after:
            stmt = stmt.where(Followup.due_at > datetime.fromisoformat(due_after).replace(tzinfo=None))
    except ValueError:
        raise HTTPException(422, "due_before / due_after must be ISO date/times") from None
    rows = db.scalars(stmt.order_by(Followup.due_at).limit(limit)).all()
    return [_followup_out(f) for f in rows]


@router.post("/followups", response_model=FollowupOut, status_code=201)
def create_followup(body: FollowupIn, request: Request, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user),
                client: Client = Depends(get_current_client)):
    lead = get_lead_or_404(db, client, body.lead_id)
    if lead.status in TERMINAL_NO_CONTACT:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"Cannot schedule follow-ups for a {lead.status} lead")
    f = Followup(lead_id=lead.id, due_at=body.due_at.replace(tzinfo=None), note=body.note)
    db.add(f)
    _sync_next_followup(db, lead)
    audit(db, user.username, "create", "followup", None, {"lead_id": lead.id},
          client_ip(request), client.id)
    db.commit()
    db.refresh(f)
    return _followup_out(f)


@router.patch("/followups/{followup_id}", response_model=FollowupOut)
def update_followup(followup_id: int, body: FollowupUpdate, request: Request,
                    db: Session = Depends(get_db), user: User = Depends(get_current_user),
                client: Client = Depends(get_current_client)):
    f = db.scalar(select(Followup).join(Lead).join(Business).where(
        Followup.id == followup_id, Business.client_id == client.id))
    if not f:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Follow-up not found")
    data = body.model_dump(exclude_unset=True)
    if data.get("status") == FollowupStatus.PENDING and f.lead.status in TERMINAL_NO_CONTACT:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"Cannot reopen follow-ups for a {f.lead.status} lead")
    if "due_at" in data and data["due_at"] is not None:
        data["due_at"] = data["due_at"].replace(tzinfo=None)
    for k, v in data.items():
        setattr(f, k, v)
    if data.get("status") in (FollowupStatus.DONE, FollowupStatus.CANCELLED):
        f.completed_at = utcnow()
    elif data.get("status") == FollowupStatus.PENDING:
        f.completed_at, f.cancel_reason = None, None
    _sync_next_followup(db, f.lead)
    audit(db, user.username, "update", "followup", f.id, {"fields": sorted(data)},
          client_ip(request), client.id)
    db.commit()
    db.refresh(f)
    return _followup_out(f)


# ---------------------------------------------------------------- opportunities

@router.get("/opportunities", response_model=list[OpportunityOut])
def list_opportunities(lead_id: int | None = None,
                       stage: OpportunityStage | None = None,
                       db: Session = Depends(get_db), _: User = Depends(get_current_user),
                client: Client = Depends(get_current_client)):
    stmt = select(SalesOpportunity).join(Lead).join(Business).where(Business.client_id == client.id)
    if lead_id:
        stmt = stmt.where(SalesOpportunity.lead_id == lead_id)
    if stage:
        stmt = stmt.where(SalesOpportunity.stage == stage)
    return db.scalars(stmt.order_by(SalesOpportunity.updated_at.desc())).all()


@router.post("/opportunities", response_model=OpportunityOut, status_code=201)
def create_opportunity(body: OpportunityIn, request: Request, db: Session = Depends(get_db),
                       user: User = Depends(get_current_user),
                client: Client = Depends(get_current_client)):
    get_lead_or_404(db, client, body.lead_id)
    opp = SalesOpportunity(**body.model_dump())
    if opp.stage in (OpportunityStage.WON, OpportunityStage.LOST):
        opp.closed_at = utcnow()
    db.add(opp)
    db.flush()
    audit(db, user.username, "create", "opportunity", opp.id, {"lead_id": body.lead_id},
          client_ip(request), client.id)
    db.commit()
    return opp


@router.patch("/opportunities/{opp_id}", response_model=OpportunityOut)
def update_opportunity(opp_id: int, body: OpportunityUpdate, request: Request,
                       db: Session = Depends(get_db), user: User = Depends(get_current_user),
                client: Client = Depends(get_current_client)):
    opp = db.scalar(select(SalesOpportunity).join(Lead).join(Business).where(
        SalesOpportunity.id == opp_id, Business.client_id == client.id))
    if not opp:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Opportunity not found")
    data = body.model_dump(exclude_unset=True)
    for k, v in data.items():
        setattr(opp, k, v)
    if "stage" in data:
        opp.closed_at = utcnow() if opp.stage in (OpportunityStage.WON, OpportunityStage.LOST) else None
    audit(db, user.username, "update", "opportunity", opp.id, {"fields": sorted(data)},
          client_ip(request), client.id)
    db.commit()
    return opp


@router.post("/followups/{followup_id}/draft", status_code=201)
def followup_draft(followup_id: int, request: Request, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user),
                   client: Client = Depends(get_current_client)):
    """Prepare the follow-up message as a draft (opened in the outreach composer)."""
    from ..services import outreach as outreach_svc
    from .outreach import _blocked, draft_out
    f = db.scalar(select(Followup).join(Lead).join(Business).where(
        Followup.id == followup_id, Business.client_id == client.id))
    if not f:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Follow-up not found")
    try:
        draft = outreach_svc.draft_for_followup(db, client, f, user.username)
    except outreach_svc.OutreachBlocked as exc:
        db.rollback()
        raise _blocked(exc) from None
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    audit(db, user.username, "followup_draft", "followup", f.id, {"draft_id": draft.id},
          client_ip(request), client.id)
    db.commit()
    return draft_out(draft)


# ---------------------------------------------------------------- bulk actions

class BulkRequest(BaseModel):
    lead_ids: list[int] = Field(min_length=1, max_length=200)
    action: str = Field(pattern="^(set_status|schedule_followup|score)$")
    status: LeadStatus | None = None
    due_at: datetime | None = None
    note: str | None = Field(default=None, max_length=2000)


@router.post("/leads/bulk")
def bulk(body: BulkRequest, request: Request, db: Session = Depends(get_db),
         user: User = Depends(get_current_user), client: Client = Depends(get_current_client)):
    """Apply one action to many leads. Opted-out / not-interested leads are protected."""
    from ..services.qualifier import apply_score
    if body.action == "set_status" and not body.status:
        raise HTTPException(422, "status is required")
    if body.action == "set_status" and body.status == LeadStatus.OPTED_OUT:
        raise HTTPException(422, "Opt-outs must be recorded one business at a time")
    if body.action == "schedule_followup" and not body.due_at:
        raise HTTPException(422, "due_at is required")
    leads = db.scalars(select(Lead).join(Business).where(
        Lead.id.in_(body.lead_ids), Business.client_id == client.id)).all()
    found = {lead.id for lead in leads}
    results = [{"lead_id": i, "result": "not_found"} for i in body.lead_ids if i not in found]
    for lead in leads:
        if lead.status in TERMINAL_NO_CONTACT and body.action != "score":
            results.append({"lead_id": lead.id, "result": f"skipped ({lead.status})"})
            continue
        if body.action == "set_status":
            if lead.status == body.status:
                results.append({"lead_id": lead.id, "result": "unchanged"})
                continue
            if body.status == LeadStatus.NOT_INTERESTED:
                cancel_pending_followups(db, lead, "Lead marked not interested")
                lead.next_followup_at = None
            lead.status = body.status
            audit(db, user.username, "bulk_update", "lead", lead.id, {"status": body.status},
                  client_ip(request), client.id)
        elif body.action == "schedule_followup":
            db.add(Followup(lead_id=lead.id, due_at=body.due_at.replace(tzinfo=None),
                            note=body.note))
            _sync_next_followup(db, lead)
        else:
            if apply_score(db, lead.business, client) is None:
                results.append({"lead_id": lead.id, "result": "skipped (OPTED_OUT)"})
                continue
        results.append({"lead_id": lead.id, "result": "ok"})
    db.commit()
    done = sum(1 for r in results if r["result"] == "ok")
    return {"updated": done, "skipped": len(results) - done, "results": results}
