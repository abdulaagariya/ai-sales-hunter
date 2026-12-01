"""Ready-made client profiles beyond the first client (Demo Electronics).

MULTIBRAND_PROFILE: a multi-brand UAE B2B seller of ExampleAir, ExampleSat and Acme ExampleFit products.
All brands start NOT authorised: authorisation wording must be entered by the user in
Settings > Brands before it can ever appear in a message.
"""
from __future__ import annotations

from .clients import (
    BrandProfile, Branding, Catalog, ClientCreate, LocalizedTemplates, Messaging, ScoringRules,
    TargetCategory, TargetLocation, Targeting,
)
from .default_templates import RECOMMENDED_TEMPLATES


def _cat(key, label, keywords, osm=None):
    return TargetCategory(key=key, label=label, keywords=keywords, osm_filters=osm or [])


CATEGORIES = [
    _cat("electronics_store", "Electronics store", ["electronics", "electronic store", "gadgets"], ["shop=electronics"]),
    _cat("appliance_store", "Home appliance store", ["home appliances", "appliances"], ["shop=appliance"]),
    _cat("mobile_shop", "Mobile phone shop", ["mobile phones", "smartphones", "mobile accessories"],
         ["shop=mobile_phone", "shop=telecommunication"]),
    _cat("salon", "Salon", ["salon", "hair", "beauty", "barber"], ["shop=hairdresser", "shop=beauty"]),
    _cat("spa", "Spa", ["spa", "massage", "wellness centre"], ["leisure=spa", "shop=massage"]),
    _cat("hotel", "Hotel", ["hotel", "resort", "hospitality"], ["tourism=hotel"]),
    _cat("serviced_apartment", "Serviced apartments", ["serviced apartments", "hotel apartments", "holiday homes"],
         ["tourism=apartment"]),
    _cat("office", "Office / company", ["office", "headquarters", "corporate office"], ["office=company"]),
    _cat("clinic", "Clinic", ["clinic", "medical centre", "dental", "dermatology"],
         ["amenity=clinic", "healthcare=clinic", "amenity=dentist"]),
    _cat("corporate_gifting", "Corporate gifting", ["corporate gifts", "gifting", "promotional gifts"], ["shop=gift"]),
    _cat("marine_yacht", "Marine & yacht dealer", ["yacht", "marine", "boat", "marina", "charter"],
         ["shop=boat", "leisure=marina"]),
    _cat("camping_outdoor", "Camping & outdoor store", ["camping", "outdoor", "adventure", "hiking", "off-road"],
         ["shop=outdoor"]),
    _cat("construction", "Construction company", ["construction", "contracting", "contractor", "civil engineering"],
         ["craft=builder"]),
    _cat("farm", "Farm", ["farm", "agriculture", "livestock", "dates", "nursery"], ["shop=farm"]),
    _cat("logistics", "Logistics company", ["logistics", "freight", "cargo", "shipping", "fleet"], ["office=logistics"]),
    _cat("sports_store", "Sports & fitness store", ["sports", "fitness equipment", "sportswear"], ["shop=sports"]),
    _cat("gym", "Gym / fitness centre", ["gym", "fitness", "crossfit", "personal training"], ["leisure=fitness_centre"]),
    _cat("pharmacy", "Pharmacy", ["pharmacy", "chemist", "drugstore"], ["amenity=pharmacy", "healthcare=pharmacy"]),
    _cat("corporate_wellness", "Corporate wellness", ["corporate wellness", "employee wellbeing", "wellness programme"]),
    _cat("other", "Other", []),
]

LOCATIONS = [
    TargetLocation(name="Dubai Marina", emirate="Dubai", bbox=[25.06, 55.12, 25.10, 55.16]),
    TargetLocation(name="Jumeirah", emirate="Dubai", bbox=[25.15, 55.20, 25.24, 55.27]),
    TargetLocation(name="Downtown Dubai", emirate="Dubai", bbox=[25.18, 55.26, 25.21, 55.29]),
    TargetLocation(name="Business Bay", emirate="Dubai", bbox=[25.17, 55.25, 25.20, 55.29]),
    TargetLocation(name="Al Quoz", emirate="Dubai", bbox=[25.11, 55.20, 25.17, 55.26]),
    TargetLocation(name="Deira", emirate="Dubai", bbox=[25.25, 55.29, 25.29, 55.34]),
    TargetLocation(name="Dubai", emirate="Dubai", bbox=[24.95, 55.05, 25.35, 55.45]),
    TargetLocation(name="Abu Dhabi", emirate="Abu Dhabi", bbox=[24.25, 54.30, 24.55, 54.70]),
    TargetLocation(name="Sharjah", emirate="Sharjah", bbox=[25.25, 55.36, 25.40, 55.55]),
    TargetLocation(name="Ajman", emirate="Ajman", bbox=[25.36, 55.42, 25.45, 55.56]),
    TargetLocation(name="Ras Al Khaimah", emirate="Ras Al Khaimah", bbox=[25.70, 55.90, 25.85, 56.05]),
]

BRANDS = [
    BrandProfile(
        key="exampleair", name="ExampleAir", priority="high",
        categories=["electronics_store", "appliance_store", "salon", "spa", "hotel", "serviced_apartment",
                    "office", "clinic", "corporate_gifting"],
        keywords=["hair", "salon", "beauty", "spa", "hotel", "hospitality", "luxury", "air purifier",
                  "vacuum", "cleaning", "guest rooms"]),
    BrandProfile(
        key="examplesat", name="ExampleSat", priority="high",
        categories=["electronics_store", "mobile_shop", "marine_yacht", "camping_outdoor", "construction",
                    "farm", "logistics"],
        keywords=["internet", "connectivity", "satellite", "yacht", "marine", "boat", "remote", "camping",
                  "off-road", "desert", "site", "fleet", "farm"]),
    BrandProfile(
        key="acme_examplefit", name="Acme ExampleFit", priority="normal",
        categories=["mobile_shop", "electronics_store", "sports_store", "gym", "pharmacy",
                    "corporate_wellness", "corporate_gifting"],
        keywords=["fitness", "wellness", "health", "smartwatch", "wearable", "sports", "gym", "running",
                  "activity tracker", "wellbeing"]),
]

_REC = RECOMMENDED_TEMPLATES

MULTIBRAND_PROFILE = ClientCreate(
    slug="multibrand-demo",
    name="Demo Multi-Brand Distribution",
    tagline="ExampleAir · ExampleSat · Acme ExampleFit",
    branding=Branding(primary_color="#3B82F6", secondary_color="#C9CED6", background_color="#0A0A0A"),
    messaging=Messaging(
        display_name="Demo Multi-Brand Distribution",
        sender_name="B2B Sales Team",
        proposal_tone="Professional, helpful and concise. Recommend one brand that clearly fits "
                      "the business. Never claim authorisation, partnership, prices, stock or "
                      "discounts unless approved in Settings > Brands.",
        value_proposition="UAE B2B supplier of ExampleAir, ExampleSat and Acme ExampleFit products for "
                          "businesses.",
        sales_intro_template=(
            "Hello {business_name} team, this is {sender_name} from {company_name}. We supply "
            "{brand} products to businesses in the UAE and believe they could suit your "
            "{category} business. {brand_statement}{also_brands}May we share more details? "
            "Reply STOP to opt out."),
        followup_template=_REC["en"]["followup"],
        permission_request_template=_REC["en"]["permission_request"],
        localized_templates={
            "ar": LocalizedTemplates(
                sales_intro=(
                    "مرحباً فريق {business_name}، معكم {sender_name} من {company_name}. نورّد منتجات "
                    "{brand} للشركات في الإمارات ونعتقد أنها قد تناسب نشاطكم. {brand_statement}{also_brands}"
                    "هل يمكننا مشاركتكم مزيداً من التفاصيل؟ للتوقف عن تلقي الرسائل، يُرجى الرد بكلمة STOP."),
                followup=_REC["ar"]["followup"], permission_request=_REC["ar"]["permission_request"]),
            "hi": LocalizedTemplates(
                sales_intro=(
                    "नमस्ते {business_name} टीम, यह {company_name} है। हम यूएई में व्यवसायों को {brand} "
                    "उत्पाद सप्लाई करते हैं, जो आपके व्यवसाय के लिए उपयोगी हो सकते हैं। {brand_statement}{also_brands}"
                    "क्या हम आपको और जानकारी भेज सकते हैं? संदेश न चाहें तो STOP लिखें।"),
                followup=_REC["hi"]["followup"], permission_request=_REC["hi"]["permission_request"]),
        },
    ),
    targeting=Targeting(categories=CATEGORIES, locations=LOCATIONS),
    scoring_rules=ScoringRules(
        category_points={"hotel": 30, "serviced_apartment": 25, "salon": 28, "spa": 25, "clinic": 22,
                         "marine_yacht": 30, "camping_outdoor": 24, "construction": 24, "farm": 20,
                         "logistics": 22, "gym": 26, "sports_store": 24, "pharmacy": 20,
                         "corporate_wellness": 24, "corporate_gifting": 24, "office": 18,
                         "electronics_store": 22, "appliance_store": 20, "mobile_shop": 20, "other": 5},
        location_points={"Dubai Marina": 10, "Jumeirah": 8, "Downtown Dubai": 8, "Business Bay": 8,
                         "Al Quoz": 6, "Deira": 6, "Dubai": 6, "Abu Dhabi": 8, "Sharjah": 5,
                         "Ajman": 4, "Ras Al Khaimah": 5},
        brand_keywords=["exampleair", "examplesat", "examplefit", "acme"],
        product_keywords=["hair dryer", "air purifier", "vacuum", "satellite internet", "smartwatch",
                          "fitness tracker", "wearable"],
        exclude_keywords=["scrap", "second hand", "second-hand", "used goods", "junk"],
        brand_fit_points=15,
    ),
    catalog=Catalog(type="none"),
    brands=BRANDS,
)


DEFAULT_PRIORITIES = {"exampleair": "high", "examplesat": "high", "acme_examplefit": "normal"}
_OLD_INTROS = {
    "en": ("Hello {business_name} team, this is {sender_name} from {company_name}. We supply "
           "{brand} products to businesses in the UAE and believe they could suit your "
           "{category} business. {brand_statement}May we share more details? Reply STOP to opt out."),
    "ar": ("مرحباً فريق {business_name}، معكم {sender_name} من {company_name}. نورّد منتجات "
           "{brand} للشركات في الإمارات ونعتقد أنها قد تناسب نشاطكم. {brand_statement}"
           "هل يمكننا مشاركتكم مزيداً من التفاصيل؟ للتوقف عن تلقي الرسائل، يُرجى الرد بكلمة STOP."),
    "hi": ("नमस्ते {business_name} टीम, यह {company_name} है। हम यूएई में व्यवसायों को {brand} "
           "उत्पाद सप्लाई करते हैं, जो आपके व्यवसाय के लिए उपयोगी हो सकते हैं। {brand_statement}"
           "क्या हम आपको और जानकारी भेज सकते हैं? संदेश न चाहें तो STOP लिखें।"),
}


def upgrade_multibrand_client(db) -> bool:
    """One-time upgrade of an existing multi-brand client: default brand priorities (only where
    never set) and the {also_brands} sentence in untouched default templates."""
    from sqlalchemy import select

    from ..models import Client
    from .clients import Messaging
    c = db.scalar(select(Client).where(Client.slug == MULTIBRAND_PROFILE.slug))
    if not c:
        return False
    changed = False
    brands = [dict(b) for b in (c.brands or [])]
    for b in brands:
        if "priority" not in b:
            b["priority"] = DEFAULT_PRIORITIES.get(b.get("key"), "normal")
            changed = True
    if changed:
        c.brands = brands
    m = Messaging(**c.messaging)
    new = MULTIBRAND_PROFILE.messaging
    templ_changed = False
    if m.sales_intro_template == _OLD_INTROS["en"]:
        m.sales_intro_template = new.sales_intro_template
        templ_changed = True
    for lang in ("ar", "hi"):
        loc = m.localized_templates.get(lang)
        if loc and loc.sales_intro == _OLD_INTROS[lang]:
            loc.sales_intro = new.localized_templates[lang].sales_intro
            templ_changed = True
    if templ_changed:
        c.messaging = m.model_dump(mode="json")
    if changed or templ_changed:
        db.commit()
    return changed or templ_changed


# ---------------------------------------------------------------- Demo Electronics priority brands
CATALOG_PRIORITY_BRANDS = {
    "exampleair": BrandProfile(
        key="exampleair", name="ExampleAir", priority="high",
        categories=["electronics_retailer", "home_appliance_store", "electronics_wholesaler",
                    "electronics_importer"],
        keywords=["exampleair", "hair", "vacuum", "air purifier", "home appliances", "personal care"]),
    "examplesat": BrandProfile(
        key="examplesat", name="ExampleSat", priority="high",
        categories=["electronics_retailer", "mobile_phone_shop", "computer_wholesaler",
                    "electronics_wholesaler", "corporate_procurement"],
        keywords=["examplesat", "internet", "satellite", "connectivity", "networking", "router"]),
}


def apply_catalog_priority_brands(db, client) -> list[str]:
    """Demo Electronics: if its product catalog contains ExampleAir or ExampleSat products, add those brands
    as high-priority brands (score bonus + recommended first). Existing brand settings are kept."""
    from sqlalchemy import func, select

    from ..models import Product
    from .clients import ScoringRules
    if client.slug != "demo-electronics":
        return []
    have = {b.get("key") for b in (client.brands or [])}
    added = []
    for key, profile in CATALOG_PRIORITY_BRANDS.items():
        if key in have:
            continue
        n = db.scalar(select(func.count()).select_from(Product).where(
            Product.client_id == client.id, func.lower(Product.brand) == key,
            Product.availability.is_distinct_from("not_listed"))) or 0
        if n:
            added.append(profile.model_dump(mode="json"))
    if added:
        client.brands = list(client.brands or []) + added
        rules = ScoringRules(**client.scoring_rules)
        if not have:
            # Single-brand electronics client: only the priority bonus, no general brand-fit points.
            rules.brand_fit_points = 0
            client.scoring_rules = rules.model_dump(mode="json")
        db.commit()
    return [a["name"] for a in added]
