"""Password hashing, JWT tokens, login throttling and the auth dependency."""
from __future__ import annotations

import threading
import time
from datetime import timedelta

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .database import get_db
from .models import User

ALGORITHM = "HS256"
MIN_PASSWORD_LENGTH = 10

# Passwords that are published (docs, demos) or trivially guessable. Logging in with one
# forces an immediate password change; they are refused as new passwords.
KNOWN_DEFAULT_PASSWORDS = {
    "str0ngpassw0rd", "strongpassword", "password123", "password1234", "passw0rd123",
    "admin12345", "admin123456", "administrator1", "changeme123", "welcome123",
    "qwerty12345", "1234567890a", "letmein12345", "saleshunter1", "saleshunter123",
}
# Routes a user who must change their password may still call.
PASSWORD_CHANGE_ALLOWED = {"/api/auth/me", "/api/auth/change-password"}


def is_default_password(username: str, password: str) -> bool:
    low = password.lower()
    return low in KNOWN_DEFAULT_PASSWORDS or (len(username) >= 3 and username.lower() in low)

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/token")


def hash_password(password: str) -> str:
    # bcrypt only uses the first 72 bytes; reject longer to avoid silent truncation.
    raw = password.encode("utf-8")
    if len(raw) > 72:
        raise ValueError("password too long (max 72 bytes)")
    return bcrypt.hashpw(raw, bcrypt.gensalt(rounds=12)).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("ascii"))
    except ValueError:
        return False


def validate_password_strength(password: str, username: str = "") -> None:
    if is_default_password(username, password):
        raise ValueError("This password is a known default or contains the username; choose another")
    problems = []
    if len(password) < MIN_PASSWORD_LENGTH:
        problems.append(f"at least {MIN_PASSWORD_LENGTH} characters")
    if not any(c.isalpha() for c in password):
        problems.append("a letter")
    if not any(c.isdigit() for c in password):
        problems.append("a number")
    if len(password.encode("utf-8")) > 72:
        problems.append("at most 72 bytes")
    if problems:
        raise ValueError("Password needs " + ", ".join(problems))


def create_access_token(username: str) -> str:
    settings = get_settings()
    now = int(time.time())
    payload = {
        "sub": username,
        "iat": now,
        "exp": now + int(timedelta(minutes=settings.access_token_minutes).total_seconds()),
    }
    return jwt.encode(payload, settings.resolved_secret_key(), algorithm=ALGORITHM)


def get_current_user(request: Request, token: str = Depends(oauth2_scheme),
                     db: Session = Depends(get_db)) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, get_settings().resolved_secret_key(), algorithms=[ALGORITHM])
    except jwt.PyJWTError:
        raise unauthorized from None
    username = payload.get("sub")
    if not username:
        raise unauthorized
    user = db.scalar(select(User).where(User.username == username))
    if not user or not user.is_active:
        raise unauthorized
    if user.must_change_password and request.url.path not in PASSWORD_CHANGE_ALLOWED:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            {"code": "password_change_required",
                             "message": "Change your password before continuing."})
    return user


class LoginThrottle:
    """In-memory lockout after repeated failed logins (per username + IP)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._failures: dict[str, list[float]] = {}

    def _key(self, username: str, ip: str) -> str:
        return f"{username.lower()}|{ip}"

    def locked_for(self, username: str, ip: str) -> int:
        s = get_settings()
        with self._lock:
            recent = [t for t in self._failures.get(self._key(username, ip), [])
                      if time.time() - t < s.login_lockout_seconds]
            self._failures[self._key(username, ip)] = recent
            if len(recent) >= s.max_login_attempts:
                return int(s.login_lockout_seconds - (time.time() - recent[0])) + 1
            return 0

    def fail(self, username: str, ip: str) -> None:
        with self._lock:
            self._failures.setdefault(self._key(username, ip), []).append(time.time())

    def reset(self, username: str, ip: str) -> None:
        with self._lock:
            self._failures.pop(self._key(username, ip), None)

    def clear(self) -> None:
        with self._lock:
            self._failures.clear()


login_throttle = LoginThrottle()
