"""JSON API shared by the Admin dashboard and authorized client agents."""
from __future__ import annotations

import json
import math
import uuid
from datetime import datetime, timedelta, timezone

from flask import Blueprint, current_app, g, jsonify, request, session

from .db import get_db, utc_now
from .security import new_secret, require_admin, require_agent, require_csrf, token_hash

api_bp = Blueprint("api", __name__)

ALLOWED_TASKS = {"notification", "restart", "shutdown"}


def _json_object():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return None
    return data


def _bounded_text(value, field: str, max_length: int, required: bool = False):
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ValueError(f"{field} must be text.")
    value = value.strip()
    if required and not value:
        raise ValueError(f"{field} is required.")
    if len(value) > max_length:
        raise ValueError(f"{field} must be {max_length} characters or fewer.")
    return value


def _percent(value, field: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{field} must be a number between 0 and 100.")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field} must be a number between 0 and 100.")
    if not math.isfinite(number) or not 0 <= number <= 100:
        raise ValueError(f"{field} must be a number between 0 and 100.")
    return round(number, 2)


def _integer(value, field: str, minimum: int = 0, maximum: int = 10**10) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{field} must be an integer.")
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field} must be an integer.")
    if isinstance(value, float) and not value.is_integer():
        raise ValueError(f"{field} must be an integer.")
    if number < minimum or number > maximum:
        raise ValueError(f"{field} must be between {minimum} and {maximum}.")
    return number


def _audit(db, action: str, target_device_id=None, details=None, admin_id=None):
    db.execute(
        """INSERT INTO audit_logs (admin_id, action, target_device_id, details_json, ip_address, created_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (
            admin_id,
            action,
            target_device_id,
            json.dumps(details or {}, separators=(",", ":")),
            request.remote_addr,
            utc_now(),
        ),
    )


def refresh_device_statuses(db) -> None:
    """Mark stale online agents offline once and record a notification event."""
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=current_app.config["ONLINE_THRESHOLD_SECONDS"])
    rows = db.execute("SELECT id, device_name, last_seen_at FROM devices WHERE status = 'online'").fetchall()
    now = utc_now()
    for row in rows:
        try:
            last_seen = datetime.fromisoformat(row["last_seen_at"])
            if last_seen.tzinfo is None:
                last_seen = last_seen.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            last_seen = datetime.min.replace(tzinfo=timezone.utc)
        if last_seen < cutoff:
            db.execute(
                "UPDATE devices SET status = 'offline', last_status_change_at = ? WHERE id = ?",
                (now, row["id"]),
            )
            _audit(db, "device_offline", row["id"], {"device_name": row["device_name"], "last_seen_at": row["last_seen_at"]})
    db.commit()


def _device_dict(row):
    return {
        "id": row["id"],
        "device_name": row["device_name"],
        "label": row["label"],
        "ip_address": row["ip_address"],
        "operating_system": row["operating_system"],
        "agent_version": row["agent_version"],
        "status": row["status"],
        "cpu_percent": row["cpu_percent"],
        "ram_percent": row["ram_percent"],
        "disk_percent": row["disk_percent"],
        "uptime_seconds": row["uptime_seconds"],
        "registered_at": row["registered_at"],
        "last_seen_at": row["last_seen_at"],
        "last_status_change_at": row["last_status_change_at"],
    }


# ---------------------------- Agent endpoints ----------------------------

@api_bp.post("/api/agent/register")
def agent_register():
    data = _json_object()
    if data is None:
        return jsonify({"error": "A JSON object is required."}), 400
    try:
        enrollment_token = _bounded_text(data.get("enrollment_token"), "enrollment_token", 256, True)
        computer_name = _bounded_text(data.get("computer_name"), "computer_name", 120, True)
        operating_system = _bounded_text(data.get("operating_system", data.get("os", "Unknown")), "operating_system", 160)
        agent_version = _bounded_text(data.get("agent_version", "unknown"), "agent_version", 40)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    db = get_db()
    enrollment = db.execute(
        """SELECT * FROM device_tokens
           WHERE token_hash = ? AND token_type = 'enrollment'
             AND used_at IS NULL AND revoked_at IS NULL""",
        (token_hash(enrollment_token),),
    ).fetchone()
    if not enrollment:
        return jsonify({"error": "Invalid, expired, already used or revoked enrollment token."}), 401
    if enrollment["expires_at"] and enrollment["expires_at"] < utc_now():
        return jsonify({"error": "Enrollment token has expired."}), 401

    device_id = str(uuid.uuid4())
    agent_token = new_secret()
    now = utc_now()
    label = enrollment["label"] or computer_name
    db.execute(
        """INSERT INTO devices
           (id, device_name, label, operating_system, agent_version, status, registered_at, last_status_change_at)
           VALUES (?, ?, ?, ?, ?, 'offline', ?, ?)""",
        (device_id, computer_name, label, operating_system or "Unknown", agent_version or "unknown", now, now),
    )
    db.execute(
        """INSERT INTO device_tokens (device_id, token_hash, token_type, label, created_at)
           VALUES (?, ?, 'agent', ?, ?)""",
        (device_id, token_hash(agent_token), f"{label} agent token", now),
    )
    db.execute("UPDATE device_tokens SET used_at = ? WHERE id = ?", (now, enrollment["id"]))
    _audit(db, "device_registered", device_id, {"device_name": computer_name, "label": label})
    db.commit()
    return jsonify({
        "device_id": device_id,
        "agent_token": agent_token,
        "heartbeat_interval": current_app.config["HEARTBEAT_INTERVAL_SECONDS"],
        "message": "Device registered. Store the agent token securely; it is shown only once.",
    }), 201


@api_bp.post("/api/agent/heartbeat")
@require_agent
def agent_heartbeat():
    data = _json_object()
    if data is None:
        return jsonify({"error": "A JSON object is required."}), 400
    try:
        cpu = _percent(data.get("cpu_percent"), "cpu_percent")
        ram = _percent(data.get("ram_percent"), "ram_percent")
        disk = _percent(data.get("disk_percent"), "disk_percent")
        uptime = _integer(data.get("uptime_seconds"), "uptime_seconds")
        operating_system = _bounded_text(data.get("operating_system", ""), "operating_system", 160)
        agent_version = _bounded_text(data.get("agent_version", ""), "agent_version", 40)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    db = get_db()
    device = db.execute("SELECT status FROM devices WHERE id = ?", (g.agent_device_id,)).fetchone()
    now = utc_now()
    source_ip = request.remote_addr
    db.execute(
        """UPDATE devices SET ip_address = ?, status = 'online', cpu_percent = ?, ram_percent = ?,
           disk_percent = ?, uptime_seconds = ?, operating_system = CASE WHEN ? = '' THEN operating_system ELSE ? END,
           agent_version = CASE WHEN ? = '' THEN agent_version ELSE ? END,
           last_seen_at = ?, last_status_change_at = CASE WHEN status != 'online' THEN ? ELSE last_status_change_at END
           WHERE id = ?""",
        (source_ip, cpu, ram, disk, uptime, operating_system, operating_system, agent_version, agent_version, now, now, g.agent_device_id),
    )
    db.execute(
        """INSERT INTO heartbeat_logs (device_id, cpu_percent, ram_percent, disk_percent, uptime_seconds, ip_address, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (g.agent_device_id, cpu, ram, disk, uptime, source_ip, now),
    )
    if device and device["status"] != "online":
        _audit(db, "device_online", g.agent_device_id, {"device_name": g.agent_device_name})
    db.commit()
    return jsonify({"ok": True, "server_time": now, "heartbeat_interval": current_app.config["HEARTBEAT_INTERVAL_SECONDS"]})


@api_bp.get("/api/agent/tasks")
@require_agent
def agent_tasks():
    db = get_db()
    now = utc_now()
    rows = db.execute(
        """SELECT id, task_type, payload_json, status, created_at
           FROM remote_tasks WHERE device_id = ? AND status IN ('pending', 'delivered')
           ORDER BY created_at ASC LIMIT 25""",
        (g.agent_device_id,),
    ).fetchall()
    # Keep delivered tasks available until an explicit result arrives. Client agents should
    # de-duplicate by task ID so a lost poll response does not lose a requested action.
    db.execute(
        "UPDATE remote_tasks SET status = 'delivered', delivered_at = COALESCE(delivered_at, ?) "
        "WHERE device_id = ? AND status = 'pending'",
        (now, g.agent_device_id),
    )
    db.commit()
    tasks = []
    for row in rows:
        try:
            payload = json.loads(row["payload_json"])
        except json.JSONDecodeError:
            payload = {}
        tasks.append({"task_id": row["id"], "type": row["task_type"], "payload": payload, "status": row["status"], "created_at": row["created_at"]})
    return jsonify({"tasks": tasks, "server_time": now})


@api_bp.post("/api/agent/tasks/<task_id>/result")
@require_agent
def agent_task_result(task_id: str):
    data = _json_object()
    if data is None:
        return jsonify({"error": "A JSON object is required."}), 400
    status = data.get("status")
    allowed_statuses = {"accepted", "rejected", "completed", "failed"}
    if status not in allowed_statuses:
        return jsonify({"error": "status must be accepted, rejected, completed or failed."}), 400
    try:
        message = _bounded_text(data.get("message", ""), "message", 300)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    db = get_db()
    task = db.execute("SELECT * FROM remote_tasks WHERE id = ? AND device_id = ?", (task_id, g.agent_device_id)).fetchone()
    if not task:
        return jsonify({"error": "Task not found for this device."}), 404
    now = utc_now()
    db.execute(
        "UPDATE remote_tasks SET status = ?, completed_at = ?, result_message = ? WHERE id = ?",
        (status, now, message, task_id),
    )
    _audit(db, "task_result", g.agent_device_id, {"task_id": task_id, "task_type": task["task_type"], "status": status, "message": message})
    db.commit()
    return jsonify({"ok": True, "task_id": task_id, "status": status})


# ---------------------------- Admin endpoints ----------------------------

@api_bp.get("/api/admin/devices")
@require_admin
def admin_devices():
    db = get_db()
    refresh_device_statuses(db)
    rows = db.execute("SELECT * FROM devices ORDER BY label COLLATE NOCASE, device_name COLLATE NOCASE").fetchall()
    devices = [_device_dict(row) for row in rows]
    online = sum(1 for item in devices if item["status"] == "online")
    return jsonify({"devices": devices, "stats": {"total": len(devices), "online": online, "offline": len(devices) - online, "active": online}})


@api_bp.get("/api/admin/devices/<device_id>")
@require_admin
def admin_device_detail(device_id: str):
    db = get_db()
    refresh_device_statuses(db)
    row = db.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
    if not row:
        return jsonify({"error": "Device not found."}), 404
    history = db.execute(
        """SELECT cpu_percent, ram_percent, disk_percent, uptime_seconds, created_at
           FROM heartbeat_logs WHERE device_id = ? ORDER BY created_at DESC LIMIT 120""",
        (device_id,),
    ).fetchall()
    return jsonify({"device": _device_dict(row), "history": [dict(item) for item in reversed(history)]})


@api_bp.post("/api/admin/devices/<device_id>/tasks")
@require_admin
def admin_create_task(device_id: str):
    require_csrf()
    data = _json_object()
    if data is None:
        return jsonify({"error": "A JSON object is required."}), 400
    task_type = data.get("type")
    if task_type not in ALLOWED_TASKS:
        return jsonify({"error": "type must be notification, restart or shutdown."}), 400
    db = get_db()
    device = db.execute("SELECT id, device_name, status FROM devices WHERE id = ?", (device_id,)).fetchone()
    if not device:
        return jsonify({"error": "Device not found."}), 404
    payload = {}
    if task_type == "notification":
        try:
            payload["message"] = _bounded_text(data.get("message"), "message", 500, True)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
    else:
        if data.get("admin_confirmed") is not True:
            return jsonify({"error": "Admin confirmation is required for restart/shutdown requests."}), 400
        payload["require_local_confirmation"] = True
        payload["reason"] = _bounded_text(data.get("reason", "Requested by lab administrator"), "reason", 200)
    task_id = str(uuid.uuid4())
    now = utc_now()
    admin_id = session.get("admin_id")
    db.execute(
        """INSERT INTO remote_tasks (id, device_id, task_type, payload_json, status, created_by, created_at)
           VALUES (?, ?, ?, ?, 'pending', ?, ?)""",
        (task_id, device_id, task_type, json.dumps(payload, separators=(",", ":")), admin_id, now),
    )
    _audit(db, "task_created", device_id, {"task_id": task_id, "task_type": task_type}, admin_id=admin_id)
    db.commit()
    return jsonify({"ok": True, "task_id": task_id, "status": "pending", "message": "Task queued for the authorized client agent."}), 201


@api_bp.post("/api/admin/enrollments")
@require_admin
def admin_create_enrollment():
    require_csrf()
    data = _json_object()
    if data is None:
        return jsonify({"error": "A JSON object is required."}), 400
    try:
        label = _bounded_text(data.get("label"), "label", 80, True)
        hours = _integer(data.get("expires_hours", 24), "expires_hours", 1, 72)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    raw = new_secret()
    now_dt = datetime.now(timezone.utc)
    expires = (now_dt + timedelta(hours=hours)).isoformat(timespec="seconds")
    db = get_db()
    db.execute(
        """INSERT INTO device_tokens (device_id, token_hash, token_type, label, created_at, expires_at)
           VALUES (NULL, ?, 'enrollment', ?, ?, ?)""",
        (token_hash(raw), label, now_dt.isoformat(timespec="seconds"), expires),
    )
    _audit(db, "enrollment_created", None, {"label": label, "expires_at": expires}, admin_id=session.get("admin_id"))
    db.commit()
    return jsonify({"label": label, "enrollment_token": raw, "expires_at": expires, "warning": "Copy this token now. It is stored only as a hash and cannot be shown again."}), 201


@api_bp.get("/api/admin/activity")
@require_admin
def admin_activity():
    db = get_db()
    rows = db.execute(
        """SELECT a.id, a.action, a.details_json, a.ip_address, a.created_at,
                  d.device_name, d.label, u.username
           FROM audit_logs a
           LEFT JOIN devices d ON d.id = a.target_device_id
           LEFT JOIN admins u ON u.id = a.admin_id
           ORDER BY a.created_at DESC LIMIT 50"""
    ).fetchall()
    activity = []
    for row in rows:
        item = dict(row)
        try:
            item["details"] = json.loads(item.pop("details_json"))
        except json.JSONDecodeError:
            item["details"] = {}
        activity.append(item)
    return jsonify({"activity": activity})


@api_bp.get("/api/admin/notifications")
@require_admin
def admin_notifications():
    db = get_db()
    refresh_device_statuses(db)
    rows = db.execute(
        """SELECT a.id, a.action, a.details_json, a.created_at, d.device_name, d.label
           FROM audit_logs a LEFT JOIN devices d ON d.id = a.target_device_id
           WHERE a.action IN ('device_offline', 'device_online')
           ORDER BY a.created_at DESC LIMIT 20"""
    ).fetchall()
    items = []
    for row in rows:
        items.append({"id": row["id"], "action": row["action"], "device_name": row["device_name"], "label": row["label"], "created_at": row["created_at"]})
    return jsonify({"notifications": items})
