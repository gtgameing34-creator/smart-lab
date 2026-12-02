# Smart Lab Remote — Compatible Windows Client Agent

This visible Client Agent is designed for the **SmartLabRemoteAdmin** package and its API contract. It does not install itself silently. It reports only basic system health metrics and displays admin notifications visibly. Restart/shutdown requests require a local confirmation dialog and are scheduled with a 60-second delay only after approval.

## Important deployment notes

- Obtain written approval from the college/lab administrator before installing the Agent.
- Use only on PCs the college authorizes for the project.
- Admin server and client must be able to communicate over an approved campus network.
- The Agent requires HTTPS and verifies the server certificate. Do not disable certificate verification.
- If the college uses a private certificate authority, put the approved CA bundle file path in `ca_bundle` in `config.json`.
- Windows Device Guard or IT application controls must not be bypassed. Ask IT to approve Python and the listed dependencies.

## Install on each authorized client PC

1. Copy this folder to the PC, e.g. `C:\SmartLabRemoteClient`.
2. Ask the Admin to create a one-time enrollment token specifically for `PC-01`.
3. Run `setup_client.bat` after IT has approved Python package installation.
4. Edit `config.json`:
   - `server_url`: the Admin server's approved HTTPS address, e.g. `https://smartlab-college.example.edu:5000`.
   - `enrollment_token`: the one-time token generated for this PC.
   - `agent_token`: leave blank on first registration.
   - `ca_bundle`: leave blank if the certificate chains to a trusted Windows/Python CA; otherwise use the CA bundle path provided by IT.
5. Run `start_client.bat` in a visible console window. The Agent enrolls once, saves its per-PC bearer token in `config.json`, then sends metrics every 10 seconds and polls for tasks.
6. Repeat with a different label and a different one-time token for each authorized PC. Never reuse tokens.

## Admin API compatibility

- `POST /api/agent/register`
- `POST /api/agent/heartbeat` (Bearer token)
- `GET /api/agent/tasks` (Bearer token)
- `POST /api/agent/tasks/<task_id>/result` (Bearer token)

## Local behavior

- Notifications appear in a visible dialog.
- Restart/shutdown require explicit local user approval. If approved, Windows schedules the action after 60 seconds to allow saving work.
- The Agent does not capture screens, keypresses, browser history, personal files, or run arbitrary commands.
- Stop the Agent by closing its console with Ctrl+C.

## Troubleshooting

- **Python launcher not found:** the setup script checks `py`, then `python`, then `python3`. If none is found, ask college IT to install/approve Python 3 and add it to PATH, then open a new Command Prompt.
- **Registration 401:** the one-time token may be incorrect, expired, or already used. Generate a new token in the Admin dashboard for this PC.
- **TLS/certificate error:** confirm the Admin URL matches the certificate and ask IT for the approved CA bundle. Do not turn off TLS verification.
- **Connection timeout:** ask IT to verify approved client-to-admin network access and firewall rules.
- **Device Guard blocks setup:** stop and ask IT to approve the Python runtime/dependencies.
- **No device appears:** verify the Agent is running and the server URL/token match the Admin registration.
