"""System settings (AI model), research sources, suppression list, logs, backups, stats, products."""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import FileResponse
from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.orm import Session

from ..database import get_db, utcnow
from ..enums import AgentName, FollowupStatus, LeadStatus, LogLevel, SuppressionChannel
from ..models import (
    AgentLog, AuditLog, Business, BusinessContact, Client, Followup, Lead, OutreachMessage,
    Product, ResearchSource, SalesOpportunity, SuppressionEntry, User,
)
from ..schemas import (
    AgentLogOut, AuditLogOut, Page, SourceIn, SourceOut, SourceUpdate, SuppressionIn,
    SuppressionOut,
)
from ..security import get_current_user
from ..services import app_settings, backup
from ..services.clients import get_current_client
from ..services.compliance import add_suppression
from ..services.logs import audit
from ..services.normalize import InvalidContact
from .auth import client_ip

router = APIRouter(prefix="/api", tags=["admin"])


# ---------------------------------------------------------------- system settings

@router.get("/system/settings", response_model=app_settings.SystemSettings)
def get_system_settings(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return app_settings.load_system_settings(db)


@router.put("/system/settings", response_model=app_settings.SystemSettings)
def put_system_settings(body: app_settings.SystemSettings, request: Request,
                        db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    app_settings.save_system_settings(db, body)
    audit(db, user.username, "update", "system_settings", details=body.model_dump(),
          ip=client_ip(request))
    db.commit()
    return body


@router.get("/system/models")
def recommended_models(_: User = Depends(get_current_user)):
    return app_settings.RECOMMENDED_MODELS


@router.get("/templates/recommended")
def recommended_templates(_: User = Depends(get_current_user)):
    """Generic, claim-free starter templates (EN/AR/HI) for any client."""
    from ..services.default_templates import RECOMMENDED_TEMPLATES
    return RECOMMENDED_TEMPLATES


# ---------------------------------------------------------------- research sources

@router.get("/sources", response_model=list[SourceOut])
def list_sources(db: Session = Depends(get_db), _: User = Depends(get_current_user),
                 client: Client = Depends(get_current_client)):
    return db.scalars(select(ResearchSource).where(ResearchSource.client_id == client.id)
                      .order_by(ResearchSource.id)).all()


@router.post("/sources", response_model=SourceOut, status_code=201)
def create_source(body: SourceIn, request: Request, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user),
                  client: Client = Depends(get_current_client)):
    src = ResearchSource(client_id=client.id, **body.model_dump())
    db.add(src)
    db.flush()
    audit(db, user.username, "create", "source", src.id, {"name": src.name},
          client_ip(request), client.id)
    db.commit()
    return src


@router.patch("/sources/{source_id}", response_model=SourceOut)
def update_source(source_id: int, body: SourceUpdate, request: Request,
                  db: Session = Depends(get_db), user: User = Depends(get_current_user),
                  client: Client = Depends(get_current_client)):
    src = db.get(ResearchSource, source_id)
    if not src or src.client_id != client.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Source not found")
    data = body.model_dump(exclude_unset=True)
    for k, v in data.items():
        setattr(src, k, v)
    audit(db, user.username, "update", "source", src.id, {"fields": sorted(data)},
          client_ip(request), client.id)
    db.commit()
    return src


# ---------------------------------------------------------------- suppression list

@router.get("/suppression", response_model=list[SuppressionOut])
def list_suppression(db: Session = Depends(get_db), _: User = Depends(get_current_user),
                     client: Client = Depends(get_current_client)):
    return db.scalars(select(SuppressionEntry).where(SuppressionEntry.client_id == client.id)
                      .order_by(SuppressionEntry.created_at.desc())).all()


@router.post("/suppression", response_model=SuppressionOut, status_code=201)
def add_to_suppression(body: SuppressionIn, request: Request, db: Session = Depends(get_db),
                       user: User = Depends(get_current_user),
                       client: Client = Depends(get_current_client)):
    if body.channel == SuppressionChannel.EMAIL and "@" not in body.value:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Email channel needs an email")
    try:
        entry = add_suppression(db, client.id, body.channel, body.value, body.reason,
                                created_by=user.username)
    except InvalidContact as exc:
        db.rollback()
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    audit(db, user.username, "add_suppression", "suppression", entry.id,
          {"channel": body.channel}, client_ip(request), client.id)
    db.commit()
    return entry


@router.delete("/suppression/{entry_id}", status_code=204)
def remove_from_suppression(entry_id: int, request: Request, db: Session = Depends(get_db),
                            user: User = Depends(get_current_user),
                            client: Client = Depends(get_current_client)):
    entry = db.get(SuppressionEntry, entry_id)
    if not entry or entry.client_id != client.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Entry not found")
    audit(db, user.username, "remove_suppression", "suppression", entry.id,
          {"value": entry.normalized_value}, client_ip(request), client.id)
    db.delete(entry)
    db.commit()


# ---------------------------------------------------------------- logs

@router.get("/logs/agents", response_model=Page)
def agent_logs(agent: AgentName | None = None, level: LogLevel | None = None,
               page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=500),
               db: Session = Depends(get_db), _: User = Depends(get_current_user),
               client: Client = Depends(get_current_client)):
    stmt = select(AgentLog).where(AgentLog.client_id == client.id)
    if agent:
        stmt = stmt.where(AgentLog.agent == agent)
    if level:
        stmt = stmt.where(AgentLog.level == level)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(AgentLog.created_at.desc(), AgentLog.id.desc())
                      .offset((page - 1) * page_size).limit(page_size)).all()
    return Page(items=[AgentLogOut.model_validate(r) for r in rows], total=total, page=page,
                page_size=page_size)


@router.get("/logs/audit", response_model=Page)
def audit_logs(page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=500),
               db: Session = Depends(get_db), _: User = Depends(get_current_user),
               client: Client = Depends(get_current_client)):
    """Audit entries for this client plus system-wide entries (logins, settings)."""
    stmt = select(AuditLog).where((AuditLog.client_id == client.id) | AuditLog.client_id.is_(None))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
                      .offset((page - 1) * page_size).limit(page_size)).all()
    return Page(items=[AuditLogOut.model_validate(r) for r in rows], total=total, page=page,
                page_size=page_size)


# ---------------------------------------------------------------- backups

@router.post("/backups", status_code=201)
def make_backup(request: Request, db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    path = backup.create_backup()
    audit(db, user.username, "backup", "database", path.name, ip=client_ip(request))
    db.commit()
    return {"filename": path.name, "size_bytes": path.stat().st_size}


@router.get("/backups")
def get_backups(_: User = Depends(get_current_user)):
    return backup.list_backups()


@router.get("/backups-info")
def get_backup_info(_: User = Depends(get_current_user)):
    """Where backups are stored (to copy them to USB / Google Drive)."""
    return backup.backup_info()


# ---------------------------------------------------------------- demo data

@router.get("/demo")
def demo_status(db: Session = Depends(get_db), _: User = Depends(get_current_user),
                client: Client = Depends(get_current_client)):
    from ..services.demo import demo_count
    return {"demo_businesses": demo_count(db, client.id)}


@router.post("/demo", status_code=201)
def demo_load(request: Request, db: Session = Depends(get_db),
              user: User = Depends(get_current_user),
              client: Client = Depends(get_current_client)):
    from ..services.demo import load_demo
    try:
        result = load_demo(db, client, user.username)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    audit(db, user.username, "demo_load", "client", client.id, result, client_ip(request), client.id)
    db.commit()
    return result


@router.delete("/demo")
def demo_delete(request: Request, db: Session = Depends(get_db),
                user: User = Depends(get_current_user),
                client: Client = Depends(get_current_client)):
    """Delete ALL demo businesses of this client and everything linked to them."""
    from ..services.demo import delete_demo
    result = delete_demo(db, client, user.username)
    audit(db, user.username, "demo_delete", "client", client.id, result, client_ip(request), client.id)
    db.commit()
    return result


@router.get("/backups/{filename}")
def download_backup(filename: str, request: Request, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    path = backup.resolve_backup(filename)
    if not path:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Backup not found")
    audit(db, user.username, "download_backup", "database", filename, ip=client_ip(request))
    db.commit()
    return FileResponse(path, media_type="application/octet-stream", filename=path.name)


# ---------------------------------------------------------------- dashboard stats

def _group_counts(db: Session, column, client_id: int, join_lead: bool = True) -> dict[str, int]:
    stmt = select(column, func.count()).select_from(Business)
    if join_lead:
        stmt = stmt.join(Lead, Lead.business_id == Business.id)
    stmt = stmt.where(Business.client_id == client_id).group_by(column)
    return {str(k) if k is not None else "unknown": v for k, v in db.execute(stmt).all()}


def _leads_by_brand(db: Session, client: Client) -> list[dict]:
    """Per brand: leads where it is the recommended brand, and leads it clearly fits."""
    from ..services.clients import client_brands
    out = []
    for b in client_brands(client):
        base = select(func.count()).select_from(Lead).join(Business).where(Business.client_id == client.id)
        best = db.scalar(base.where(Lead.best_brand == b.key)) or 0
        fits = db.scalar(base.where(or_(Lead.best_brand == b.key,
                                        cast(Lead.brand_fits, String).like(f'%"{b.key}"%')))) or 0
        out.append({"key": b.key, "name": b.name, "priority": b.priority,
                    "recommended": best, "fits": fits})
    return out


@router.get("/stats")
def stats(db: Session = Depends(get_db), _: User = Depends(get_current_user),
          client: Client = Depends(get_current_client)):
    """Real database metrics for the active client's dashboard."""
    cid = client.id
    now = utcnow()
    by_status = {s.value: 0 for s in LeadStatus} | _group_counts(db, Lead.status, cid)
    by_temp = {"HOT": 0, "WARM": 0, "COLD": 0} | _group_counts(db, Lead.temperature, cid)
    by_temp.pop("unknown", None)
    unscored = db.scalar(select(func.count()).select_from(Lead).join(Business).where(
        Business.client_id == cid, Lead.score.is_(None))) or 0

    contacts = dict(db.execute(
        select(BusinessContact.contact_type, func.count()).join(Business)
        .where(Business.client_id == cid).group_by(BusinessContact.contact_type)).all())

    fu_base = select(func.count()).select_from(Followup).join(Lead).join(Business).where(
        Business.client_id == cid, Followup.status == FollowupStatus.PENDING)
    msg_counts = dict(db.execute(
        select(OutreachMessage.status, func.count()).join(Lead).join(Business)
        .where(Business.client_id == cid).group_by(OutreachMessage.status)).all())
    opp_counts = dict(db.execute(
        select(SalesOpportunity.stage, func.count()).join(Lead).join(Business)
        .where(Business.client_id == cid).group_by(SalesOpportunity.stage)).all())
    week_ago = now - timedelta(days=7)
    month_ago = (now - timedelta(days=29)).replace(hour=0, minute=0, second=0, microsecond=0)
    per_day = dict(db.execute(
        select(func.date(Business.created_at), func.count()).where(
            Business.client_id == cid, Business.created_at >= month_ago)
        .group_by(func.date(Business.created_at))).all())
    added_by_day = [{"date": (month_ago + timedelta(days=i)).date().isoformat(),
                     "count": per_day.get((month_ago + timedelta(days=i)).date().isoformat(), 0)}
                    for i in range(30)]
    scores = db.scalars(select(Lead.score).join(Business).where(
        Business.client_id == cid, Lead.score.is_not(None))).all()
    histogram = [{"range": f"{lo}-{lo + 9 if lo < 90 else 100}",
                  "count": sum(1 for s in scores if lo <= s <= (lo + 9 if lo < 90 else 100))}
                 for lo in range(0, 100, 10)]
    opp_value = {k: float(v or 0) for k, v in db.execute(
        select(SalesOpportunity.stage, func.sum(SalesOpportunity.estimated_value_aed))
        .join(Lead).join(Business).where(Business.client_id == cid)
        .group_by(SalesOpportunity.stage)).all()}

    return {
        "client": {"id": client.id, "name": client.name},
        "generated_at": now.isoformat(timespec="seconds"),
        "businesses_total": sum(by_status.values()),
        "businesses_added_7d": db.scalar(select(func.count()).select_from(Business).where(
            Business.client_id == cid, Business.created_at >= week_ago)) or 0,
        "verified_businesses": db.scalar(select(func.count()).select_from(Business).where(
            Business.client_id == cid, Business.verified_at.is_not(None))) or 0,
        "leads_by_status": by_status,
        "leads_by_temperature": by_temp,
        "leads_unscored": unscored,
        "businesses_by_category": _group_counts(db, Business.category, cid, join_lead=False),
        "businesses_by_emirate": _group_counts(db, Business.emirate, cid, join_lead=False),
        "contacts_by_type": {"phone": 0, "whatsapp": 0, "email": 0} | contacts,
        "followups_pending": db.scalar(fu_base) or 0,
        "followups_overdue": db.scalar(fu_base.where(Followup.due_at < now)) or 0,
        "messages_by_status": msg_counts,
        "opportunities_by_stage": opp_counts,
        "opportunity_value_aed_by_stage": opp_value,
        "businesses_added_by_day": added_by_day,
        "score_histogram": histogram,
        "average_score": round(sum(scores) / len(scores), 1) if scores else None,
        "leads_by_brand": _leads_by_brand(db, client),
        "suppressed_contacts": db.scalar(select(func.count()).select_from(SuppressionEntry).where(
            SuppressionEntry.client_id == cid)) or 0,
        "products_total": db.scalar(select(func.count()).select_from(Product).where(
            Product.client_id == cid)) or 0,
    }
