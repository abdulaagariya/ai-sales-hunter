"""White-label client profiles: seeding, configuration, validation, logo upload."""
import copy

from conftest import EXAMPLEAIR_PROFILE

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def test_demo_electronics_seeded_as_first_client(app_client, auth):
    clients = app_client.get("/api/clients", headers=auth).json()
    assert len(clients) == 1
    iz = clients[0]
    assert iz["name"] == "Demo Electronics"
    assert iz["website"] is None
    assert iz["branding"]["primary_color"] == "#10B981"
    keys = {c["key"] for c in iz["targeting"]["categories"]}
    assert {"electronics_wholesaler", "mobile_phone_shop", "gaming_shop"} <= keys
    assert {l["name"] for l in iz["targeting"]["locations"]} >= {"Deira", "Al Quoz", "Ajman"}
    assert iz["scoring_rules"]["hot_threshold"] == 75
    assert iz["catalog"]["type"] == "none"


def test_seed_is_idempotent(app_client, auth):
    from app.database import SessionLocal
    from app.services.clients import seed_default_client

    with SessionLocal() as db:
        assert seed_default_client(db) is None
    assert len(app_client.get("/api/clients", headers=auth).json()) == 1


def test_create_second_client(app_client, auth, exampleair):
    clients = app_client.get("/api/clients", headers=auth).json()
    assert [c["slug"] for c in clients] == ["demo-electronics", "exampleair-b2b-test"]
    d = clients[1]
    assert {c["key"] for c in d["targeting"]["categories"]} == {
        "hotel", "salon", "office", "clinic", "mall", "corporate_gifting"}
    assert d["messaging"]["proposal_tone"].startswith("Premium")


def test_duplicate_slug_rejected(app_client, auth, exampleair):
    r = app_client.post("/api/clients", headers=auth, json=EXAMPLEAIR_PROFILE)
    assert r.status_code == 422


def test_profile_validation(app_client, auth):
    bad = copy.deepcopy(EXAMPLEAIR_PROFILE)
    bad["slug"] = "bad-colour"
    bad["branding"]["primary_color"] = "purple"
    assert app_client.post("/api/clients", headers=auth, json=bad).status_code == 422

    bad = copy.deepcopy(EXAMPLEAIR_PROFILE)
    bad["slug"] = "bad-scoring"
    bad["scoring_rules"] = {"category_points": {"spaceship": 10}}
    assert app_client.post("/api/clients", headers=auth, json=bad).status_code == 422

    bad = copy.deepcopy(EXAMPLEAIR_PROFILE)
    bad["slug"] = "bad-template"
    bad["messaging"]["sales_intro_template"] = "Hello {first_name}, this is a long enough template."
    assert app_client.post("/api/clients", headers=auth, json=bad).status_code == 422

    bad = copy.deepcopy(EXAMPLEAIR_PROFILE)
    bad["slug"] = "bad-thresholds"
    bad["scoring_rules"] = {"hot_threshold": 50, "warm_threshold": 60}
    assert app_client.post("/api/clients", headers=auth, json=bad).status_code == 422


def test_update_profile(app_client, iz):
    cid = iz["X-Client-Id"]
    current = app_client.get(f"/api/clients/{cid}", headers=iz).json()
    messaging = current["messaging"] | {"business_whatsapp_number": "050 999 8888",
                                         "default_language": "ar"}
    r = app_client.patch(f"/api/clients/{cid}", headers=iz,
                         json={"messaging": messaging, "tagline": "B2B Electronics"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["messaging"]["business_whatsapp_number"] == "+971509998888"
    assert body["messaging"]["default_language"] == "ar"
    assert body["tagline"] == "B2B Electronics"

    bad = current["messaging"] | {"business_whatsapp_number": "12ab"}
    assert app_client.patch(f"/api/clients/{cid}", headers=iz,
                            json={"messaging": bad}).status_code == 422


def test_logo_upload_and_validation(app_client, iz):
    cid = iz["X-Client-Id"]
    r = app_client.post(f"/api/clients/{cid}/logo", headers=iz,
                        files={"file": ("logo.png", PNG, "image/png")})
    assert r.status_code == 200 and r.json()["has_logo"] is True
    got = app_client.get(f"/api/clients/{cid}/logo")
    assert got.status_code == 200 and got.headers["content-type"] == "image/png"

    svg = b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>"
    r = app_client.post(f"/api/clients/{cid}/logo", headers=iz,
                        files={"file": ("logo.png", svg, "image/png")})
    assert r.status_code == 415
    big = b"\x89PNG\r\n\x1a\n" + b"\x00" * (1024 * 1024 + 10)
    r = app_client.post(f"/api/clients/{cid}/logo", headers=iz,
                        files={"file": ("big.png", big, "image/png")})
    assert r.status_code == 413


def test_client_header_required(app_client, auth):
    assert app_client.get("/api/businesses", headers=auth).status_code == 400
    assert app_client.get("/api/businesses",
                          headers={**auth, "X-Client-Id": "999"}).status_code == 404


def test_deactivated_client_blocked(app_client, auth, exampleair):
    cid = exampleair["X-Client-Id"]
    app_client.patch(f"/api/clients/{cid}", headers=auth, json={"is_active": False})
    assert app_client.get("/api/businesses", headers=exampleair).status_code == 403


def test_import_logo_from_website(app_client, iz):
    app_client.patch(f"/api/clients/{iz['X-Client-Id']}", headers=iz,
                     json={"website": "https://store.example.com"})
    import httpx

    from app.routers.clients import get_fetcher
    from app.main import app
    from app.services.fetcher import SafeFetcher

    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100
    html = ('<html><head><link rel="icon" href="/i32.png" sizes="32x32">'
            '<link rel="icon" href="/i192.png" sizes="192x192">'
            '<link rel="icon" href="/logo.svg" sizes="512x512"></head>'
            '<body><img class="custom-logo" src="/wordmark.png"></body></html>')
    seen = []

    def handler(req):
        seen.append(req.url.path)
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /wp-admin/\n")
        if req.url.path == "/":
            return httpx.Response(200, text=html, headers={"content-type": "text/html"})
        if req.url.path == "/i192.png":
            return httpx.Response(200, content=png, headers={"content-type": "image/png"})
        return httpx.Response(404)

    app.dependency_overrides[get_fetcher] = lambda: SafeFetcher(
        transport=httpx.MockTransport(handler), resolver=lambda h: ["93.184.216.34"],
        min_delay=0, sleep=lambda s: None)
    try:
        cid = iz["X-Client-Id"]
        r = app_client.post(f"/api/clients/{cid}/logo/from-website", headers=iz)
        assert r.status_code == 200, r.text
        assert r.json()["has_logo"] is True
        assert "/logo.svg" not in seen and "/i192.png" in seen  # largest raster icon, never SVG
        assert app_client.get(f"/api/clients/{cid}/logo").content == png
        audit = app_client.get("/api/logs/audit", headers=iz).json()["items"]
        assert audit[0]["action"] == "import_logo"
    finally:
        app.dependency_overrides.pop(get_fetcher, None)
