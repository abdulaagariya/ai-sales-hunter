"""Contact Intelligence, Business Analyst and Lead Qualifier API (scoped to the active client)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Client, LeadScore, User
from ..security import get_current_user
from ..services import analyst, contact_intel, qualifier
from ..services.ai import OllamaClient
from ..services.clients import get_current_client
from ..services.discovery import jobs
from ..services.fetcher import SafeFetcher
from ..services.logs import audit
from .auth import client_ip
from .businesses import get_business_or_404

router = APIRouter(prefix="/api/intelligence", tags=["intelligence"])


def get_fetcher_factory():
    """Overridden in tests."""
    return SafeFetcher


def get_ai_factory():
    """Overridden in tests."""
    return OllamaClient


def _start(kind: str, client_id: int, params: dict, target):
    try:
        return jobs.start(kind, client_id, params, target).as_dict()
    except RuntimeError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None


# ---------------------------------------------------------------- contact intelligence

@router.post("/validate-contacts")
def validate_contacts(request: Request, db: Session = Depends(get_db),
                      user: User = Depends(get_current_user),
                      client: Client = Depends(get_current_client)):
    report = contact_intel.validate_contacts(db, client)
    audit(db, user.username, "validate_contacts", "contacts", details={
        "checked": report["checked"]}, ip=client_ip(request), client_id=client.id)
    db.commit()
    return report


@router.post("/businesses/{business_id}/enrich")
def enrich_one(business_id: int, request: Request, db: Session = Depends(get_db),
               user: User = Depends(get_current_user),
               client: Client = Depends(get_current_client),
               fetcher_factory=Depends(get_fetcher_factory)):
    """Check the business's own website for published contact details."""
    biz = get_business_or_404(db, client, business_id)
    if biz.lead and biz.lead.status == "OPTED_OUT":
        raise HTTPException(status.HTTP_409_CONFLICT, "This business opted out")
    with fetcher_factory() as fetcher:
        result = contact_intel.enrich_business(db, client, biz, fetcher)
    audit(db, user.username, "enrich", "business", biz.id, {"status": result["status"]},
          client_ip(request), client.id)
    db.commit()
    return result


class BatchRequest(BaseModel):
    limit: int = Field(default=20, ge=1, le=200)
    force: bool = False


@router.post("/enrich", status_code=202)
def enrich_batch(body: BatchRequest, request: Request, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user),
                 client: Client = Depends(get_current_client),
                 fetcher_factory=Depends(get_fetcher_factory)):
    cid = client.id
    job = _start("enrich", cid, body.model_dump(), lambda j: contact_intel.run_enrich_batch(
        cid, body.limit, body.force, j, fetcher_factory))
    audit(db, user.username, "enrich_batch", "discovery", job["id"], body.model_dump(),
          client_ip(request), cid)
    db.commit()
    return job


# ---------------------------------------------------------------- lead qualifier

@router.post("/businesses/{business_id}/score")
def score_one(business_id: int, db: Session = Depends(get_db),
              _: User = Depends(get_current_user),
              client: Client = Depends(get_current_client)):
    biz = get_business_or_404(db, client, business_id)
    result = qualifier.apply_score(db, biz, client)
    if result is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Opted-out leads are not scored")
    db.commit()
    return {"score": result.score, "temperature": result.temperature,
            "explanation": result.explanation, "breakdown": result.breakdown(),
            "lead_status": biz.lead.status}


class ScoreAllRequest(BaseModel):
    only_unscored: bool = False


@router.post("/score-all")
def score_all(body: ScoreAllRequest, request: Request, db: Session = Depends(get_db),
              user: User = Depends(get_current_user),
              client: Client = Depends(get_current_client)):
    counts = qualifier.score_all(db, client, body.only_unscored)
    audit(db, user.username, "score_all", "leads", details=counts, ip=client_ip(request),
          client_id=client.id)
    db.commit()
    return counts


@router.get("/businesses/{business_id}/scores")
def score_history(business_id: int, db: Session = Depends(get_db),
                  _: User = Depends(get_current_user),
                  client: Client = Depends(get_current_client)):
    biz = get_business_or_404(db, client, business_id)
    if not biz.lead:
        return []
    rows = db.scalars(select(LeadScore).where(LeadScore.lead_id == biz.lead.id)
                      .order_by(LeadScore.created_at.desc(), LeadScore.id.desc())).all()
    return [{"id": r.id, "score": r.score, "temperature": r.temperature,
             "explanation": r.explanation, "breakdown": r.breakdown, "scored_by": r.scored_by,
             "created_at": r.created_at.isoformat()} for r in rows]


# ---------------------------------------------------------------- business analyst

@router.post("/businesses/{business_id}/analyze")
def analyze_one(business_id: int, request: Request, db: Session = Depends(get_db),
                user: User = Depends(get_current_user),
                client: Client = Depends(get_current_client),
                ai_factory=Depends(get_ai_factory)):
    biz = get_business_or_404(db, client, business_id)
    analysis = analyst.analyze_business(db, client, biz, ai_factory)
    audit(db, user.username, "analyze", "business", biz.id,
          {"generated_by": analysis["generated_by"]}, client_ip(request), client.id)
    db.commit()
    return analysis


class AnalyzeBatchRequest(BaseModel):
    limit: int = Field(default=10, ge=1, le=100)
    min_score: int = Field(default=40, ge=0, le=100)


@router.post("/analyze", status_code=202)
def analyze_batch(body: AnalyzeBatchRequest, request: Request, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user),
                  client: Client = Depends(get_current_client),
                  ai_factory=Depends(get_ai_factory)):
    cid = client.id
    job = _start("analyze", cid, body.model_dump(), lambda j: analyst.run_analyze_batch(
        cid, body.limit, body.min_score, j, ai_factory))
    audit(db, user.username, "analyze_batch", "leads", job["id"], body.model_dump(),
          client_ip(request), cid)
    db.commit()
    return job
