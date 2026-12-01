"""Login, password hashing, first-run setup and protected endpoints."""
from conftest import ADMIN

from app.security import hash_password, verify_password


def test_password_hashing():
    h = hash_password("Unit-Test-Pass-42")
    assert h.startswith("$2") and "Unit-Test-Pass-42" not in h
    assert verify_password("Unit-Test-Pass-42", h)
    assert not verify_password("wrong", h)


def test_setup_flow(app_client):
    assert app_client.get("/api/auth/status").json() == {"setup_required": True}
    weak = app_client.post("/api/auth/setup", json={"username": "admin", "password": "short"})
    assert weak.status_code == 422
    ok = app_client.post("/api/auth/setup", json=ADMIN)
    assert ok.status_code == 201
    assert app_client.get("/api/auth/status").json() == {"setup_required": False}
    again = app_client.post("/api/auth/setup", json={"username": "evil", "password": "An0therPass99"})
    assert again.status_code == 409


def test_login_success_and_failure(app_client, token):
    ok = app_client.post("/api/auth/token", data=ADMIN)
    assert ok.status_code == 200 and ok.json()["access_token"]
    bad = app_client.post("/api/auth/token", data={"username": "admin", "password": "nope"})
    assert bad.status_code == 401
    me = app_client.get("/api/auth/me", headers={"Authorization": f"Bearer {ok.json()['access_token']}"})
    assert me.json()["username"] == "admin"


def test_login_lockout(app_client, token):
    for _ in range(5):
        assert app_client.post("/api/auth/token",
                               data={"username": "admin", "password": "bad"}).status_code == 401
    locked = app_client.post("/api/auth/token", data=ADMIN)
    assert locked.status_code == 429


def test_protected_endpoints_require_token(app_client, token):
    for path in ["/api/clients", "/api/businesses", "/api/stats", "/api/followups",
                 "/api/system/settings", "/api/backups", "/api/logs/audit"]:
        assert app_client.get(path).status_code == 401, path
    bad = {"Authorization": "Bearer not.a.token"}
    assert app_client.get("/api/clients", headers=bad).status_code == 401


def test_health_is_public(app_client):
    r = app_client.get("/api/health")
    assert r.status_code == 200 and r.json()["database"] is True


def test_change_password(app_client, auth):
    r = app_client.post("/api/auth/change-password", headers=auth,
                        json={"current_password": "wrong", "new_password": "NewPassw0rd123"})
    assert r.status_code == 400
    r = app_client.post("/api/auth/change-password", headers=auth,
                        json={"current_password": ADMIN["password"], "new_password": "NewPassw0rd123"})
    assert r.status_code == 204
    assert app_client.post("/api/auth/token", data={"username": "admin",
                           "password": "NewPassw0rd123"}).status_code == 200


def test_audit_log_records_logins(app_client, iz):
    app_client.post("/api/auth/token", data={"username": "admin", "password": "bad"})
    items = app_client.get("/api/logs/audit", headers=iz).json()["items"]
    actions = {i["action"] for i in items}
    assert {"admin_setup", "login_failed"} <= actions


def test_public_branding_for_login_screen(app_client, iz, exampleair):
    r = app_client.get("/api/auth/branding").json()
    assert r["name"] == "Demo Electronics" and set(r) == {"id", "name", "tagline", "has_logo", "branding"}
    did = int(exampleair["X-Client-Id"])
    assert app_client.get(f"/api/auth/branding?client_id={did}").json()["name"].startswith("ExampleAir")
    app_client.patch(f"/api/clients/{did}", headers=iz, json={"is_active": False})
    assert app_client.get(f"/api/auth/branding?client_id={did}").json()["name"] == "Demo Electronics"
    assert app_client.get("/api/auth/branding?client_id=999").json()["id"] == int(iz["X-Client-Id"])
