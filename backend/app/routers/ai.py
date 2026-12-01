"""Local AI (Ollama): status, test generation and model downloads."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..database import get_db
from ..enums import AgentName, Language, LogLevel
from ..models import User
from ..security import get_current_user
from ..services import ai
from ..services.app_settings import RECOMMENDED_MODELS, SystemSettings, load_system_settings
from ..services.logs import agent_log, audit
from .auth import client_ip

router = APIRouter(prefix="/api/system/ai", tags=["local-ai"])

# Neutral prompts: they must not lead the model to invent company names or claims.
_TEST_PROMPTS = {
    "en": "Write one short, polite sentence thanking a business partner for their time. "
          "Do not mention any company, product, price or place.",
    "ar": "اكتب جملة واحدة قصيرة ومهذبة تشكر فيها شريك عمل على وقته. "
          "لا تذكر أي شركة أو منتج أو سعر أو مكان.",
    "hi": "किसी व्यावसायिक साझेदार को उनके समय के लिए धन्यवाद देते हुए एक छोटा, विनम्र वाक्य लिखें। "
          "किसी कंपनी, उत्पाद, कीमत या स्थान का उल्लेख न करें।",
}


def get_ai_client() -> ai.OllamaClient:
    return ai.OllamaClient()


class TestRequest(BaseModel):
    language: Language = Language.EN
    prompt: str | None = Field(default=None, max_length=1000)


class PullRequest(BaseModel):
    model: str = Field(max_length=80)


@router.get("/status")
def ai_status(db: Session = Depends(get_db), _: User = Depends(get_current_user),
              client: ai.OllamaClient = Depends(get_ai_client)):
    """Is Ollama running, which models are installed, and which one will be used."""
    settings = load_system_settings(db)
    result = {
        "base_url": client.base_url, "reachable": False, "version": None,
        "configured_model": settings.ollama_model, "active_model": None,
        "configured_model_installed": False, "fallback_used": False,
        "installed_models": [], "loaded_models": [],
        "recommended_models": RECOMMENDED_MODELS, "message": None,
    }
    try:
        with client:
            result["version"] = client.version()
            result["reachable"] = True
            result["installed_models"] = client.installed_models()
            result["loaded_models"] = client.loaded_models()
            try:
                active, fell_back = client.resolve_model(settings.ollama_model)
                result.update(active_model=active, fallback_used=fell_back,
                              configured_model_installed=not fell_back)
                if fell_back:
                    result["message"] = (f"'{settings.ollama_model}' is not installed; "
                                         f"'{active}' will be used until it is.")
            except ai.AIModelMissing as exc:
                result["message"] = str(exc)
    except ai.AIUnavailable as exc:
        result["message"] = str(exc) + " Start Ollama from the Start menu."
    return result


@router.post("/test")
def ai_test(body: TestRequest, request: Request, db: Session = Depends(get_db),
            user: User = Depends(get_current_user),
            client: ai.OllamaClient = Depends(get_ai_client)):
    """Run a short generation to prove the local AI works (no customer data is used)."""
    settings: SystemSettings = load_system_settings(db)
    prompt = body.prompt or _TEST_PROMPTS[body.language]
    try:
        with client:
            res = client.chat(prompt, model=settings.ollama_model, language=body.language,
                              temperature=settings.ai_temperature, max_tokens=200,
                              system="You are a helpful B2B sales assistant. Be concise.")
    except ai.AIUnavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from None
    except ai.AIModelMissing as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    except ai.AIError as exc:
        agent_log(db, None, AgentName.SYSTEM, "ai_test", str(exc), LogLevel.ERROR)
        db.commit()
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from None
    agent_log(db, None, AgentName.SYSTEM, "ai_test",
              f"AI test OK with {res.model} in {res.duration_ms} ms",
              details={"language": body.language, "tokens": res.output_tokens,
                       "warnings": res.warnings})
    audit(db, user.username, "ai_test", "system", res.model, ip=client_ip(request))
    db.commit()
    return {"text": res.text, "model": res.model, "requested_model": res.requested_model,
            "duration_ms": res.duration_ms, "output_tokens": res.output_tokens,
            "fallback_used": res.fallback_used, "warnings": res.warnings,
            "language_ok": ai.script_matches(res.text, body.language)}


@router.post("/pull", status_code=202)
def ai_pull(body: PullRequest, request: Request, db: Session = Depends(get_db),
            user: User = Depends(get_current_user)):
    """Download a model in the background (e.g. qwen2.5:3b for weaker PCs)."""
    try:
        model = SystemSettings(ollama_model=body.model).ollama_model
    except ValueError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Invalid model name") from None
    job = ai.pull_manager.start(model)
    audit(db, user.username, "ai_pull", "system", model, ip=client_ip(request))
    db.commit()
    return job.as_dict()


@router.get("/pull/{model:path}")
def ai_pull_status(model: str, _: User = Depends(get_current_user)):
    job = ai.pull_manager.get(model)
    if not job:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No download started for this model")
    return job.as_dict()
