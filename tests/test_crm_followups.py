"""Phase 8: activity timeline, notes, CRM filters, bulk actions, follow-up drafts, history export."""
import csv
import io

from conftest import make_business
from test_outreach import _draft, _grant, _setup_whatsapp


def _send(c, h, bid, **kw):
    d = _draft(c, h, bid, **kw).json()
    msg = c.post(f"/api/outreach/drafts/{d['id']}/prepare", headers=h).json()
    return c.post(f"/api/outreach/messages/{msg['id']}/sent", headers=h).json()


# ---------------------------------------------------------------- timeline & notes

def test_timeline_collects_history(app_client, iz):
    _setup_whatsapp(app_client, iz)
    b = make_business(app_client, iz)
    bid = b["id"]
    app_client.post(f"/api/intelligence/businesses/{bid}/score", headers=iz)
    app_client.post(f"/api/businesses/{bid}/notes", headers=iz, json={"body": "Met owner at GITEX"})
    _grant(app_client, iz, bid)
    sent = _send(app_client, iz, bid)
    app_client.post(f"/api/outreach/messages/{sent['id']}/reply", headers=iz,
                    json={"outcome": "interested", "summary": "Call on Sunday"})
    app_client.patch(f"/api/leads/{b['lead']['id']}", headers=iz, json={"status": "INTERESTED", "notes": "x"})
    tl = app_client.get(f"/api/businesses/{bid}/timeline", headers=iz).json()
    kinds = [e["kind"] for e in tl]
    for k in ("created", "contact", "score", "note", "consent", "draft", "message", "followup", "reply"):
        assert k in kinds, k
    assert tl == sorted(tl, key=lambda e: e["at"], reverse=True)
    note = next(e for e in tl if e["kind"] == "note")
    assert note["detail"] == "Met owner at GITEX" and note["by"] == "admin"
    assert any(e["title"] == "Reply: interested" and e["detail"] == "Call on Sunday" for e in tl)
    assert any(e["title"] == "Follow-up cancelled" for e in tl)  # cancelled by the reply


def test_notes_add_delete_and_isolation(app_client, iz, exampleair):
    b = make_business(app_client, iz)
    n = app_client.post(f"/api/businesses/{b['id']}/notes", headers=iz, json={"body": "Hello"}).json()
    assert app_client.post(f"/api/businesses/{b['id']}/notes", headers=exampleair, json={"body": "x"}).status_code == 404
    assert app_client.get(f"/api/businesses/{b['id']}/timeline", headers=exampleair).status_code == 404
    assert app_client.delete(f"/api/businesses/{b['id']}/notes/{n['id']}", headers=exampleair).status_code == 404
    assert app_client.delete(f"/api/businesses/{b['id']}/notes/{n['id']}", headers=iz).status_code == 204
    assert not [e for e in app_client.get(f"/api/businesses/{b['id']}/timeline", headers=iz).json() if e["kind"] == "note"]
    assert app_client.post(f"/api/businesses/{b['id']}/notes", headers=iz, json={"body": ""}).status_code == 422


# ---------------------------------------------------------------- filters

def test_contact_and_followup_filters(app_client, iz):
    a = make_business(app_client, iz)  # phone + whatsapp + email
    make_business(app_client, iz, name="Phone Only", website=None,
                  contacts=[{"contact_type": "phone", "value": "06 555 1111"}])
    make_business(app_client, iz, name="Nothing Co", website=None, contacts=[])
    total = lambda q: app_client.get(f"/api/businesses?{q}", headers=iz).json()["total"]  # noqa: E731
    assert total("contact=whatsapp") == 1 and total("contact=phone") == 2
    assert total("contact=any") == 2 and total("contact=none") == 1
    app_client.post("/api/followups", headers=iz, json={"lead_id": a["lead"]["id"], "due_at": "2020-01-01T09:00:00"})
    assert total("followup=overdue") == 1 and total("followup=scheduled") == 1 and total("followup=none") == 2
    assert app_client.get("/api/businesses?contact=fax", headers=iz).status_code == 422


def test_followup_due_window_filters(app_client, iz):
    b = make_business(app_client, iz)
    for due in ("2020-01-01T09:00:00", "2030-01-01T09:00:00"):
        app_client.post("/api/followups", headers=iz, json={"lead_id": b["lead"]["id"], "due_at": due})
    due_now = app_client.get("/api/followups?status=pending&due_before=2026-11-20T23:59:59", headers=iz).json()
    later = app_client.get("/api/followups?status=pending&due_after=2026-11-20T23:59:59", headers=iz).json()
    assert [f["due_at"][:4] for f in due_now] == ["2020"] and [f["due_at"][:4] for f in later] == ["2030"]
    assert app_client.get("/api/followups?due_after=yesterday", headers=iz).status_code == 422


# ---------------------------------------------------------------- bulk actions

def test_bulk_actions_protect_opted_out(app_client, iz, exampleair):
    a = make_business(app_client, iz)
    b = make_business(app_client, iz, name="Second Shop", website=None, contacts=[])
    c = make_business(app_client, iz, name="Gone Shop", website=None,
                      contacts=[{"contact_type": "phone", "value": "06 555 2222"}])
    app_client.post(f"/api/businesses/{c['id']}/opt-out", headers=iz, json={})
    other = make_business(app_client, exampleair, name="Hotel X", category="hotel", website=None, contacts=[])
    ids = [a["lead"]["id"], b["lead"]["id"], c["lead"]["id"], other["lead"]["id"]]

    r = app_client.post("/api/leads/bulk", headers=iz, json={"lead_ids": ids, "action": "set_status", "status": "RESEARCHING"}).json()
    assert r["updated"] == 2
    res = {x["lead_id"]: x["result"] for x in r["results"]}
    assert res[c["lead"]["id"]] == "skipped (OPTED_OUT)" and res[other["lead"]["id"]] == "not_found"

    r = app_client.post("/api/leads/bulk", headers=iz, json={"lead_ids": ids[:3], "action": "schedule_followup",
                                                            "due_at": "2030-02-01T09:00:00", "note": "Ramadan check-in"}).json()
    assert r["updated"] == 2
    assert len(app_client.get("/api/followups?status=pending", headers=iz).json()) == 2
    r = app_client.post("/api/leads/bulk", headers=iz, json={"lead_ids": ids[:3], "action": "score"}).json()
    assert r["updated"] == 2
    assert app_client.post("/api/leads/bulk", headers=iz, json={"lead_ids": ids[:1], "action": "set_status",
                                                               "status": "OPTED_OUT"}).status_code == 422
    r = app_client.post("/api/leads/bulk", headers=iz, json={"lead_ids": ids[:2], "action": "set_status", "status": "NOT_INTERESTED"}).json()
    assert r["updated"] == 2 and app_client.get("/api/followups?status=pending", headers=iz).json() == []


# ---------------------------------------------------------------- follow-up drafts

def test_followup_draft_uses_last_channel_and_language(app_client, iz):
    _setup_whatsapp(app_client, iz)
    b = make_business(app_client, iz)
    _grant(app_client, iz, b["id"])
    sent = _send(app_client, iz, b["id"], language="ar")
    f = app_client.get("/api/followups?status=pending", headers=iz).json()[0]
    assert sent["followup_scheduled"]
    r = app_client.post(f"/api/followups/{f['id']}/draft", headers=iz)
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["channel"] == "whatsapp" and d["language"] == "ar" and d["purpose"] == "followup"
    assert d["generated_by"] == "template" and "STOP" in d["body"]
    assert app_client.get("/api/followups?status=pending", headers=iz).json()[0]["draft_id"] == d["id"]


def test_followup_without_opt_in_becomes_permission_reminder(app_client, iz):
    _setup_whatsapp(app_client, iz)
    b = make_business(app_client, iz, contacts=[{"contact_type": "whatsapp", "value": "050 111 2222"}])
    _send(app_client, iz, b["id"], purpose="permission_request")
    f = app_client.get("/api/followups?status=pending", headers=iz).json()[0]
    d = app_client.post(f"/api/followups/{f['id']}/draft", headers=iz).json()
    assert d["purpose"] == "permission_request"


def test_followup_falls_back_to_email_and_blocks_refusals(app_client, iz):
    b = make_business(app_client, iz)  # no WhatsApp opt-in, but has a business email
    app_client.post(f"/api/businesses/{b['id']}/consent", headers=iz, json={
        "channel": "whatsapp", "status": "denied", "basis": "Said no WhatsApp please"})
    f = app_client.post("/api/followups", headers=iz, json={"lead_id": b["lead"]["id"], "due_at": "2030-01-01T09:00:00"}).json()
    d = app_client.post(f"/api/followups/{f['id']}/draft", headers=iz).json()
    assert d["channel"] == "email" and d["purpose"] == "followup"

    app_client.post(f"/api/businesses/{b['id']}/consent", headers=iz, json={
        "channel": "email", "status": "withdrawn", "basis": "Unsubscribed"})
    r = app_client.post(f"/api/followups/{f['id']}/draft", headers=iz)
    assert r.status_code == 409
    app_client.patch(f"/api/followups/{f['id']}", headers=iz, json={"status": "done"})
    assert app_client.post(f"/api/followups/{f['id']}/draft", headers=iz).status_code == 409


# ---------------------------------------------------------------- history export

def test_outreach_history_export(app_client, iz, exampleair):
    _setup_whatsapp(app_client, iz)
    b = make_business(app_client, iz, notes="=HYPERLINK(1)")
    _grant(app_client, iz, b["id"])
    _send(app_client, iz, b["id"], language="ar")
    r = app_client.get("/api/outreach/messages/export.csv", headers=iz)
    assert r.status_code == 200 and "demo-electronics-outreach-history.csv" in r.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert len(rows) == 1 and rows[0]["status"] == "sent_confirmed" and rows[0]["language"] == "ar"
    assert rows[0]["message"].startswith("مرحباً")
    empty = app_client.get("/api/outreach/messages/export.csv", headers=exampleair)
    assert len(list(csv.DictReader(io.StringIO(empty.content.decode("utf-8-sig"))))) == 0


def test_followup_phone_only_explains_next_step(app_client, iz):
    b = make_business(app_client, iz, name="Phone Shop", website=None,
                      contacts=[{"contact_type": "phone", "value": "06 555 7777"}])
    f = app_client.post("/api/followups", headers=iz, json={"lead_id": b["lead"]["id"], "due_at": "2030-01-01T09:00:00"}).json()
    r = app_client.post(f"/api/followups/{f['id']}/draft", headers=iz)
    assert r.status_code == 409 and "Call +971 6 555 7777" in r.json()["detail"]["message"]
