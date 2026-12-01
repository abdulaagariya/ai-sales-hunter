"""Authentication: first-run admin setup, login, current user, password change."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db, utcnow
from ..models import User
from ..schemas import ChangePasswordRequest, SetupRequest, TokenResponse, UserOut
from ..security import (
    create_access_token, get_current_user, hash_password, is_default_password, login_throttle,
    validate_password_strength, verify_password,
)
from ..services.logs import audit

router = APIRouter(prefix="/api/auth", tags=["auth"])

# Constant hash so failed lookups take as long as real password checks.
_DUMMY_HASH = hash_password("timing-equaliser-0")


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.get("/status")
def auth_status(db: Session = Depends(get_db)) -> dict:
    """Public: tells the UI whether first-run admin setup is still required."""
    users = db.scalar(select(func.count(User.id))) or 0
    return {"setup_required": users == 0}


@router.post("/setup", response_model=TokenResponse, status_code=201)
def first_run_setup(body: SetupRequest, request: Request, db: Session = Depends(get_db)):
    """Create the first admin account. Only works while no users exist."""
    if (db.scalar(select(func.count(User.id))) or 0) > 0:
        raise HTTPException(status.HTTP_409_CONFLICT, "Setup already completed")
    try:
        validate_password_strength(body.password, body.username)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    user = User(username=body.username, password_hash=hash_password(body.password),
                last_login_at=utcnow())
    db.add(user)
    audit(db, body.username, "admin_setup", "user", body.username, ip=client_ip(request))
    db.commit()
    return TokenResponse(access_token=create_access_token(user.username), username=user.username)


@router.post("/token", response_model=TokenResponse)
def login(request: Request, form: OAuth2PasswordRequestForm = Depends(),
          db: Session = Depends(get_db)):
    ip = client_ip(request)
    wait = login_throttle.locked_for(form.username, ip)
    if wait:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            f"Too many failed attempts. Try again in {wait} seconds.")
    user = db.scalar(select(User).where(User.username == form.username))
    ok = verify_password(form.password, user.password_hash if user else _DUMMY_HASH)
    if not user or not ok or not user.is_active:
        login_throttle.fail(form.username, ip)
        audit(db, form.username, "login_failed", "user", form.username, ip=ip)
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect username or password",
                            headers={"WWW-Authenticate": "Bearer"})
    login_throttle.reset(form.username, ip)
    user.last_login_at = utcnow()
    if is_default_password(user.username, form.password):
        user.must_change_password = True
    audit(db, user.username, "login", "user", user.username, ip=ip)
    db.commit()
    return TokenResponse(access_token=create_access_token(user.username), username=user.username)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


@router.post("/change-password", status_code=204)
def change_password(body: ChangePasswordRequest, request: Request,
                    user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is incorrect")
    if body.new_password == body.current_password:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            "The new password must be different from the current one")
    try:
        validate_password_strength(body.new_password, user.username)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    user.password_hash = hash_password(body.new_password)
    user.must_change_password = False
    audit(db, user.username, "password_changed", "user", user.username, ip=client_ip(request))
    db.commit()


@router.get("/branding")
def public_branding(client_id: int | None = None, db: Session = Depends(get_db)) -> dict | None:
    """Public: name, logo and colours of the active client for the login screen.

    Only branding is returned (no customer data). Falls back to the first active client;
    returns null when no client exists.
    """
    from ..models import Client
    c = db.get(Client, client_id) if client_id else None
    if not c or not c.is_active:
        c = db.scalar(select(Client).where(Client.is_active.is_(True)).order_by(Client.id))
    if not c:
        return None
    return {"id": c.id, "name": c.name, "tagline": c.tagline, "has_logo": bool(c.logo_filename),
            "branding": c.branding}
