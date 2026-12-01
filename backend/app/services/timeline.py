"""Activity timeline: one chronological history per business, built from existing records."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..models import (
    AgentLog, AuditLog, Business, BusinessNote, ConsentRecord, Followup, LeadScore, OutreachDraft,
    OutreachMessage, SalesOpportunity,
)

CHANNEL_LABELS = {"whatsapp": "WhatsApp", "email": "Email", "phone": "Phone"}


def _ch(value: str) -> str:
    return CHANNEL_LABELS.get(value, value.title())


AGENT_LABELS = {
    "business_hunter": "Business Hunter", "contact_intelligence": "Contact Intelligence",
    "business_analyst": "Business Analyst", "lead_qualifier": "Lead Qualifier",
    "proposal_writer": "Proposal Writer", "whatsapp_outreach": "WhatsApp Outreach",
    "followup_manager": "Follow-up Manager", "system": "System",
}


def _ev(at: datetime | None, kind: str, title: str, detail: str | None = None,
        by: str | None = None, ref: dict | None = None) -> dict | None:
    if at is None:
        return None
    return {"at": at.isoformat(timespec="seconds"), "kind": kind, "title": title,
            "detail": detail, "by": by, "ref": ref or {}}


def build_timeline(db: Session, biz: Business, limit: int = 300) -> list[dict]:
    lead = biz.lead
    ev: list[dict | None] = [_ev(biz.created_at, "created", "Business added",
                                 biz.source_url and f"Source: {biz.source_url}")]
    for c in biz.contacts:
        ev.append(_ev(c.created_at, "contact", f"{_ch(c.contact_type)} added: {c.value}",
                      c.source_url and f"Found on {c.source_url}"))
    for n in db.scalars(select(BusinessNote).where(BusinessNote.business_id == biz.id)):
        ev.append(_ev(n.created_at, "note", "Note", n.body, n.author, {"note_id": n.id}))
    for r in db.scalars(select(ConsentRecord).where(ConsentRecord.business_id == biz.id)):
        ev.append(_ev(r.recorded_at, "consent", f"{_ch(r.channel)} consent: {r.status}",
                      r.basis, r.recorded_by))
    for log in db.scalars(select(AgentLog).where(AgentLog.business_id == biz.id)):
        if log.action in ("draft", "prepared", "sent_confirmed", "reply"):
            continue  # shown from the outreach records below
        ev.append(_ev(log.created_at, "agent", AGENT_LABELS.get(log.agent, log.agent), log.message))
    if lead:
        for s in db.scalars(select(LeadScore).where(LeadScore.lead_id == lead.id)):
            ev.append(_ev(s.created_at, "score", f"Scored {s.score} ({s.temperature})",
                          s.explanation))
        for d in db.scalars(select(OutreachDraft).where(OutreachDraft.lead_id == lead.id)):
            who = (d.meta or {}).get("created_by")
            ev.append(_ev(d.created_at, "draft",
                          f"{_ch(d.channel)} draft ({d.purpose.replace('_', ' ')}, "
                          f"{d.language.upper()}, {'template' if d.generated_by == 'template' else 'AI'})",
                          None, who, {"draft_id": d.id}))
        for m in db.scalars(select(OutreachMessage).where(OutreachMessage.lead_id == lead.id)):
            ev.append(_ev(m.opened_at, "message", f"{_ch(m.channel)} chat opened to {m.recipient}",
                          None, m.created_by, {"message_id": m.id}))
            ev.append(_ev(m.sent_confirmed_at, "message", f"{_ch(m.channel)} message sent",
                          m.body[:300], m.created_by, {"message_id": m.id}))
            if m.replied_at:
                ev.append(_ev(m.replied_at, "reply",
                              f"Reply: {(m.interest_level or 'replied').replace('_', ' ')}",
                              m.reply_summary, None, {"message_id": m.id}))
        for f in db.scalars(select(Followup).where(Followup.lead_id == lead.id)):
            ev.append(_ev(f.created_at, "followup",
                          f"Follow-up scheduled for {f.due_at.date().isoformat()}", f.note))
            if f.completed_at:
                ev.append(_ev(f.completed_at, "followup", f"Follow-up {f.status}", f.cancel_reason))
        for o in db.scalars(select(SalesOpportunity).where(SalesOpportunity.lead_id == lead.id)):
            ev.append(_ev(o.created_at, "opportunity", f"Opportunity: {o.title}",
                          f"Stage: {o.stage}"))
        audits = db.scalars(select(AuditLog).where(
            AuditLog.client_id == biz.client_id,
            or_((AuditLog.entity == "lead") & (AuditLog.entity_id == str(lead.id)),
                (AuditLog.entity == "business") & (AuditLog.entity_id == str(biz.id))),
            AuditLog.action.in_(["update", "opt_out", "mark_verified", "bulk_update"])))
        for a in audits:
            d = a.details or {}
            if a.entity == "lead" and "status" in (d.get("fields") or []):
                ev.append(_ev(a.created_at, "status", f"Status set to {d.get('status')}",
                              None, a.username))
            elif a.action == "bulk_update" and d.get("status"):
                ev.append(_ev(a.created_at, "status", f"Status set to {d.get('status')} (bulk)",
                              None, a.username))
            elif a.entity == "business" and a.action == "update":
                ev.append(_ev(a.created_at, "edit", "Details edited",
                              ", ".join(d.get("fields") or []), a.username))
    events = [e for e in ev if e]
    events.sort(key=lambda e: e["at"], reverse=True)
    return events[:limit]
