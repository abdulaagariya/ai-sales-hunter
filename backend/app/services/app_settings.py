"""Machine-wide settings shared by all clients (currently: the local AI model).

Client-specific settings (branding, WhatsApp profile, templates, targeting, scoring)
live in the client profile - see services/clients.py.
"""
from __future__ import annotations

import json
import re

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import AppSetting

# Models the Settings page offers. Any valid Ollama tag is also accepted.
RECOMMENDED_MODELS = [
    {"name": "qwen3:8b", "size_gb": 5.2, "default": True,
     "note": "Default. Best Arabic and Hindi quality (Hindi still needs human review). "
             "Needs about 8 GB free RAM."},
    {"name": "qwen2.5:7b", "size_gb": 4.7, "default": False,
     "note": "About twice as fast for English and Arabic; weaker Arabic and poor Hindi."},
    {"name": "qwen2.5:3b", "size_gb": 1.9, "default": False,
     "note": "Lighter and faster. For weaker PCs with 8-16 GB RAM."},
    {"name": "qwen2.5:1.5b", "size_gb": 1.0, "default": False,
     "note": "Minimum. For very constrained PCs; weaker writing quality."},
]
_MODEL_TAG = re.compile(r"^[a-z0-9][a-z0-9._/-]*(:[a-z0-9][a-z0-9._-]*)?$")


class SystemSettings(BaseModel):
    ollama_model: str = Field(default_factory=lambda: get_settings().ollama_model, max_length=80)
    ai_temperature: float = Field(default=0.4, ge=0.0, le=1.5)

    @field_validator("ollama_model")
    @classmethod
    def _model_tag(cls, v: str) -> str:
        v = v.strip().lower()
        if not _MODEL_TAG.match(v):
            raise ValueError("Invalid Ollama model name")
        return v


def load_system_settings(db: Session) -> SystemSettings:
    stored = {}
    for row in db.scalars(select(AppSetting)).all():
        if row.key in SystemSettings.model_fields and row.value is not None:
            try:
                stored[row.key] = json.loads(row.value)
            except json.JSONDecodeError:
                continue
    good: dict = {}
    for k, v in stored.items():  # ignore individually corrupt values
        try:
            SystemSettings(**{**good, k: v})
            good[k] = v
        except ValueError:
            pass
    return SystemSettings(**good)


def save_system_settings(db: Session, new: SystemSettings) -> SystemSettings:
    for key, value in new.model_dump(mode="json").items():
        payload = json.dumps(value)
        row = db.get(AppSetting, key)
        if row is None:
            db.add(AppSetting(key=key, value=payload))
        else:
            row.value = payload
    db.flush()
    return new
