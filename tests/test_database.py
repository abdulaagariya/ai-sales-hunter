"""Schema, persistence, backups, system settings and dashboard stats."""
import sqlite3

from conftest import make_business
from sqlalchemy import create_engine, inspect, text

from app.database import engine
from app.models import REQUIRED_TABLES


def test_all_required_tables_exist(app_client):
    tables = set(inspect(engine).get_table_names())
    missing = set(REQUIRED_TABLES) - tables
    assert not missing, missing
    assert {"users", "app_settings", "audit_logs"} <= tables


def test_client_scoping_columns_and_indexes(app_client):
    insp = inspect(engine)
    for table in ["businesses", "products", "research_sources", "suppression_list", "agent_logs"]:
        assert "client_id" in {c["name"] for c in insp.get_columns(table)}, table
    biz_indexes = {i["name"] for i in insp.get_indexes("businesses")}
    assert {"ix_business_client_name", "ix_business_client_domain"} <= biz_indexes
    for table in REQUIRED_TABLES:
        cols = {c["name"] for c in insp.get_columns(table)}
        assert cols & {"created_at", "recorded_at"}, f"{table} has no timestamp"


def test_foreign_keys_enforced(app_client):
    with engine.connect() as conn:
        assert conn.execute(text("PRAGMA foreign_keys")).scalar() == 1


def test_data_persists_across_connections(app_client, iz):
    b = make_business(app_client, iz)
    fresh = create_engine(str(engine.url))
    with fresh.connect() as conn:
        name = conn.execute(text("SELECT name FROM businesses WHERE id=:i"), {"i": b["id"]}).scalar()
    fresh.dispose()
    assert name == b["name"]


def test_backup_create_list_download(app_client, iz):
    make_business(app_client, iz)
    r = app_client.post("/api/backups", headers=iz)
    assert r.status_code == 201
    name = r.json()["filename"]
    assert name in [b["filename"] for b in app_client.get("/api/backups", headers=iz).json()]
    dl = app_client.get(f"/api/backups/{name}", headers=iz)
    assert dl.status_code == 200 and dl.content[:15] == b"SQLite format 3"

    from app.services.backup import resolve_backup
    path = resolve_backup(name)
    con = sqlite3.connect(path)
    try:
        assert con.execute("SELECT count(*) FROM businesses").fetchone()[0] == 1
    finally:
        con.close()
    for evil in ["..%2F..%2F.env", "saleshunter-x.db", "../test.db"]:
        assert app_client.get(f"/api/backups/{evil}", headers=iz).status_code == 404


def test_ai_model_setting_default_and_switch(app_client, auth):
    s = app_client.get("/api/system/settings", headers=auth).json()
    assert s["ollama_model"] == "qwen3:8b"
    models = app_client.get("/api/system/models", headers=auth).json()
    assert [m["name"] for m in models][:2] == ["qwen3:8b", "qwen2.5:7b"]
    assert "qwen2.5:3b" in [m["name"] for m in models]  # selectable for weaker PCs

    r = app_client.put("/api/system/settings", headers=auth,
                       json={"ollama_model": "qwen2.5:3b", "ai_temperature": 0.3})
    assert r.status_code == 200
    assert app_client.get("/api/system/settings", headers=auth).json()["ollama_model"] == "qwen2.5:3b"
    bad = app_client.put("/api/system/settings", headers=auth,
                         json={"ollama_model": "rm -rf /; qwen"})
    assert bad.status_code == 422


def test_stats_reflect_real_data(app_client, iz):
    empty = app_client.get("/api/stats", headers=iz).json()
    assert empty["businesses_total"] == 0 and empty["followups_pending"] == 0
    make_business(app_client, iz)
    s = app_client.get("/api/stats", headers=iz).json()
    assert s["businesses_total"] == 1
    assert s["leads_by_status"]["NEW"] == 1
    assert s["leads_unscored"] == 1
    assert s["contacts_by_type"] == {"phone": 1, "whatsapp": 1, "email": 1}
    assert s["businesses_by_category"] == {"electronics_wholesaler": 1}
    assert s["businesses_by_emirate"] == {"Dubai": 1}


def test_stats_time_series_and_histogram(app_client, iz):
    make_business(app_client, iz)
    app_client.post("/api/intelligence/score-all", headers=iz, json={})
    s = app_client.get("/api/stats", headers=iz).json()
    assert len(s["businesses_added_by_day"]) == 30
    assert s["businesses_added_by_day"][-1]["count"] == 1
    assert sum(b["count"] for b in s["score_histogram"]) == 1
    assert next(b for b in s["score_histogram"] if b["range"] == "70-79")["count"] == 1
    assert s["average_score"] == 70.0 and s["opportunity_value_aed_by_stage"] == {}
