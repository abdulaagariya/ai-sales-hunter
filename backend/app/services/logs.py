"""Audit trail (user actions) and agent activity logs."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from ..enums import AgentName, LogLevel
from ..models import AgentLog, AuditLog


def audit(db: Session, username: str | None, action: str, entity: str | None = None,
          entity_id: Any = None, details: dict | None = None, ip: str | None = None,
          client_id: int | None = None) -> None:
    """Add an audit entry to the session; the caller commits."""
    db.add(AuditLog(
        client_id=client_id, username=username, action=action, entity=entity,
        entity_id=None if entity_id is None else str(entity_id),
        details=details, ip_address=ip,
    ))


def agent_log(db: Session, client_id: int | None, agent: AgentName | str, action: str,
              message: str, level: LogLevel | str = LogLevel.INFO, details: dict | None = None,
              business_id: int | None = None) -> None:
    db.add(AgentLog(client_id=client_id, agent=str(agent), action=action, level=str(level), message=message,
                    details=details, business_id=business_id))
