"""Client profiles (white-label): list, create, update, logo upload."""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..models import Client, User
from ..security import get_current_user
from ..services import clients as svc
from ..services.logs import audit
from .auth import client_ip

router = APIRouter(prefix="/api/clients", tags=["clients"])

MAX_LOGO_BYTES = 1024 * 1024
# Raster formats only: SVG can carry scripts.
_LOGO_SIGNATURES = {
    b"\x89PNG\r\n\x1a\n": ("png", "image/png"),
    b"\xff\xd8\xff": ("jpg", "image/jpeg"),
}
_MEDIA_TYPES = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp"}


def logo_dir(client: Client):
    return get_settings().resolved_uploads_dir() / "clients" / client.slug


def _sniff_image(head: bytes) -> str | None:
    for sig, (ext, _) in _LOGO_SIGNATURES.items():
        if head.startswith(sig):
            return ext
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    return None


def _client_or_404(db: Session, client_id: int) -> Client:
    c = db.get(Client, client_id)
    if not c:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Client not found")
    return c


@router.get("", response_model=list[svc.ClientOut])
def list_clients(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return [svc.client_out(c) for c in db.scalars(select(Client).order_by(Client.id)).all()]


@router.post("", response_model=svc.ClientOut, status_code=201)
def create_client(body: svc.ClientCreate, request: Request, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    try:
        c = svc.create_client(db, body)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    audit(db, user.username, "create", "client", c.id, {"slug": c.slug}, client_ip(request), c.id)
    db.commit()
    return svc.client_out(c)


@router.get("/{client_id}", response_model=svc.ClientOut)
def get_client(client_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return svc.client_out(_client_or_404(db, client_id))


@router.patch("/{client_id}", response_model=svc.ClientOut)
def update_client(client_id: int, body: svc.ClientUpdate, request: Request,
                  db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    c = _client_or_404(db, client_id)
    data = body.model_dump(exclude_unset=True, mode="json")
    targeting = body.targeting or svc.Targeting(**c.targeting)
    rules = body.scoring_rules or svc.ScoringRules(**c.scoring_rules)
    brands = body.brands if body.brands is not None else svc.client_brands(c)
    try:
        svc.check_scoring_against_targeting(targeting, rules)
        svc.check_brands(brands, targeting)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    if body.messaging is not None:
        old = svc.Messaging(**c.messaging)
        new = data["messaging"]
        if (new["business_whatsapp_number"] != old.business_whatsapp_number
                and old.business_whatsapp_number and old.whatsapp_number_confirmed
                and new["whatsapp_number_confirmed"]):
            # A different number needs a fresh, explicit confirmation.
            new["whatsapp_number_confirmed"] = False
    for k, v in data.items():
        setattr(c, k, v)
    audit(db, user.username, "update", "client", c.id, {"fields": sorted(data)},
          client_ip(request), c.id)
    db.commit()
    return svc.client_out(c)


@router.post("/{client_id}/logo", response_model=svc.ClientOut)
async def upload_logo(client_id: int, request: Request, file: UploadFile = File(...),
                      db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    c = _client_or_404(db, client_id)
    data = await file.read(MAX_LOGO_BYTES + 1)
    save_logo(c, data)
    audit(db, user.username, "upload_logo", "client", c.id, {"bytes": len(data)},
          client_ip(request), c.id)
    db.commit()
    return svc.client_out(c)


def save_logo(c: Client, data: bytes) -> None:
    """Validate (size + real image signature) and store a client's logo."""
    if len(data) > MAX_LOGO_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Logo must be 1 MB or smaller")
    ext = _sniff_image(data[:16])
    if not ext:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                            "Logo must be a PNG, JPEG or WebP image")
    folder = logo_dir(c)
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("logo.*"):
        old.unlink()
    (folder / f"logo.{ext}").write_bytes(data)
    c.logo_filename = f"logo.{ext}"


def get_fetcher():
    """Overridden in tests."""
    from ..services.fetcher import SafeFetcher
    return SafeFetcher()


@router.post("/{client_id}/logo/from-website", response_model=svc.ClientOut)
def logo_from_website(client_id: int, request: Request, db: Session = Depends(get_db),
                      user: User = Depends(get_current_user), fetcher=Depends(get_fetcher)):
    """Import the logo the client publishes on its own website (robots.txt respected)."""
    from ..services.fetcher import FetchBlocked, FetchFailed
    from ..services.logo_import import import_logo
    c = _client_or_404(db, client_id)
    if not c.website:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Set the client's website first")
    try:
        with fetcher:
            data, source = import_logo(fetcher, c.website)
    except FetchBlocked as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from None
    except FetchFailed as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from None
    save_logo(c, data)
    audit(db, user.username, "import_logo", "client", c.id, {"source": source, "bytes": len(data)},
          client_ip(request), c.id)
    db.commit()
    return svc.client_out(c)


@router.get("/{client_id}/logo")
def get_logo(client_id: int, db: Session = Depends(get_db)):
    """Public so the login screen and <img> tags can show the brand logo."""
    c = _client_or_404(db, client_id)
    if not c.logo_filename:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No logo uploaded")
    path = logo_dir(c) / c.logo_filename
    if not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Logo file missing")
    ext = c.logo_filename.rsplit(".", 1)[-1]
    return FileResponse(path, media_type=_MEDIA_TYPES.get(ext, "application/octet-stream"),
                        headers={"X-Content-Type-Options": "nosniff"})
