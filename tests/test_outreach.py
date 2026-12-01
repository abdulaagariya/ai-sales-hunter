"""Phase 7: proposal drafts, WhatsApp click-to-chat, consent enforcement, manual-send tracking."""
from urllib.parse import parse_qs, unquote, urlsplit

import pytest
from conftest import make_business
from test_ai import fake_ollama

from app.routers.intelligence import get_ai_factory
from app.services import outreach as svc
from app.services.ai import OllamaClient


def _setup_whatsapp(c, h, confirmed=True, limit=30):
    cid = h["X-Client-Id"]
    m = c.get(f"/api/clients/{cid}", headers=h).json()["messaging"]
    m.update(business_whatsapp_number="050 999 0000", whatsapp_number_confirmed=confirmed,
             daily_whatsapp_limit=limit)
    r = c.patch(f"/api/clients/{cid}", headers=h, json={"messaging": m})
    assert r.status_code == 200, r.text


def _grant(c, h, bid, channel="whatsapp"):
    r = c.post(f"/api/businesses/{bid}/consent", headers=h, json={
        "channel": channel, "status": "granted", "basis": "Owner replied YES on WhatsApp"})
    assert r.status_code == 201


def _draft(c, h, bid, **kw):
    return c.post(f"/api/outreach/businesses/{bid}/drafts", headers=h,
                  json={"channel": "whatsapp", "language": "en", "purpose": "wholesale_partnership",
                        "mode": "template", **kw})


@pytest.fixture()
def ready(app_client, iz):
    _setup_whatsapp(app_client, iz)
    b = make_business(app_client, iz)
    _grant(app_client, iz, b["id"])
    return b


# ---------------------------------------------------------------- link building

def test_whatsapp_url_encoding():
    url = svc.whatsapp_url("+971 50 111 2222", "Hello & welcome! مرحباً 100% ?")
    parts = urlsplit(url)
    assert parts.scheme == "https" and parts.netloc == "wa.me" and parts.path == "/971501112222"
    assert parse_qs(parts.query)["text"][0] == "Hello & welcome! مرحباً 100% ?"
    assert "&" not in parts.query.split("text=", 1)[1]  # '&' inside the text is encoded
    assert svc.whatsapp_url("0501112222", "x").startswith("https://wa.me/971501112222?")


def test_mailto_url():
    url = svc.mailto_url("sales@x.example.com", "Hi there", "Line 1\nLine 2")
    assert url.startswith("mailto:sales@x.example.com?subject=Hi%20there&body=")
    assert unquote(url.split("body=")[1]) == "Line 1\nLine 2"


def test_draft_safety_checks():
    facts = '{"business_name": "Al Noor"}'
    bad = ("We are the authorised distributor of Samsung, everything in stock, 20% discount, "
           "only AED 999, guaranteed lowest price. Contact [Name].")
    joined = " ".join(svc.check_draft(bad, "en", facts))
    for word in ("price", "discount", "stock", "authorisation", "placeholder", "promise", "'999'"):
        assert word in joined, word
    assert svc.check_draft("Hello Al Noor team, may we talk?", "en", facts) == []
    assert any("Arabic" in w for w in svc.check_draft("Hello", "ar", facts))


# ---------------------------------------------------------------- consent enforcement

def test_without_opt_in_only_permission_request(app_client, iz):
    _setup_whatsapp(app_client, iz)
    b = make_business(app_client, iz)
    chk = app_client.get(f"/api/outreach/businesses/{b['id']}/check", headers=iz).json()
    assert chk["allowed"] is False and chk["permission_request_only"] is True
    assert chk["recipient"] == "+971 50 111 2222" and chk["whatsapp_ready"] is True

    r = _draft(app_client, iz, b["id"])
    assert r.status_code == 409
    assert r.json()["detail"]["suggestion"] == "permission_request"

    ok = _draft(app_client, iz, b["id"], purpose="permission_request")
    assert ok.status_code == 201, ok.text
    d = ok.json()
    assert "May we send you" in d["body"] and "STOP" in d["body"]
    assert "Al Noor Electronics Trading LLC" in d["body"]


def test_email_introduction_allowed_without_whatsapp_opt_in(app_client, iz):
    b = make_business(app_client, iz)
    r = _draft(app_client, iz, b["id"], channel="email")
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["recipient"] == "sales@alnoor.example.com"
    assert d["subject"] == "Demo Electronics: partnership enquiry"


@pytest.mark.parametrize("block", ["opt_out", "not_interested", "suppressed", "withdrawn"])
def test_blocked_contacts_get_no_drafts(app_client, iz, ready, block):
    bid, lead_id = ready["id"], ready["lead"]["id"]
    if block == "opt_out":
        app_client.post(f"/api/businesses/{bid}/opt-out", headers=iz, json={})
    elif block == "not_interested":
        app_client.patch(f"/api/leads/{lead_id}", headers=iz, json={"status": "NOT_INTERESTED"})
    elif block == "suppressed":
        app_client.post("/api/suppression", headers=iz, json={"channel": "whatsapp", "value": "+971501112222"})
    else:
        app_client.post(f"/api/businesses/{bid}/consent", headers=iz, json={
            "channel": "whatsapp", "status": "withdrawn", "basis": "Asked to stop"})
    for purpose in ("wholesale_partnership", "permission_request"):
        r = _draft(app_client, iz, bid, purpose=purpose)
        assert r.status_code == 409, (block, purpose)


def test_no_published_whatsapp(app_client, iz):
    b = make_business(app_client, iz, contacts=[{"contact_type": "phone", "value": "04 222 3333"}])
    r = _draft(app_client, iz, b["id"], purpose="permission_request")
    assert r.status_code == 409 and "no published WhatsApp" in r.json()["detail"]["message"]


# ---------------------------------------------------------------- templates per language

@pytest.mark.parametrize("lang,marker", [("en", "Hello"), ("ar", "مرحباً"), ("hi", "नमस्ते")])
def test_language_templates(app_client, iz, ready, lang, marker):
    for purpose in ("wholesale_partnership", "followup", "permission_request"):
        r = _draft(app_client, iz, ready["id"], language=lang, purpose=purpose)
        assert r.status_code == 201, r.text
        d = r.json()
        assert d["body"].startswith(marker) and "STOP" in d["body"]
        assert "{" not in d["body"] and d["generated_by"] == "template" and not d["needs_review"]
    lead = app_client.get(f"/api/businesses/{ready['id']}", headers=iz).json()["lead"]
    assert lead["status"] == "DRAFT_READY"


def test_missing_language_template(app_client, exampleair):
    _setup_whatsapp(app_client, exampleair)
    b = make_business(app_client, exampleair, name="Palm Hotel", category="hotel", website=None,
                      contacts=[{"contact_type": "whatsapp", "value": "050 444 5555"}])
    _grant(app_client, exampleair, b["id"])
    r = _draft(app_client, exampleair, b["id"], language="ar")
    assert r.status_code == 422 and "No AR template" in r.json()["detail"]


# ---------------------------------------------------------------- AI drafts

def _ai(reply):
    return lambda: (lambda: OllamaClient("http://localhost:11434",
                                         transport=fake_ollama(models=("qwen3:8b",), reply=reply)))


@pytest.fixture()
def set_ai(app_client):
    from app.main import app

    def install(f):
        app.dependency_overrides[get_ai_factory] = f
    yield install
    app.dependency_overrides.pop(get_ai_factory, None)


def test_ai_draft_clean(app_client, iz, ready, set_ai):
    set_ai(_ai("Hello Al Noor Electronics Trading LLC team, Demo Electronics in Dubai "
               "would welcome a short conversation about a wholesale partnership."))
    d = _draft(app_client, iz, ready["id"], mode="ai").json()
    assert d["generated_by"] == "qwen3:8b" and d["warnings"] == []
    assert d["needs_review"]  # every AI draft needs a person's approval
    assert d["body"].endswith("Reply STOP to opt out.")  # opt-out line added
    assert app_client.post(f"/api/outreach/drafts/{d['id']}/prepare", headers=iz).status_code == 409
    app_client.post(f"/api/outreach/drafts/{d['id']}/approve", headers=iz)
    assert app_client.post(f"/api/outreach/drafts/{d['id']}/prepare", headers=iz).status_code == 200


def test_checker_catches_boasts_brand_claims_and_false_thanks():
    facts = '{"business_name": "Tech Wholesale LLC"}'
    w = " ".join(svc.check_draft("As a leading wholesaler we partner with brands like HP.", "en",
                                 facts, None, ["hp"]))
    assert "boast" in w and "brand 'hp'" in w
    assert any("other customers" in x for x in svc.check_draft(
        "نحن نعمل مع شركات متعددة في دبي", "ar", facts))
    assert any("not replied" in x for x in svc.check_draft(
        "आपके संदेश के लिए धन्यवाद, टेक व्होल्सेल", "hi", facts, "followup"))
    assert svc.check_draft("Please feel free to reach out at your convenience.", "en", facts) == []


def test_ai_draft_with_invented_claims_needs_approval(app_client, iz, ready, set_ai):
    set_ai(_ai("We are the authorised Samsung distributor with 15% discount on all stock."))
    d = _draft(app_client, iz, ready["id"], mode="ai").json()
    assert d["needs_review"] and len(d["warnings"]) >= 2
    r = app_client.post(f"/api/outreach/drafts/{d['id']}/prepare", headers=iz)
    assert r.status_code == 409 and "needs review" in r.json()["detail"]["message"]
    edited = app_client.patch(f"/api/outreach/drafts/{d['id']}", headers=iz, json={
        "body": "Hello Al Noor team, may we talk about a partnership? Reply STOP to opt out."}).json()
    assert edited["edited"] and edited["status"] == "draft"
    app_client.post(f"/api/outreach/drafts/{d['id']}/approve", headers=iz)
    assert app_client.post(f"/api/outreach/drafts/{d['id']}/prepare", headers=iz).status_code == 200


def test_hindi_ai_draft_always_reviewed_and_place_fixed(app_client, iz, ready, set_ai):
    set_ai(_ai("नमस्ते अल नूर टीम, डुबई से इन्फिनिटीज़ोन इलेक्ट्रॉनिक्स आपसे बात करना चाहेगा।"))
    d = _draft(app_client, iz, ready["id"], mode="ai", language="hi").json()
    assert d["needs_review"] and "दुबई" in d["body"] and "डुबई" not in d["body"]
    assert any("Hindi" in w for w in d["warnings"])


def test_ai_unavailable_falls_back_to_template(app_client, iz, ready, set_ai):
    from test_ai import down_client
    set_ai(lambda: down_client)
    d = _draft(app_client, iz, ready["id"], mode="ai", language="ar").json()
    assert d["generated_by"] == "template" and d["body"].startswith("مرحباً")
    assert any("Local AI unavailable" in w for w in d["warnings"])


# ---------------------------------------------------------------- manual send flow

def test_full_whatsapp_flow(app_client, iz, ready):
    d = _draft(app_client, iz, ready["id"]).json()
    m = app_client.post(f"/api/outreach/drafts/{d['id']}/prepare", headers=iz)
    assert m.status_code == 200, m.text
    msg = m.json()
    assert msg["status"] == "opened" and msg["url"].startswith("https://wa.me/971501112222?text=")
    assert parse_qs(urlsplit(msg["url"]).query)["text"][0] == d["body"]
    assert app_client.get(f"/api/businesses/{ready['id']}", headers=iz).json()["lead"]["status"] == "OPENED"

    sent = app_client.post(f"/api/outreach/messages/{msg['id']}/sent", headers=iz).json()
    assert sent["status"] == "sent_confirmed" and sent["lead_status"] == "SENT"
    assert sent["followup_scheduled"]
    lead = app_client.get(f"/api/businesses/{ready['id']}", headers=iz).json()["lead"]
    assert lead["last_contact_at"] and lead["next_followup_at"]
    assert app_client.post(f"/api/outreach/messages/{msg['id']}/sent", headers=iz).status_code == 409

    r = app_client.post(f"/api/outreach/messages/{msg['id']}/reply", headers=iz,
                        json={"outcome": "interested", "summary": "Wants a call next week"}).json()
    assert r["lead_status"] == "INTERESTED" and r["cancelled_followups"] == 1
    hist = app_client.get(f"/api/outreach/messages?lead_id={ready['lead']['id']}", headers=iz).json()
    assert hist[0]["outcome"] == "interested" and hist[0]["reply_summary"] == "Wants a call next week"
    stats = app_client.get("/api/stats", headers=iz).json()
    assert stats["messages_by_status"] == {"replied": 1}


def test_permission_request_flow_grants_consent(app_client, iz):
    _setup_whatsapp(app_client, iz)
    b = make_business(app_client, iz)
    d = _draft(app_client, iz, b["id"], purpose="permission_request").json()
    msg = app_client.post(f"/api/outreach/drafts/{d['id']}/prepare", headers=iz).json()
    sent = app_client.post(f"/api/outreach/messages/{msg['id']}/sent", headers=iz).json()
    assert sent["lead_status"] == "PERMISSION_PENDING"
    detail = app_client.get(f"/api/businesses/{b['id']}", headers=iz).json()
    assert detail["consent_status"]["whatsapp"] == "pending"
    assert _draft(app_client, iz, b["id"]).status_code == 409  # still no full message
    app_client.post(f"/api/outreach/messages/{msg['id']}/reply", headers=iz,
                    json={"outcome": "permission_granted", "summary": "Replied YES"})
    detail = app_client.get(f"/api/businesses/{b['id']}", headers=iz).json()
    assert detail["consent_status"]["whatsapp"] == "granted"
    assert _draft(app_client, iz, b["id"]).status_code == 201


@pytest.mark.parametrize("outcome,status", [("not_interested", "NOT_INTERESTED"), ("opted_out", "OPTED_OUT")])
def test_negative_replies_stop_outreach(app_client, iz, ready, outcome, status):
    d = _draft(app_client, iz, ready["id"]).json()
    msg = app_client.post(f"/api/outreach/drafts/{d['id']}/prepare", headers=iz).json()
    app_client.post(f"/api/outreach/messages/{msg['id']}/sent", headers=iz)
    r = app_client.post(f"/api/outreach/messages/{msg['id']}/reply", headers=iz, json={"outcome": outcome}).json()
    assert r["lead_status"] == status
    assert app_client.get("/api/followups?status=pending", headers=iz).json() == []
    assert _draft(app_client, iz, ready["id"], purpose="followup").status_code == 409
    if outcome == "opted_out":
        assert len(app_client.get("/api/suppression", headers=iz).json()) == 3


def test_cancel_unsent_message(app_client, iz, ready):
    d = _draft(app_client, iz, ready["id"]).json()
    msg = app_client.post(f"/api/outreach/drafts/{d['id']}/prepare", headers=iz).json()
    c = app_client.post(f"/api/outreach/messages/{msg['id']}/cancel", headers=iz).json()
    assert c["status"] == "cancelled"
    assert app_client.get(f"/api/businesses/{ready['id']}", headers=iz).json()["lead"]["status"] == "DRAFT_READY"
    assert app_client.post(f"/api/outreach/messages/{msg['id']}/reply", headers=iz,
                           json={"outcome": "interested"}).status_code == 409


def test_whatsapp_number_must_be_set_and_confirmed(app_client, iz):
    b = make_business(app_client, iz)
    _grant(app_client, iz, b["id"])
    d = _draft(app_client, iz, b["id"]).json()
    r = app_client.post(f"/api/outreach/drafts/{d['id']}/prepare", headers=iz)
    assert r.status_code == 409 and "business WhatsApp number" in r.json()["detail"]["message"]
    _setup_whatsapp(app_client, iz, confirmed=False)
    r = app_client.post(f"/api/outreach/drafts/{d['id']}/prepare", headers=iz)
    assert r.status_code == 409 and "Confirm" in r.json()["detail"]["message"]


def test_consent_rechecked_at_prepare_time(app_client, iz, ready):
    d = _draft(app_client, iz, ready["id"]).json()
    app_client.post(f"/api/businesses/{ready['id']}/opt-out", headers=iz, json={})
    assert app_client.post(f"/api/outreach/drafts/{d['id']}/prepare", headers=iz).status_code == 409


def test_daily_limit_prevents_bulk(app_client, iz):
    _setup_whatsapp(app_client, iz, limit=2)
    ids = []
    for i in range(3):
        b = make_business(app_client, iz, name=f"Shop {i} Electronics", website=None,
                          contacts=[{"contact_type": "whatsapp", "value": f"050 111 22{i}{i}"}])
        _grant(app_client, iz, b["id"])
        ids.append(_draft(app_client, iz, b["id"]).json()["id"])
    assert app_client.post(f"/api/outreach/drafts/{ids[0]}/prepare", headers=iz).status_code == 200
    assert app_client.post(f"/api/outreach/drafts/{ids[1]}/prepare", headers=iz).status_code == 200
    r = app_client.post(f"/api/outreach/drafts/{ids[2]}/prepare", headers=iz)
    assert r.status_code == 409 and "Daily limit" in r.json()["detail"]["message"]
    s = app_client.get("/api/outreach/summary", headers=iz).json()
    assert s["prepared_today"] == 2 and s["remaining_today"] == 0


def test_followups_respect_max(app_client, iz, ready):
    cid = iz["X-Client-Id"]
    m = app_client.get(f"/api/clients/{cid}", headers=iz).json()["messaging"]
    app_client.patch(f"/api/clients/{cid}", headers=iz, json={"messaging": {**m, "max_followups": 0}})
    d = _draft(app_client, iz, ready["id"]).json()
    msg = app_client.post(f"/api/outreach/drafts/{d['id']}/prepare", headers=iz).json()
    assert app_client.post(f"/api/outreach/messages/{msg['id']}/sent", headers=iz).json()["followup_scheduled"] is None


def test_email_prepare_gives_mailto(app_client, iz):
    b = make_business(app_client, iz)
    d = _draft(app_client, iz, b["id"], channel="email").json()
    msg = app_client.post(f"/api/outreach/drafts/{d['id']}/prepare", headers=iz).json()
    assert msg["url"].startswith("mailto:sales@alnoor.example.com?subject=")


def test_outreach_is_client_scoped(app_client, iz, exampleair, ready):
    d = _draft(app_client, iz, ready["id"]).json()
    msg = app_client.post(f"/api/outreach/drafts/{d['id']}/prepare", headers=iz).json()
    assert _draft(app_client, exampleair, ready["id"]).status_code == 404
    for path in [f"/api/outreach/drafts/{d['id']}/approve", f"/api/outreach/drafts/{d['id']}/prepare",
                 f"/api/outreach/messages/{msg['id']}/sent", f"/api/outreach/messages/{msg['id']}/cancel"]:
        assert app_client.post(path, headers=exampleair).status_code == 404, path
    assert app_client.get("/api/outreach/messages", headers=exampleair).json() == []
    assert app_client.get("/api/outreach/drafts", headers=exampleair).json() == []


def test_changing_number_requires_reconfirmation(app_client, iz):
    _setup_whatsapp(app_client, iz)
    cid = iz["X-Client-Id"]
    m = app_client.get(f"/api/clients/{cid}", headers=iz).json()["messaging"]
    assert m["whatsapp_number_confirmed"] is True
    m["business_whatsapp_number"] = "055 777 0000"   # still "confirmed": True in the payload
    out = app_client.patch(f"/api/clients/{cid}", headers=iz, json={"messaging": m}).json()["messaging"]
    assert out["business_whatsapp_number"] == "+971557770000" and out["whatsapp_number_confirmed"] is False
    out["whatsapp_number_confirmed"] = True          # explicit confirmation of the new number
    out = app_client.patch(f"/api/clients/{cid}", headers=iz, json={"messaging": out}).json()["messaging"]
    assert out["whatsapp_number_confirmed"] is True


def test_arabic_fixes_and_company_name_check(app_client, iz, ready, set_ai):
    set_ai(_ai("مرحباً، نحن شركة إيفينسي زون إلكترونيكس في منطقة الأوز في دبى."))
    d = _draft(app_client, iz, ready["id"], mode="ai", language="ar").json()
    assert "القوز" in d["body"] and "الأوز" not in d["body"] and "دبي" in d["body"]
    assert any("company name" in w for w in d["warnings"])


def test_hindi_and_recommended_templates(app_client, iz):
    from app.services.default_templates import DEFAULT_LOCALIZED, RECOMMENDED_TEMPLATES
    import re
    forbidden = re.compile(r"AED|\d+\s?%|छूट|स्टॉक|अधिकृत|कीमत|सबसे")
    for kind in ("sales_intro", "followup"):
        t = DEFAULT_LOCALIZED["hi"][kind]
        assert "STOP" in t and not forbidden.search(t) and len(t) < 260, kind
    for lang, kinds in RECOMMENDED_TEMPLATES.items():
        for kind, t in kinds.items():
            assert "STOP" in t and "{business_name}" in t and "{company_name}" in t, (lang, kind)
    r = app_client.get("/api/templates/recommended", headers=iz).json()
    assert set(r) == {"en", "ar", "hi"} and r["hi"]["followup"].startswith("नमस्ते")


def test_upgrade_replaces_only_unedited_old_hindi(app_client, iz):
    from app.database import SessionLocal
    from app.models import Client
    from app.services.clients import Messaging, upgrade_default_client
    from app.services.default_templates import DEFAULT_LOCALIZED, OLD_DEFAULT_HI
    with SessionLocal() as db:
        c = db.get(Client, int(iz["X-Client-Id"]))
        m = Messaging(**c.messaging)
        m.localized_templates["hi"].sales_intro = OLD_DEFAULT_HI["sales_intro"]
        m.localized_templates["hi"].followup = "मेरा अपना फॉलो-अप {business_name} STOP"   # user edit
        c.messaging = m.model_dump(mode="json")
        db.commit()
        assert upgrade_default_client(db) is True
        hi = Messaging(**db.get(Client, c.id).messaging).localized_templates["hi"]
    assert hi.sales_intro == DEFAULT_LOCALIZED["hi"]["sales_intro"]
    assert hi.followup == "मेरा अपना फॉलो-अप {business_name} STOP"
