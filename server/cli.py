"""Management commands: initialize DB, create admin and issue enrollment tokens."""
from __future__ import annotations

import argparse
import getpass
from datetime import datetime, timedelta, timezone

from werkzeug.security import generate_password_hash

from . import create_app
from .db import get_db, init_db, utc_now
from .security import new_secret, token_hash


def command_init_db(_args):
    app = create_app()
    with app.app_context():
        init_db()
    print("Database initialized.")


def command_create_admin(args):
    username = args.username.strip()
    if not username or len(username) > 80:
        raise SystemExit("Username must be between 1 and 80 characters.")
    password = getpass.getpass("New admin password: ")
    confirm = getpass.getpass("Confirm password: ")
    if len(password) < 12:
        raise SystemExit("Use a password with at least 12 characters.")
    if password != confirm:
        raise SystemExit("Passwords do not match.")
    app = create_app()
    with app.app_context():
        db = get_db()
        try:
            db.execute(
                "INSERT INTO admins (username, password_hash, created_at) VALUES (?, ?, ?)",
                (username, generate_password_hash(password), utc_now()),
            )
            db.commit()
        except Exception as exc:
            db.rollback()
            raise SystemExit(f"Could not create administrator: {exc}")
    print(f"Administrator '{username}' created.")


def command_create_enrollment(args):
    label = args.label.strip()
    if not label or len(label) > 80:
        raise SystemExit("Label must be between 1 and 80 characters.")
    if not 1 <= args.expires_hours <= 72:
        raise SystemExit("--expires-hours must be between 1 and 72.")
    raw = new_secret()
    now = datetime.now(timezone.utc)
    expires = (now + timedelta(hours=args.expires_hours)).isoformat(timespec="seconds")
    app = create_app()
    with app.app_context():
        db = get_db()
        db.execute(
            """INSERT INTO device_tokens (device_id, token_hash, token_type, label, created_at, expires_at)
               VALUES (NULL, ?, 'enrollment', ?, ?, ?)""",
            (token_hash(raw), label, now.isoformat(timespec="seconds"), expires),
        )
        db.commit()
    print("ENROLLMENT TOKEN (copy now; it cannot be displayed again):")
    print(raw)
    print(f"Label: {label}\nExpires: {expires}")


def command_list_devices(_args):
    app = create_app()
    with app.app_context():
        rows = get_db().execute(
            "SELECT label, device_name, status, ip_address, last_seen_at FROM devices ORDER BY label"
        ).fetchall()
        if not rows:
            print("No devices registered.")
        for row in rows:
            print(f"{row['label'] or row['device_name']}: {row['status']} | {row['ip_address'] or 'IP unknown'} | {row['last_seen_at'] or 'Never seen'}")


def main():
    parser = argparse.ArgumentParser(prog="python -m server.cli", description="Smart Lab Remote Admin management commands")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init-db", help="Initialize the SQLite database").set_defaults(func=command_init_db)
    create_admin = commands.add_parser("create-admin", help="Create an administrator login")
    create_admin.add_argument("--username", required=True)
    create_admin.set_defaults(func=command_create_admin)
    enrollment = commands.add_parser("create-enrollment", help="Create a one-time client enrollment token")
    enrollment.add_argument("--label", required=True, help="Computer label, such as PC-01")
    enrollment.add_argument("--expires-hours", type=int, default=24)
    enrollment.set_defaults(func=command_create_enrollment)
    commands.add_parser("list-devices", help="List registered computers").set_defaults(func=command_list_devices)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
