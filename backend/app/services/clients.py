"""Client profiles (white-label configuration) and the active-client request dependency.

Every client-scoped API call must send the header  X-Client-Id: <id>.
Records belonging to another client are reported as 404 (never leaked).
"""
from __future__ import annotations

import re

from fastapi import Depends, Header, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..enums import Language
from ..models import Client
from .default_templates import (
    DEFAULT_LOCALIZED, DEFAULT_PERMISSION_EN, OLD_DEFAULT_HI,
)
from .normalize import InvalidContact, normalize_phone, normalize_website

_HEX = r"^#[0-9A-Fa-f]{6}$"
_KEY = r"^[a-z0-9][a-z0-9_]{1,47}$"
ALLOWED_PLACEHOLDERS = {"business_name", "sender_name", "company_name", "category", "area",
                        "brand", "brand_statement", "also_brands"}


def _check_site(v: str | None) -> str | None:
    if not v:
        return None
    try:
        return normalize_website(v)[0]
    except InvalidContact as exc:
        raise ValueError(str(exc)) from exc


# ---------------------------------------------------------------- profile sections

class Branding(BaseModel):
    primary_color: str = Field(default="#10B981", pattern=_HEX, description="Accent / action colour")
    secondary_color: str = Field(default="#C9CED6", pattern=_HEX, description="Typography colour")
    background_color: str = Field(default="#0A0A0A", pattern=_HEX)


def _check_placeholders(v: str | None) -> str | None:
    if v is None:
        return v
    unknown = set(re.findall(r"\{(\w+)\}", v)) - ALLOWED_PLACEHOLDERS
    if unknown:
        raise ValueError(f"Unknown placeholders {sorted(unknown)}; "
                         f"allowed: {sorted(ALLOWED_PLACEHOLDERS)}")
    return v


DEFAULT_PERMISSION_EN = (
    "Hello {business_name} team, this is {sender_name} from {company_name}. May we send you "
    "information about working together on WhatsApp? Reply YES to receive details, or STOP "
    "and we will not contact you again.")


class LocalizedTemplates(BaseModel):
    """Message templates for one language (Arabic / Hindi). English uses the main fields."""
    sales_intro: str | None = Field(default=None, max_length=1500)
    followup: str | None = Field(default=None, max_length=1500)
    permission_request: str | None = Field(default=None, max_length=1500)

    _ph = field_validator("sales_intro", "followup", "permission_request")(_check_placeholders)


class Messaging(BaseModel):
    business_whatsapp_number: str = Field(default="", max_length=32)
    whatsapp_number_confirmed: bool = Field(
        default=False, description="User confirmed the number is a registered WhatsApp Business "
                                   "account and is the one logged in where chats are opened")
    daily_whatsapp_limit: int = Field(default=30, ge=1, le=200,
                                      description="Max WhatsApp chats prepared per day (anti-bulk)")
    country_code: str = Field(default="971", pattern=r"^\d{1,4}$")
    display_name: str = Field(min_length=2, max_length=80)
    sender_name: str = Field(default="Sales Team", min_length=2, max_length=80)
    default_language: Language = Language.EN
    languages: list[Language] = Field(default_factory=lambda: [Language.EN, Language.AR, Language.HI])
    proposal_tone: str = Field(
        default="Professional, concise and respectful. No exaggerated claims.",
        min_length=5, max_length=500)
    value_proposition: str = Field(default="", max_length=1500,
                                   description="What the client offers; used by the proposal writer")
    sales_intro_template: str = Field(min_length=20, max_length=1500)
    followup_template: str = Field(min_length=20, max_length=1500)
    permission_request_template: str = Field(default=DEFAULT_PERMISSION_EN, min_length=20,
                                             max_length=1500)
    localized_templates: dict[Language, LocalizedTemplates] = Field(default_factory=dict)
    followup_interval_days: int = Field(default=3, ge=1, le=60)
    max_followups: int = Field(default=2, ge=0, le=10)

    @field_validator("business_whatsapp_number")
    @classmethod
    def _valid_number(cls, v: str, info) -> str:
        v = v.strip()
        if not v:
            return ""  # not configured yet - allowed
        cc = (info.data or {}).get("country_code", "971")
        try:
            return "+" + normalize_phone(v, default_cc=cc)
        except InvalidContact as exc:
            raise ValueError(str(exc)) from exc

    _ph = field_validator("sales_intro_template", "followup_template",
                          "permission_request_template")(_check_placeholders)

    def template(self, kind: str, language: str) -> str | None:
        """kind: sales_intro | followup | permission_request."""
        if language == Language.EN:
            return {"sales_intro": self.sales_intro_template, "followup": self.followup_template,
                    "permission_request": self.permission_request_template}[kind]
        loc = self.localized_templates.get(Language(language))
        return getattr(loc, kind) if loc else None

    @model_validator(mode="after")
    def _default_in_languages(self):
        if self.default_language not in self.languages:
            self.languages = [self.default_language, *self.languages]
        return self


# One OpenStreetMap filter: "key=value" pairs joined by "+" (all must match),
# e.g. "shop=electronics" or "shop=wholesale+wholesale=electronics".
_OSM_FILTER = r"^[a-z_:]{1,30}=[A-Za-z0-9_:;-]{1,40}(\+[a-z_:]{1,30}=[A-Za-z0-9_:;-]{1,40}){0,3}$"


class TargetCategory(BaseModel):
    key: str = Field(pattern=_KEY)
    label: str = Field(min_length=2, max_length=80)
    keywords: list[str] = Field(default_factory=list, max_length=40)
    osm_filters: list[str] = Field(default_factory=list, max_length=10,
                                   description="OpenStreetMap tag filters used by the hunter")

    @field_validator("osm_filters")
    @classmethod
    def _osm(cls, v: list[str]) -> list[str]:
        for f in v:
            if not re.match(_OSM_FILTER, f):
                raise ValueError(f"Invalid OpenStreetMap filter '{f}'. Use key=value[+key=value]")
        return v


class TargetLocation(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    emirate: str | None = Field(default=None, max_length=40)
    bbox: list[float] | None = Field(default=None, min_length=4, max_length=4,
                                     description="[south, west, north, east] for map searches")

    @field_validator("bbox")
    @classmethod
    def _bbox(cls, v: list[float] | None) -> list[float] | None:
        if v is None:
            return v
        s, w, n, e = v
        if not (-90 <= s < n <= 90 and -180 <= w < e <= 180):
            raise ValueError("bbox must be [south, west, north, east] with south<north, west<east")
        if (n - s) * (e - w) > 1.0:
            raise ValueError("bbox is too large (max ~1 square degree) for fair use of map data")
        return v


class Targeting(BaseModel):
    categories: list[TargetCategory] = Field(min_length=1, max_length=60)
    locations: list[TargetLocation] = Field(default_factory=list, max_length=100)
    general_category: str | None = Field(
        default=None, pattern=_KEY,
        description="Suggested when a website covers many of the categories (a generalist)")

    @model_validator(mode="after")
    def _general_known(self):
        if self.general_category and self.general_category not in self.category_keys():
            raise ValueError("general_category must be one of the configured category keys")
        return self

    @field_validator("categories")
    @classmethod
    def _unique_keys(cls, v: list[TargetCategory]):
        keys = [c.key for c in v]
        if len(keys) != len(set(keys)):
            raise ValueError("category keys must be unique")
        return v

    def category_keys(self) -> set[str]:
        return {c.key for c in self.categories}


class ScoringRules(BaseModel):
    """Points used by the lead qualifier (Phase 5). Total is capped at 100."""
    category_points: dict[str, int] = Field(default_factory=dict,
                                            description="category key -> 0..40 points")
    location_points: dict[str, int] = Field(default_factory=dict,
                                            description="location/emirate name -> 0..20 points")
    has_website: int = Field(default=10, ge=0, le=30)
    has_phone: int = Field(default=5, ge=0, le=30)
    has_whatsapp: int = Field(default=10, ge=0, le=30)
    has_email: int = Field(default=5, ge=0, le=30)
    verified_source: int = Field(default=10, ge=0, le=30)
    brand_match_points: int = Field(default=15, ge=0, le=40)
    product_match_points: int = Field(default=15, ge=0, le=40)
    brand_keywords: list[str] = Field(default_factory=list, max_length=100)
    product_keywords: list[str] = Field(default_factory=list, max_length=100)
    exclude_keywords: list[str] = Field(
        default_factory=list, max_length=100,
        description="Words in the name/description that suggest a poor fit (e.g. 'scrap')")
    exclude_penalty: int = Field(default=30, ge=0, le=100)
    brand_fit_points: int = Field(default=15, ge=0, le=40,
                                  description="Multi-brand clients: points when a brand clearly fits")
    priority_bonus_points: int = Field(default=10, ge=0, le=20,
                                       description="Bonus when a high-priority brand clearly fits")
    hot_threshold: int = Field(default=75, ge=1, le=100)
    warm_threshold: int = Field(default=40, ge=0, le=99)

    @field_validator("category_points")
    @classmethod
    def _cat_range(cls, v: dict[str, int]):
        for k, pts in v.items():
            if not 0 <= pts <= 40:
                raise ValueError(f"category_points[{k}] must be 0-40")
        return v

    @field_validator("location_points")
    @classmethod
    def _loc_range(cls, v: dict[str, int]):
        for k, pts in v.items():
            if not 0 <= pts <= 20:
                raise ValueError(f"location_points[{k}] must be 0-20")
        return v

    @model_validator(mode="after")
    def _thresholds(self):
        if self.warm_threshold >= self.hot_threshold:
            raise ValueError("warm_threshold must be below hot_threshold")
        return self


class BrandProfile(BaseModel):
    """One brand a multi-brand client sells, with its own targeting and compliance settings.

    Authorisation, partnership, price, stock or discount wording may ONLY appear in
    messages when it is entered here (dealer_statement / approved_claims).
    """
    key: str = Field(pattern=_KEY)
    name: str = Field(min_length=2, max_length=60)
    categories: list[str] = Field(default_factory=list, max_length=60,
                                  description="Target category keys this brand fits")
    keywords: list[str] = Field(default_factory=list, max_length=60,
                                description="Signals in a business's name/description/products")
    priority: str = Field(default="normal", pattern="^(high|normal|low)$",
                          description="High-priority brands are recommended first and add a score bonus")
    authorized_dealer: bool = False
    dealer_statement: str | None = Field(
        default=None, max_length=300,
        description="Exact wording allowed in messages when authorized, e.g. 'We are an "
                    "authorised ExampleAir reseller in the UAE.'")
    approved_claims: str | None = Field(
        default=None, max_length=500,
        description="Other wording you approve verbatim (offers, availability). Leave empty if none.")

    @model_validator(mode="after")
    def _statement_needed(self):
        if self.authorized_dealer and not (self.dealer_statement or "").strip():
            raise ValueError(f"{self.name}: enter the exact authorised-dealer wording")
        if not self.authorized_dealer:
            self.dealer_statement = (self.dealer_statement or "").strip() or None
        return self


def check_brands(brands: list[BrandProfile], targeting: Targeting) -> None:
    keys = [b.key for b in brands]
    if len(keys) != len(set(keys)):
        raise ValueError("brand keys must be unique")
    known = targeting.category_keys()
    for b in brands:
        unknown = set(b.categories) - known
        if unknown:
            raise ValueError(f"{b.name}: unknown categories {sorted(unknown)}")


class Catalog(BaseModel):
    type: str = Field(default="none", pattern=r"^(none|woocommerce|csv)$")
    url: str | None = Field(default=None, max_length=300,
                            description="Public store URL for read-only WooCommerce sync")

    _url = field_validator("url")(_check_site)

    @model_validator(mode="after")
    def _url_required(self):
        if self.type == "woocommerce" and not self.url:
            raise ValueError("catalog.url is required for WooCommerce")
        return self


# ---------------------------------------------------------------- API models

class ClientCreate(BaseModel):
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,47}$")
    name: str = Field(min_length=2, max_length=120)
    tagline: str | None = Field(default=None, max_length=200)
    website: str | None = Field(default=None, max_length=300)
    branding: Branding = Field(default_factory=Branding)
    messaging: Messaging
    targeting: Targeting
    scoring_rules: ScoringRules = Field(default_factory=ScoringRules)
    catalog: Catalog = Field(default_factory=Catalog)
    brands: list[BrandProfile] = Field(default_factory=list, max_length=20)

    _site = field_validator("website")(_check_site)


class ClientUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    tagline: str | None = Field(default=None, max_length=200)
    website: str | None = Field(default=None, max_length=300)
    is_active: bool | None = None
    branding: Branding | None = None
    messaging: Messaging | None = None
    targeting: Targeting | None = None
    scoring_rules: ScoringRules | None = None
    catalog: Catalog | None = None
    brands: list[BrandProfile] | None = Field(default=None, max_length=20)

    _site = field_validator("website")(_check_site)


class ClientOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    slug: str
    name: str
    tagline: str | None
    website: str | None
    is_active: bool
    has_logo: bool = False
    branding: Branding
    messaging: Messaging
    targeting: Targeting
    scoring_rules: ScoringRules
    catalog: Catalog
    brands: list[BrandProfile] = []


def client_brands(c: Client) -> list[BrandProfile]:
    return [BrandProfile(**b) for b in (c.brands or [])]


def client_out(c: Client) -> ClientOut:
    return ClientOut(
        id=c.id, slug=c.slug, name=c.name, tagline=c.tagline, website=c.website,
        is_active=c.is_active, has_logo=bool(c.logo_filename),
        branding=Branding(**c.branding), messaging=Messaging(**c.messaging),
        targeting=Targeting(**c.targeting), scoring_rules=ScoringRules(**c.scoring_rules),
        catalog=Catalog(**c.catalog), brands=client_brands(c),
    )


def check_scoring_against_targeting(targeting: Targeting, rules: ScoringRules) -> None:
    unknown = set(rules.category_points) - targeting.category_keys()
    if unknown:
        raise ValueError(f"scoring_rules.category_points has unknown categories: {sorted(unknown)}")


# ---------------------------------------------------------------- first client profile

DEFAULT_PROFILE = ClientCreate(
    slug="demo-electronics",
    name="Demo Electronics",
    tagline="AI Sales Hunter",
    branding=Branding(primary_color="#10B981", secondary_color="#C9CED6", background_color="#0A0A0A"),
    messaging=Messaging(
        display_name="Demo Electronics",
        sender_name="Demo Sales Team",
        proposal_tone="Professional, concise and respectful B2B tone. Never invent prices, "
                      "discounts, stock levels or brand authorisations.",
        value_proposition="Example consumer electronics supplier serving wholesalers, "
                          "retailers and corporate buyers across the UAE.",
        sales_intro_template=(
            "Hello {business_name} team, this is {sender_name} from {company_name}, Dubai. "
            "We supply consumer electronics to businesses across the UAE and would like to "
            "explore whether a partnership could be useful for you. May we share more details?"),
        followup_template=(
            "Hello {business_name} team, following up on our earlier message from {sender_name} "
            "at {company_name}. Please let us know if you would like more information. "
            "Reply STOP if you prefer not to hear from us."),
        permission_request_template=DEFAULT_PERMISSION_EN,
        localized_templates={lang: LocalizedTemplates(**t) for lang, t in DEFAULT_LOCALIZED.items()},
    ),
    targeting=Targeting(
        categories=[
            TargetCategory(key="electronics_wholesaler", label="Electronics wholesaler",
                           keywords=["electronics wholesale", "wholesaler", "trading"],
                           osm_filters=["shop=wholesale+wholesale=electronics"]),
            TargetCategory(key="electronics_retailer", label="Electronics retailer",
                           keywords=["electronics store", "electronics shop"],
                           osm_filters=["shop=electronics", "shop=hifi"]),
            TargetCategory(key="mobile_phone_shop", label="Mobile phone shop",
                           keywords=["mobile phones", "smartphones", "mobile shop"],
                           osm_filters=["shop=mobile_phone", "shop=telecommunication"]),
            TargetCategory(key="laptop_distributor", label="Laptop distributor",
                           keywords=["laptops", "notebooks", "distributor"]),
            TargetCategory(key="computer_wholesaler", label="Computer wholesaler",
                           keywords=["computers", "it hardware", "pc"],
                           osm_filters=["shop=computer"]),
            TargetCategory(key="home_appliance_store", label="Home appliance store",
                           keywords=["home appliances", "kitchen appliances"],
                           osm_filters=["shop=appliance"]),
            TargetCategory(key="camera_retailer", label="Camera retailer",
                           keywords=["cameras", "photography", "lenses"],
                           osm_filters=["shop=photo", "shop=camera"]),
            TargetCategory(key="gaming_shop", label="Gaming shop",
                           keywords=["gaming", "consoles", "playstation", "xbox"],
                           osm_filters=["shop=video_games"]),
            TargetCategory(key="electronics_importer", label="Consumer electronics importer",
                           keywords=["importer", "import"]),
            TargetCategory(key="exporter", label="Exporter", keywords=["export", "re-export"]),
            TargetCategory(key="corporate_procurement", label="Corporate procurement",
                           keywords=["procurement", "it procurement", "corporate supply"]),
            TargetCategory(key="other", label="Other"),
        ],
        general_category="electronics_retailer",
        locations=[
            TargetLocation(name="Deira", emirate="Dubai", bbox=[25.25, 55.29, 25.29, 55.34]),
            TargetLocation(name="Bur Dubai", emirate="Dubai", bbox=[25.23, 55.27, 25.27, 55.31]),
            TargetLocation(name="Al Quoz", emirate="Dubai", bbox=[25.11, 55.20, 25.17, 55.26]),
            TargetLocation(name="Business Bay", emirate="Dubai", bbox=[25.17, 55.25, 25.20, 55.29]),
            TargetLocation(name="Dubai", emirate="Dubai", bbox=[24.95, 55.05, 25.35, 55.45]),
            TargetLocation(name="Sharjah", emirate="Sharjah", bbox=[25.25, 55.36, 25.40, 55.55]),
            TargetLocation(name="Abu Dhabi", emirate="Abu Dhabi", bbox=[24.25, 54.30, 24.55, 54.70]),
            TargetLocation(name="Ajman", emirate="Ajman", bbox=[25.36, 55.42, 25.45, 55.56]),
        ],
    ),
    scoring_rules=ScoringRules(
        category_points={
            "electronics_wholesaler": 30, "electronics_importer": 30, "laptop_distributor": 28,
            "computer_wholesaler": 28, "corporate_procurement": 25, "exporter": 22,
            "electronics_retailer": 20, "mobile_phone_shop": 18, "home_appliance_store": 15,
            "camera_retailer": 15, "gaming_shop": 15, "other": 5,
        },
        location_points={"Deira": 10, "Bur Dubai": 8, "Al Quoz": 8, "Business Bay": 6,
                         "Dubai": 8, "Sharjah": 6, "Abu Dhabi": 6, "Ajman": 4},
        brand_keywords=["apple", "samsung", "sony", "lg", "hp", "dell", "lenovo", "asus",
                        "acer", "canon", "nikon", "xiaomi", "huawei", "jbl", "bose"],
        product_keywords=["laptop", "smartphone", "tablet", "camera", "headphones", "television",
                          "console", "accessories", "smartwatch", "monitor"],
        exclude_keywords=["furniture", "scrap", "second hand", "second-hand", "used goods",
                          "junk", "auction"],
    ),
    catalog=Catalog(type="none"),
)


def create_client(db: Session, data: ClientCreate) -> Client:
    check_scoring_against_targeting(data.targeting, data.scoring_rules)
    check_brands(data.brands, data.targeting)
    if db.scalar(select(Client.id).where(Client.slug == data.slug)):
        raise ValueError(f"A client with slug '{data.slug}' already exists")
    c = Client(
        slug=data.slug, name=data.name, tagline=data.tagline, website=data.website,
        branding=data.branding.model_dump(mode="json"),
        messaging=data.messaging.model_dump(mode="json"),
        targeting=data.targeting.model_dump(mode="json"),
        scoring_rules=data.scoring_rules.model_dump(mode="json"),
        catalog=data.catalog.model_dump(mode="json"),
        brands=[b.model_dump(mode="json") for b in data.brands],
    )
    db.add(c)
    db.flush()
    return c


def seed_default_client(db: Session) -> Client | None:
    """Create the Demo Electronics profile on first run only."""
    if (db.scalar(select(func.count(Client.id))) or 0) > 0:
        return None
    c = create_client(db, DEFAULT_PROFILE)
    db.commit()
    return c


def upgrade_default_client(db: Session) -> bool:
    """Fill newly added default fields (OSM filters, map areas) on the Demo Electronics profile.

    Only empty fields are filled, so user edits are never overwritten.
    """
    c = db.scalar(select(Client).where(Client.slug == DEFAULT_PROFILE.slug))
    if not c:
        return False
    defaults = DEFAULT_PROFILE.targeting
    cat_defaults = {x.key: x.osm_filters for x in defaults.categories}
    loc_defaults = {x.name: x.bbox for x in defaults.locations}
    targeting = Targeting(**c.targeting)
    changed = False
    if targeting.general_category is None and defaults.general_category:
        targeting.general_category = defaults.general_category
        changed = True
    for cat in targeting.categories:
        if not cat.osm_filters and cat_defaults.get(cat.key):
            cat.osm_filters = cat_defaults[cat.key]
            changed = True
    for loc in targeting.locations:
        if loc.bbox is None and loc_defaults.get(loc.name):
            loc.bbox = loc_defaults[loc.name]
            changed = True
    branding = Branding(**c.branding)
    if branding.secondary_color.upper() == "#C0C0C0":  # old default -> brief's silver
        branding.secondary_color = DEFAULT_PROFILE.branding.secondary_color
        c.branding = branding.model_dump(mode="json")
        changed = True
    messaging = Messaging(**c.messaging)
    if not messaging.localized_templates:
        messaging.localized_templates = DEFAULT_PROFILE.messaging.localized_templates
        messaging.permission_request_template = DEFAULT_PERMISSION_EN
        c.messaging = messaging.model_dump(mode="json")
        changed = True
    hi = messaging.localized_templates.get(Language.HI)
    new_hi = DEFAULT_PROFILE.messaging.localized_templates[Language.HI]
    if hi:
        updated = False
        for kind, old_text in OLD_DEFAULT_HI.items():
            if getattr(hi, kind) == old_text:  # never edited by the user
                setattr(hi, kind, getattr(new_hi, kind))
                updated = True
        if updated:
            c.messaging = messaging.model_dump(mode="json")
            changed = True
    rules = ScoringRules(**c.scoring_rules)
    if not rules.exclude_keywords and DEFAULT_PROFILE.scoring_rules.exclude_keywords:
        rules.exclude_keywords = DEFAULT_PROFILE.scoring_rules.exclude_keywords
        c.scoring_rules = rules.model_dump(mode="json")
        changed = True
    if changed:
        c.targeting = targeting.model_dump(mode="json")
        db.commit()
    return changed


# ---------------------------------------------------------------- dependency

def get_current_client(
    x_client_id: int | None = Header(default=None, alias="X-Client-Id"),
    db: Session = Depends(get_db),
) -> Client:
    if x_client_id is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "X-Client-Id header is required")
    client = db.get(Client, x_client_id)
    if not client:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Client not found")
    if not client.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Client profile is deactivated")
    return client


def client_targeting(client: Client) -> Targeting:
    return Targeting(**client.targeting)
