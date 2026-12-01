"""Phase 9: read-only product sync (WooCommerce Store API), CSV catalog, product intelligence."""
import json
import time

import httpx
import pytest
from conftest import make_business

from app.routers.catalog import get_catalog_fetcher_factory
from app.services import catalog as svc
from app.services.fetcher import SafeFetcher


def store_product(pid, name, price="1299", regular="1599", brand="ExampleAir", cats=None, **extra):
    return {
        "id": pid, "name": name, "sku": extra.pop("sku", ""),
        "permalink": f"https://shop.example.com/product/{pid}/",
        "prices": {"price": price, "regular_price": regular, "sale_price": price, "price_range": None,
                   "currency_code": extra.pop("currency", "AED"), "currency_minor_unit": extra.pop("minor", 0)},
        "is_in_stock": extra.pop("in_stock", True), "is_on_backorder": False,
        "on_sale": price != regular,
        "categories": cats or [
            {"id": 1, "name": "Best Deals", "slug": "best-deals", "link": "https://shop.example.com/product-category/best-deals/"},
            {"id": 2, "name": "Hair Care", "slug": "hair-care", "link": "https://shop.example.com/product-category/hair-care/"},
            {"id": 3, "name": "Styling Tools", "slug": "styling-tools",
             "link": "https://shop.example.com/product-category/hair-care/styling-tools/"}],
        "brands": [{"id": 9, "name": brand, "slug": brand.lower()}] if brand else [],
        "images": [{"src": f"https://shop.example.com/img/{pid}.jpg"}],
        "short_description": "<p>Smooth &amp; shiny <b>results</b>.</p>",
        **extra,
    }


CATALOG = [
    store_product(1, "ExampleAir HS08 Airwrap i.d.&#8482; Multi-Styler &#038; Dryer"),
    store_product(2, "Samsung Galaxy S25 Ultra 256GB", price="4199", regular="4199", brand="Samsung", sku="SM-S938B",
                  cats=[{"id": 4, "name": "Smartphones", "slug": "smartphones", "link": "https://shop.example.com/c/phones/smartphones/"}]),
    store_product(3, "Apple AirPods Pro", price="899", regular="899", brand="Apple", in_stock=False,
                  cats=[{"id": 5, "name": "Headphones", "slug": "headphones", "link": "https://shop.example.com/c/headphones/"}]),
]


def fake_store(products, per_page=2, robots="User-agent: *\nDisallow: /wp-admin/\n", seen=None, status=200):
    def handler(req):
        if seen is not None:
            seen.append((req.method, req.url.path, dict(req.url.params)))
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text=robots)
        if req.url.path != "/wp-json/wc/store/v1/products":
            return httpx.Response(404, text="not found")
        if status != 200:
            return httpx.Response(status, json={"code": "rest_no_route"})
        page = int(req.url.params.get("page", 1))
        chunk = products[(page - 1) * per_page: page * per_page]
        pages = max(1, -(-len(products) // per_page))
        return httpx.Response(200, json=chunk, headers={"x-wp-totalpages": str(pages), "x-wp-total": str(len(products))})
    return lambda: SafeFetcher(transport=httpx.MockTransport(handler), resolver=lambda h: ["93.184.216.34"],
                               min_delay=0, sleep=lambda s: None)


@pytest.fixture()
def store(app_client, iz):
    from app.main import app
    cid = iz["X-Client-Id"]
    app_client.patch(f"/api/clients/{cid}", headers=iz, json={"catalog": {"type": "woocommerce", "url": "https://shop.example.com"}})
    state = {"products": list(CATALOG), "seen": []}
    app.dependency_overrides[get_catalog_fetcher_factory] = lambda: fake_store(state["products"], seen=state["seen"])
    yield state
    app.dependency_overrides.pop(get_catalog_fetcher_factory, None)


def _sync(c, h):
    r = c.post("/api/products/sync", headers=h)
    assert r.status_code == 202, r.text
    for _ in range(300):
        job = c.get(f"/api/discovery/jobs/{r.json()['id']}", headers=h).json()
        if job["status"] in ("done", "failed"):
            return job
        time.sleep(0.05)
    raise AssertionError("sync timeout")


# ---------------------------------------------------------------- parsing

def test_parse_store_product():
    p = svc.parse_store_product(CATALOG[0])
    assert p["name"] == "ExampleAir HS08 Airwrap i.d.™ Multi-Styler & Dryer"
    assert str(p["price_aed"]) == "1299.00" and str(p["regular_price_aed"]) == "1599.00" and p["on_sale"]
    assert p["category"] == "Styling Tools"            # deepest, promo category ignored
    assert p["categories"] == ["Hair Care", "Styling Tools"]
    assert p["brand"] == "ExampleAir" and p["availability"] == "in_stock"
    assert (p["model"], p["model_source"]) == ("HS08", "name")
    assert p["description"] == "Smooth & shiny results ."
    s = svc.parse_store_product(CATALOG[1])
    assert s["sku"] == "SM-S938B" and s["regular_price_aed"] is None
    assert s["model"] is None  # "S25" / "256GB" are not model numbers; SKU is kept separately


@pytest.mark.parametrize("name,sku,model", [
    ("ASUS TUF A16 FA607NUG Gaming Laptop, 16in 144Hz", None, "FA607NUG"),
    ("Apple AirTag, Track & Locate, MX532", "SKU00010", "MX532"),
    ("Samsung Galaxy S25 Ultra 256GB (SM-S938B)", "", "SM-S938B"),
    ("Apple AirPods Max Type-C (2024)", "JP00005", None),
])
def test_model_from_name_not_store_sku(name, sku, model):
    assert svc.model_from(sku, name)[0] == model


def test_parse_minor_units_currency_and_ranges():
    cents = svc.parse_store_product(store_product(9, "X", price="129900", regular="129900", minor=2))
    assert str(cents["price_aed"]) == "1299.00"
    usd = svc.parse_store_product(store_product(9, "X", currency="USD"))
    assert usd["price_aed"] is None and "no conversion" in usd["price_note"]
    var = store_product(9, "Y")
    var["prices"]["price_range"] = {"min_amount": "999", "max_amount": "1499"}
    v = svc.parse_store_product(var)
    assert str(v["price_aed"]) == "999.00" and "Lowest price" in v["price_note"]
    assert svc.parse_store_product(CATALOG[2])["availability"] == "out_of_stock"


# ---------------------------------------------------------------- sync

def test_sync_is_read_only_paginated_and_upserts(app_client, iz, store):
    job = _sync(app_client, iz)
    assert job["status"] == "done", job
    assert job["result"]["counts"]["created"] == 3 and job["result"]["counts"]["pages"] == 2
    assert all(m == "GET" for m, _, _ in store["seen"])           # never writes to the shop
    assert {p for _, p, _ in store["seen"]} <= {"/robots.txt", "/wp-json/wc/store/v1/products"}
    page = app_client.get("/api/products?sort=price&order=desc", headers=iz).json()
    assert page["total"] == 3 and page["items"][0]["name"].startswith("Samsung")

    store["products"][0] = store_product(1, "ExampleAir HS08 Airwrap", price="1199")
    store["products"].pop(2)                                     # AirPods removed from the shop
    job = _sync(app_client, iz)
    c = job["result"]["counts"]
    assert c["created"] == 0 and c["updated"] == 1 and c["unchanged"] == 1 and c["not_listed"] == 1
    assert app_client.get("/api/products", headers=iz).json()["total"] == 2
    gone = app_client.get("/api/products?availability=not_listed", headers=iz).json()["items"]
    assert [g["name"] for g in gone] == ["Apple AirPods Pro"]
    s = app_client.get("/api/products/summary", headers=iz).json()
    assert s["listed"] == 2 and s["total"] == 3 and s["last_synced_at"]
    assert [b["name"] for b in s["brands"]] == ["ExampleAir", "Samsung"] or set(b["name"] for b in s["brands"]) == {"ExampleAir", "Samsung"}
    src = [x for x in app_client.get("/api/sources", headers=iz).json() if x["source_type"] == "woocommerce"]
    assert src and src[0]["records_found"] == 2
    logs = app_client.get("/api/logs/agents?agent=product_sync", headers=iz).json()["items"]
    assert logs[0]["action"] == "woocommerce_sync"


def test_sync_respects_robots_and_reports_non_woocommerce(app_client, iz):
    from app.main import app
    cid = iz["X-Client-Id"]
    app_client.patch(f"/api/clients/{cid}", headers=iz, json={"catalog": {"type": "woocommerce", "url": "https://shop.example.com"}})
    app.dependency_overrides[get_catalog_fetcher_factory] = lambda: fake_store(CATALOG, robots="User-agent: *\nDisallow: /wp-json/\n")
    try:
        job = _sync(app_client, iz)
        assert job["status"] == "failed" and "robots.txt" in job["error"]
        app.dependency_overrides[get_catalog_fetcher_factory] = lambda: fake_store(CATALOG, status=404)
        job = _sync(app_client, iz)
        assert job["status"] == "failed" and "No public WooCommerce Store API" in job["error"]
    finally:
        app.dependency_overrides.pop(get_catalog_fetcher_factory, None)
    assert app_client.get("/api/products", headers=iz).json()["total"] == 0


def test_sync_requires_woocommerce_catalog(app_client, exampleair):
    assert app_client.post("/api/products/sync", headers=exampleair).status_code == 422


# ---------------------------------------------------------------- CSV catalog

def test_csv_catalog_import(app_client, exampleair):
    csv = ("Product,Model,Brand,Category,Price (AED),URL,Stock\n"
           "ExampleAir V15 Detect,SV47,ExampleAir,Vacuums,\"2,999\",https://x.example.com/v15,In stock\n"
           "ExampleAir Supersonic,HD15,ExampleAir,Hair dryers,1799,javascript:alert(1),no\n"
           ",,,,,,\n")
    files = {"file": ("catalog.csv", csv.encode(), "text/csv")}
    r = app_client.post("/api/products/import-csv", headers=exampleair, files=files).json()
    assert r["counts"]["created"] == 2 and r["counts"]["error"] == 1
    items = {p["name"]: p for p in app_client.get("/api/products", headers=exampleair).json()["items"]}
    assert items["ExampleAir V15 Detect"]["price_aed"] == "2999.00" and items["ExampleAir V15 Detect"]["availability"] == "in_stock"
    assert items["ExampleAir Supersonic"]["product_url"] is None          # unsafe link dropped
    again = app_client.post("/api/products/import-csv", headers=exampleair, files=files).json()
    assert again["counts"]["created"] == 0 and again["counts"]["unchanged"] == 2
    assert app_client.post("/api/products/import-csv", headers=exampleair,
                           files={"file": ("c.csv", b"sku,price\n1,2", "text/csv")}).status_code == 422


# ---------------------------------------------------------------- intelligence

def test_product_matches_and_brands_to_scoring(app_client, iz, store):
    _sync(app_client, iz)
    b = make_business(app_client, iz, name="Galaxy Phones Deira", category="mobile_phone_shop",
                      brands=["Samsung"], product_categories=["Smartphones", "Accessories"])
    m = app_client.get(f"/api/products/matches/{b['id']}", headers=iz).json()
    assert m[0]["name"].startswith("Samsung Galaxy")
    assert any("Samsung" in r for r in m[0]["reasons"])
    cid = iz["X-Client-Id"]
    before = app_client.get(f"/api/clients/{cid}", headers=iz).json()["scoring_rules"]["brand_keywords"]
    added = app_client.post("/api/products/brands-to-scoring", headers=iz).json()["added"]
    after = app_client.get(f"/api/clients/{cid}", headers=iz).json()["scoring_rules"]["brand_keywords"]
    assert "ExampleAir" in added and "exampleair" in after and "samsung" in before and "Samsung" not in added
    assert app_client.post("/api/products/brands-to-scoring", headers=iz).json()["added"] == []


def test_catalog_is_client_scoped(app_client, iz, exampleair, store):
    _sync(app_client, iz)
    assert app_client.get("/api/products", headers=exampleair).json()["total"] == 0
    assert app_client.get("/api/products/summary", headers=exampleair).json()["total"] == 0
    b = make_business(app_client, iz)
    assert app_client.get(f"/api/products/matches/{b['id']}", headers=exampleair).status_code == 404


def test_ai_drafts_get_real_catalog_brands(app_client, iz, store):
    from test_ai import fake_ollama
    from test_outreach import _grant, _setup_whatsapp

    from app.main import app
    from app.routers.intelligence import get_ai_factory
    from app.services.ai import OllamaClient
    _sync(app_client, iz)
    _setup_whatsapp(app_client, iz)
    b = make_business(app_client, iz)
    _grant(app_client, iz, b["id"])
    seen = []
    app.dependency_overrides[get_ai_factory] = lambda: (lambda: OllamaClient(
        "http://localhost:11434", transport=fake_ollama(models=("qwen3:8b",), reply="Hello from Demo Electronics.", seen=seen)))
    try:
        app_client.post(f"/api/outreach/businesses/{b['id']}/drafts", headers=iz,
                        json={"channel": "whatsapp", "language": "en", "purpose": "wholesale_partnership", "mode": "ai"})
    finally:
        app.dependency_overrides.pop(get_ai_factory, None)
    user_msg = seen[0]["messages"][-1]["content"]
    assert "Brands in our current catalogue:" in user_msg and "ExampleAir" in user_msg
    assert "1299" not in json.dumps(seen[0])          # prices never sent to the AI


def test_matches_use_business_category_and_spread_brands(app_client, iz, store):
    many_apple = [store_product(100 + i, f"Apple Accessory {i}", brand="Apple",
                                cats=[{"id": 7, "name": "Accessories", "slug": "accessories",
                                       "link": "https://shop.example.com/c/accessories/"}]) for i in range(5)]
    store["products"] = list(CATALOG) + many_apple
    _sync(app_client, iz)
    b = make_business(app_client, iz, name="Star Mobiles", category="mobile_phone_shop",
                      brands=["Apple", "Samsung"], product_categories=None, website=None, contacts=[])
    m = app_client.get(f"/api/products/matches/{b['id']}", headers=iz).json()
    assert m[0]["name"].startswith("Samsung Galaxy")          # brand + "phone" category overlap
    assert any("phone" in r for r in m[0]["reasons"])
    # Spread across brands: no more than 2 per brand before other brands have been shown.
    assert [x["brand"] for x in m[:3]].count("Apple") <= 2
    assert {x["brand"] for x in m[:3]} == {"Samsung", "Apple"}


def test_phone_does_not_match_headphones():
    words = svc._words("Mobile phone shop")
    assert "phone" in words
    assert "phone" not in svc._words("Headphones & Speakers")
    assert "phone" in svc._words("Smartphones") and "phone" in svc._words("Smart Phones")
    assert "headphone" in svc._words("Earbuds")


def test_zero_price_is_not_shown_as_aed_0():
    p = svc.parse_store_product(store_product(50, "Apple MacBook Air (2025)", price="0", regular="0", in_stock=False))
    assert p["price_aed"] is None and p["price_note"] == "No price shown on the store"
    assert p["availability"] == "out_of_stock"
