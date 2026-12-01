"""Business Hunter API (scoped to the active client): CSV import, website analysis,
OpenStreetMap hunts."""
from __future__ import annotations

from fastapi import (
    APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile, status,
)
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..database import get_db, utcnow
from ..enums import AgentName, LogLevel
from ..models import Client, User
from ..security import get_current_user
from ..services import discovery as svc
from ..services import osm
from ..services.clients import ScoringRules, client_targeting, get_current_client
from ..services.fetcher import FetchBlocked, FetchFailed, SafeFetcher
from ..services.logs import agent_log, audit
from ..services.website_intel import analyze_website
from .auth import client_ip

router = APIRouter(prefix="/api/discovery", tags=["business-hunter"])


def get_fetcher() -> SafeFetcher:
    return SafeFetcher()


def get_osm_transport():
    """Overridden in tests; None means real network."""
    return None


async def _read_csv_upload(file: UploadFile) -> bytes:
    name = (file.filename or "").lower()
    if not name.endswith(".csv"):
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Please upload a .csv file")
    raw = await file.read(svc.MAX_CSV_BYTES + 1)
    if len(raw) > svc.MAX_CSV_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "CSV must be 5 MB or smaller")
    if not raw.strip():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The file is empty")
    return raw


# ---------------------------------------------------------------- options

@router.get("/options")
def discovery_options(_: User = Depends(get_current_user),
                      client: Client = Depends(get_current_client)):
    """What the hunter can search for this client (from the client profile)."""
    t = client_targeting(client)
    from ..services.clients import client_brands
    high = [b for b in client_brands(client) if b.priority == "high"]
    preselected = sorted({c for b in high for c in b.categories}) if high else None
    return {
        "preselected_categories": preselected,
        "priority_brands": [b.name for b in high],
        "categories": [{"key": c.key, "label": c.label, "osm_ready": bool(c.osm_filters),
                        "keywords": c.keywords} for c in t.categories],
        "locations": [{"name": l.name, "emirate": l.emirate, "map_ready": bool(l.bbox)}
                      for l in t.locations],
        "osm_attribution": osm.ATTRIBUTION,
    }


# ---------------------------------------------------------------- CSV

@router.get("/csv/template")
def csv_template(_: User = Depends(get_current_user)):
    return Response(svc.csv_template(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="business-import-template.csv"'})


@router.post("/csv/preview")
async def csv_preview(file: UploadFile = File(...), db: Session = Depends(get_db),
                      _: User = Depends(get_current_user),
                      client: Client = Depends(get_current_client)):
    raw = await _read_csv_upload(file)
    try:
        rows, notes = svc.parse_csv(db, client, raw)
    except svc.CsvError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    counts = {s: sum(1 for r in rows if r.status == s) for s in ("new", "duplicate", "error")}
    return {"counts": counts, "notes": notes, "rows": [r.as_dict() for r in rows][:500]}


@router.post("/csv/import")
async def csv_import(request: Request, file: UploadFile = File(...),
                     on_duplicate: str = Form("skip", pattern="^(skip|merge)$"),
                     db: Session = Depends(get_db), user: User = Depends(get_current_user),
                     client: Client = Depends(get_current_client)):
    raw = await _read_csv_upload(file)
    try:
        result = svc.import_csv(db, client, raw, file.filename or "upload.csv", on_duplicate,
                                user.username)
    except svc.CsvError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    audit(db, user.username, "csv_import", "businesses", details={
        "filename": file.filename, **result["counts"]}, ip=client_ip(request), client_id=client.id)
    db.commit()
    return result


# ---------------------------------------------------------------- website

class WebsiteRequest(BaseModel):
    url: str = Field(min_length=4, max_length=300)
    save: bool = False
    category: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9_]{1,47}$")
    name: str | None = Field(default=None, min_length=2, max_length=200)
    on_duplicate: str = Field(default="merge", pattern="^(skip|merge)$")


@router.post("/website")
def analyze_site(body: WebsiteRequest, request: Request, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user),
                 client: Client = Depends(get_current_client),
                 fetcher: SafeFetcher = Depends(get_fetcher)):
    """Read a company's public website (respecting robots.txt) and optionally save it."""
    targeting = client_targeting(client)
    try:
        with fetcher:
            report = analyze_website(fetcher, body.url, targeting,
                                     ScoringRules(**client.scoring_rules))
    except FetchBlocked as exc:
        agent_log(db, client.id, AgentName.CONTACT_INTELLIGENCE, "website_blocked", str(exc),
                  LogLevel.WARNING, {"url": body.url})
        db.commit()
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from None
    except FetchFailed as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from None

    result = {"report": report.as_dict(), "saved": None}
    agent_log(db, client.id, AgentName.CONTACT_INTELLIGENCE, "website_analyzed",
              f"Analysed {report.domain}: {len(report.contacts)} public contacts on "
              f"{len(report.pages_fetched)} pages", details={
                  "url": body.url, "pages": report.pages_fetched,
                  "skipped": report.pages_skipped,
                  "personal_emails_skipped": report.personal_emails_skipped})
    if body.save:
        category = body.category or report.suggested_category or \
            ("other" if "other" in targeting.category_keys() else None)
        if not category:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                                "Choose a category for this business")
        try:
            data = svc.report_to_business(report, category, body.name)
        except ValueError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
        source = svc.get_or_create_source(db, client, "company_website", f"Website: {report.domain}",
                                          url=report.website)
        source.robots_allowed = True
        source.last_run_at = utcnow()
        data.source_id = source.id
        out = svc.save_business(db, client, data, body.on_duplicate, verified_at=utcnow())
        if out.status == "created":
            source.records_found += 1
        result["saved"] = out.__dict__
        audit(db, user.username, "website_import", "business", out.business_id,
              {"url": body.url, "status": out.status}, client_ip(request), client.id)
    db.commit()
    return result


# ---------------------------------------------------------------- OpenStreetMap hunts

class HuntRequest(BaseModel):
    categories: list[str] | None = Field(default=None, max_length=60)
    locations: list[str] | None = Field(default=None, max_length=100)
    limit: int = Field(default=100, ge=1, le=osm.MAX_RESULTS)
    dry_run: bool = True


@router.post("/osm/hunt", status_code=202)
def start_osm_hunt(body: HuntRequest, request: Request, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user),
                   client: Client = Depends(get_current_client),
                   transport=Depends(get_osm_transport)):
    """Start a background OpenStreetMap search. dry_run=true previews without saving."""
    cid = client.id

    def target(job):
        try:
            return svc.run_osm_hunt(cid, body.categories, body.locations, body.limit,
                                    body.dry_run, job, transport)
        except Exception as exc:
            svc.log_job_failure(cid, "osm_hunt", str(exc))
            raise

    try:
        job = svc.jobs.start("osm_hunt", cid, body.model_dump(), target)
    except RuntimeError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    audit(db, user.username, "osm_hunt", "discovery", job.id, body.model_dump(),
          client_ip(request), cid)
    db.commit()
    return job.as_dict()


@router.get("/jobs")
def list_jobs(_: User = Depends(get_current_user), client: Client = Depends(get_current_client)):
    return [j.as_dict() for j in svc.jobs.list(client.id)]


@router.get("/jobs/{job_id}")
def get_job(job_id: str, _: User = Depends(get_current_user),
            client: Client = Depends(get_current_client)):
    job = svc.jobs.get(job_id, client.id)
    if not job:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    return job.as_dict()
