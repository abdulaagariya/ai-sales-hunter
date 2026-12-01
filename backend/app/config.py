"""Application configuration loaded from environment variables / project-root .env."""
from __future__ import annotations

import secrets
from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
BACKUP_DIR = DATA_DIR / "backups"
IMPORT_DIR = DATA_DIR / "imports"

_PLACEHOLDER_SECRET = "change-me-generate-a-long-random-string"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    app_env: str = "development"
    database_url: str = f"sqlite:///{(DATA_DIR / 'saleshunter.db').as_posix()}"
    secret_key: str = ""
    access_token_minutes: int = 8 * 60
    admin_username: str = "admin"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen3:8b"
    frontend_origin: str = "http://localhost:5173"
    max_login_attempts: int = 5
    login_lockout_seconds: int = 300
    backup_dir: str = ""
    uploads_dir: str = ""
    overpass_url: str = ""

    def resolved_uploads_dir(self) -> Path:
        if not self.uploads_dir:
            return DATA_DIR / "uploads"
        p = Path(self.uploads_dir)
        return p if p.is_absolute() else (PROJECT_ROOT / p).resolve()

    def resolved_backup_dir(self) -> Path:
        if not self.backup_dir:
            return BACKUP_DIR
        p = Path(self.backup_dir)
        return p if p.is_absolute() else (PROJECT_ROOT / p).resolve()

    @field_validator("ollama_base_url")
    @classmethod
    def _local_ollama(cls, v: str) -> str:
        from urllib.parse import urlsplit
        host = (urlsplit(v).hostname or "").lower()
        if host not in {"localhost", "127.0.0.1", "::1"}:
            raise ValueError("OLLAMA_BASE_URL must be local (localhost); remote AI is not allowed")
        return v.rstrip("/")

    def resolved_database_url(self) -> str:
        """Make relative sqlite paths relative to the project root, not the CWD."""
        prefix = "sqlite:///"
        if self.database_url.startswith(prefix):
            raw = self.database_url[len(prefix):]
            if raw and raw != ":memory:" and not Path(raw).is_absolute():
                return prefix + (PROJECT_ROOT / raw).resolve().as_posix()
        return self.database_url

    def resolved_secret_key(self) -> str:
        """Use SECRET_KEY from env, otherwise a random key persisted under data/."""
        if self.secret_key and self.secret_key != _PLACEHOLDER_SECRET:
            return self.secret_key
        key_file = DATA_DIR / ".secret_key"
        if key_file.exists():
            return key_file.read_text(encoding="utf-8").strip()
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        key = secrets.token_urlsafe(64)
        key_file.write_text(key, encoding="utf-8")
        return key


@lru_cache
def get_settings() -> Settings:
    return Settings()
