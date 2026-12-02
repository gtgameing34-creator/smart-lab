"""Flask application factory for Smart Lab Remote Admin."""
from __future__ import annotations

import os
import traceback
from pathlib import Path

from flask import Flask, redirect, render_template, request, session, url_for

from .admin import admin_bp
from .api import api_bp
from .db import close_db, init_db
from .security import csrf_token, is_admin_logged_in


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)

    app.config.from_mapping(
        SECRET_KEY=os.environ.get("LAB_SECRET_KEY") or "",
        DATABASE=os.environ.get("LAB_DB_PATH") or str(Path(app.instance_path) / "smartlab.sqlite3"),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Strict",
        SESSION_COOKIE_SECURE=os.environ.get("LAB_COOKIE_SECURE") == "1",
        PERMANENT_SESSION_LIFETIME=60 * 60 * 8,
        ONLINE_THRESHOLD_SECONDS=35,
        HEARTBEAT_INTERVAL_SECONDS=10,
        MAX_CONTENT_LENGTH=64 * 1024,
    )
    if test_config:
        app.config.update(test_config)
    if not app.config.get("SECRET_KEY"):
        # Suitable for local development only. Set LAB_SECRET_KEY for persistent sessions.
        app.config["SECRET_KEY"] = os.urandom(32)
        app.logger.warning("LAB_SECRET_KEY is not set; sessions will reset when the server restarts.")

    app.teardown_appcontext(close_db)
    app.register_blueprint(admin_bp)
    app.register_blueprint(api_bp)

    @app.context_processor
    def inject_helpers():
        return {"csrf_token": csrf_token}

    @app.get("/")
    def index():
        return redirect(url_for("admin.dashboard" if is_admin_logged_in() else "admin.login"))

    @app.errorhandler(413)
    def too_large(_error):
        return {"error": "Request body is too large."}, 413

    @app.errorhandler(400)
    def bad_request(error):
        if request.path.startswith("/api/"):
            return {"error": getattr(error, "description", "Bad request.")}, 400
        return render_template("not_found.html"), 400

    @app.errorhandler(404)
    def not_found(_error):
        if request.path.startswith("/api/"):
            return {"error": "API endpoint not found. Confirm that the latest Smart Lab Remote Admin server is running."}, 404
        return render_template("not_found.html"), 404

    @app.errorhandler(405)
    def method_not_allowed(_error):
        if request.path.startswith("/api/"):
            return {"error": "HTTP method not allowed for this API endpoint."}, 405
        return render_template("not_found.html"), 405

    @app.errorhandler(500)
    def internal_server_error(error):
        original = getattr(error, "original_exception", None)
        if original is not None:
            details = "".join(traceback.format_exception(type(original), original, original.__traceback__))
            app.logger.error("Unhandled exception on %s:\n%s", request.path, details)
        else:
            app.logger.exception("HTTP 500 while handling %s", request.path)
        if request.path.startswith("/api/"):
            return {"error": "Internal server error. See the Admin CMD window for the Python traceback."}, 500
        return render_template("not_found.html"), 500

    with app.app_context():
        init_db()
        # Optional bootstrap admin. Prefer `python -m server.cli create-admin` for production.
        username = os.environ.get("LAB_ADMIN_USERNAME")
        password = os.environ.get("LAB_ADMIN_PASSWORD")
        if username and password:
            from werkzeug.security import generate_password_hash
            from .db import get_db, utc_now

            db = get_db()
            exists = db.execute("SELECT id FROM admins WHERE username = ?", (username,)).fetchone()
            if not exists:
                db.execute(
                    "INSERT INTO admins (username, password_hash, created_at) VALUES (?, ?, ?)",
                    (username, generate_password_hash(password), utc_now()),
                )
                db.commit()
                app.logger.info("Bootstrap administrator '%s' created.", username)

    return app
