"""Product Intelligence: read-only catalog sync (public WooCommerce Store API or CSV) and
matching of catalog products to businesses.

The WooCommerce sync uses only the public, unauthenticated Store API
(GET /wp-json/wc/store/v1/products) - the same information any shop visitor sees.
No credentials, no admin endpoints, no write requests. The production site is never modified.
"""
from __future__ import annotations

import csv
import html
import io
import re
from decimal import Decimal, InvalidOperation

from bs4 import BeautifulSoup
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import SessionLocal, utcnow
from ..enums import AgentName, LogLevel, SourceType
from ..models import Business, Client, Product
from .clients import Catalog, ScoringRules
from .fetcher import FetchFailed, SafeFetcher
from .logs import agent_log

STORE_API = "/wp-json/wc/store/v1/products"
PER_PAGE = 100
MAX_PAGES = 50
SOURCE_WOO = "woocommerce"
SOURCE_CSV = "csv"
# Merchandising categories that say nothing about what the product is.
PROMO_CATEGORY_SLUGS = {
    "best-deals", "new-arrival", "new-arrivals", "sale", "offers", "deals", "featured",
    "uncategorized", "clearance", "hot-deals", "trending", "best-sellers", "bestsellers",
}
_MODEL_TOKEN = re.compile(r"\b([A-Z]{1,5}(?:-[A-Z]{0,3})?\d{2,5}[A-Z0-9-]{0,6})\b")


class CatalogError(Exception):
    pass


def _text(value: str | None) -> str | None:
    if not value:
        return None
    plain = BeautifulSoup(html.unescape(value), "html.parser").get_text(" ")
    plain = " ".join(plain.split())
    return plain or None


def _money(raw, minor_unit: int) -> Decimal | None:
    if raw in (None, ""):
        return None
    try:
        return (Decimal(str(raw)) / (Decimal(10) ** minor_unit)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None


def model_from(sku: str | None, name: str) -> tuple[str | None, str | None]:
    """Manufacturer model from the product name (the most specific code-like token).

    Shop SKUs are often internal stock codes (e.g. 'SKU00010'), so they are kept in the
    `sku` field and not presented as the model.
    """
    tokens = [t for t in _MODEL_TOKEN.findall(name)
              if len(re.sub(r"[^A-Z0-9]", "", t)) >= 4  # 'S25', 'A16' are product lines
              and not re.fullmatch(r"\d+(GB|TB|MB|W|MP|HZ|MAH)", t, re.I)]
    if not tokens:
        return None, None
    best = max(tokens, key=lambda t: (len(re.sub(r"[^A-Z0-9]", "", t)), -name.find(t)))
    return best[:120], "name"


def main_category(categories: list[dict]) -> str | None:
    """Most specific non-promotional category (deepest link path)."""
    useful = [c for c in categories if c.get("slug") not in PROMO_CATEGORY_SLUGS]
    if not useful:
        return None
    best = max(useful, key=lambda c: (c.get("link") or "").rstrip("/").count("/"))
    return _text(best.get("name"))


def parse_store_product(p: dict) -> dict:
    """Map one WooCommerce Store API product to our Product fields."""
    name = _text(p.get("name")) or f"Product {p.get('id')}"
    prices = p.get("prices") or {}
    minor = int(prices.get("currency_minor_unit") or 0)
    currency = (prices.get("currency_code") or "").upper()
    price = regular = None
    note = None
    if currency == "AED":
        rng = prices.get("price_range")
        if rng:  # variable product: lowest variation price
            price = _money(rng.get("min_amount"), minor)
            note = "Lowest price of the available options"
        else:
            price = _money(prices.get("price"), minor)
            regular = _money(prices.get("regular_price"), minor)
        if price is not None and price <= 0:  # e.g. unavailable items listed at 0
            price, regular, note = None, None, "No price shown on the store"
    elif currency:
        note = f"Store currency is {currency}; price not stored (no conversion)"
    if p.get("is_on_backorder"):
        availability = "on_backorder"
    elif p.get("is_in_stock"):
        availability = "in_stock"
    elif p.get("is_in_stock") is False:
        availability = "out_of_stock"
    else:
        availability = None
    model, model_source = model_from(p.get("sku"), name)
    brands = [_text(b.get("name")) for b in p.get("brands") or [] if b.get("name")]
    cats = [_text(c.get("name")) for c in p.get("categories") or []
            if c.get("slug") not in PROMO_CATEGORY_SLUGS and c.get("name")]
    images = p.get("images") or []
    return {
        "external_id": str(p.get("id")), "name": name[:300], "sku": (p.get("sku") or None),
        "model": model, "model_source": model_source,
        "brand": brands[0][:120] if brands else None,
        "category": main_category(p.get("categories") or []),
        "categories": cats or None,
        "price_aed": price,
        "regular_price_aed": regular if regular and price and regular > price else None,
        "on_sale": bool(p.get("on_sale")) if currency == "AED" else None,
        "price_note": note,
        "product_url": p.get("permalink"),
        "image_url": images[0].get("src") if images else None,
        "availability": availability,
        "description": (_text(p.get("short_description")) or "")[:1000] or None,
    }


def _upsert(db: Session, client_id: int, source: str, data: dict, now) -> str:
    existing = db.scalar(select(Product).where(
        Product.client_id == client_id, Product.source == source,
        Product.external_id == data["external_id"]))
    if existing:
        changed = any(getattr(existing, k) != v for k, v in data.items())
        for k, v in data.items():
            setattr(existing, k, v)
        existing.last_synced_at = now
        return "updated" if changed else "unchanged"
    db.add(Product(client_id=client_id, source=source, last_synced_at=now, **data))
    return "created"


def sync_woocommerce(client_id: int, job=None, fetcher_factory=SafeFetcher) -> dict:
    with SessionLocal() as db:
        client = db.get(Client, client_id)
        catalog = Catalog(**client.catalog)
        if catalog.type != "woocommerce" or not catalog.url:
            raise CatalogError("This client's catalog is not set to a WooCommerce store URL")
        base = catalog.url.rstrip("/")
        now = utcnow()
        counts = {"created": 0, "updated": 0, "unchanged": 0, "not_listed": 0, "pages": 0}
        seen: set[str] = set()
        with fetcher_factory() as fetcher:
            total_pages = 1
            page = 1
            while page <= min(total_pages, MAX_PAGES):
                if job:
                    job.progress = f"Reading product page {page} of {total_pages}"
                try:
                    data, headers = fetcher.fetch_json(base + STORE_API,
                                                       {"per_page": PER_PAGE, "page": page})
                except FetchFailed as exc:
                    if page == 1 and "404" in str(exc):
                        raise CatalogError("No public WooCommerce Store API found at this URL "
                                           "(the shop may be disabled or not WooCommerce)") from exc
                    raise
                if not isinstance(data, list):
                    raise CatalogError("Unexpected response from the store")
                headers = {k.lower(): v for k, v in headers.items()}
                try:
                    total_pages = int(headers.get("x-wp-totalpages") or 1)
                except ValueError:
                    total_pages = 1
                for item in data:
                    parsed = parse_store_product(item)
                    seen.add(parsed["external_id"])
                    counts[_upsert(db, client_id, SOURCE_WOO, parsed, now)] += 1
                counts["pages"] += 1
                db.commit()
                if not data:
                    break
                page += 1
        for gone in db.scalars(select(Product).where(
                Product.client_id == client_id, Product.source == SOURCE_WOO)):
            if gone.external_id not in seen and gone.availability != "not_listed":
                gone.availability = "not_listed"
                counts["not_listed"] += 1
        from .discovery import get_or_create_source
        src = get_or_create_source(db, client, SourceType.WOOCOMMERCE, f"Catalog: {base}",
                                   url=base, terms_notes="Public WooCommerce Store API, read-only")
        src.last_run_at = now
        src.robots_allowed = True
        src.records_found = len(seen)
        total = len(seen)
        from .client_profiles import apply_catalog_priority_brands
        priority_added = apply_catalog_priority_brands(db, client)
        if priority_added:
            counts["priority_brands_added"] = priority_added
        agent_log(db, client_id, AgentName.PRODUCT_SYNC, "woocommerce_sync",
                  f"Synced {total} products from {base}: {counts['created']} new, "
                  f"{counts['updated']} updated, {counts['not_listed']} no longer listed",
                  details=counts)
        db.commit()
        return {"counts": counts, "products": total, "store": base}


def log_sync_failure(client_id: int, error: str) -> None:
    with SessionLocal() as db:
        agent_log(db, client_id, AgentName.PRODUCT_SYNC, "sync_failed", error, LogLevel.ERROR)
        db.commit()


# ---------------------------------------------------------------- CSV catalog

CSV_ALIASES = {
    "name": ["name", "product", "product_name", "title"],
    "model": ["model", "model_number"],
    "sku": ["sku", "code", "item_code"],
    "brand": ["brand", "manufacturer"],
    "category": ["category", "type"],
    "price_aed": ["price_aed", "price", "price (aed)", "aed"],
    "product_url": ["product_url", "url", "link"],
    "image_url": ["image_url", "image"],
    "availability": ["availability", "stock", "stock_status"],
}
AVAILABILITY_VALUES = {"in stock": "in_stock", "in_stock": "in_stock", "yes": "in_stock",
                       "out of stock": "out_of_stock", "out_of_stock": "out_of_stock", "no": "out_of_stock",
                       "backorder": "on_backorder", "on_backorder": "on_backorder"}


def import_catalog_csv(db: Session, client: Client, raw: bytes) -> dict:
    if len(raw) > 5 * 1024 * 1024:
        raise CatalogError("File is larger than 5 MB")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    mapping = {}
    for h in reader.fieldnames or []:
        for field, aliases in CSV_ALIASES.items():
            if (h or "").strip().lower() in aliases and field not in mapping.values():
                mapping[h] = field
    if "name" not in mapping.values():
        raise CatalogError("A 'name' (or 'product') column is required")
    now = utcnow()
    counts = {"created": 0, "updated": 0, "unchanged": 0, "error": 0}
    errors = []
    for i, row in enumerate(reader, start=2):
        if i > 10001:
            break
        r = {mapping[k]: (v or "").strip() for k, v in row.items() if k in mapping}
        if not r.get("name"):
            counts["error"] += 1
            errors.append(f"Row {i}: missing name")
            continue
        price = None
        if r.get("price_aed"):
            try:
                price = Decimal(re.sub(r"[^\d.]", "", r["price_aed"])).quantize(Decimal("0.01"))
            except InvalidOperation:
                errors.append(f"Row {i}: price '{r['price_aed']}' ignored")
        url = r.get("product_url") or None
        if url and not url.lower().startswith(("http://", "https://")):
            url = None
        key = r.get("sku") or r.get("model") or r["name"]
        data = {
            "external_id": key[:64], "name": r["name"][:300], "sku": r.get("sku") or None,
            "model": r.get("model") or r.get("sku") or None,
            "model_source": "csv" if (r.get("model") or r.get("sku")) else None,
            "brand": r.get("brand") or None, "category": r.get("category") or None,
            "categories": [r["category"]] if r.get("category") else None,
            "price_aed": price, "regular_price_aed": None, "on_sale": None, "price_note": None,
            "product_url": url, "image_url": r.get("image_url") or None,
            "availability": AVAILABILITY_VALUES.get((r.get("availability") or "").lower()),
            "description": None,
        }
        counts[_upsert(db, client.id, SOURCE_CSV, data, now)] += 1
    agent_log(db, client.id, AgentName.PRODUCT_SYNC, "csv_import",
              f"Catalog CSV: {counts['created']} new, {counts['updated']} updated, "
              f"{counts['error']} errors", details=counts)
    db.commit()
    return {"counts": counts, "errors": errors[:50]}


# ---------------------------------------------------------------- intelligence

def catalog_summary(db: Session, client_id: int) -> dict:
    base = select(Product).where(Product.client_id == client_id)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    listed = base.where(Product.availability.is_distinct_from("not_listed"))
    brands = db.execute(select(Product.brand, func.count()).where(
        Product.client_id == client_id, Product.brand.is_not(None),
        Product.availability.is_distinct_from("not_listed"))
        .group_by(Product.brand).order_by(func.count().desc())).all()
    cats = db.execute(select(Product.category, func.count()).where(
        Product.client_id == client_id, Product.category.is_not(None),
        Product.availability.is_distinct_from("not_listed"))
        .group_by(Product.category).order_by(func.count().desc())).all()
    avail = dict(db.execute(select(Product.availability, func.count()).where(
        Product.client_id == client_id).group_by(Product.availability)).all())
    last = db.scalar(select(func.max(Product.last_synced_at)).where(Product.client_id == client_id))
    return {
        "total": total,
        "listed": db.scalar(select(func.count()).select_from(listed.subquery())) or 0,
        "brands": [{"name": b, "count": n} for b, n in brands],
        "categories": [{"name": c, "count": n} for c, n in cats],
        "availability": {str(k): v for k, v in avail.items()},
        "last_synced_at": last.isoformat(timespec="seconds") if last else None,
    }


def catalog_brands(db: Session, client_id: int, limit: int = 12) -> list[str]:
    rows = db.execute(select(Product.brand, func.count()).where(
        Product.client_id == client_id, Product.brand.is_not(None),
        Product.availability.is_distinct_from("not_listed"))
        .group_by(Product.brand).order_by(func.count().desc()).limit(limit)).all()
    return [b for b, _ in rows]


SYNONYMS = {
    "smartphone": "phone", "mobile": "phone", "cellphone": "phone", "iphone": "phone",
    "notebook": "laptop", "macbook": "laptop", "computer": "laptop", "pc": "laptop",
    "earphone": "headphone", "earbud": "headphone", "headset": "headphone", "airpod": "headphone",
    "console": "gaming", "playstation": "gaming", "xbox": "gaming", "game": "gaming",
    "tv": "television", "photo": "camera", "photography": "camera",
}


_STOPWORDS = {"and", "the", "for", "with", "of", "to", "in", "on", "at", "by", "or", "an",
              "our", "we", "you", "your", "all", "more", "new", "best", "top", "uae", "dubai"}


def _words(*values) -> set[str]:
    text = " ".join(v for v in values if v).lower()
    words = set()
    for w in re.findall(r"[a-z][a-z0-9]{1,}", text):
        if w in _STOPWORDS:
            continue
        w = w[:-1] if w.endswith("s") and len(w) > 3 else w
        words.add(SYNONYMS.get(w, w))
    return words


def product_matches(db: Session, biz: Business, limit: int = 8) -> list[dict]:
    """Catalog products that fit what the business sells (brand overlap counts most)."""
    products = db.scalars(select(Product).where(
        Product.client_id == biz.client_id,
        Product.availability.is_distinct_from("not_listed"))).all()
    if not products:
        return []
    from .clients import client_targeting
    client = db.get(Client, biz.client_id)
    label = next((c.label for c in client_targeting(client).categories if c.key == biz.category), "")
    biz_brands = {b.lower() for b in (biz.brands or [])}
    biz_words = _words(" ".join(biz.product_categories or []), biz.description, biz.name, label)
    biz_words -= {"shop", "store", "retailer", "wholesaler", "trading", "distributor", "llc",
                  "electronic", "other", "company", "group"}
    scored = []
    for p in products:
        reasons, score = [], 0
        if p.brand and p.brand.lower() in biz_brands:
            score += 3
            reasons.append(f"they mention {p.brand}")
        # Whole words only ('phone' must not match 'headphone'), plus true synonyms.
        overlap = biz_words & _words(p.category, " ".join(p.categories or []))
        if overlap:
            score += len(overlap)
            reasons.append("similar products: " + ", ".join(sorted(overlap)[:3]))
        if score:
            if p.availability == "in_stock":
                score += 0.5
            scored.append((score, p, reasons))
    scored.sort(key=lambda x: (-x[0], x[1].name))
    # Spread suggestions across brands: at most 2 per brand unless there are no others.
    picked, per_brand, rest = [], {}, []
    for item in scored:
        brand = (item[1].brand or "").lower()
        if per_brand.get(brand, 0) < 2:
            picked.append(item)
            per_brand[brand] = per_brand.get(brand, 0) + 1
        else:
            rest.append(item)
    picked = (picked + rest)[:limit]  # keep the spread order (no re-sort)
    return [{"id": p.id, "name": p.name, "brand": p.brand, "category": p.category,
             "price_aed": float(p.price_aed) if p.price_aed is not None else None,
             "availability": p.availability, "product_url": p.product_url,
             "image_url": p.image_url, "reasons": reasons}
            for _, p, reasons in picked]


def add_catalog_brands_to_scoring(db: Session, client: Client) -> list[str]:
    rules = ScoringRules(**client.scoring_rules)
    existing = {b.lower() for b in rules.brand_keywords}
    room = 100 - len(rules.brand_keywords)  # ScoringRules allows up to 100 keywords
    added = [b for b in catalog_brands(db, client.id, limit=40) if b.lower() not in existing][:room]
    if added:
        rules.brand_keywords = rules.brand_keywords + [b.lower() for b in added]
        client.scoring_rules = rules.model_dump(mode="json")
    return added

