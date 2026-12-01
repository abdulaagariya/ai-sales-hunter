"""Business Hunter: website analysis, safe fetching, CSV import, OpenStreetMap hunts.

All network access is faked; no real websites or map services are contacted.
"""
import json
import time

import httpx
import pytest
from conftest import make_business

from app.routers.discovery import get_fetcher, get_osm_transport
from app.services import osm
from app.services.clients import DEFAULT_PROFILE
from app.services.fetcher import FetchBlocked, FetchFailed, SafeFetcher
from app.services.website_intel import is_generic_email, parse_page

# ---------------------------------------------------------------- fake website

HOME = """<!doctype html><html><head>
<title>Al Noor Electronics | Wholesale Mobile Phones Dubai</title>
<meta name="description" content="Electronics wholesaler and mobile shop in Deira, Dubai.">
<meta property="og:site_name" content="Al Noor Electronics">
</head><body>
<nav><a href="/contact-us">Contact Us</a> <a href="/private/admin">Staff</a>
<a href="https://facebook.com/alnoor">Facebook</a>
<a href="https://wa.me/971501112222">Chat on WhatsApp</a></nav>
<p>We are an electronics wholesaler supplying smartphones, tablets and accessories.
Brands: Samsung, Apple and Xiaomi. Visit our showroom in Deira.</p>
<script>var x = "fake@example.com 04 999 9999";</script>
</body></html>"""

CONTACT = """<html><head><title>Contact - Al Noor Electronics</title>
<script type="application/ld+json">{"@context":"https://schema.org","@type":"ElectronicsStore",
"name":"Al Noor Electronics Trading LLC","telephone":"+971 4 222 3333",
"address":{"@type":"PostalAddress","streetAddress":"Shop 5, Naif Road",
"addressLocality":"Deira","addressRegion":"Dubai","addressCountry":"AE"}}</script>
</head><body>
<a href="tel:+97142223333">Call us</a>
<a href="mailto:sales@alnoor.example.com?subject=Hi">sales@alnoor.example.com</a>
<p>Manager: john.smith@alnoor.example.com, mobile 055 777 8888</p>
<span class="__cf_email__" data-cfemail="1b72757d745b7a777574">[email&#160;protected]</span>
<img src="logo@2x.png">
</body></html>"""

ROBOTS = "User-agent: *\nDisallow: /private\nCrawl-delay: 2\n"


def fake_web(pages: dict, log: list | None = None):
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url).rstrip("/")
        if log is not None:
            log.append((url, request.headers.get("user-agent")))
        if url not in pages:
            return httpx.Response(404, text="not found")
        status, ctype, body = pages[url]
        headers = {"content-type": ctype}
        if status in (301, 302):
            headers["location"] = body
            body = ""
        return httpx.Response(status, headers=headers, text=body)
    return httpx.MockTransport(handler)


SITE = {
    "https://alnoor.example.com/robots.txt": (200, "text/plain", ROBOTS),
    "https://alnoor.example.com": (200, "text/html; charset=utf-8", HOME),
    "https://alnoor.example.com/contact-us": (200, "text/html", CONTACT),
    "https://alnoor.example.com/private/admin": (200, "text/html", "<p>secret 04 111 1111</p>"),
}


def public_resolver(host):
    return {"intranet.example.com": ["10.0.0.5"]}.get(host, ["93.184.216.34"])


def make_fetcher(pages=SITE, log=None, sleeps=None):
    return SafeFetcher(transport=fake_web(pages, log), resolver=public_resolver, min_delay=0,
                       sleep=(sleeps.append if sleeps is not None else lambda s: None))


@pytest.fixture()
def fake_fetcher(app_client):
    from app.main import app
    log, sleeps = [], []
    app.dependency_overrides[get_fetcher] = lambda: make_fetcher(SITE, log, sleeps)
    yield log, sleeps
    app.dependency_overrides.pop(get_fetcher, None)


# ---------------------------------------------------------------- fetcher safety

@pytest.mark.parametrize("url", [
    "http://127.0.0.1/", "http://localhost/admin", "http://[::1]/", "http://10.1.2.3/",
    "http://192.168.1.1/", "http://169.254.169.254/latest/meta-data", "file:///c:/windows",
    "ftp://example.com/", "http://intranet.example.com/", "http://user:pw@example.com/",
    "http://example.com:8080/",
])
def test_fetcher_blocks_unsafe_urls(url):
    with make_fetcher() as f, pytest.raises(FetchBlocked):
        f.fetch(url)


def test_robots_disallow_respected():
    with make_fetcher() as f:
        assert f.allowed_by_robots("https://alnoor.example.com/contact-us")
        with pytest.raises(FetchBlocked, match="robots.txt"):
            f.fetch("https://alnoor.example.com/private/admin")


def test_robots_unreachable_means_no_crawl():
    pages = {"https://down.example.com/robots.txt": (503, "text/plain", ""),
             "https://down.example.com": (200, "text/html", "<p>hi</p>")}
    with make_fetcher(pages) as f, pytest.raises(FetchBlocked):
        f.fetch("https://down.example.com/")


def test_missing_robots_allows_and_honest_user_agent():
    log = []
    pages = {"https://open.example.com": (200, "text/html", "<p>open</p>")}
    with make_fetcher(pages, log) as f:
        assert f.fetch("https://open.example.com/").status == 200
    assert all(ua.startswith("AISalesHunter/") for _, ua in log)


def test_restricted_pages_not_bypassed_and_non_html_skipped():
    pages = {"https://x.example.com/robots.txt": (404, "text/plain", ""),
             "https://x.example.com/members": (403, "text/html", "login required"),
             "https://x.example.com/file.pdf": (200, "application/pdf", "%PDF")}
    with make_fetcher(pages) as f:
        with pytest.raises(FetchBlocked, match="restricted"):
            f.fetch("https://x.example.com/members")
        with pytest.raises(FetchFailed, match="Not a web page"):
            f.fetch("https://x.example.com/file.pdf")


def test_redirect_to_private_address_blocked():
    pages = {"https://r.example.com/robots.txt": (404, "text/plain", ""),
             "https://r.example.com": (302, "text/html", "http://127.0.0.1/")}
    with make_fetcher(pages) as f, pytest.raises(FetchBlocked):
        f.fetch("https://r.example.com/")


def test_crawl_delay_honoured():
    sleeps = []
    with make_fetcher(sleeps=sleeps) as f:
        f.fetch("https://alnoor.example.com/")
        f.fetch("https://alnoor.example.com/contact-us")
    assert sleeps and max(sleeps) > 1.5


# ---------------------------------------------------------------- extraction

def test_parse_page_extracts_published_contacts():
    f = parse_page(CONTACT, "https://alnoor.example.com/contact-us")
    assert "Al Noor Electronics Trading LLC" in f.names
    assert "Naif Road" in f.address and "Deira" in f.address
    assert "+97142223333" in f.phones
    assert "sales@alnoor.example.com" in f.emails
    # Protected (Cloudflare-obfuscated) email is not decoded.
    assert not any("protected" in e for e in f.emails)


def test_generic_vs_personal_email():
    for e in ["info@x.example.com", "sales@x.example.com", "sales.dubai@x.example.com", "b2b@x.example.com", "contact2@x.example.com"]:
        assert is_generic_email(e), e
    for e in ["john.smith@x.example.com", "ahmed@x.example.com", "m.khan@x.example.com"]:
        assert not is_generic_email(e), e


def test_analyze_website_endpoint(app_client, iz, fake_fetcher):
    log, _ = fake_fetcher
    r = app_client.post("/api/discovery/website", headers=iz,
                        json={"url": "alnoor.example.com"})
    assert r.status_code == 200, r.text
    rep = r.json()["report"]
    assert r.json()["saved"] is None
    assert rep["name"] == "Al Noor Electronics"
    assert rep["website"] == "https://alnoor.example.com"
    contacts = {(c["contact_type"], c["normalized"]) for c in rep["contacts"]}
    assert ("whatsapp", "971501112222") in contacts
    assert ("phone", "97142223333") in contacts
    assert ("email", "sales@alnoor.example.com") in contacts
    assert ("phone", "971557778888") in contacts
    assert not any(n == "971499999999" for _, n in contacts)  # number only inside <script>
    assert ("phone", "97141111111") not in contacts  # robots-disallowed page never read
    assert rep["personal_emails_skipped"] == 1
    assert "https://alnoor.example.com/contact-us" in rep["pages_fetched"]
    assert not any("/private" in u for u, _ in log)
    assert not any("facebook" in u for u, _ in log)  # off-site links not followed
    assert {"Samsung", "Apple", "Xiaomi"} <= {b.title() for b in rep["brands"]} | set(rep["brands"])
    assert rep["suggested_category"] in {"electronics_wholesaler", "mobile_phone_shop"}
    assert rep["category_evidence"]
    assert rep["area"] == "Deira" and rep["emirate"] == "Dubai"


def test_website_save_and_merge(app_client, iz, fake_fetcher):
    r = app_client.post("/api/discovery/website", headers=iz, json={
        "url": "https://alnoor.example.com", "save": True, "category": "electronics_wholesaler"})
    saved = r.json()["saved"]
    assert saved["status"] == "created"
    b = app_client.get(f"/api/businesses/{saved['business_id']}", headers=iz).json()
    assert b["category"] == "electronics_wholesaler" and b["emirate"] == "Dubai"
    assert all(c["verified_at"] and c["source_url"].startswith("https://alnoor.example.com")
               for c in b["contacts"])
    assert b["source_url"].rstrip("/") == "https://alnoor.example.com"
    again = app_client.post("/api/discovery/website", headers=iz, json={
        "url": "https://alnoor.example.com", "save": True}).json()["saved"]
    assert again["status"] == "merged" and again["business_id"] == saved["business_id"]
    assert app_client.get("/api/businesses", headers=iz).json()["total"] == 1
    sources = app_client.get("/api/sources", headers=iz).json()
    assert sources[0]["source_type"] == "company_website" and sources[0]["records_found"] == 1


def test_website_blocked_paths_return_403(app_client, iz, fake_fetcher):
    r = app_client.post("/api/discovery/website", headers=iz, json={"url": "http://127.0.0.1"})
    assert r.status_code == 403
    logs = app_client.get("/api/logs/agents", headers=iz).json()["items"]
    assert logs[0]["action"] == "website_blocked"


# ---------------------------------------------------------------- CSV import

CSV_GOOD = (
    "Business Name,Category,Phone,WhatsApp,Email,Area,Emirate,Website,Brands,Notes,Fax\n"
    "Star Mobiles,Mobile phone shop,04 555 6666,050 222 3333,info@star.example.com,Deira,Dubai,,"
    "Samsung; Apple,,x\n"
    "Gamer Hub,gaming_shop,06 555 7777,,,,Sharjah,gamerhub.example.com,,=HYPERLINK(1),\n"
    "No Phone Co,spaceships,12345,,,Al Quoz,,,,,\n"
    ",electronics_retailer,04 111 2222,,,,,,,,\n"
    "Star Mobiles LLC,mobile_phone_shop,,,,,Dubai,,,,\n"
)


def _upload(c, path, headers, content, name="leads.csv", **form):
    return c.post(path, headers=headers, files={"file": (name, content, "text/csv")}, data=form)


def test_csv_template(app_client, iz):
    r = app_client.get("/api/discovery/csv/template", headers=iz)
    assert r.status_code == 200 and r.text.lstrip("\ufeff").startswith("name,category,website")


def test_csv_preview(app_client, iz):
    r = _upload(app_client, "/api/discovery/csv/preview", iz, CSV_GOOD.encode())
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["counts"] == {"new": 3, "duplicate": 1, "error": 1}
    rows = {row["row"]: row for row in body["rows"]}
    assert rows[2]["category"] == "mobile_phone_shop" and rows[2]["contacts"] == 3
    assert rows[4]["category"] == "other"
    assert any("Unknown category" in m for m in rows[4]["messages"])
    assert any("Skipped invalid phone" in m for m in rows[4]["messages"])
    assert rows[5]["status"] == "error"
    assert rows[6]["status"] == "duplicate"
    assert any("Ignored columns: Fax" in n for n in body["notes"])
    assert app_client.get("/api/businesses", headers=iz).json()["total"] == 0  # nothing saved


def test_csv_import_and_duplicates(app_client, iz):
    make_business(app_client, iz, name="Gamer Hub", category="gaming_shop", website=None,
                  emirate="Sharjah", contacts=[])
    r = _upload(app_client, "/api/discovery/csv/import", iz, CSV_GOOD.encode(),
                on_duplicate="skip")
    assert r.status_code == 200, r.text
    assert r.json()["counts"] == {"created": 2, "merged": 0, "duplicate": 2, "error": 1}
    items = app_client.get("/api/businesses?q=No Phone", headers=iz).json()["items"]
    assert items[0]["area"] == "Al Quoz" and items[0]["emirate"] == "Dubai"
    star = app_client.get("/api/businesses?q=Star Mobiles", headers=iz).json()["items"][0]
    detail = app_client.get(f"/api/businesses/{star['id']}", headers=iz).json()
    assert detail["brands"] == ["Samsung", "Apple"] and detail["source_id"]

    merged = _upload(app_client, "/api/discovery/csv/import", iz, CSV_GOOD.encode(),
                     on_duplicate="merge").json()
    assert merged["counts"]["created"] == 0 and merged["counts"]["merged"] == 3
    gh = app_client.get("/api/businesses?q=Gamer Hub", headers=iz).json()["items"][0]
    assert gh["primary_phone"] == "+971 6 555 7777" and gh["website"]
    logs = app_client.get("/api/logs/agents", headers=iz).json()["items"]
    assert logs[0]["action"] == "csv_import" and logs[0]["agent"] == "business_hunter"


def test_csv_validation(app_client, iz):
    assert _upload(app_client, "/api/discovery/csv/preview", iz, b"name\nA",
                   name="leads.xlsx").status_code == 415
    big = b"name\n" + b"x" * (5 * 1024 * 1024 + 10)
    assert _upload(app_client, "/api/discovery/csv/preview", iz, big).status_code == 413
    assert _upload(app_client, "/api/discovery/csv/preview", iz,
                   b"phone,email\n0501234567,a@b.example.com").status_code == 422
    assert _upload(app_client, "/api/discovery/csv/preview", iz,
                   b"\x00\x01\x02binary").status_code == 422
    cp = "name,area\nCaf\xe9 Electronics,Deira\n".encode("cp1252")
    r = _upload(app_client, "/api/discovery/csv/preview", iz, cp)
    assert r.status_code == 200 and any("not UTF-8" in n for n in r.json()["notes"])
    assert _upload(app_client, "/api/discovery/csv/import", iz, CSV_GOOD.encode(),
                   on_duplicate="overwrite").status_code == 422


def test_csv_arabic_names(app_client, iz):
    data = "name,category,emirate\nمؤسسة النور للإلكترونيات,electronics_retailer,Dubai\n"
    r = _upload(app_client, "/api/discovery/csv/import", iz, data.encode("utf-8-sig"))
    assert r.json()["counts"]["created"] == 1
    assert app_client.get("/api/businesses", headers=iz).json()["items"][0]["name"] == \
        "مؤسسة النور للإلكترونيات"


def test_csv_import_is_client_scoped(app_client, iz, exampleair):
    _upload(app_client, "/api/discovery/csv/import", iz, CSV_GOOD.encode())
    assert app_client.get("/api/businesses", headers=exampleair).json()["total"] == 0
    hotel = "name,category\nPalm Hotel,hotel\nSome Shop,mobile_phone_shop\n"
    r = _upload(app_client, "/api/discovery/csv/preview", exampleair, hotel.encode()).json()
    rows = {row["row"]: row for row in r["rows"]}
    assert rows[2]["category"] == "hotel"
    assert rows[3]["status"] == "error"  # ExampleAir profile has no 'other' fallback category


# ---------------------------------------------------------------- OpenStreetMap

ELEMENTS = [
    {"type": "node", "id": 101, "lat": 25.27, "lon": 55.31, "tags": {
        "shop": "mobile_phone", "name": "Deira Mobile Center", "name:en": "Deira Mobile Center",
        "phone": "+971 4 333 4444;+971 50 999 0000", "website": "https://dmc.example.com",
        "addr:street": "Al Sabkha Road", "brand": "Samsung"}},
    {"type": "way", "id": 202, "center": {"lat": 25.26, "lon": 55.30}, "tags": {
        "shop": "video_games", "name": "Pixel Games", "contact:email": "info@pixel.example.com"}},
    {"type": "node", "id": 303, "tags": {"shop": "electronics"}},              # no name
    {"type": "node", "id": 404, "tags": {"shop": "bakery", "name": "Bread"}},  # off-target
    {"type": "node", "id": 505, "tags": {"shop": "electronics", "name": "Bad Site",
                                         "website": "not a url", "phone": "123"}},
]


def fake_overpass(seen: list | None = None):
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(200, json={"elements": ELEMENTS})
    return httpx.MockTransport(handler)


@pytest.fixture()
def overpass(app_client):
    from app.main import app
    seen = []
    app.dependency_overrides[get_osm_transport] = lambda: fake_overpass(seen)
    yield seen
    app.dependency_overrides.pop(get_osm_transport, None)


def _wait_job(c, headers, job_id, timeout=15):
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = c.get(f"/api/discovery/jobs/{job_id}", headers=headers).json()
        if job["status"] in ("done", "failed"):
            return job
        time.sleep(0.05)
    raise AssertionError("job did not finish")


def test_build_query_and_filter_safety():
    q = osm.build_query(["shop=electronics", "shop=wholesale+wholesale=electronics"],
                        [25.25, 55.29, 25.29, 55.34], limit=50)
    assert 'nwr["shop"="electronics"](25.25,55.29,25.29,55.34);' in q
    assert 'nwr["shop"="wholesale"]["wholesale"="electronics"]' in q
    assert "out center tags 50;" in q
    for bad in ['shop=x"];out;', "shop", "shop=a b"]:
        with pytest.raises(ValueError):
            osm.build_query([bad], [25, 55, 25.1, 55.1])
    assert "out center tags 500;" in osm.build_query(["shop=x"], [25, 55, 25.1, 55.1], 99999)


def test_candidate_mapping():
    cats = DEFAULT_PROFILE.targeting.categories
    loc = DEFAULT_PROFILE.targeting.locations[0]
    c = osm.to_candidate(ELEMENTS[0], cats, loc)
    assert c.category == "mobile_phone_shop" and c.phones == ["+971 4 333 4444", "+971 50 999 0000"]
    assert c.source_url == "https://www.openstreetmap.org/node/101" and c.emirate == "Dubai"
    assert osm.to_candidate(ELEMENTS[1], cats, loc).lat == 25.26
    assert osm.to_candidate(ELEMENTS[2], cats, loc) is None
    assert osm.to_candidate(ELEMENTS[3], cats, loc) is None


def test_osm_dry_run_saves_nothing(app_client, iz, overpass):
    r = app_client.post("/api/discovery/osm/hunt", headers=iz,
                        json={"locations": ["Deira"], "dry_run": True})
    assert r.status_code == 202, r.text
    job = _wait_job(app_client, iz, r.json()["id"])
    assert job["status"] == "done", job
    res = job["result"]
    assert res["counts"]["found"] == 3 and res["counts"]["skipped"] == 2
    assert {p["name"] for p in res["preview"]} == {"Deira Mobile Center", "Pixel Games", "Bad Site"}
    assert "OpenStreetMap contributors" in res["attribution"]
    assert app_client.get("/api/businesses", headers=iz).json()["total"] == 0
    query = overpass[0].content.decode()
    assert "25.25%2C55.29%2C25.29%2C55.34" in query or "25.25,55.29,25.29,55.34" in query


def test_osm_hunt_saves_and_dedupes(app_client, iz, overpass):
    r = app_client.post("/api/discovery/osm/hunt", headers=iz,
                        json={"locations": ["Deira"], "dry_run": False})
    job = _wait_job(app_client, iz, r.json()["id"])
    assert job["status"] == "done", job
    assert job["result"]["counts"]["created"] == 3
    page = app_client.get("/api/businesses?sort=name&order=asc", headers=iz).json()
    names = [i["name"] for i in page["items"]]
    assert names == ["Bad Site", "Deira Mobile Center", "Pixel Games"]
    dmc = page["items"][1]
    detail = app_client.get(f"/api/businesses/{dmc['id']}", headers=iz).json()
    assert detail["source_url"] == "https://www.openstreetmap.org/node/101"
    assert len([c for c in detail["contacts"] if c["contact_type"] == "phone"]) == 2
    assert "OpenStreetMap contributors" in detail["notes"]
    assert detail["brands"] == ["Samsung"] and detail["area"] == "Deira"
    bad = app_client.get(f"/api/businesses/{page['items'][0]['id']}", headers=iz).json()
    assert bad["website"] is None and bad["contacts"] == []

    again = _wait_job(app_client, iz, app_client.post(
        "/api/discovery/osm/hunt", headers=iz,
        json={"locations": ["Deira"], "dry_run": False}).json()["id"])
    assert again["result"]["counts"]["created"] == 0
    assert app_client.get("/api/businesses", headers=iz).json()["total"] == 3
    src = [s for s in app_client.get("/api/sources", headers=iz).json()
           if s["name"].startswith("OpenStreetMap")][0]
    assert src["records_found"] == 3 and "ODbL" in src["terms_notes"]
    logs = app_client.get("/api/logs/agents?agent=business_hunter", headers=iz).json()["items"]
    assert logs and "OpenStreetMap hunt" in logs[0]["message"]


def test_osm_hunt_needs_configured_filters(app_client, exampleair, overpass):
    r = app_client.post("/api/discovery/osm/hunt", headers=exampleair, json={"dry_run": True})
    job = _wait_job(app_client, exampleair, r.json()["id"])
    assert job["status"] == "failed" and "OpenStreetMap filters" in job["error"]


def test_jobs_are_client_scoped(app_client, iz, exampleair, overpass):
    job_id = app_client.post("/api/discovery/osm/hunt", headers=iz,
                             json={"locations": ["Deira"]}).json()["id"]
    _wait_job(app_client, iz, job_id)
    assert app_client.get(f"/api/discovery/jobs/{job_id}", headers=exampleair).status_code == 404
    assert app_client.get("/api/discovery/jobs", headers=exampleair).json() == []


def test_options_endpoint(app_client, iz):
    o = app_client.get("/api/discovery/options", headers=iz).json()
    cats = {c["key"]: c["osm_ready"] for c in o["categories"]}
    assert cats["mobile_phone_shop"] is True and cats["electronics_importer"] is False
    assert all(l["map_ready"] for l in o["locations"])


def test_profile_upgrade_fills_missing_map_settings(app_client, iz):
    from app.database import SessionLocal
    from app.models import Client
    from app.services.clients import Targeting, upgrade_default_client

    with SessionLocal() as db:
        c = db.get(Client, int(iz["X-Client-Id"]))
        t = Targeting(**c.targeting)
        for cat in t.categories:
            cat.osm_filters = []
        t.locations[0].bbox = None
        t.categories[1].osm_filters = ["shop=custom_user_edit"]
        c.targeting = t.model_dump(mode="json")
        db.commit()
        assert upgrade_default_client(db) is True
        t2 = Targeting(**db.get(Client, c.id).targeting)
    assert t2.locations[0].bbox is not None
    assert t2.categories[1].osm_filters == ["shop=custom_user_edit"]  # user edit kept
    assert t2.categories[0].osm_filters == ["shop=wholesale+wholesale=electronics"]
    assert json.dumps(t2.model_dump())


def test_gzip_compressed_pages_are_read():
    """Regression: compressed responses were decompressed twice (found on a real site)."""
    import gzip

    def handler(request):
        body = {"/robots.txt": "User-agent: *\nDisallow: /wp-admin/\n",
                "/": "<html><title>Gzip Shop</title><a href='tel:+97143334444'>call</a></html>"}
        path = request.url.path
        if path not in body:
            return httpx.Response(404)
        return httpx.Response(200, content=gzip.compress(body[path].encode()),
                              headers={"content-type": "text/html", "content-encoding": "gzip"})

    f = SafeFetcher(transport=httpx.MockTransport(handler), resolver=public_resolver,
                    min_delay=0, sleep=lambda s: None)
    with f:
        assert f.allowed_by_robots("https://gz.example.com/")
        assert not f.allowed_by_robots("https://gz.example.com/wp-admin/x")
        assert "Gzip Shop" in f.fetch("https://gz.example.com/").text


def test_address_must_look_like_an_address():
    from app.services.website_intel import plausible_address
    assert plausible_address("Shop 5, Naif Road, Deira, Dubai") == "Shop 5, Naif Road, Deira, Dubai"
    assert plausible_address("We are your trusted online destination for the latest "
                             "electronics and tech products " * 3) is None
    assert plausible_address("Quality products") is None


def test_category_weighting_prefers_name_and_titles():
    from app.services.website_intel import suggest_category
    t = DEFAULT_PROFILE.targeting
    body = "We sell gaming consoles, xbox, playstation and laptops."
    assert suggest_category(body, t, "Dubai Laptops Distributor | Notebooks wholesale")[0] == \
        "laptop_distributor"
    assert suggest_category(body, t, "")[0] == "gaming_shop"


def test_generalist_site_gets_general_category():
    from app.services.website_intel import suggest_category
    t = DEFAULT_PROFILE.targeting
    body = ("gaming gaming gaming consoles xbox; laptops; computers; home appliances; "
            "cameras; smartphones")
    cat, evidence = suggest_category(body, t, "")
    assert cat == "electronics_retailer" and evidence[0].startswith("covers ")
    no_general = t.model_copy(update={"general_category": None})
    assert suggest_category(body, no_general, "")[0] == "gaming_shop"
