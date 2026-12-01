"""Consent, suppression and opt-out enforcement (all scoped per client).

Rule summary (enforced by every outreach path):
- A contact on the suppression list (for the channel or 'all') may never be messaged.
- A lead with status OPTED_OUT or NOT_INTERESTED may not receive new outreach.
- WhatsApp marketing messages need consent status 'granted' for the business.
  Without it, only a permission-request message may be prepared.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..database import utcnow
from ..enums import (
    AgentName, Channel, ConsentStatus, DraftPurpose, FollowupStatus, LeadStatus,
    SuppressionChannel, TERMINAL_NO_CONTACT,
)
from ..models import Business, ConsentRecord, Followup, Lead, SuppressionEntry
from .logs import agent_log
from .normalize import InvalidContact, normalize_contact


def is_suppressed(db: Session, client_id: int, channel: str, value: str) -> bool:
    try:
        norm = normalize_contact("email" if channel == "email" else "phone", value)
    except InvalidContact:
        norm = value.strip().lower()
    hit = db.scalar(
        select(SuppressionEntry.id).where(
            SuppressionEntry.client_id == client_id,
            SuppressionEntry.normalized_value == norm,
            or_(SuppressionEntry.channel == channel, SuppressionEntry.channel == SuppressionChannel.ALL),
        )
    )
    return hit is not None


def add_suppression(db: Session, client_id: int, channel: str, value: str, reason: str | None,
                    business_id: int | None = None, created_by: str | None = None) -> SuppressionEntry:
    kind = "email" if channel == SuppressionChannel.EMAIL else "phone"
    if channel == SuppressionChannel.ALL and "@" in value:
        kind = "email"
    norm = normalize_contact(kind, value)
    existing = db.scalar(select(SuppressionEntry).where(
        SuppressionEntry.client_id == client_id, SuppressionEntry.channel == channel,
        SuppressionEntry.normalized_value == norm))
    if existing:
        return existing
    entry = SuppressionEntry(client_id=client_id, channel=channel, value=value.strip(), normalized_value=norm,
                             reason=reason, business_id=business_id, created_by=created_by)
    db.add(entry)
    db.flush()
    return entry


def current_consent(db: Session, business_id: int, channel: str) -> str:
    rec = db.scalar(
        select(ConsentRecord)
        .where(ConsentRecord.business_id == business_id, ConsentRecord.channel == channel)
        .order_by(ConsentRecord.recorded_at.desc(), ConsentRecord.id.desc())
        .limit(1)
    )
    return rec.status if rec else ConsentStatus.UNKNOWN


@dataclass
class OutreachCheck:
    allowed: bool
    reasons: list[str] = field(default_factory=list)
    permission_request_only: bool = False


def check_outreach(db: Session, lead: Lead, channel: str, recipient: str,
                   purpose: str | None = None) -> OutreachCheck:
    """Decide whether a message on `channel` to `recipient` may be prepared for `lead`."""
    reasons: list[str] = []
    if lead.status in TERMINAL_NO_CONTACT:
        reasons.append(f"Lead status is {lead.status}; no further outreach allowed.")
    if is_suppressed(db, lead.business.client_id, channel, recipient):
        reasons.append("Recipient is on the suppression list.")
    consent = current_consent(db, lead.business_id, channel)
    if consent in (ConsentStatus.DENIED, ConsentStatus.WITHDRAWN):
        reasons.append(f"Consent for {channel} is {consent}.")
    if reasons:
        return OutreachCheck(False, reasons)

    if channel == Channel.WHATSAPP and consent != ConsentStatus.GRANTED:
        if purpose == DraftPurpose.PERMISSION_REQUEST:
            return OutreachCheck(True, ["No WhatsApp opt-in yet: permission request only."], True)
        return OutreachCheck(
            False,
            ["WhatsApp opt-in not recorded. Prepare a permission request, or use another "
             "permitted channel."],
            True,
        )
    return OutreachCheck(True)


def opt_out_business(db: Session, business: Business, reason: str, username: str | None) -> dict:
    """Full opt-out: suppress all contacts, withdraw consent, stop follow-ups, mark lead."""
    suppressed = 0
    for c in business.contacts:
        channel = SuppressionChannel.EMAIL if c.contact_type == "email" else SuppressionChannel.ALL
        try:
            add_suppression(db, business.client_id, channel, c.value, reason, business.id, username)
            suppressed += 1
        except InvalidContact:
            continue
    for ch in Channel:
        db.add(ConsentRecord(business_id=business.id, channel=ch, status=ConsentStatus.WITHDRAWN,
                             basis="opt_out", evidence=reason, recorded_by=username))
    cancelled = 0
    if business.lead:
        lead = business.lead
        lead.status = LeadStatus.OPTED_OUT
        lead.next_followup_at = None
        cancelled = cancel_pending_followups(db, lead, "Business opted out")
    agent_log(db, business.client_id, AgentName.FOLLOWUP_MANAGER, "opt_out",
              f"{business.name} opted out; {suppressed} contacts suppressed, "
              f"{cancelled} follow-ups cancelled.", business_id=business.id)
    db.flush()
    return {"suppressed_contacts": suppressed, "cancelled_followups": cancelled}


def cancel_pending_followups(db: Session, lead: Lead, reason: str) -> int:
    pending = db.scalars(select(Followup).where(
        Followup.lead_id == lead.id, Followup.status == FollowupStatus.PENDING)).all()
    for f in pending:
        f.status = FollowupStatus.CANCELLED
        f.cancel_reason = reason
        f.completed_at = utcnow()
    return len(pending)
