"""Phase 10 additions: forced password change, demo data separation, automatic backups."""
import os
import time
from pathlib import Path

from conftest import make_business
from test_outreach import _setup_whatsapp

from app.database import SessionLocal
from app.models import User
from app.security import hash_password, is_default_password

# ---------------------------------------------------------------- forced password change


def _make_user(username, password):
    with SessionLocal() as db:
        db.add(User(username=username, password_hash=hash_password(password)))
        db.commit()


def test_default_password_detection():
    assert is_default_password("admin", "Str0ngPassw0rd")
    assert is_default_password("admin", "MyAdminPass99")       # contains the username
    assert not is_default_password("admin", "Gulf-Falcon-2026!")


def test_setup_and_change_refuse_default_passwords(app_client):
    r = app_client.post("/api/auth/setup", json={"username": "admin", "password": "Str0ngPassw0rd"})
    assert r.status_code == 422 and "known default" in r.text


def test_login_with_default_password_forces_change(app_client, token):
    _make_user("sales", "Str0ngPassw0rd")
    tok = app_client.post("/api/auth/token", data={"username": "sales", "password": "Str0ngPassw0rd"}).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}
    me = app_client.get("/api/auth/me", headers=h).json()
    assert me["must_change_password"] is True
    blocked = app_client.get("/api/clients", headers=h)
    assert blocked.status_code == 403 and blocked.json()["detail"]["code"] == "password_change_required"
    same = app_client.post("/api/auth/change-password", headers=h,
                           json={"current_password": "Str0ngPassw0rd", "new_password": "Str0ngPassw0rd"})
    assert same.status_code == 422
    weak = app_client.post("/api/auth/change-password", headers=h,
                           json={"current_password": "Str0ngPassw0rd", "new_password": "password123"})
    assert weak.status_code == 422
    ok = app_client.post("/api/auth/change-password", headers=h,
                         json={"current_password": "Str0ngPassw0rd", "new_password": "Gulf-Falcon-2026!"})
    assert ok.status_code == 204
    assert app_client.get("/api/clients", headers=h).status_code == 200
    assert app_client.get("/api/auth/me", headers=h).json()["must_change_password"] is False


# ---------------------------------------------------------------- demo data

def test_demo_load_mark_and_delete(app_client, iz):
    real = make_business(app_client, iz, name="Real Customer LLC")
    r = app_client.post("/api/demo", headers=iz)
    assert r.status_code == 201 and r.json()["created"] == 12
    assert app_client.post("/api/demo", headers=iz).status_code == 409
    assert app_client.get("/api/demo", headers=iz).json() == {"demo_businesses": 12}
    items = app_client.get("/api/businesses?page_size=50", headers=iz).json()["items"]
    demo = [b for b in items if b["is_demo"]]
    assert len(demo) == 12 and all(b["name"].endswith("(Demo)") for b in demo)
    assert all(not b["website"] or b["website"].endswith(".example") for b in demo)
    assert next(b for b in items if b["id"] == real["id"])["is_demo"] is False
    assert any(b["lead"]["status"] == "INTERESTED" for b in demo)
    stats = app_client.get("/api/stats", headers=iz).json()
    assert stats["businesses_total"] == 13 and stats["followups_pending"] == 2

    # demo data can never be contacted
    _setup_whatsapp(app_client, iz)
    target = next(b for b in demo if b["primary_whatsapp"])
    app_client.post(f"/api/businesses/{target['id']}/consent", headers=iz, json={
        "channel": "whatsapp", "status": "granted", "basis": "demo"})
    d = app_client.post(f"/api/outreach/businesses/{target['id']}/drafts", headers=iz, json={
        "channel": "whatsapp", "language": "en", "purpose": "wholesale_partnership", "mode": "template"}).json()
    r = app_client.post(f"/api/outreach/drafts/{d['id']}/prepare", headers=iz)
    assert r.status_code == 409 and "DEMO" in r.json()["detail"]["message"]

    app_client.post(f"/api/businesses/{demo[0]['id']}/opt-out", headers=iz, json={})
    deleted = app_client.delete("/api/demo", headers=iz).json()
    assert deleted == {"deleted": 12}
    left = app_client.get("/api/businesses", headers=iz).json()
    assert left["total"] == 1 and left["items"][0]["name"] == "Real Customer LLC"
    assert app_client.get("/api/suppression", headers=iz).json() == []   # demo opt-out removed too
    assert app_client.get("/api/followups", headers=iz).json() == []
    assert app_client.get("/api/stats", headers=iz).json()["businesses_total"] == 1
    assert app_client.delete("/api/demo", headers=iz).json() == {"deleted": 0}


def test_demo_uses_each_clients_profile_and_is_scoped(app_client, iz, exampleair):
    app_client.post("/api/demo", headers=exampleair)
    cats = {b["category"] for b in app_client.get("/api/businesses?page_size=50", headers=exampleair).json()["items"]}
    assert cats <= {"hotel", "salon", "office", "clinic", "mall", "corporate_gifting"}
    assert app_client.get("/api/businesses", headers=iz).json()["total"] == 0
    assert app_client.delete("/api/demo", headers=iz).json() == {"deleted": 0}
    assert app_client.get("/api/demo", headers=exampleair).json()["demo_businesses"] == 12


# ---------------------------------------------------------------- backups

def test_backup_info_and_automatic_backup(app_client, auth):
    from app.services import backup
    info = app_client.get("/api/backups-info", headers=auth).json()
    assert Path(info["folder"]).is_absolute() and info["keep_automatic"] == 30
    before = info["count"]
    assert before >= 1                       # startup made one (none existed in the last 24 h)
    assert backup.auto_backup() is None      # recent backup exists: skipped
    newest = max(Path(info["folder"]).glob("saleshunter-*.db"), key=os.path.getmtime)
    old = time.time() - 48 * 3600
    for p in Path(info["folder"]).glob("saleshunter-*.db"):
        os.utime(p, (old, old))
    assert backup.auto_backup() is not None  # older than a day: new backup
    assert newest.exists()


def test_prune_keeps_newest(tmp_path):
    from app.services import backup
    for i in range(5):
        p = tmp_path / f"saleshunter-2026010{i}-000000.db"
        p.write_bytes(b"x")
        os.utime(p, (1_700_000_000 + i, 1_700_000_000 + i))
    assert backup.prune_backups(keep=3, backup_dir=tmp_path) == 2
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "saleshunter-20260102-000000.db", "saleshunter-20260103-000000.db", "saleshunter-20260104-000000.db"]
