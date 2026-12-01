"""Shared fixtures. Every test runs against a fresh temporary SQLite database."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

# Must be set before the app (and its engine) is imported.
_TMP = Path(tempfile.mkdtemp(prefix="iz-tests-"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP / 'test.db').as_posix()}"
os.environ["BACKUP_DIR"] = str(_TMP / "backups")
os.environ["UPLOADS_DIR"] = str(_TMP / "uploads")
os.environ["SECRET_KEY"] = "test-secret-key-not-used-in-production-0123456789"

# Arabic/Hindi output must not crash on Windows consoles using a legacy code page.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

ADMIN = {"username": "admin", "password": "Unit-Test-Pass-42"}


@pytest.fixture()
def app_client():
    from fastapi.testclient import TestClient

    from app.database import Base, engine
    from app.main import app
    from app.security import login_throttle
    from app.services.discovery import jobs

    Base.metadata.drop_all(engine)
    login_throttle.clear()
    jobs.clear()
    with TestClient(app) as c:  # lifespan creates tables and seeds Demo Electronics
        yield c


@pytest.fixture()
def token(app_client) -> str:
    r = app_client.post("/api/auth/setup", json=ADMIN)
    assert r.status_code == 201, r.text
    return r.json()["access_token"]


@pytest.fixture()
def auth(token) -> dict:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def iz(app_client, auth) -> dict:
    """Headers for the seeded Demo Electronics client."""
    clients = app_client.get("/api/clients", headers=auth).json()
    iz = next(c for c in clients if c["slug"] == "demo-electronics")
    return {**auth, "X-Client-Id": str(iz["id"])}


EXAMPLEAIR_PROFILE = {
    "slug": "exampleair-b2b-test",
    "name": "ExampleAir B2B Partner (test)",
    "website": "https://example.com",
    "branding": {"primary_color": "#7C3AED", "secondary_color": "#E5E7EB",
                 "background_color": "#111111"},
    "messaging": {
        "display_name": "ExampleAir B2B Partner",
        "sender_name": "Corporate Sales",
        "proposal_tone": "Premium, polished and consultative.",
        "sales_intro_template": "Hello {business_name}, {sender_name} from {company_name} here. "
                                "May we share how our products could suit your premises?",
        "followup_template": "Hello {business_name}, a short follow-up from {company_name}. "
                             "Reply STOP to opt out.",
    },
    "targeting": {
        "categories": [
            {"key": "hotel", "label": "Hotel", "keywords": ["hotel", "resort"]},
            {"key": "salon", "label": "Salon", "keywords": ["salon", "spa"]},
            {"key": "office", "label": "Office"},
            {"key": "clinic", "label": "Clinic"},
            {"key": "mall", "label": "Mall"},
            {"key": "corporate_gifting", "label": "Corporate gifting"},
        ],
        "locations": [{"name": "Dubai Marina", "emirate": "Dubai"}],
    },
    "scoring_rules": {"category_points": {"hotel": 35, "salon": 30}},
    "catalog": {"type": "none"},
}


@pytest.fixture()
def exampleair(app_client, auth) -> dict:
    """Headers for a second, ExampleAir-style client profile."""
    r = app_client.post("/api/clients", headers=auth, json=EXAMPLEAIR_PROFILE)
    assert r.status_code == 201, r.text
    return {**auth, "X-Client-Id": str(r.json()["id"])}


def make_business(c, headers, **overrides) -> dict:
    body = {
        "name": "Al Noor Electronics Trading LLC",
        "category": "electronics_wholesaler",
        "website": "https://alnoor.example.com",
        "area": "Deira",
        "emirate": "Dubai",
        "source_url": "https://alnoor.example.com/contact",
        "contacts": [
            {"contact_type": "phone", "value": "04 222 3333"},
            {"contact_type": "whatsapp", "value": "+971 50 111 2222"},
            {"contact_type": "email", "value": "Sales@AlNoor.example.com"},
        ],
    }
    body.update(overrides)
    r = c.post("/api/businesses", headers=headers, json=body)
    assert r.status_code == 201, r.text
    return r.json()
