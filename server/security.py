"""Authentication, token and CSRF helpers."""
from __future__ import annotations

import hashlib
import hmac
import secrets
from functools import wraps

from flask import abort, g, jsonify, request, session

from .db import get_db


def new_secret() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def safe_equal(left: str, right: str) -> bool:
    return hmac.compare_digest(left.encode("utf-8"), right.encode("utf-8"))


def is_admin_logged_in() -> bool:
    return bool(session.get("admin_id"))


def require_admin(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not is_admin_logged_in():
            if request.path.startswith("/api/"):
                return jsonify({"error": "Admin login required."}), 401
            from flask import redirect, url_for
            return redirect(url_for("admin.login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def csrf_token() -> str:
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(24)
    return session["csrf_token"]


def require_csrf() -> None:
    expected = session.get("csrf_token", "")
    supplied = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token", "")
    if not expected or not supplied or not safe_equal(expected, supplied):
        abort(400, description="Invalid or missing CSRF token.")


def require_agent(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            return jsonify({"error": "Missing agent bearer token."}), 401
        raw_token = auth[7:].strip()
        if not raw_token or len(raw_token) > 256:
            return jsonify({"error": "Invalid agent token."}), 401
        db = get_db()
        row = db.execute(
            """SELECT dt.device_id, dt.token_hash, d.device_name
               FROM device_tokens dt JOIN devices d ON d.id = dt.device_id
               WHERE dt.token_hash = ? AND dt.token_type = 'agent'
                 AND dt.revoked_at IS NULL""",
            (token_hash(raw_token),),
        ).fetchone()
        if not row or not safe_equal(row["token_hash"], token_hash(raw_token)):
            return jsonify({"error": "Invalid or revoked agent token."}), 401
        g.agent_device_id = row["device_id"]
        g.agent_device_name = row["device_name"]
        return view(*args, **kwargs)
    return wrapped
