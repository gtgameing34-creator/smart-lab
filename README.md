# Smart Lab Remote — Admin Software (token-fix-v4)

A Flask-based Admin console for an **authorized** college computer lab. It provides a dashboard and API for up to 10+ Windows client agents on an approved campus Wi-Fi/LAN network.

This package implements the **Admin application and the client-facing API contract**. The Windows Client Agent is a separate component and must be installed visibly on each participating PC. The API will not install software on other computers.

## Included features

- Password-protected administrator login with Werkzeug password hashing.
- SQLite database, initialized automatically on first run.
- One-time, expiring enrollment tokens and unique per-device bearer tokens.
- Agent registration and 10-second heartbeat API.
- Online/offline state based on heartbeat freshness (35-second default threshold).
- CPU, RAM, disk, uptime, OS, IP and agent-version display.
- Dashboard search, status filter, resource chart and connection alerts.
- Device history view using recent heartbeat records.
- Admin-queued visible notification, restart-request and shutdown-request tasks.
- Client confirmation is required before restart/shutdown; the Admin server itself never shuts a PC down.
- Audit records for registrations, status changes, queued tasks and task results.
- CSRF protection for Admin POST actions and session-based dashboard authentication.

The software intentionally does **not** collect screenshots, keystrokes, browser history, personal files, or hidden user activity, and it does not provide arbitrary command execution or covert remote desktop access.

## Requirements

- Windows 10/11 or another supported Python platform for the Admin host.
- Python 3.10+ and the `py` launcher.
- Flask 3.x (installed from `requirements.txt`).
- For a LAN deployment: college IT approval, an approved TLS certificate, and permitted network access between the Admin host and enrolled PCs.

If Windows Device Guard or another college policy blocks package installation, stop and ask the college IT administrator to approve/install the dependency. Do not disable or bypass security controls.

## Project structure

```text
SmartLabRemoteAdmin/
  app.py
  requirements.txt
  setup_admin.bat
  create_admin.bat
  start_admin.bat
  README.md
  server/
    __init__.py
    admin.py
    api.py
    cli.py
    db.py
    security.py
    templates/
    static/
  tests/
    test_api.py
  instance/                 # SQLite database is created here
```

## Windows setup — Admin Laptop

1. Extract the ZIP into a folder you can write to, for example `C:\SmartLabRemoteAdmin`.
2. Open the folder and double-click `setup_admin.bat`, or open Command Prompt in the folder and run:

   ```cmd
   py --version
   py -m venv .venv
   call .venv\Scripts\activate.bat
   python -m pip install -r requirements.txt
   python -m server.cli init-db
   ```

3. Create a unique Admin password:

   ```cmd
   create_admin.bat
   ```

   Or run `python -m server.cli create-admin --username admin`. The CLI prompts for the password; it is not stored in clear text.

4. Start the local-only dashboard:

   ```cmd
   start_admin.bat
   ```

5. Open `http://127.0.0.1:5000` on the Admin Laptop and sign in.

The default launcher binds to `127.0.0.1`, so it is only available on the Admin Laptop. This is intentional and safe for initial testing. The bundled `app.py` runner is intended for a supervised college project/demo; for a permanent production deployment, ask IT to run it behind an approved production WSGI server and HTTPS reverse proxy.

## Enable access from the college Wi-Fi/LAN

Do not expose the development server directly to a public network. Ask the college IT administrator to approve a deployment address, firewall rule, and TLS certificate for the Admin Laptop.

For a certificate/key issued or approved by IT, open a new Command Prompt and configure the environment before starting `app.py`:

```cmd
set LAB_SECRET_KEY=replace-with-a-long-random-secret
set LAB_HOST=0.0.0.0
set LAB_PORT=5000
set LAB_TLS_CERT=C:\approved\server-cert.pem
set LAB_TLS_KEY=C:\approved\server-key.pem
set LAB_COOKIE_SECURE=1
call .venv\Scripts\activate.bat
python app.py
```

Agents must use the corresponding HTTPS URL, for example `https://ADMIN-LAPTOP-IP:5000`. The Client Agent should verify the certificate (do not set TLS verification to false). The certificate must be valid for the hostname/IP used by the agents. If the college Wi-Fi uses client isolation, ask IT to allow only the approved Admin host and lab PC group to communicate. Do not disable the firewall globally.

For an isolated classroom demonstration only, the server has an explicit `LAB_ALLOW_INSECURE_LAN=1` opt-in to allow HTTP on a LAN. This is not suitable for real deployment because bearer tokens and telemetry are not encrypted. Do not use it on an untrusted network.

## Create the Admin login

Admin accounts are created explicitly via the CLI. Example:

```cmd
call .venv\Scripts\activate.bat
python -m server.cli create-admin --username labadmin
```

Choose a long, unique password (at least 12 characters). Do not share it with client users.

## Enroll each client PC

The dashboard's **Register a PC** button creates a one-time enrollment token. Alternatively, use the CLI:

```cmd
python -m server.cli create-enrollment --label PC-01 --expires-hours 24
```

Repeat for `PC-02` through `PC-10`. Each token:

- expires after the configured number of hours (1–72),
- can be used once,
- is stored as a hash in SQLite,
- should be supplied only to the corresponding authorized PC's Agent during its first registration.

The registration endpoint returns a unique **agent bearer token** once. The Client Agent must save it securely and use it for later API calls. Do not paste agent tokens into group chats or shared documents.

List registered devices:

```cmd
python -m server.cli list-devices
```

## Client Agent integration contract

This Admin package expects a separate, visible Client Agent. For compatibility, implement these exact requests:

### `POST /api/agent/register`

JSON body:

```json
{
  "computer_name": "LAB-PC-01",
  "operating_system": "Windows 11 Pro",
  "agent_version": "1.0.0",
  "enrollment_token": "ONE_TIME_ENROLLMENT_TOKEN"
}
```

Response (`201`):

```json
{
  "device_id": "UUID",
  "agent_token": "ONE_TIME_RETURNED_BEARER_TOKEN",
  "heartbeat_interval": 10,
  "message": "Device registered. Store the agent token securely; it is shown only once."
}
```

The enrollment token is consumed at registration. The raw agent token is not stored in the database; only its SHA-256 hash is retained.

### `POST /api/agent/heartbeat`

Header: `Authorization: Bearer AGENT_TOKEN`

JSON body:

```json
{
  "cpu_percent": 18.5,
  "ram_percent": 62.1,
  "disk_percent": 44.0,
  "uptime_seconds": 86400,
  "operating_system": "Windows 11 Pro",
  "agent_version": "1.0.0"
}
```

The server records the network source IP address (rather than trusting a client-supplied IP). Returns `ok`, server time and the heartbeat interval.

### `GET /api/agent/tasks`

Header: `Authorization: Bearer AGENT_TOKEN`

Returns queued tasks. A task remains available until the Agent posts a result, so the Agent must de-duplicate by `task_id` and avoid repeating an already handled action.

Possible task types:

- `notification`: `payload.message` is displayed visibly to the local user.
- `restart`: `payload.require_local_confirmation` is `true`; the Agent must show a local confirmation dialog and only proceed after explicit approval.
- `shutdown`: same local confirmation requirement as restart.

The Agent must never execute arbitrary shell commands. Restart/shutdown are requests, not remote forced actions.

### `POST /api/agent/tasks/<task_id>/result`

Header: `Authorization: Bearer AGENT_TOKEN`

JSON body, where status is one of `accepted`, `rejected`, `completed`, or `failed`:

```json
{
  "status": "rejected",
  "message": "User declined the restart request."
}
```

### Admin-only JSON endpoints

These require a valid logged-in Admin session. POST requests also require the `X-CSRF-Token` header whose value is in the page's `<meta name="csrf-token">` element.

- `GET /api/admin/devices`
- `GET /api/admin/devices/<device_id>`
- `POST /api/admin/devices/<device_id>/tasks` with `{"type":"notification","message":"Please save your work."}`
- For a restart/shutdown request, include `{"type":"restart","admin_confirmed":true,"reason":"Scheduled maintenance"}`.
- `POST /api/admin/enrollments` with `{"label":"PC-01","expires_hours":24}`
- `GET /api/admin/activity`
- `GET /api/admin/notifications`

## Run tests

Install dependencies first, then from the project root:

```cmd
call .venv\Scripts\activate.bat
python -m unittest discover -s tests -v
```

The tests use a temporary SQLite database and Flask's test client; they do not contact lab PCs.

## Troubleshooting

- **`py` is not recognized:** ask IT to install/repair the approved Python 3.10+ installation and Python Launcher.
- **`pip.exe` blocked by Device Guard:** do not bypass it. Ask IT to approve/install Flask for this project.
- **Login fails:** create an Admin account with `python -m server.cli create-admin --username labadmin`.
- **A PC remains offline:** confirm its Agent is running, its bearer token is valid, and the Admin host is reachable on the approved network/port.
- **No heartbeat for 35 seconds:** the dashboard marks the Agent offline. This threshold can be changed with `ONLINE_THRESHOLD_SECONDS` in the app configuration.
- **HTTPS certificate error:** use a certificate valid for the exact Admin hostname/IP and install the approved issuing CA on client PCs as directed by IT. Do not disable certificate verification.
- **No devices appear:** create an enrollment token, register the Client Agent and then wait for its first heartbeat.
- **Register a PC shows `Unexpected token '<'` or an HTML response:** the dashboard expected JSON but received an HTML login/error page. Refresh the updated dashboard and sign in again. Confirm the latest `app.py` is running from the `SmartLabRemoteAdmin` folder. HTTP 500 means inspect the Admin CMD window for the Python/SQLite error and ask the IT administrator to review it. Do not insert tokens directly into SQLite or disable security controls.

## Notes

- The Admin app is not a remote desktop tool.
- The Agent must be visible and users should be informed that system health metrics are collected.
- Collect only the minimum device telemetry approved by the college.
- Back up `instance/smartlab.sqlite3` securely and restrict file access to the Admin account/IT staff.


## Troubleshooting: `Unexpected token '<'` when generating an enrollment token

This browser error means the dashboard tried to parse an HTML page as JSON. Common causes are an old Admin server process still running, an older cached dashboard JavaScript file, an expired Admin session, or an API route error. The enrollment API in this release is `POST /api/admin/enrollments` and returns JSON.

1. Stop the running Admin server with **Ctrl+C** in the exact Command Prompt window where it was started.
2. Extract this release into a new folder, for example `C:\SmartLabRemoteAdmin-v3`. Do not run an old extracted copy. Keep your existing `instance\smartlab.sqlite3` database backed up; copy it into the new folder's `instance` directory only if you need to preserve registered devices and Admin accounts. Never overwrite a newer database with an older backup.
3. Open Command Prompt in the new folder and run `start_admin.bat` (or activate `.venv` and run `python app.py`). Confirm the startup output says `enrollment-fix-v3`.
4. Open the dashboard, sign in again, and press **Ctrl+Shift+R**. The browser should load `dashboard.js?v=3`.
5. Try **Register a PC → Generate token** again. This release displays a useful HTTP error instead of the raw JSON parsing exception.
6. If it reports HTTP 401, sign in again. If HTTP 404, an old/different server folder is still running. If HTTP 500, copy the Python traceback from the Admin Command Prompt (do not share passwords or enrollment tokens).

Do not disable Smart App Control or Windows security features to work around this issue.


## Fix for “Unexpected token '<'” during enrollment

This build uses a new dashboard script URL (`dashboard.js?v=token-fix-v4`) and a shared API response reader. It reports HTML/login/error responses as a useful message instead of trying to parse them as JSON. When starting the server, the CMD window must print `Smart Lab Remote Admin release: token-fix-v4`. The dashboard footer also shows `Build token-fix-v4`. If either marker is missing, an older server or a different project folder is still running.

For an update, stop the old server with Ctrl+C, extract this ZIP into a NEW folder (for example `C:\SmartLabRemoteAdmin-v4`), recreate/approve its Python environment as required, start `app.py` from that exact folder, and open `http://127.0.0.1:5000` followed by Ctrl+Shift+R. Do not overwrite or delete the existing `instance\smartlab.sqlite3` database unless you have a backup.


## Version token-fix-v5 — enrollment HTTP 500 fix

Fixed a missing `session` import in `server/api.py`. The enrollment route called `session.get("admin_id")` when creating a token, which raised `NameError` and returned HTTP 500. The Admin API now imports `session`. The HTTP 500 handler also prints the full Python traceback to the Admin CMD window for easier diagnosis.

When starting this build, CMD should print `Smart Lab Remote Admin release: token-fix-v5`; the dashboard footer should show `Build token-fix-v5`. Stop the previous server with Ctrl+C, start `app.py` from this extracted folder, then hard-refresh the browser with Ctrl+Shift+R. Keep the existing `instance\smartlab.sqlite3` database; do not delete it.
