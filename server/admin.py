"""Admin web pages and authentication."""
from __future__ import annotations

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from .db import get_db, utc_now
from .security import csrf_token, require_admin, require_csrf

admin_bp = Blueprint("admin", __name__)


@admin_bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        require_csrf()
        username = request.form.get("username", "").strip()[:80]
        password = request.form.get("password", "")
        if not username or not password or len(password) > 256:
            flash("Invalid username or password.", "danger")
            return render_template("login.html"), 401
        db = get_db()
        admin = db.execute("SELECT * FROM admins WHERE username = ?", (username,)).fetchone()
        if not admin or not check_password_hash(admin["password_hash"], password):
            flash("Invalid username or password.", "danger")
            return render_template("login.html"), 401
        session.clear()
        session.permanent = True
        session["admin_id"] = admin["id"]
        session["admin_username"] = admin["username"]
        csrf_token()
        db.execute("UPDATE admins SET last_login_at = ? WHERE id = ?", (utc_now(), admin["id"]))
        db.execute(
            "INSERT INTO audit_logs (admin_id, action, details_json, ip_address, created_at) VALUES (?, 'admin_login', '{}', ?, ?)",
            (admin["id"], request.remote_addr, utc_now()),
        )
        db.commit()
        return redirect(url_for("admin.dashboard"))
    return render_template("login.html")


@admin_bp.post("/logout")
@require_admin
def logout():
    require_csrf()
    db = get_db()
    db.execute(
        "INSERT INTO audit_logs (admin_id, action, details_json, ip_address, created_at) VALUES (?, 'admin_logout', '{}', ?, ?)",
        (session.get("admin_id"), request.remote_addr, utc_now()),
    )
    db.commit()
    session.clear()
    return redirect(url_for("admin.login"))


@admin_bp.get("/dashboard")
@require_admin
def dashboard():
    return render_template("dashboard.html", admin_username=session.get("admin_username", "Admin"))


@admin_bp.get("/devices/<device_id>")
@require_admin
def device_detail(device_id: str):
    db = get_db()
    device = db.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
    if not device:
        return render_template("not_found.html"), 404
    return render_template("device_detail.html", device=device, admin_username=session.get("admin_username", "Admin"))
