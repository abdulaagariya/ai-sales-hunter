"""Part 3: multi-brand client (ExampleAir, ExampleSat, Acme ExampleFit) - brand fit, scoring,
brand-aware proposals, per-brand authorised-dealer settings, data separation."""
import copy

import pytest
from conftest import make_business
from test_ai import fake_ollama
from test_outreach import _grant, _setup_whatsapp

from app.routers.intelligence import get_ai_factory
from app.services.ai import OllamaClient
from app.services.client_profiles import MULTIBRAND_PROFILE

DEALER = "We are an authorised ExampleSat reseller in the UAE."


@pytest.fixture()
def mb(app_client, auth):
    r = app_client.post("/api/clients", headers=auth, json=MULTIBRAND_PROFILE.model_dump(mode="json"))
    assert r.status_code == 201, r.text
    return {**auth, "X-Client-Id": str(r.json()["id"])}


def biz(c, h, name, category, **kw):
    return make_business(c, h, name=name, category=category, website=kw.pop("website", None),
                         emirate=kw.pop("emirate", "Dubai"), area=kw.pop("area", "Dubai Marina"),
                         contacts=kw.pop("contacts", [{"contact_type": "whatsapp", "value": "050 123 9876"}]),
                         **kw)


def _set_brand(c, h, key, **changes):
    cid = h["X-Client-Id"]
    brands = c.get(f"/api/clients/{cid}", headers=h).json()["brands"]
    for b in brands:
        if b["key"] == key:
            b.update(changes)
    return c.patch(f"/api/clients/{cid}", headers=h, json={"brands": brands})


# ---------------------------------------------------------------- profile

def test_profile_brands_and_validation(app_client, auth, mb):
    p = app_client.get(f"/api/clients/{mb['X-Client-Id']}", headers=auth).json()
    assert [b["name"] for b in p["brands"]] == ["ExampleAir", "ExampleSat", "Acme ExampleFit"]
    assert all(b["authorized_dealer"] is False and b["dealer_statement"] is None for b in p["brands"])
    assert "marine_yacht" in next(b for b in p["brands"] if b["key"] == "examplesat")["categories"]

    r = _set_brand(app_client, mb, "examplesat", authorized_dealer=True, dealer_statement="")
    assert r.status_code == 422 and "authorised-dealer wording" in r.text
    r = _set_brand(app_client, mb, "exampleair", categories=["spaceships"])
    assert r.status_code == 422 and "unknown categories" in r.text
    bad = copy.deepcopy(MULTIBRAND_PROFILE.model_dump(mode="json"))
    bad["slug"] = "dup-brands"
    bad["brands"][1]["key"] = "exampleair"
    assert app_client.post("/api/clients", headers=auth, json=bad).status_code == 422


# ---------------------------------------------------------------- brand fit + scoring

@pytest.mark.parametrize("name,category,extra,expected", [
    ("Marina Yacht Charters", "marine_yacht", {}, "ExampleSat"),
    ("Glow Beauty Salon", "salon", {}, "ExampleAir"),
    ("Iron Gym JLT", "gym", {}, "Acme ExampleFit"),
    ("Desert Camping Gear", "camping_outdoor", {"description": "Off-road and camping equipment"}, "ExampleSat"),
    ("Life Pharmacy Marina", "pharmacy", {}, "Acme ExampleFit"),
    ("Tech Hub Electronics", "electronics_store", {"brands": ["ExampleAir"]}, "ExampleAir"),
])
def test_best_brand_per_business(app_client, mb, name, category, extra, expected):
    b = biz(app_client, mb, name, category, **extra)
    d = app_client.get(f"/api/businesses/{b['id']}", headers=mb).json()
    assert d["best_brand"] == expected, d["brand_fit"]
    assert d["brand_fit"][0]["reasons"]
    listed = app_client.get("/api/businesses", headers=mb).json()["items"][0]
    assert listed["best_brand"] == expected


def test_electronics_store_fits_several_brands(app_client, mb):
    b = biz(app_client, mb, "City Electronics", "electronics_store")
    fits = app_client.get(f"/api/businesses/{b['id']}", headers=mb).json()["brand_fit"]
    assert {f["name"] for f in fits} == {"ExampleAir", "ExampleSat", "Acme ExampleFit"}


def test_no_fit_for_other(app_client, mb):
    b = biz(app_client, mb, "Random Trading", "other")
    d = app_client.get(f"/api/businesses/{b['id']}", headers=mb).json()
    assert d["brand_fit"] == [] and d["best_brand"] is None


def test_scoring_brand_fit_factor_only_for_multibrand(app_client, iz, mb):
    b = biz(app_client, mb, "Marina Yacht Charters", "marine_yacht")
    s = app_client.post(f"/api/intelligence/businesses/{b['id']}/score", headers=mb).json()
    f = next(x for x in s["breakdown"]["factors"] if x["factor"] == "brand_fit")
    assert f["points"] == 15 and "ExampleSat" in f["detail"]
    assert s["breakdown"]["brand_fit"][0]["name"] == "ExampleSat"
    other = make_business(app_client, iz)
    s2 = app_client.post(f"/api/intelligence/businesses/{other['id']}/score", headers=iz).json()
    assert not [x for x in s2["breakdown"]["factors"] if x["factor"] == "brand_fit"]
    assert s2["score"] == 70  # Demo Electronics scoring unchanged


# ---------------------------------------------------------------- proposals

def _draft(c, h, bid, **kw):
    return c.post(f"/api/outreach/businesses/{bid}/drafts", headers=h, json={
        "channel": "whatsapp", "language": "en", "purpose": "wholesale_partnership", "mode": "template", **kw})


def test_proposal_recommends_best_brand_without_claims(app_client, mb):
    _setup_whatsapp(app_client, mb)
    b = biz(app_client, mb, "Marina Yacht Charters", "marine_yacht")
    _grant(app_client, mb, b["id"])
    d = _draft(app_client, mb, b["id"]).json()
    assert d["brand"] == "examplesat" and d["brand_name"] == "ExampleSat"
    assert "We supply ExampleSat products" in d["body"] and "marine & yacht dealer business" in d["body"]
    assert "authoris" not in d["body"].lower() and "{" not in d["body"] and "  " not in d["body"]
    dy = _draft(app_client, mb, b["id"], brand="exampleair").json()
    assert "We supply ExampleAir products" in dy["body"]
    assert _draft(app_client, mb, b["id"], brand="sony").status_code == 422
    for lang, word in (("ar", "ExampleSat"), ("hi", "ExampleSat")):
        assert word in _draft(app_client, mb, b["id"], language=lang).json()["body"]


def test_authorised_statement_only_when_set(app_client, mb):
    _setup_whatsapp(app_client, mb)
    b = biz(app_client, mb, "Marina Yacht Charters", "marine_yacht")
    _grant(app_client, mb, b["id"])
    assert _set_brand(app_client, mb, "examplesat", authorized_dealer=True, dealer_statement=DEALER).status_code == 200
    d = _draft(app_client, mb, b["id"]).json()
    assert DEALER in d["body"]
    dy = _draft(app_client, mb, b["id"], brand="exampleair").json()       # ExampleAir still not authorised
    assert "authoris" not in dy["body"].lower()


@pytest.fixture()
def ai_reply(app_client):
    from app.main import app
    seen = []

    def install(reply):
        app.dependency_overrides[get_ai_factory] = lambda: (lambda: OllamaClient(
            "http://localhost:11434", transport=fake_ollama(models=("qwen3:8b",), reply=reply, seen=seen)))
    yield install, seen
    app.dependency_overrides.pop(get_ai_factory, None)


def test_ai_draft_brand_rules_and_checks(app_client, mb, ai_reply):
    install, seen = ai_reply
    _setup_whatsapp(app_client, mb)
    b = biz(app_client, mb, "Marina Yacht Charters", "marine_yacht")
    _grant(app_client, mb, b["id"])

    install("Hello Marina Yacht Charters team, we are the authorised ExampleSat dealer for "
            "Demo Multi-Brand Distribution. Interested?")
    d = _draft(app_client, mb, b["id"], mode="ai").json()
    prompt = seen[-1]["messages"][-1]["content"]
    assert "Recommend ExampleSat products" in prompt and "NOT an authorised or official ExampleSat dealer" in prompt
    assert any("authorisation" in w for w in d["warnings"])           # invented claim flagged

    _set_brand(app_client, mb, "examplesat", authorized_dealer=True, dealer_statement=DEALER,
               approved_claims="Installation support is available on request.")
    install(f"Hello Marina Yacht Charters team from Demo Multi-Brand Distribution. {DEALER} "
            "Installation support is available on request. Interested?")
    d = _draft(app_client, mb, b["id"], mode="ai").json()
    prompt = seen[-1]["messages"][-1]["content"]
    assert DEALER in prompt and "Installation support is available on request." in prompt
    assert not any("authorisation" in w for w in d["warnings"]), d["warnings"]
    assert not any("brand 'examplesat'" in w.lower() for w in d["warnings"])  # own brand is fine


# ---------------------------------------------------------------- separation

def test_multibrand_data_separate_from_demo_electronics(app_client, iz, mb):
    b = biz(app_client, mb, "Marina Yacht Charters", "marine_yacht")
    assert app_client.get("/api/businesses", headers=iz).json()["total"] == 0
    assert app_client.get(f"/api/businesses/{b['id']}", headers=iz).status_code == 404
    izp = app_client.get(f"/api/clients/{iz['X-Client-Id']}", headers=iz).json()
    assert izp["brands"] == []
    r = app_client.post("/api/businesses", headers=iz, json={"name": "Yacht Co", "category": "marine_yacht"})
    assert r.status_code == 422   # Demo Electronics has no such category


def test_own_brand_keywords_not_flagged(app_client, mb, ai_reply):
    install, seen = ai_reply
    _setup_whatsapp(app_client, mb)
    b = biz(app_client, mb, "Iron Gym JLT", "gym")
    _grant(app_client, mb, b["id"])
    install("Hello Iron Gym JLT team, Demo Multi-Brand Distribution supplies Acme ExampleFit devices for gyms. "
            "May we share details?")
    d = _draft(app_client, mb, b["id"], mode="ai").json()
    assert d["warnings"] == [], d["warnings"]
    system = seen[-1]["messages"][0]["content"]
    assert "Never write placeholders such as [Name]" in system
