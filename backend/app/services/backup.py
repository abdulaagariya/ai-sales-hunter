"""SQLite backup using the online backup API (safe while the app is running)."""
from __future__ import annotations

import re
import sqlite3
from datetime import datetime
from pathlib import Path

from ..config import get_settings

_BACKUP_NAME = re.compile(r"^saleshunter-\d{8}-\d{6}(-\d+)?\.db$")


def _db_path() -> Path:
    url = get_settings().resolved_database_url()
    if not url.startswith("sqlite:///"):
        raise RuntimeError("Backups are only supported for SQLite")
    return Path(url[len("sqlite:///"):])


def create_backup(backup_dir: Path | None = None) -> Path:
    backup_dir = backup_dir or get_settings().resolved_backup_dir()
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = backup_dir / f"saleshunter-{stamp}.db"
    n = 1
    while target.exists():
        target = backup_dir / f"saleshunter-{stamp}-{n}.db"
        n += 1
    src = sqlite3.connect(_db_path())
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return target


def list_backups(backup_dir: Path | None = None) -> list[dict]:
    backup_dir = backup_dir or get_settings().resolved_backup_dir()
    if not backup_dir.exists():
        return []
    items = []
    for p in sorted(backup_dir.glob("saleshunter-*.db"), reverse=True):
        if _BACKUP_NAME.match(p.name):
            st = p.stat()
            items.append({"filename": p.name, "size_bytes": st.st_size,
                          "created_at": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds")})
    return items


def resolve_backup(filename: str, backup_dir: Path | None = None) -> Path | None:
    """Return the backup path only for a valid name inside the backup dir (no traversal)."""
    backup_dir = backup_dir or get_settings().resolved_backup_dir()
    if not _BACKUP_NAME.match(filename):
        return None
    p = (backup_dir / filename).resolve()
    if p.parent != backup_dir.resolve() or not p.is_file():
        return None
    return p


KEEP_AUTOMATIC = 30


def prune_backups(keep: int = KEEP_AUTOMATIC, backup_dir: Path | None = None) -> int:
    """Keep only the newest `keep` backups. Returns how many were removed."""
    backup_dir = backup_dir or get_settings().resolved_backup_dir()
    files = sorted((p for p in backup_dir.glob("saleshunter-*.db") if _BACKUP_NAME.match(p.name)),
                   key=lambda p: p.stat().st_mtime, reverse=True)
    for old in files[keep:]:
        old.unlink()
    return max(0, len(files) - keep)


def auto_backup(max_age_hours: float = 24.0) -> Path | None:
    """Back up at startup when the newest backup is older than `max_age_hours` (or missing)."""
    import time
    backup_dir = get_settings().resolved_backup_dir()
    newest = max((p.stat().st_mtime for p in backup_dir.glob("saleshunter-*.db")), default=None) \
        if backup_dir.exists() else None
    if newest and time.time() - newest < max_age_hours * 3600:
        return None
    if not _db_path().exists():
        return None
    path = create_backup(backup_dir)
    prune_backups(backup_dir=backup_dir)
    return path


def backup_info() -> dict:
    backup_dir = get_settings().resolved_backup_dir()
    items = list_backups(backup_dir)
    return {"folder": str(backup_dir), "count": len(items),
            "latest": items[0] if items else None, "keep_automatic": KEEP_AUTOMATIC}
