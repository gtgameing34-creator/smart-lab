from __future__ import annotations

import json
import logging
import os
import platform
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import psutil
import requests
import tkinter as tk
from tkinter import messagebox

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"
LOG_PATH = BASE_DIR / "agent.log"
STATE_PATH = BASE_DIR / "agent_state.json"
AGENT_VERSION = "1.0.0"

logging.basicConfig(
    filename=LOG_PATH,
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)


def load_config() -> dict[str, Any]:
    if not CONFIG_PATH.exists():
        raise FileNotFoundError(
            "config.json is missing. Copy config.example.json to config.json and edit it."
        )
    data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    server_url = str(data.get("server_url", "")).strip().rstrip("/")
    if not server_url.startswith("https://"):
        raise ValueError("server_url must use HTTPS for network connections.")
    if not data.get("enrollment_token") and not data.get("agent_token"):
        raise ValueError("Set a one-time enrollment_token or an existing agent_token.")
    interval = int(data.get("heartbeat_seconds", 10))
    if not 5 <= interval <= 120:
        raise ValueError("heartbeat_seconds must be between 5 and 120.")
    ca_bundle = str(data.get("ca_bundle", "")).strip()
    if ca_bundle and not Path(ca_bundle).is_file():
        raise ValueError("ca_bundle file does not exist.")
    return {
        "server_url": server_url,
        "enrollment_token": str(data.get("enrollment_token", "")).strip(),
        "agent_token": str(data.get("agent_token", "")).strip(),
        "device_id": str(data.get("device_id", "")).strip(),
        "heartbeat_seconds": interval,
        "ca_bundle": ca_bundle,
    }


def save_config(config: dict[str, Any]) -> None:
    # The token is stored locally for this PC. Restrict this folder to the approved user/IT staff.
    CONFIG_PATH.write_text(json.dumps(config, indent=2), encoding="utf-8")


def tls_verify(config: dict[str, Any]) -> bool | str:
    # TLS verification is always enabled. A college-issued CA bundle can be configured.
    return config["ca_bundle"] or True


def api_session(config: dict[str, Any], token: str | None = None) -> requests.Session:
    session = requests.Session()
    session.verify = tls_verify(config)
    session.headers.update({"Accept": "application/json", "User-Agent": f"SmartLabRemote-Agent/{AGENT_VERSION}"})
    if token:
        session.headers["Authorization"] = f"Bearer {token}"
    return session


def register(config: dict[str, Any]) -> dict[str, Any]:
    payload = {
        "computer_name": socket.gethostname(),
        "operating_system": f"{platform.system()} {platform.release()} ({platform.version()})",
        "agent_version": AGENT_VERSION,
        "enrollment_token": config["enrollment_token"],
    }
    with api_session(config) as client:
        response = client.post(f"{config['server_url']}/api/agent/register", json=payload, timeout=15)
    response.raise_for_status()
    result = response.json()
    if not result.get("device_id") or not result.get("agent_token"):
        raise RuntimeError("The Admin server returned an incomplete registration response.")
    config["device_id"] = result["device_id"]
    config["agent_token"] = result["agent_token"]
    config["enrollment_token"] = ""  # one-time token is no longer needed
    save_config(config)
    logging.info("Registered this PC with device ID %s", config["device_id"])
    print("Registration successful. This PC is now enrolled.")
    return config


def collect_metrics() -> dict[str, Any]:
    disk_root = Path.home().anchor or "C:\\"
    try:
        disk_percent = psutil.disk_usage(disk_root).percent
    except (OSError, ValueError):
        disk_percent = 0.0
    boot_time = psutil.boot_time()
    uptime = max(0, int(time.time() - boot_time))
    return {
        "cpu_percent": round(psutil.cpu_percent(interval=0.3), 2),
        "ram_percent": round(psutil.virtual_memory().percent, 2),
        "disk_percent": round(float(disk_percent), 2),
        "uptime_seconds": uptime,
        "operating_system": f"{platform.system()} {platform.release()} ({platform.version()})",
        "agent_version": AGENT_VERSION,
    }


def load_state() -> dict[str, Any]:
    if not STATE_PATH.exists():
        return {"handled_task_ids": []}
    try:
        state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        if not isinstance(state.get("handled_task_ids"), list):
            return {"handled_task_ids": []}
        return state
    except (OSError, json.JSONDecodeError):
        return {"handled_task_ids": []}


def save_handled_task(task_id: str) -> None:
    state = load_state()
    ids = [str(item) for item in state.get("handled_task_ids", []) if item != task_id]
    ids.append(task_id)
    # Keep a bounded history to prevent the state file growing forever.
    STATE_PATH.write_text(json.dumps({"handled_task_ids": ids[-500:]}, indent=2), encoding="utf-8")


def visible_notice(title: str, message: str) -> None:
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    messagebox.showinfo(title, message[:500], parent=root)
    root.destroy()


def local_confirmation(action: str, reason: str) -> bool:
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    accepted = messagebox.askyesno(
        "Smart Lab Remote – Confirmation",
        f"The lab administrator requested: {action.upper()} this computer.\n\n"
        f"Reason: {reason or 'Not specified'}\n\n"
        "Do you approve this action?",
        parent=root,
    )
    root.destroy()
    return bool(accepted)


def post_task_result(client: requests.Session, config: dict[str, Any], task_id: str, status: str, message: str) -> None:
    response = client.post(
        f"{config['server_url']}/api/agent/tasks/{task_id}/result",
        json={"status": status, "message": message[:300]},
        timeout=12,
    )
    response.raise_for_status()


def handle_task(client: requests.Session, config: dict[str, Any], task: dict[str, Any]) -> None:
    task_id = str(task.get("task_id", ""))
    task_type = str(task.get("type", ""))
    payload = task.get("payload") if isinstance(task.get("payload"), dict) else {}
    if not task_id:
        return

    handled = set(load_state().get("handled_task_ids", []))
    if task_id in handled:
        return

    try:
        if task_type == "notification":
            message = str(payload.get("message", "Admin sent a notification."))
            visible_notice("Message from Lab Admin", message)
            post_task_result(client, config, task_id, "completed", "Notification displayed to the local user.")
        elif task_type in {"restart", "shutdown"}:
            if payload.get("require_local_confirmation") is not True:
                post_task_result(client, config, task_id, "rejected", "Request did not require local confirmation.")
            else:
                reason = str(payload.get("reason", "Requested by lab administrator"))
                approved = local_confirmation(task_type, reason)
                if not approved:
                    post_task_result(client, config, task_id, "rejected", "Local user declined the request.")
                else:
                    # Give the local user 60 seconds to save work; this remains a visible Windows action.
                    post_task_result(client, config, task_id, "accepted", "Local user approved; Windows action scheduled in 60 seconds.")
                    if task_type == "restart":
                        subprocess.Popen(["shutdown", "/r", "/t", "60", "/c", "Approved Smart Lab Remote restart request"])
                    else:
                        subprocess.Popen(["shutdown", "/s", "/t", "60", "/c", "Approved Smart Lab Remote shutdown request"])
                    visible_notice("Action scheduled", "The approved action is scheduled in 60 seconds. Save your work now. Contact your lab administrator if this was unexpected.")
        else:
            post_task_result(client, config, task_id, "failed", f"Unsupported task type: {task_type}")
        save_handled_task(task_id)
    except Exception as exc:
        logging.exception("Could not handle task %s", task_id)
        # Don't mark as handled if the result could not be sent; it will be retried next poll.
        print(f"Task {task_id} could not be processed: {exc}")


def run() -> int:
    if os.name != "nt":
        print("This package is intended for authorized Windows lab PCs.")
        return 2
    try:
        config = load_config()
        if not config["agent_token"]:
            config = register(config)
        print("Smart Lab Remote Client Agent is running visibly.")
        print(f"Computer: {socket.gethostname()}")
        print(f"Admin server: {config['server_url']}")
        print("Press Ctrl+C to stop the Agent.")
        logging.info("Agent started on %s", socket.gethostname())
        with api_session(config, config["agent_token"]) as client:
            while True:
                try:
                    heartbeat = client.post(
                        f"{config['server_url']}/api/agent/heartbeat",
                        json=collect_metrics(),
                        timeout=12,
                    )
                    heartbeat.raise_for_status()
                    tasks_response = client.get(f"{config['server_url']}/api/agent/tasks", timeout=12)
                    tasks_response.raise_for_status()
                    tasks = tasks_response.json().get("tasks", [])
                    for task in tasks:
                        if isinstance(task, dict):
                            handle_task(client, config, task)
                    print(f"Heartbeat OK — {time.strftime('%H:%M:%S')} — tasks: {len(tasks)}")
                except requests.RequestException as exc:
                    logging.warning("Network/API error: %s", exc)
                    print(f"Connection problem: {exc}")
                except Exception as exc:
                    logging.exception("Agent loop error")
                    print(f"Agent error: {exc}")
                time.sleep(config["heartbeat_seconds"])
    except KeyboardInterrupt:
        print("Agent stopped by the local user.")
        return 0
    except Exception as exc:
        logging.exception("Agent could not start")
        print(f"Could not start Agent: {exc}")
        input("Press Enter to close...")
        return 1


if __name__ == "__main__":
    raise SystemExit(run())
