"""Database tables for the AI Sales Hunter (multi-client / white-label)."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    JSON, Boolean, DateTime, ForeignKey, Index, Integer, Numeric, String, Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base, TimestampMixin, utcnow
from .enums import (
    ConsentStatus, DraftStatus, FollowupStatus, LeadStatus, LogLevel, MessageStatus,
    OpportunityStage,
)

# ---------------------------------------------------------------- system tables


class User(Base, TimestampMixin):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Set when the password is a known default/weak one: every API call except
    # /me and /change-password is refused until the password is changed.
    must_change_password: Mapped[bool | None] = mapped_column(Boolean, default=False)


class Client(Base, TimestampMixin):
    """A white-label client profile. All business data is scoped to one client."""
    __tablename__ = "clients"
    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(48), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    tagline: Mapped[str | None] = mapped_column(String(200))
    website: Mapped[str | None] = mapped_column(String(300))
    logo_filename: Mapped[str | None] = mapped_column(String(120))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # Validated JSON sections (see services/clients.py for their schemas)
    branding: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    messaging: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    targeting: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    scoring_rules: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    catalog: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    # Multi-brand sellers: per-brand targeting and compliance settings (empty = single brand)
    brands: Mapped[list | None] = mapped_column(JSON, default=list)


class AppSetting(Base):
    """Machine-wide settings shared by all clients (e.g. the local AI model)."""
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int | None] = mapped_column(ForeignKey("clients.id", ondelete="SET NULL"), index=True)
    username: Mapped[str | None] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    entity: Mapped[str | None] = mapped_column(String(64))
    entity_id: Mapped[str | None] = mapped_column(String(64))
    details: Mapped[dict | None] = mapped_column(JSON)
    ip_address: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


# ---------------------------------------------------------------- research


class ResearchSource(Base, TimestampMixin):
    __tablename__ = "research_sources"
    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(
        ForeignKey("clients.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    url: Mapped[str | None] = mapped_column(String(500))
    robots_allowed: Mapped[bool | None] = mapped_column(Boolean)
    terms_notes: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime)
    records_found: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    businesses: Mapped[list[Business]] = relationship(back_populates="source")


# ---------------------------------------------------------------- businesses


class Business(Base, TimestampMixin):
    __tablename__ = "businesses"
    __table_args__ = (
        Index("ix_business_client_name", "client_id", "normalized_name"),
        Index("ix_business_client_domain", "client_id", "website_domain"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(
        ForeignKey("clients.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(200), nullable=False)
    # Category key from the client's configured target categories.
    category: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    website: Mapped[str | None] = mapped_column(String(300))
    website_domain: Mapped[str | None] = mapped_column(String(200))
    address: Mapped[str | None] = mapped_column(String(400))
    area: Mapped[str | None] = mapped_column(String(100))
    emirate: Mapped[str | None] = mapped_column(String(50), index=True)
    product_categories: Mapped[list | None] = mapped_column(JSON)
    brands: Mapped[list | None] = mapped_column(JSON)
    description: Mapped[str | None] = mapped_column(Text)
    ai_summary: Mapped[str | None] = mapped_column(Text)
    # Business Analyst output: potential, angle, evidence, model, warnings, generated_at
    ai_analysis: Mapped[dict | None] = mapped_column(JSON)
    enriched_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Demo/sample records: badged in the UI, never contactable, deletable in one click.
    is_demo: Mapped[bool | None] = mapped_column(Boolean, default=False, index=True)
    source_id: Mapped[int | None] = mapped_column(
        ForeignKey("research_sources.id", ondelete="SET NULL"), index=True
    )
    source_url: Mapped[str | None] = mapped_column(String(500))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime)
    notes: Mapped[str | None] = mapped_column(Text)

    source: Mapped[ResearchSource | None] = relationship(back_populates="businesses")
    contacts: Mapped[list[BusinessContact]] = relationship(
        back_populates="business", cascade="all, delete-orphan", passive_deletes=True
    )
    lead: Mapped[Lead | None] = relationship(
        back_populates="business", cascade="all, delete-orphan", passive_deletes=True,
        uselist=False,
    )
    consent_records: Mapped[list[ConsentRecord]] = relationship(
        back_populates="business", cascade="all, delete-orphan", passive_deletes=True,
        order_by="ConsentRecord.recorded_at.desc()",
    )


class BusinessNote(Base):
    """Dated CRM notes (the activity timeline shows them with other events)."""
    __tablename__ = "business_notes"
    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    author: Mapped[str | None] = mapped_column(String(64))
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class BusinessContact(Base, TimestampMixin):
    __tablename__ = "business_contacts"
    __table_args__ = (
        UniqueConstraint("business_id", "contact_type", "normalized_value",
                         name="uq_contact_per_business"),
        Index("ix_contact_lookup", "contact_type", "normalized_value"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    contact_type: Mapped[str] = mapped_column(String(16), nullable=False)
    value: Mapped[str] = mapped_column(String(200), nullable=False)
    normalized_value: Mapped[str] = mapped_column(String(200), nullable=False)
    label: Mapped[str | None] = mapped_column(String(100))
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(500))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime)

    business: Mapped[Business] = relationship(back_populates="contacts")


# ---------------------------------------------------------------- leads


class Lead(Base, TimestampMixin):
    __tablename__ = "leads"
    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    status: Mapped[str] = mapped_column(String(24), default=LeadStatus.NEW, nullable=False, index=True)
    score: Mapped[int | None] = mapped_column(Integer, index=True)
    temperature: Mapped[str | None] = mapped_column(String(8), index=True)
    product_interests: Mapped[list | None] = mapped_column(JSON)
    last_contact_at: Mapped[datetime | None] = mapped_column(DateTime)
    next_followup_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    notes: Mapped[str | None] = mapped_column(Text)
    # Multi-brand clients (set when scored): recommended brand key + all strongly fitting brands
    best_brand: Mapped[str | None] = mapped_column(String(48), index=True)
    brand_fits: Mapped[list | None] = mapped_column(JSON)

    business: Mapped[Business] = relationship(back_populates="lead")
    scores: Mapped[list[LeadScore]] = relationship(
        back_populates="lead", cascade="all, delete-orphan", passive_deletes=True,
        order_by="LeadScore.created_at.desc()",
    )
    drafts: Mapped[list[OutreachDraft]] = relationship(
        back_populates="lead", cascade="all, delete-orphan", passive_deletes=True
    )
    messages: Mapped[list[OutreachMessage]] = relationship(
        back_populates="lead", cascade="all, delete-orphan", passive_deletes=True,
        order_by="OutreachMessage.created_at.desc()",
    )
    followups: Mapped[list[Followup]] = relationship(
        back_populates="lead", cascade="all, delete-orphan", passive_deletes=True,
        order_by="Followup.due_at",
    )
    opportunities: Mapped[list[SalesOpportunity]] = relationship(
        back_populates="lead", cascade="all, delete-orphan", passive_deletes=True
    )


class LeadScore(Base):
    __tablename__ = "lead_scores"
    id: Mapped[int] = mapped_column(primary_key=True)
    lead_id: Mapped[int] = mapped_column(
        ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True
    )
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    temperature: Mapped[str] = mapped_column(String(8), nullable=False)
    breakdown: Mapped[dict | None] = mapped_column(JSON)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    scored_by: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    lead: Mapped[Lead] = relationship(back_populates="scores")


# ---------------------------------------------------------------- products


class Product(Base, TimestampMixin):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("client_id", "source", "external_id", name="uq_product_source"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(
        ForeignKey("clients.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    external_id: Mapped[str | None] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(300), nullable=False, index=True)
    model: Mapped[str | None] = mapped_column(String(120))
    sku: Mapped[str | None] = mapped_column(String(120))
    brand: Mapped[str | None] = mapped_column(String(120), index=True)
    category: Mapped[str | None] = mapped_column(String(200), index=True)
    price_aed: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    product_url: Mapped[str | None] = mapped_column(String(500))
    image_url: Mapped[str | None] = mapped_column(String(500))
    availability: Mapped[str | None] = mapped_column(String(40))
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime)
    regular_price_aed: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    on_sale: Mapped[bool | None] = mapped_column(Boolean)
    categories: Mapped[list | None] = mapped_column(JSON)
    description: Mapped[str | None] = mapped_column(Text)
    model_source: Mapped[str | None] = mapped_column(String(16))  # sku | name
    price_note: Mapped[str | None] = mapped_column(String(120))


# ---------------------------------------------------------------- outreach


class OutreachDraft(Base, TimestampMixin):
    __tablename__ = "outreach_drafts"
    id: Mapped[int] = mapped_column(primary_key=True)
    lead_id: Mapped[int] = mapped_column(
        ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True
    )
    channel: Mapped[str] = mapped_column(String(16), nullable=False)
    language: Mapped[str] = mapped_column(String(4), nullable=False)
    purpose: Mapped[str] = mapped_column(String(32), nullable=False)
    subject: Mapped[str | None] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text, nullable=False)
    generated_by: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default=DraftStatus.DRAFT, nullable=False)
    recipient: Mapped[str | None] = mapped_column(String(200))
    # warnings, needs_review, compliance notes, facts used
    meta: Mapped[dict | None] = mapped_column(JSON)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)
    approved_by: Mapped[str | None] = mapped_column(String(64))

    lead: Mapped[Lead] = relationship(back_populates="drafts")


class OutreachMessage(Base, TimestampMixin):
    __tablename__ = "outreach_messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    lead_id: Mapped[int] = mapped_column(
        ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True
    )
    draft_id: Mapped[int | None] = mapped_column(ForeignKey("outreach_drafts.id", ondelete="SET NULL"))
    channel: Mapped[str] = mapped_column(String(16), nullable=False)
    recipient: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    whatsapp_url: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default=MessageStatus.PREPARED, nullable=False, index=True)
    opened_at: Mapped[datetime | None] = mapped_column(DateTime)
    sent_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime)
    replied_at: Mapped[datetime | None] = mapped_column(DateTime)
    reply_summary: Mapped[str | None] = mapped_column(Text)
    interest_level: Mapped[str | None] = mapped_column(String(16))
    purpose: Mapped[str | None] = mapped_column(String(32))
    language: Mapped[str | None] = mapped_column(String(4))
    created_by: Mapped[str | None] = mapped_column(String(64))

    lead: Mapped[Lead] = relationship(back_populates="messages")


class ConsentRecord(Base):
    __tablename__ = "consent_records"
    __table_args__ = (Index("ix_consent_business_channel", "business_id", "channel"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False
    )
    channel: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default=ConsentStatus.UNKNOWN, nullable=False)
    basis: Mapped[str | None] = mapped_column(String(200))
    evidence: Mapped[str | None] = mapped_column(Text)
    recorded_by: Mapped[str | None] = mapped_column(String(64))
    recorded_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    business: Mapped[Business] = relationship(back_populates="consent_records")


class SuppressionEntry(Base):
    __tablename__ = "suppression_list"
    __table_args__ = (
        UniqueConstraint("client_id", "channel", "normalized_value", name="uq_suppression"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(
        ForeignKey("clients.id", ondelete="CASCADE"), nullable=False, index=True
    )
    channel: Mapped[str] = mapped_column(String(16), nullable=False)
    value: Mapped[str] = mapped_column(String(200), nullable=False)
    normalized_value: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    reason: Mapped[str | None] = mapped_column(String(300))
    business_id: Mapped[int | None] = mapped_column(ForeignKey("businesses.id", ondelete="SET NULL"))
    created_by: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class Followup(Base, TimestampMixin):
    __tablename__ = "followups"
    __table_args__ = (Index("ix_followup_status_due", "status", "due_at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    lead_id: Mapped[int] = mapped_column(
        ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True
    )
    due_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default=FollowupStatus.PENDING, nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    draft_id: Mapped[int | None] = mapped_column(ForeignKey("outreach_drafts.id", ondelete="SET NULL"))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)
    cancel_reason: Mapped[str | None] = mapped_column(String(200))

    lead: Mapped[Lead] = relationship(back_populates="followups")


class AgentLog(Base):
    __tablename__ = "agent_logs"
    __table_args__ = (Index("ix_agent_log_agent_time", "agent", "created_at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int | None] = mapped_column(
        ForeignKey("clients.id", ondelete="CASCADE"), index=True
    )
    agent: Mapped[str] = mapped_column(String(32), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    level: Mapped[str] = mapped_column(String(8), default=LogLevel.INFO, nullable=False, index=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[dict | None] = mapped_column(JSON)
    business_id: Mapped[int | None] = mapped_column(ForeignKey("businesses.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False, index=True)


class SalesOpportunity(Base, TimestampMixin):
    __tablename__ = "sales_opportunities"
    id: Mapped[int] = mapped_column(primary_key=True)
    lead_id: Mapped[int] = mapped_column(
        ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    stage: Mapped[str] = mapped_column(String(16), default=OpportunityStage.PROSPECTING, nullable=False, index=True)
    product_categories: Mapped[list | None] = mapped_column(JSON)
    # Entered by the user only - never generated.
    estimated_value_aed: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    notes: Mapped[str | None] = mapped_column(Text)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)

    lead: Mapped[Lead] = relationship(back_populates="opportunities")


REQUIRED_TABLES = [
    "clients",
    "businesses", "business_contacts", "leads", "products", "research_sources",
    "lead_scores", "outreach_drafts", "outreach_messages", "consent_records",
    "suppression_list", "followups", "agent_logs", "sales_opportunities",
]
