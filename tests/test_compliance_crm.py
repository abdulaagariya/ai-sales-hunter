"""Consent, suppression, opt-out enforcement, CRM status, follow-ups and opportunities."""
from conftest import make_business

from app.database import SessionLocal
from app.enums import DraftPurpose
from app.models import Lead
from app.services.compliance import check_outreach


def _check(lead_id, channel, recipient, purpose=None):
    with SessionLocal() as db:
        return check_outreach(db, db.get(Lead, lead_id), channel, recipient, purpose)


def test_whatsapp_requires_opt_in(app_client, iz):
    b = make_business(app_client, iz)
    lead_id = b["lead"]["id"]
    wa = "+971501112222"

    res = _check(lead_id, "whatsapp", wa, DraftPurpose.WHOLESALE)
    assert not res.allowed and res.permission_request_only
    res = _check(lead_id, "whatsapp", wa, DraftPurpose.PERMISSION_REQUEST)
    assert res.allowed and res.permission_request_only

    r = app_client.post(f"/api/businesses/{b['id']}/consent", headers=iz, json={
        "channel": "whatsapp", "status": "granted",
        "basis": "Owner replied YES on WhatsApp to permission request"})
    assert r.status_code == 201
    res = _check(lead_id, "whatsapp", wa, DraftPurpose.WHOLESALE)
    assert res.allowed and not res.permission_request_only

    app_client.post(f"/api/businesses/{b['id']}/consent", headers=iz, json={
        "channel": "whatsapp", "status": "withdrawn", "basis": "Asked us to stop"})
    assert not _check(lead_id, "whatsapp", wa, DraftPurpose.WHOLESALE).allowed


def test_suppression_list_blocks_outreach(app_client, iz):
    b = make_business(app_client, iz)
    app_client.post(f"/api/businesses/{b['id']}/consent", headers=iz, json={
        "channel": "email", "status": "granted", "basis": "Requested catalogue by email"})
    assert _check(b["lead"]["id"], "email", "sales@alnoor.example.com").allowed
    r = app_client.post("/api/suppression", headers=iz,
                        json={"channel": "email", "value": "SALES@alnoor.example.com"})
    assert r.status_code == 201
    assert not _check(b["lead"]["id"], "email", "sales@alnoor.example.com").allowed
    detail = app_client.get(f"/api/businesses/{b['id']}", headers=iz).json()
    assert any(c["is_suppressed"] for c in detail["contacts"] if c["contact_type"] == "email")
    assert app_client.post("/api/suppression", headers=iz,
                           json={"channel": "email", "value": "0501234567"}).status_code == 422


def test_full_opt_out(app_client, iz):
    b = make_business(app_client, iz)
    lead_id = b["lead"]["id"]
    app_client.post("/api/followups", headers=iz,
                    json={"lead_id": lead_id, "due_at": "2030-01-01T09:00:00"})
    r = app_client.post(f"/api/businesses/{b['id']}/opt-out", headers=iz,
                        json={"reason": "Replied STOP"})
    assert r.json() == {"suppressed_contacts": 3, "cancelled_followups": 1}

    detail = app_client.get(f"/api/businesses/{b['id']}", headers=iz).json()
    assert detail["lead"]["status"] == "OPTED_OUT" and detail["lead"]["next_followup_at"] is None
    assert set(detail["consent_status"].values()) == {"withdrawn"}
    assert all(c["is_suppressed"] for c in detail["contacts"])
    assert not _check(lead_id, "phone", "04 222 3333").allowed

    # No new follow-ups, no status changes until fresh consent is recorded.
    assert app_client.post("/api/followups", headers=iz, json={
        "lead_id": lead_id, "due_at": "2030-02-01T09:00:00"}).status_code == 409
    assert app_client.patch(f"/api/leads/{lead_id}", headers=iz,
                            json={"status": "QUALIFIED"}).status_code == 409
    app_client.post(f"/api/businesses/{b['id']}/consent", headers=iz, json={
        "channel": "email", "status": "granted", "basis": "Business re-subscribed in writing"})
    assert app_client.patch(f"/api/leads/{lead_id}", headers=iz,
                            json={"status": "QUALIFIED"}).status_code == 200
    agent_logs = app_client.get("/api/logs/agents", headers=iz).json()["items"]
    assert any(log["action"] == "opt_out" for log in agent_logs)


def test_lead_status_and_followups(app_client, iz):
    b = make_business(app_client, iz)
    lead_id = b["lead"]["id"]
    r = app_client.patch(f"/api/leads/{lead_id}", headers=iz, json={
        "status": "RESEARCHING", "notes": "Big Deira wholesaler", "product_interests": ["Laptops"]})
    assert r.status_code == 200 and r.json()["status"] == "RESEARCHING"
    assert app_client.patch(f"/api/leads/{lead_id}", headers=iz,
                            json={"status": "MADE_UP"}).status_code == 422

    f1 = app_client.post("/api/followups", headers=iz, json={
        "lead_id": lead_id, "due_at": "2030-03-01T09:00:00", "note": "Call back"}).json()
    app_client.post("/api/followups", headers=iz,
                    json={"lead_id": lead_id, "due_at": "2030-02-01T09:00:00"})
    lead = app_client.get(f"/api/businesses/{b['id']}", headers=iz).json()["lead"]
    assert lead["next_followup_at"].startswith("2030-02-01")
    assert len(app_client.get("/api/followups?status=pending", headers=iz).json()) == 2
    done = app_client.patch(f"/api/followups/{f1['id']}", headers=iz, json={"status": "done"})
    assert done.json()["completed_at"]
    assert len(app_client.get("/api/followups?status=pending", headers=iz).json()) == 1

    app_client.patch(f"/api/leads/{lead_id}", headers=iz, json={"status": "NOT_INTERESTED"})
    assert app_client.get("/api/followups?status=pending", headers=iz).json() == []
    lead = app_client.get(f"/api/businesses/{b['id']}", headers=iz).json()["lead"]
    assert lead["next_followup_at"] is None


def test_opportunities(app_client, iz):
    b = make_business(app_client, iz)
    r = app_client.post("/api/opportunities", headers=iz, json={
        "lead_id": b["lead"]["id"], "title": "Laptop wholesale pilot",
        "estimated_value_aed": "25000.00"})
    assert r.status_code == 201 and r.json()["stage"] == "prospecting"
    won = app_client.patch(f"/api/opportunities/{r.json()['id']}", headers=iz,
                           json={"stage": "won"})
    assert won.json()["closed_at"]
    assert app_client.post("/api/opportunities", headers=iz, json={
        "lead_id": b["lead"]["id"], "title": "Negative", "estimated_value_aed": -5}).status_code == 422
    stats = app_client.get("/api/stats", headers=iz).json()
    assert stats["opportunities_by_stage"] == {"won": 1}


def test_followups_filter_by_lead(app_client, iz):
    a = make_business(app_client, iz)
    b = make_business(app_client, iz, name="Other Shop", website=None, contacts=[])
    for lead in (a["lead"]["id"], b["lead"]["id"]):
        app_client.post("/api/followups", headers=iz, json={"lead_id": lead, "due_at": "2030-01-01T09:00:00"})
    only = app_client.get(f"/api/followups?lead_id={a['lead']['id']}", headers=iz).json()
    assert len(only) == 1 and only[0]["lead_id"] == a["lead"]["id"]
