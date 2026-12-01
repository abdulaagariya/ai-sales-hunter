"""Business CRUD, duplicate detection, search/filter/sort, export, deletion."""
import csv
import io

from conftest import make_business


def test_create_business_with_contacts_and_lead(app_client, iz):
    b = make_business(app_client, iz)
    assert b["primary_phone"] == "+971 4 222 3333"
    assert b["primary_whatsapp"] == "+971 50 111 2222"
    assert b["primary_email"] == "sales@alnoor.example.com"
    assert b["website"] == "https://alnoor.example.com"
    assert b["lead"]["status"] == "NEW" and b["lead"]["score"] is None
    assert b["consent_status"] == {"whatsapp": "unknown", "email": "unknown", "phone": "unknown"}
    assert all(c["source_url"] == "https://alnoor.example.com/contact" for c in b["contacts"])


def test_category_must_belong_to_client(app_client, iz):
    r = app_client.post("/api/businesses", headers=iz,
                        json={"name": "Grand Hotel", "category": "hotel"})
    assert r.status_code == 422 and "Unknown category" in r.text


def test_invalid_contact_rejected(app_client, iz):
    r = app_client.post("/api/businesses", headers=iz, json={
        "name": "Bad Phone Shop", "category": "mobile_phone_shop",
        "contacts": [{"contact_type": "whatsapp", "value": "12345"}]})
    assert r.status_code == 422


def test_duplicate_detection(app_client, iz):
    first = make_business(app_client, iz)
    cases = [
        {"name": "Totally Different", "website": "http://www.alnoor.example.com/", "contacts": []},
        {"name": "Other Name", "website": None,
         "contacts": [{"contact_type": "phone", "value": "+971 50 111 2222"}]},
        {"name": "AL NOOR ELECTRONICS", "website": None, "contacts": []},
    ]
    for case in cases:
        r = app_client.post("/api/businesses", headers=iz,
                            json={"category": "electronics_retailer", "emirate": "Dubai", **case})
        assert r.status_code == 409, case
        assert r.json()["detail"]["existing_id"] == first["id"]
    # Same name in a different emirate is a different branch, so allowed.
    make_business(app_client, iz, name="Al Noor Electronics", website=None, emirate="Sharjah",
                  contacts=[])


def test_list_search_filter_sort_paginate(app_client, iz):
    make_business(app_client, iz)
    make_business(app_client, iz, name="Gamer Zone", category="gaming_shop", website=None,
                  emirate="Sharjah", area="Al Nahda",
                  contacts=[{"contact_type": "phone", "value": "06 555 1234"}])
    make_business(app_client, iz, name="Camera World", category="camera_retailer", website=None,
                  emirate="Abu Dhabi", contacts=[])

    page = app_client.get("/api/businesses", headers=iz).json()
    assert page["total"] == 3
    assert app_client.get("/api/businesses?q=gamer", headers=iz).json()["total"] == 1
    assert app_client.get("/api/businesses?q=5551234", headers=iz).json()["total"] == 1
    assert app_client.get("/api/businesses?emirate=Abu Dhabi", headers=iz).json()["total"] == 1
    assert app_client.get("/api/businesses?category=gaming_shop", headers=iz).json()["total"] == 1
    assert app_client.get("/api/businesses?status=NEW", headers=iz).json()["total"] == 3
    names = [i["name"] for i in app_client.get("/api/businesses?sort=name&order=asc",
                                                headers=iz).json()["items"]]
    assert names == sorted(names)
    p2 = app_client.get("/api/businesses?page=2&page_size=2", headers=iz).json()
    assert len(p2["items"]) == 1 and p2["total"] == 3
    assert app_client.get("/api/businesses?sort=hack", headers=iz).status_code == 422


def test_update_and_verify(app_client, iz):
    b = make_business(app_client, iz)
    r = app_client.patch(f"/api/businesses/{b['id']}", headers=iz,
                         json={"brands": ["Samsung", "samsung", "Sony"], "mark_verified": True,
                               "category": "laptop_distributor"})
    assert r.status_code == 200
    body = r.json()
    assert body["brands"] == ["Samsung", "Sony"] and body["verified_at"]
    assert body["category"] == "laptop_distributor"
    assert app_client.patch(f"/api/businesses/{b['id']}", headers=iz,
                            json={"category": "salon"}).status_code == 422

    cid = body["contacts"][0]["id"]
    v = app_client.post(f"/api/businesses/{b['id']}/contacts/{cid}/verify", headers=iz)
    assert v.status_code == 200 and v.json()["is_verified"] is True


def test_add_and_remove_contact(app_client, iz):
    b = make_business(app_client, iz, contacts=[])
    r = app_client.post(f"/api/businesses/{b['id']}/contacts", headers=iz,
                        json={"contact_type": "whatsapp", "value": "055 444 3333"})
    assert r.status_code == 201 and r.json()["display_value"] == "+971 55 444 3333"
    dup = app_client.post(f"/api/businesses/{b['id']}/contacts", headers=iz,
                          json={"contact_type": "whatsapp", "value": "+971554443333"})
    assert dup.status_code == 422
    assert app_client.delete(f"/api/businesses/{b['id']}/contacts/{r.json()['id']}",
                             headers=iz).status_code == 204


def test_csv_export(app_client, iz):
    make_business(app_client, iz, notes="=cmd|' /C calc'!A0")
    r = app_client.get("/api/businesses/export.csv", headers=iz)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert "demo-electronics-leads.csv" in r.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert len(rows) == 1
    assert rows[0]["business_name"] == "Al Noor Electronics Trading LLC"
    assert rows[0]["whatsapp"] == "+971 50 111 2222"
    assert rows[0]["notes"].startswith("'=")  # formula injection neutralised


def test_json_export_and_delete(app_client, iz):
    b = make_business(app_client, iz)
    exp = app_client.get(f"/api/businesses/{b['id']}/export", headers=iz)
    assert exp.status_code == 200 and exp.json()["business"]["name"] == b["name"]
    assert app_client.delete(f"/api/businesses/{b['id']}", headers=iz).status_code == 204
    assert app_client.get(f"/api/businesses/{b['id']}", headers=iz).status_code == 404

    from sqlalchemy import func, select

    from app.database import SessionLocal
    from app.models import BusinessContact, Lead
    with SessionLocal() as db:  # cascade removed children
        assert db.scalar(select(func.count(BusinessContact.id))) == 0
        assert db.scalar(select(func.count(Lead.id))) == 0
