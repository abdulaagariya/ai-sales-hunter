"""Brand priority (High / Normal / Low) for multi-brand clients and Demo Electronics."""
import time

import pytest
from conftest import make_business
import zlib

from test_multibrand import _draft, _set_brand, ai_reply, mb  # noqa: F401  (fixtures)
from test_multibrand import biz as _biz


def biz(c, h, name, category, **kw):
    """Each test business gets its own WhatsApp number (duplicate detection is per number)."""
    n = zlib.crc32(name.encode()) % 10000
    return _biz(c, h, name, category, contacts=[{"contact_type": "whatsapp", "value": f"050 222 {n:04d}"}], **kw)
from test_outreach import _grant, _setup_whatsapp


def _score(c, h, bid):
    return c.post(f"/api/intelligence/businesses/{bid}/score", headers=h).json()


def _factor(s, name):
    return next((f for f in s["breakdown"]["factors"] if f["factor"] == name), None)


# ---------------------------------------------------------------- settings

def test_default_priorities_and_change(app_client, mb):
    p = app_client.get(f"/api/clients/{mb['X-Client-Id']}", headers=mb).json()
    assert {b["key"]: b["priority"] for b in p["brands"]} == {
        "exampleair": "high", "examplesat": "high", "acme_examplefit": "normal"}
    assert _set_brand(app_client, mb, "acme_examplefit", priority="high").status_code == 200
    p = app_client.get(f"/api/clients/{mb['X-Client-Id']}", headers=mb).json()
    assert next(b for b in p["brands"] if b["key"] == "acme_examplefit")["priority"] == "high"
    assert _set_brand(app_client, mb, "exampleair", priority="urgent").status_code == 422


# ---------------------------------------------------------------- ranking

def test_high_priority_brand_recommended_first(app_client, mb):
    shop = biz(app_client, mb, "City Electronics", "electronics_store")   # fits all three
    fits = app_client.get(f"/api/businesses/{shop['id']}", headers=mb).json()["brand_fit"]
    assert [f["name"] for f in fits][:2] == ["ExampleAir", "ExampleSat"] and fits[-1]["name"] == "Acme ExampleFit"
    gifts = biz(app_client, mb, "Gulf Corporate Gifts", "corporate_gifting")  # ExampleAir (high) + ExampleFit (normal)
    assert app_client.get(f"/api/businesses/{gifts['id']}", headers=mb).json()["best_brand"] == "ExampleAir"
    _set_brand(app_client, mb, "exampleair", priority="low")
    assert app_client.get(f"/api/businesses/{gifts['id']}", headers=mb).json()["best_brand"] == "Acme ExampleFit"


def test_strong_fit_beats_priority_of_weak_fit(app_client, mb):
    # A gym is a target customer for ExampleFit only; "hotel" in the text is a weak ExampleAir signal.
    gym = biz(app_client, mb, "Hotel Fitness Club", "gym")
    assert app_client.get(f"/api/businesses/{gym['id']}", headers=mb).json()["best_brand"] == "Acme ExampleFit"


# ---------------------------------------------------------------- scoring

def test_priority_bonus_in_score_explanation(app_client, mb):
    yacht = biz(app_client, mb, "Marina Yacht Charters", "marine_yacht")
    s = _score(app_client, mb, yacht["id"])
    f = _factor(s, "brand_priority")
    assert f["points"] == 10 and f["detail"] == "good fit for ExampleSat (high-priority brand)"
    assert "+10 good fit for ExampleSat (high-priority brand)" in s["explanation"]
    assert 0 <= s["score"] <= 100

    gym = biz(app_client, mb, "Iron Gym JLT", "gym")
    g = _score(app_client, mb, gym["id"])
    assert _factor(g, "brand_priority")["points"] == 0
    assert s["score"] - g["score"] >= 10 - 4   # same contacts; category points differ slightly


def test_temperature_ranges_unchanged(app_client, mb):
    from app.services.clients import ScoringRules
    r = ScoringRules()
    assert (r.hot_threshold, r.warm_threshold) == (75, 40)


# ---------------------------------------------------------------- filter, badge, stats

def test_brand_filter_badge_and_stats(app_client, mb):
    ids = {}
    for name, cat in [("City Electronics", "electronics_store"), ("Marina Yacht Charters", "marine_yacht"),
                      ("Iron Gym JLT", "gym"), ("Gulf Corporate Gifts", "corporate_gifting")]:
        ids[name] = biz(app_client, mb, name, cat)["id"]
    app_client.post("/api/intelligence/score-all", headers=mb, json={})
    names = lambda q: sorted(i["name"] for i in app_client.get(f"/api/businesses?{q}", headers=mb).json()["items"])  # noqa: E731
    assert names("brand=exampleair") == ["City Electronics", "Gulf Corporate Gifts"]
    assert names("brand=examplesat") == ["City Electronics", "Marina Yacht Charters"]
    assert names("brand=acme_examplefit") == ["City Electronics", "Gulf Corporate Gifts", "Iron Gym JLT"]
    items = {i["name"]: i for i in app_client.get("/api/businesses", headers=mb).json()["items"]}
    assert items["Marina Yacht Charters"]["best_brand"] == "ExampleSat"
    assert items["Marina Yacht Charters"]["lead"]["best_brand"] == "examplesat"
    by = {b["name"]: b for b in app_client.get("/api/stats", headers=mb).json()["leads_by_brand"]}
    assert by["ExampleAir"]["recommended"] == 2 and by["ExampleAir"]["fits"] == 2 and by["ExampleAir"]["priority"] == "high"
    assert by["ExampleSat"]["recommended"] == 1 and by["Acme ExampleFit"]["recommended"] == 1
    assert by["Acme ExampleFit"]["fits"] == 3
    assert app_client.get("/api/businesses?brand=ExampleAir!", headers=mb).status_code == 422


# ---------------------------------------------------------------- proposals

def test_proposal_recommends_high_priority_and_mentions_others_briefly(app_client, mb):
    _setup_whatsapp(app_client, mb)
    gifts = biz(app_client, mb, "Gulf Corporate Gifts", "corporate_gifting")
    _grant(app_client, mb, gifts["id"])
    d = _draft(app_client, mb, gifts["id"]).json()
    assert d["brand"] == "exampleair" and d["also_brands"] == ["Acme ExampleFit"]
    assert "We supply ExampleAir products" in d["body"]
    assert "We can also supply Acme ExampleFit if useful." in d["body"]
    for word in ("price", "stock", "discount", "authoris"):
        assert word not in d["body"].lower()
    hi = _draft(app_client, mb, gifts["id"], language="hi").json()["body"]
    assert "Acme ExampleFit उत्पाद भी" in hi
    yacht = biz(app_client, mb, "Marina Yacht Charters", "marine_yacht")   # only ExampleSat fits
    _grant(app_client, mb, yacht["id"])
    y = _draft(app_client, mb, yacht["id"]).json()
    assert y["also_brands"] == [] and "also supply" not in y["body"]


def test_ai_prompt_priority_rules(app_client, mb, ai_reply):  # noqa: F811
    install, seen = ai_reply
    _setup_whatsapp(app_client, mb)
    gifts = biz(app_client, mb, "Gulf Corporate Gifts", "corporate_gifting")
    _grant(app_client, mb, gifts["id"])
    install("Hello Gulf Corporate Gifts team, Demo Multi-Brand Distribution supplies ExampleAir products for "
            "corporate gifts. We can also supply Acme ExampleFit.")
    d = _draft(app_client, mb, gifts["id"], mode="ai").json()
    prompt = seen[-1]["messages"][-1]["content"]
    assert "Recommend ExampleAir products to this business first" in prompt
    assert "at most one short sentence saying we can also supply Acme ExampleFit" in prompt
    assert "NOT an authorised or official ExampleAir dealer" in prompt
    assert d["warnings"] == []


# ---------------------------------------------------------------- business hunter

def test_hunter_preselects_high_priority_categories(app_client, iz, mb):
    o = app_client.get("/api/discovery/options", headers=mb).json()
    assert o["priority_brands"] == ["ExampleAir", "ExampleSat"]
    assert set(o["preselected_categories"]) == {
        "electronics_store", "appliance_store", "salon", "spa", "hotel", "serviced_apartment", "office",
        "clinic", "corporate_gifting", "mobile_shop", "marine_yacht", "camping_outdoor", "construction",
        "farm", "logistics"}
    assert "gym" not in o["preselected_categories"]
    assert app_client.get("/api/discovery/options", headers=iz).json()["preselected_categories"] is None


# ---------------------------------------------------------------- Demo Electronics via catalog

def test_demo_electronics_gets_priority_from_catalog(app_client, iz):
    from test_catalog import fake_store, store_product

    from app.main import app
    from app.routers.catalog import get_catalog_fetcher_factory
    cid = iz["X-Client-Id"]
    b = make_business(app_client, iz)                     # electronics wholesaler, Deira
    before = _score(app_client, iz, b["id"])
    assert before["score"] == 70 and _factor(before, "brand_priority") is None

    app_client.patch(f"/api/clients/{cid}", headers=iz, json={"catalog": {"type": "woocommerce", "url": "https://shop.example.com"}})
    products = [store_product(1, "ExampleAir HS08 Airwrap"), store_product(2, "ExampleSat Standard Kit", brand="ExampleSat"),
                store_product(3, "Apple AirPods Pro", brand="Apple")]
    app.dependency_overrides[get_catalog_fetcher_factory] = lambda: fake_store(products)
    try:
        job = app_client.post("/api/products/sync", headers=iz).json()
        for _ in range(200):
            j = app_client.get(f"/api/discovery/jobs/{job['id']}", headers=iz).json()
            if j["status"] in ("done", "failed"):
                break
            time.sleep(0.05)
    finally:
        app.dependency_overrides.pop(get_catalog_fetcher_factory, None)
    assert j["status"] == "done" and j["result"]["counts"]["priority_brands_added"] == ["ExampleAir", "ExampleSat"]
    prof = app_client.get(f"/api/clients/{cid}", headers=iz).json()
    assert [(x["name"], x["priority"]) for x in prof["brands"]] == [("ExampleAir", "high"), ("ExampleSat", "high")]
    assert prof["scoring_rules"]["brand_fit_points"] == 0

    after = _score(app_client, iz, b["id"])
    assert after["score"] == 80 and _factor(after, "brand_fit") is None
    assert "+10 good fit for ExampleAir (high-priority brand)" in after["explanation"]


def test_demo_electronics_without_those_brands_unchanged(app_client, iz):
    from app.database import SessionLocal
    from app.models import Client
    from app.services.client_profiles import apply_catalog_priority_brands
    with SessionLocal() as db:
        assert apply_catalog_priority_brands(db, db.get(Client, int(iz["X-Client-Id"]))) == []
    assert app_client.get(f"/api/clients/{iz['X-Client-Id']}", headers=iz).json()["brands"] == []


# ---------------------------------------------------------------- upgrade of the existing client

def test_upgrade_sets_default_priorities_once(app_client, mb):
    from app.database import SessionLocal
    from app.models import Client
    from app.services.client_profiles import _OLD_INTROS, upgrade_multibrand_client
    from app.services.clients import Messaging
    with SessionLocal() as db:
        c = db.get(Client, int(mb["X-Client-Id"]))
        c.brands = [{k: v for k, v in b.items() if k != "priority"} for b in c.brands]   # as created before
        m = Messaging(**c.messaging)
        m.sales_intro_template = _OLD_INTROS["en"]
        c.messaging = m.model_dump(mode="json")
        db.commit()
        assert upgrade_multibrand_client(db) is True
        c = db.get(Client, c.id)
        assert {b["key"]: b["priority"] for b in c.brands} == {"exampleair": "high", "examplesat": "high", "acme_examplefit": "normal"}
        assert "{also_brands}" in Messaging(**c.messaging).sales_intro_template
        c.brands = [{**b, "priority": "low"} if b["key"] == "exampleair" else b for b in c.brands]  # user change
        db.commit()
        assert upgrade_multibrand_client(db) is False                    # user choices kept
        assert next(b for b in db.get(Client, c.id).brands if b["key"] == "exampleair")["priority"] == "low"
