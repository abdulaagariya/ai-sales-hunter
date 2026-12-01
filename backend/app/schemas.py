"""Request/response models (Pydantic v2)."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .enums import (
    Channel, ConsentStatus, FollowupStatus, LeadStatus, OpportunityStage,
    SourceType, SuppressionChannel, UAE_EMIRATES,
)


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


def _clean_list(v: list[str] | None) -> list[str] | None:
    if v is None:
        return None
    out, seen = [], set()
    for item in v:
        s = str(item).strip()
        if s and s.lower() not in seen:
            seen.add(s.lower())
            out.append(s[:80])
    return out[:50]


def _check_emirate(v: str | None) -> str | None:
    if v is None or not v.strip():
        return None
    for e in UAE_EMIRATES:
        if e.lower() == v.strip().lower():
            return e
    raise ValueError(f"emirate must be one of {UAE_EMIRATES}")


def _check_http_url(v: str | None) -> str | None:
    if v is None or not v.strip():
        return None
    v = v.strip()
    if not v.lower().startswith(("http://", "https://")):
        raise ValueError("URL must start with http:// or https://")
    return v


# ---------------------------------------------------------------- auth

class SetupRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(min_length=1, max_length=128)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(max_length=128)
    new_password: str = Field(max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    username: str


class UserOut(ORM):
    id: int
    username: str
    last_login_at: datetime | None
    must_change_password: bool | None = False


# ---------------------------------------------------------------- contacts

class ContactIn(BaseModel):
    contact_type: str = Field(pattern=r"^(phone|whatsapp|email)$")
    value: str = Field(min_length=3, max_length=200)
    label: str | None = Field(default=None, max_length=100)
    is_primary: bool = False
    source_url: str | None = Field(default=None, max_length=500)


class ContactOut(ORM):
    id: int
    contact_type: str
    value: str
    normalized_value: str
    display_value: str | None = None
    label: str | None
    is_primary: bool
    is_verified: bool
    is_suppressed: bool = False
    source_url: str | None
    verified_at: datetime | None


# ---------------------------------------------------------------- businesses

class BusinessBase(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    category: str = Field(default="other", pattern=r"^[a-z0-9][a-z0-9_]{1,47}$")
    website: str | None = Field(default=None, max_length=300)
    address: str | None = Field(default=None, max_length=400)
    area: str | None = Field(default=None, max_length=100)
    emirate: str | None = None
    product_categories: list[str] | None = None
    brands: list[str] | None = None
    description: str | None = Field(default=None, max_length=5000)
    source_id: int | None = None
    source_url: str | None = Field(default=None, max_length=500)
    notes: str | None = Field(default=None, max_length=5000)

    _emirate = field_validator("emirate")(_check_emirate)
    _lists = field_validator("product_categories", "brands")(_clean_list)
    _url = field_validator("source_url")(_check_http_url)


class BusinessCreate(BusinessBase):
    contacts: list[ContactIn] = Field(default_factory=list, max_length=20)


class BusinessUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    category: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9_]{1,47}$")
    website: str | None = Field(default=None, max_length=300)
    address: str | None = Field(default=None, max_length=400)
    area: str | None = Field(default=None, max_length=100)
    emirate: str | None = None
    product_categories: list[str] | None = None
    brands: list[str] | None = None
    description: str | None = Field(default=None, max_length=5000)
    source_url: str | None = Field(default=None, max_length=500)
    notes: str | None = Field(default=None, max_length=5000)
    mark_verified: bool = False

    _emirate = field_validator("emirate")(_check_emirate)
    _lists = field_validator("product_categories", "brands")(_clean_list)
    _url = field_validator("source_url")(_check_http_url)


class LeadOut(ORM):
    id: int
    status: str
    score: int | None
    temperature: str | None
    best_brand: str | None = None
    brand_fits: list[str] | None = None
    product_interests: list[str] | None
    last_contact_at: datetime | None
    next_followup_at: datetime | None
    notes: str | None
    created_at: datetime
    updated_at: datetime


class BusinessSummary(ORM):
    id: int
    is_demo: bool | None = False
    name: str
    category: str
    website: str | None
    area: str | None
    emirate: str | None
    source_url: str | None
    verified_at: datetime | None
    created_at: datetime
    updated_at: datetime
    primary_phone: str | None = None
    primary_whatsapp: str | None = None
    primary_email: str | None = None
    best_brand: str | None = None
    lead: LeadOut | None = None


class ConsentOut(ORM):
    id: int
    channel: str
    status: str
    basis: str | None
    evidence: str | None
    recorded_by: str | None
    recorded_at: datetime


class BusinessDetail(BusinessSummary):
    address: str | None
    product_categories: list[str] | None
    brands: list[str] | None
    description: str | None
    ai_summary: str | None
    ai_analysis: dict | None = None
    enriched_at: datetime | None = None
    notes: str | None
    source_id: int | None
    contacts: list[ContactOut] = []
    consent_records: list[ConsentOut] = []
    consent_status: dict[str, str] = {}
    brand_fit: list[dict] = []


class Page(BaseModel):
    items: list
    total: int
    page: int
    page_size: int


# ---------------------------------------------------------------- leads / CRM

class LeadUpdate(BaseModel):
    status: LeadStatus | None = None
    product_interests: list[str] | None = None
    notes: str | None = Field(default=None, max_length=5000)
    next_followup_at: datetime | None = None

    _lists = field_validator("product_interests")(_clean_list)


class ConsentIn(BaseModel):
    channel: Channel
    status: ConsentStatus
    basis: str = Field(min_length=3, max_length=200,
                       description="How consent was obtained, e.g. 'Replied YES on WhatsApp 2026-11-20'")
    evidence: str | None = Field(default=None, max_length=2000)


class OptOutIn(BaseModel):
    reason: str = Field(default="Requested opt-out", min_length=3, max_length=300)


class FollowupIn(BaseModel):
    lead_id: int
    due_at: datetime
    note: str | None = Field(default=None, max_length=2000)


class FollowupUpdate(BaseModel):
    status: FollowupStatus | None = None
    due_at: datetime | None = None
    note: str | None = Field(default=None, max_length=2000)


class FollowupOut(ORM):
    id: int
    lead_id: int
    due_at: datetime
    status: str
    note: str | None
    draft_id: int | None
    completed_at: datetime | None
    cancel_reason: str | None
    created_at: datetime
    business_id: int | None = None
    business_name: str | None = None


class OpportunityIn(BaseModel):
    lead_id: int
    title: str = Field(min_length=3, max_length=200)
    stage: OpportunityStage = OpportunityStage.PROSPECTING
    product_categories: list[str] | None = None
    estimated_value_aed: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    notes: str | None = Field(default=None, max_length=5000)


class OpportunityUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=200)
    stage: OpportunityStage | None = None
    product_categories: list[str] | None = None
    estimated_value_aed: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    notes: str | None = Field(default=None, max_length=5000)


class OpportunityOut(ORM):
    id: int
    lead_id: int
    title: str
    stage: str
    product_categories: list[str] | None
    estimated_value_aed: Decimal | None
    notes: str | None
    closed_at: datetime | None
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------- compliance

class SuppressionIn(BaseModel):
    channel: SuppressionChannel = SuppressionChannel.ALL
    value: str = Field(min_length=3, max_length=200)
    reason: str | None = Field(default=None, max_length=300)


class SuppressionOut(ORM):
    id: int
    channel: str
    value: str
    normalized_value: str
    reason: str | None
    business_id: int | None
    created_by: str | None
    created_at: datetime


# ---------------------------------------------------------------- sources / logs / products

class SourceIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    source_type: SourceType
    url: str | None = Field(default=None, max_length=500)
    terms_notes: str | None = Field(default=None, max_length=2000)
    is_active: bool = True

    _url = field_validator("url")(_check_http_url)


class SourceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    terms_notes: str | None = Field(default=None, max_length=2000)
    is_active: bool | None = None


class SourceOut(ORM):
    id: int
    name: str
    source_type: str
    url: str | None
    robots_allowed: bool | None
    terms_notes: str | None
    is_active: bool
    last_run_at: datetime | None
    records_found: int
    created_at: datetime


class AgentLogOut(ORM):
    id: int
    agent: str
    action: str
    level: str
    message: str
    details: dict | None
    business_id: int | None
    created_at: datetime


class AuditLogOut(ORM):
    id: int
    username: str | None
    action: str
    entity: str | None
    entity_id: str | None
    details: dict | None
    ip_address: str | None
    created_at: datetime


class ProductOut(ORM):
    id: int
    source: str
    external_id: str | None
    name: str
    model: str | None
    sku: str | None
    brand: str | None
    category: str | None
    price_aed: Decimal | None
    product_url: str | None
    image_url: str | None
    availability: str | None
    last_synced_at: datetime | None
    regular_price_aed: Decimal | None = None
    on_sale: bool | None = None
    categories: list[str] | None = None
    description: str | None = None
    model_source: str | None = None
    price_note: str | None = None
