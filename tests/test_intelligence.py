"""Phase 5: lead scoring, contact validation/enrichment, business analyst."""
import json
import time

import pytest
from conftest import make_business
from test_ai import fake_ollama
from test_discovery import make_fetcher

from app.database import SessionLocal
from app.models import BusinessContact
from app.routers.intelligence import get_ai_factory, get_fetcher_factory
from app.services.ai import OllamaClient


def _score(c, h, bid):
    r = c.post(f"/api/intelligence/businesses/{bid}/score", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def _factor(result, name):
    return next(f for f in result["breakdown"]["factors"] if f["factor"] == name)


# ---------------------------------------------------------------- lead qualifier

def test_score_breakdown_and_explanation(app_client, iz):
    b = make_business(app_client, iz)  # wholesaler, Deira, website, phone, WhatsApp, email
    s = _score(app_client, iz, b["id"])
    assert _factor(s, "category")["points"] == 30
    assert _factor(s, "location")["points"] == 10       # Deira, more specific than Dubai
    assert _factor(s, "has_whatsapp")["points"] == 10
    assert _factor(s, "verified_source")["points"] == 0
    assert s["score"] == 70 and s["temperature"] == "WARM"
    assert "+30 category: Electronics wholesaler" in s["explanation"]
    assert "Missing:" in s["explanation"] and "official source" in s["explanation"]
    assert s["lead_status"] == "QUALIFIED"
    lead = app_client.get(f"/api/businesses/{b['id']}", headers=iz).json()["lead"]
    assert lead["score"] == 70 and lead["temperature"] == "WARM"


def test_hot_lead_with_brands_products_and_verified(app_client, iz):
    b = make_business(app_client, iz, brands=["Samsung", "Apple", "Sony"],
                      product_categories=["Laptops", "Smartphones", "Headphones"])
    app_client.patch(f"/api/businesses/{b['id']}", headers=iz, json={"mark_verified": True})
    s = _score(app_client, iz, b["id"])
    assert _factor(s, "brand_match")["points"] == 15
    assert _factor(s, "product_match")["points"] == 15   # plurals match "laptop" etc.
    assert s["score"] == 100 and s["temperature"] == "HOT"
    assert "Capped at 100" in s["explanation"]


def test_partial_brand_match_scaled(app_client, iz):
    b = make_business(app_client, iz, brands=["Samsung"])
    assert _factor(_score(app_client, iz, b["id"]), "brand_match")["points"] == 9  # 60 % of 15


def test_no_contact_means_not_warm(app_client, iz):
    b = make_business(app_client, iz, contacts=[], brands=["Samsung", "Apple", "Sony"])
    s = _score(app_client, iz, b["id"])
    assert s["score"] == 39 and s["temperature"] == "COLD"
    assert "no way to contact" in s["explanation"]
    assert s["lead_status"] == "NEW"


def test_unknown_location_and_other_category(app_client, iz):
    b = make_business(app_client, iz, name="Fujairah Phones", category="other", website=None,
                      area="Dibba", emirate="Fujairah",
                      contacts=[{"contact_type": "phone", "value": "09 222 3333"}])
    s = _score(app_client, iz, b["id"])
    assert _factor(s, "location")["points"] == 0 and "not a target area" in s["explanation"]
    assert s["temperature"] == "COLD" and s["lead_status"] == "NEW"


def test_scoring_never_moves_status_backwards(app_client, iz):
    b = make_business(app_client, iz)
    app_client.patch(f"/api/leads/{b['lead']['id']}", headers=iz, json={"status": "SENT"})
    assert _score(app_client, iz, b["id"])["lead_status"] == "SENT"


def test_opted_out_not_scored(app_client, iz):
    b = make_business(app_client, iz)
    app_client.post(f"/api/businesses/{b['id']}/opt-out", headers=iz, json={})
    assert app_client.post(f"/api/intelligence/businesses/{b['id']}/score",
                           headers=iz).status_code == 409


def test_score_all_and_history(app_client, iz):
    a = make_business(app_client, iz)
    make_business(app_client, iz, name="Quiet Shop", website=None, contacts=[],
                  category="camera_retailer", area=None, emirate="Ajman")
    r = app_client.post("/api/intelligence/score-all", headers=iz, json={}).json()
    assert r["scored"] == 2 and r["WARM"] == 1 and r["COLD"] == 1 and r["qualified"] == 1
    again = app_client.post("/api/intelligence/score-all", headers=iz,
                            json={"only_unscored": True}).json()
    assert again["scored"] == 0 and again["skipped"] == 2
    _score(app_client, iz, a["id"])
    hist = app_client.get(f"/api/intelligence/businesses/{a['id']}/scores", headers=iz).json()
    assert len(hist) == 2 and hist[0]["scored_by"] == "rules-v1"
    stats = app_client.get("/api/stats", headers=iz).json()
    assert stats["leads_by_temperature"] == {"HOT": 0, "WARM": 1, "COLD": 1}
    assert stats["leads_unscored"] == 0


def test_client_specific_rules(app_client, exampleair):
    b = make_business(app_client, exampleair, name="Palm Grand Hotel", category="hotel",
                      website=None, area="Dubai Marina", emirate="Dubai",
                      contacts=[{"contact_type": "phone", "value": "04 777 8888"}])
    s = _score(app_client, exampleair, b["id"])
    assert _factor(s, "category")["points"] == 35 and "Hotel" in s["explanation"]


# ---------------------------------------------------------------- contact validation

def test_validate_contacts(app_client, iz):
    b = make_business(app_client, iz)
    with SessionLocal() as db:  # simulate a bad legacy value stored before validation existed
        db.add(BusinessContact(business_id=b["id"], contact_type="phone", value="12345",
                               normalized_value="12345"))
        db.commit()
    app_client.post("/api/suppression", headers=iz,
                    json={"channel": "all", "value": "04 222 3333", "reason": "asked"})
    r = app_client.post("/api/intelligence/validate-contacts", headers=iz).json()
    assert r["checked"] == 4 and r["valid"] == 3
    assert r["invalid"][0]["value"] == "12345"
    assert r["suppressed"][0]["value"] == "04 222 3333"
    assert r["unverified"] == 3
    assert "NOT treated as WhatsApp" in r["note"]


# ---------------------------------------------------------------- enrichment

@pytest.fixture()
def fake_sites(app_client):
    from app.main import app
    app.dependency_overrides[get_fetcher_factory] = lambda: (lambda: make_fetcher())
    yield
    app.dependency_overrides.pop(get_fetcher_factory, None)


def test_enrich_from_official_website(app_client, iz, fake_sites):
    b = make_business(app_client, iz, contacts=[{"contact_type": "phone", "value": "04 222 3333"}],
                      area=None, brands=None)
    r = app_client.post(f"/api/intelligence/businesses/{b['id']}/enrich", headers=iz)
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["status"] == "enriched"
    assert res["contacts_confirmed"] == 1          # existing landline found on the site
    assert res["contacts_added"] >= 3               # WhatsApp, sales@ email, mobile
    assert {"address", "brands"} <= set(res["fields_filled"])
    assert res["personal_emails_skipped"] == 1
    assert res["lead_status"] == "QUALIFIED" and res["temperature"] in ("WARM", "HOT")
    d = app_client.get(f"/api/businesses/{b['id']}", headers=iz).json()
    assert d["enriched_at"] and "Naif Road" in d["address"]
    assert all(c["verified_at"] for c in d["contacts"])
    assert all(c["source_url"].startswith("https://alnoor.example.com") for c in d["contacts"])
    assert _factor(_score(app_client, iz, b["id"]), "verified_source")["points"] == 10


def test_enrich_without_website_or_when_blocked(app_client, iz, fake_sites):
    no_site = make_business(app_client, iz, name="Offline Shop", website=None, contacts=[])
    r = app_client.post(f"/api/intelligence/businesses/{no_site['id']}/enrich", headers=iz).json()
    assert r["status"] == "no_website"
    blocked = make_business(app_client, iz, name="Private Co", website="https://intranet.example.com",
                            contacts=[])
    r = app_client.post(f"/api/intelligence/businesses/{blocked['id']}/enrich", headers=iz).json()
    assert r["status"] == "blocked"
    lead = app_client.get(f"/api/businesses/{blocked['id']}", headers=iz).json()["lead"]
    assert lead["status"] == "NEW"  # restored after the failed attempt


def _wait(c, h, job_id):
    for _ in range(300):
        job = c.get(f"/api/discovery/jobs/{job_id}", headers=h).json()
        if job["status"] in ("done", "failed"):
            return job
        time.sleep(0.05)
    raise AssertionError("job timeout")


def test_enrich_batch_job(app_client, iz, fake_sites):
    make_business(app_client, iz, contacts=[])
    make_business(app_client, iz, name="No Web", website=None, contacts=[])
    job = _wait(app_client, iz, app_client.post("/api/intelligence/enrich", headers=iz,
                                                json={"limit": 10}).json()["id"])
    assert job["status"] == "done", job
    assert job["result"]["targets"] == 1 and job["result"]["counts"]["enriched"] == 1
    job2 = _wait(app_client, iz, app_client.post("/api/intelligence/enrich", headers=iz,
                                                 json={}).json()["id"])
    assert job2["result"]["targets"] == 0  # already enriched; use force to re-check


# ---------------------------------------------------------------- business analyst

def _ai(reply: str):
    return lambda: (lambda: OllamaClient("http://localhost:11434",
                                         transport=fake_ollama(models=("qwen3:8b",), reply=reply)))


@pytest.fixture()
def set_ai(app_client):
    from app.main import app

    def install(factory):
        app.dependency_overrides[get_ai_factory] = factory
    yield install
    app.dependency_overrides.pop(get_ai_factory, None)


GOOD = json.dumps({"summary": "Al Noor Electronics Trading LLC is an electronics wholesaler in "
                              "Deira with published WhatsApp and email contacts.",
                   "wholesale_potential": "high",
                   "partnership_angle": "Offer a wholesale supply conversation.",
                   "evidence": ["category: Electronics wholesaler", "area: Deira"]})


def test_analyst_clean_output(app_client, iz, set_ai):
    b = make_business(app_client, iz)
    set_ai(_ai(GOOD))
    a = app_client.post(f"/api/intelligence/businesses/{b['id']}/analyze", headers=iz).json()
    assert a["wholesale_potential"] == "high" and a["needs_review"] is False
    assert a["generated_by"] == "qwen3:8b" and a["facts"]["name"] == b["name"]
    d = app_client.get(f"/api/businesses/{b['id']}", headers=iz).json()
    assert d["ai_summary"].startswith("Al Noor") and d["ai_analysis"]["evidence"]


def test_analyst_flags_invented_facts(app_client, iz, set_ai):
    b = make_business(app_client, iz, brands=["Samsung"])
    bad = json.dumps({"summary": "They sell Huawei laptops and have 500 employees.",
                      "wholesale_potential": "enormous", "evidence": []})
    set_ai(_ai(bad))
    a = app_client.post(f"/api/intelligence/businesses/{b['id']}/analyze", headers=iz).json()
    assert a["needs_review"] is True and a["wholesale_potential"] == "unknown"
    joined = " ".join(a["warnings"])
    assert "huawei" in joined and "'500'" in joined and "laptop" in joined
    logs = app_client.get("/api/logs/agents?agent=business_analyst", headers=iz).json()["items"]
    assert logs[0]["level"] == "warning"


def test_analyst_falls_back_without_ai(app_client, iz, set_ai):
    from test_ai import down_client
    b = make_business(app_client, iz, brands=["Samsung"])
    _score(app_client, iz, b["id"])
    set_ai(lambda: down_client)
    a = app_client.post(f"/api/intelligence/businesses/{b['id']}/analyze", headers=iz).json()
    assert a["generated_by"].startswith("rules") and a["needs_review"] is False
    assert "is an electronics wholesaler in Deira, Dubai" in a["summary"]
    assert "Samsung" in a["summary"] and a["wholesale_potential"] == "high"  # scored 79 = HOT


def test_analyze_batch_job(app_client, iz, set_ai):
    make_business(app_client, iz)
    make_business(app_client, iz, name="Cold Shop", website=None, contacts=[],
                  category="other", emirate="Ajman")
    app_client.post("/api/intelligence/score-all", headers=iz, json={})
    set_ai(_ai(GOOD))
    job = _wait(app_client, iz, app_client.post("/api/intelligence/analyze", headers=iz,
                                                json={"min_score": 40}).json()["id"])
    assert job["status"] == "done", job
    assert job["result"]["counts"]["analyzed"] == 1  # only the WARM lead


# ---------------------------------------------------------------- isolation + migration

def test_intelligence_is_client_scoped(app_client, iz, exampleair, set_ai, fake_sites):
    b = make_business(app_client, iz)
    for path in ["score", "enrich", "analyze"]:
        r = app_client.post(f"/api/intelligence/businesses/{b['id']}/{path}", headers=exampleair)
        assert r.status_code == 404, path
    assert app_client.get(f"/api/intelligence/businesses/{b['id']}/scores",
                          headers=exampleair).status_code == 404


def test_ensure_columns_adds_missing_column(app_client):
    from sqlalchemy import inspect, text

    from app.database import engine, ensure_columns
    with engine.begin() as conn:
        conn.execute(text('ALTER TABLE businesses DROP COLUMN "enriched_at"'))
    assert "enriched_at" not in {c["name"] for c in inspect(engine).get_columns("businesses")}
    assert ensure_columns() == ["businesses.enriched_at"]
    assert ensure_columns() == []


def test_poor_fit_keywords_penalised(app_client, iz):
    b = make_business(app_client, iz, name="Used Furniture Electronic Buyers In Dubai",
                      category="electronics_retailer", website=None)
    s = _score(app_client, iz, b["id"])
    assert _factor(s, "poor_fit")["points"] == -30 and "furniture" in s["explanation"]
    assert s["temperature"] == "COLD" and s["lead_status"] == "NEW"


def test_analyst_not_given_internal_score(app_client, iz, set_ai):
    b = make_business(app_client, iz)
    _score(app_client, iz, b["id"])
    set_ai(_ai(GOOD))
    a = app_client.post(f"/api/intelligence/businesses/{b['id']}/analyze", headers=iz).json()
    assert "lead_score" not in a["facts"] and "lead_temperature" not in a["facts"]
