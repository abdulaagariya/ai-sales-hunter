"""Reset (or create) a local admin account from the command line.

Usage:  .venv\\Scripts\\python scripts\\reset_admin_password.py <username>
The password is asked for interactively and never echoed or stored in plain text.
"""
from __future__ import annotations

import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from sqlalchemy import select  # noqa: E402

from app.database import SessionLocal, init_db  # noqa: E402
from app.models import User  # noqa: E402
from app.security import hash_password, validate_password_strength  # noqa: E402


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    username = sys.argv[1]
    pw = getpass.getpass("New password: ")
    if pw != getpass.getpass("Repeat password: "):
        print("Passwords do not match.")
        return 1
    try:
        validate_password_strength(pw, username)
    except ValueError as exc:
        print(exc)
        return 1
    init_db()
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == username))
        if user:
            user.password_hash = hash_password(pw)
            user.is_active = True
            user.must_change_password = False
            print(f"Password updated for '{username}'.")
        else:
            db.add(User(username=username, password_hash=hash_password(pw)))
            print(f"Admin '{username}' created.")
        db.commit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
