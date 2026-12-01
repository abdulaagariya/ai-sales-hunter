"""Multi-client data separation: no client can see or change another client's data."""
from conftest import make_business


def _hotel(c, headers, **kw):
    return make_business(c, headers, **({"name": "Palm Grand Hotel", "category": "hotel",
                                         "website": "https://palmgrand.example.com",
                                         "contacts": [{"contact_type": "phone",
                                                       "value": "04 777 8888"}]} | kw))


def test_lists_are_separate(app_client, iz, exampleair):
    make_business(app_client, iz)
    _hotel(app_client, exampleair)
    iz_items = app_client.get("/api/businesses", headers=iz).json()["items"]
    dy_items = app_client.get("/api/businesses", headers=exampleair).json()["items"]
    assert [i["name"] for i in iz_items] == ["Al Noor Electronics Trading LLC"]
    assert [i["name"] for i in dy_items] == ["Palm Grand Hotel"]


def test_cross_client_access_is_404(app_client, iz, exampleair):
    b = make_business(app_client, iz)
    bid, lead_id = b["id"], b["lead"]["id"]
    assert app_client.get(f"/api/businesses/{bid}", headers=exampleair).status_code == 404
    assert app_client.patch(f"/api/businesses/{bid}", headers=exampleair,
                            json={"notes": "x"}).status_code == 404
    assert app_client.delete(f"/api/businesses/{bid}", headers=exampleair).status_code == 404
    assert app_client.get(f"/api/businesses/{bid}/export", headers=exampleair).status_code == 404
    assert app_client.post(f"/api/businesses/{bid}/opt-out", headers=exampleair,
                           json={}).status_code == 404
    assert app_client.patch(f"/api/leads/{lead_id}", headers=exampleair,
                            json={"status": "VERIFIED"}).status_code == 404
    assert app_client.post("/api/followups", headers=exampleair,
                           json={"lead_id": lead_id, "due_at": "2030-01-01T09:00:00"}).status_code == 404
    assert app_client.post("/api/opportunities", headers=exampleair,
                           json={"lead_id": lead_id, "title": "Steal"}).status_code == 404

    f = app_client.post("/api/followups", headers=iz,
                        json={"lead_id": lead_id, "due_at": "2030-01-01T09:00:00"}).json()
    assert app_client.patch(f"/api/followups/{f['id']}", headers=exampleair,
                            json={"status": "done"}).status_code == 404
    assert app_client.get("/api/followups", headers=exampleair).json() == []
    # The Demo Electronics record is untouched.
    assert app_client.get(f"/api/businesses/{bid}", headers=iz).json()["lead"]["status"] == "NEW"


def test_same_business_can_exist_for_both_clients(app_client, iz, exampleair):
    # A mall could buy electronics AND ExampleAir products: each client keeps its own record.
    iz_b = make_business(app_client, iz, name="City Centre Mall", category="other",
                         website="https://citycentre.example.com")
    dy_b = _hotel(app_client, exampleair, name="City Centre Mall", category="mall",
                  website="https://citycentre.example.com")
    assert iz_b["id"] != dy_b["id"]


def test_suppression_and_opt_out_are_per_client(app_client, iz, exampleair):
    b = make_business(app_client, iz)
    app_client.post(f"/api/businesses/{b['id']}/opt-out", headers=iz, json={"reason": "STOP"})
    assert len(app_client.get("/api/suppression", headers=iz).json()) == 3
    assert app_client.get("/api/suppression", headers=exampleair).json() == []
    entry = app_client.get("/api/suppression", headers=iz).json()[0]
    assert app_client.delete(f"/api/suppression/{entry['id']}", headers=exampleair).status_code == 404


def test_stats_sources_logs_are_per_client(app_client, iz, exampleair):
    make_business(app_client, iz)
    make_business(app_client, iz, name="Second Shop", website=None, contacts=[],
                  category="mobile_phone_shop")
    _hotel(app_client, exampleair)
    assert app_client.get("/api/stats", headers=iz).json()["businesses_total"] == 2
    assert app_client.get("/api/stats", headers=exampleair).json()["businesses_total"] == 1

    src = app_client.post("/api/sources", headers=iz, json={
        "name": "Manual research", "source_type": "manual"}).json()
    assert app_client.get("/api/sources", headers=exampleair).json() == []
    assert app_client.patch(f"/api/sources/{src['id']}", headers=exampleair,
                            json={"is_active": False}).status_code == 404
    r = app_client.post("/api/businesses", headers=exampleair, json={
        "name": "Sneaky", "category": "hotel", "source_id": src["id"]})
    assert r.status_code == 422


def test_audit_entries_tagged_with_client(app_client, iz, exampleair):
    make_business(app_client, iz)
    iz_actions = [(i["action"], i["entity"]) for i in
                  app_client.get("/api/logs/audit", headers=iz).json()["items"]]
    dy_actions = [(i["action"], i["entity"]) for i in
                  app_client.get("/api/logs/audit", headers=exampleair).json()["items"]]
    assert ("create", "business") in iz_actions
    assert ("create", "business") not in dy_actions
