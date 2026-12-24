# Office Syndrome Monitoring & AI Assistant

Flask + SQLite web portal and the existing OpenCV/MediaPipe posture detector. The portal can stay online while the camera process is stopped or started from the Camera page.

## What runs

- **Web portal:** Flask served by Waitress on port `5001` by default. Dashboard, history, notifications, camera controls, live camera view, and assistant chat require the configured single-user login.
- **Posture detector:** `camera.py` runs as a child process of `main.py`. It sends posture samples and processed JPEG frames to the local web API in background threads. Frames are kept in memory and are not written to disk.
- **LINE relay:** optionally starts from the camera process when `LINE_ACCESS_TOKEN` is configured; it uses port `5000` by default.
- **Assistant:** local rule-based health information and answers calculated from stored detections. Questions and answers are stored in the local SQLite database. No health or chat data is sent to an external LLM.

The assistant provides general information only; it is not a medical diagnosis or a substitute for professional care.

## Raspberry Pi: install and configure

The service template assumes the repository is located at `/home/<user>/Office_Syndrome_WebApp`.

1. Install Python and create the environment from the project directory:

   ```bash
   cd ~/Office_Syndrome_WebApp
   python3 -m venv .venv
   . .venv/bin/activate
   python -m pip install --upgrade pip
   python -m pip install -r requirements.txt
   cp .env.example .env
   ```

2. Edit `.env`:

   - Set a unique `APP_USERNAME` and strong `APP_PASSWORD`.
   - Replace `SECRET_KEY` with a random value, for example:
     `python -c 'import secrets; print(secrets.token_urlsafe(48))'`
   - Set `DEVICE_API_KEY` and `WEB_API_KEY` to the **same random API key**.
   - Set `HOST=0.0.0.0` so other devices on the trusted LAN can open the portal.
   - Keep `WEB_API_URL=http://127.0.0.1:5001/api/v1/detection` when the camera and web app run on this Pi.
   - Keep `SESSION_COOKIE_SECURE=0` for plain HTTP on a trusted local network. Set it to `1` only when HTTPS is configured.

   Restrict the environment file to its owner:

   ```bash
   chmod 600 .env
   ```

3. Give the service user permission to access the camera if required by the Pi OS (commonly membership in the `video` group), then install and enable the systemd service:

   ```bash
   sudo cp deploy/office-syndrome@.service /etc/systemd/system/
   sudo systemctl daemon-reload
   sudo systemctl enable --now office-syndrome@"$USER".service
   sudo systemctl status office-syndrome@"$USER".service
   ```

   The service starts the web portal and camera automatically. `CAMERA_HEADLESS=1` lets OpenCV run without a desktop display; view the processed camera feed in the authenticated web portal.

4. Open `http://<RASPBERRY_PI_LAN_IP>:5001` from a device on the same trusted Wi-Fi/LAN and sign in. The Camera page shows the current feed and can start/stop only the detector; the web portal remains online. The dashboard and history show data after detections have been reported.

Service operations:

```bash
sudo systemctl restart office-syndrome@"$USER".service
sudo journalctl -u office-syndrome@"$USER".service -f
```

Do not expose this HTTP service directly to the public internet. Restrict port `5001` to the trusted LAN; use HTTPS and a VPN or another protected gateway for access from outside it. The optional LINE integration may need a separately configured public HTTPS webhook.

## Windows development: start everything

From `C:\End_Project\Office_Syndrome_WebApp` in PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Set the same required secrets in `.env`; set `CAMERA_HEADLESS=0` if you want the local OpenCV window and keyboard controls. Then start all local services with:

```powershell
python main.py
```

This starts the web portal on port `5001` and the posture detector. The optional LINE relay uses port `5000`. Press `Ctrl+C` to stop both; the Camera page can stop/restart just the detector while leaving the web portal running.

Open <http://127.0.0.1:5001>. Health check: <http://127.0.0.1:5001/api/v1/health>.

To run only one side for development:

```powershell
python -m backend.app
python -m posture_capture.main
```

`run_all.py` remains available as a compatibility alias for `main.py`.

## API summary

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/api/v1/dashboard` | Today's latest detection, warning episodes, accumulated risk time |
| `GET` | `/api/v1/history?date=YYYY-MM-DD&event_type=WARNING` | Filter detections by Bangkok date and status |
| `GET` | `/api/v1/device/status` | Last-seen time and online status (offline after 30 seconds by default) |
| `POST` | `/api/v1/detection` | Store a camera sample; requires `X-API-Key` |
| `GET` | `/api/v1/camera/status` | Capture-process and live-feed status |
| `GET` | `/api/v1/camera/stream` | Authenticated MJPEG stream from the processed camera frames |
| `POST` | `/api/v1/camera/control` | Start or stop the detector; requires login and CSRF token |
| `GET` | `/api/v1/notifications` | List notifications and unread count |
| `POST` | `/api/v1/notifications/<id>/read` | Mark one notification as read |
| `GET` | `/api/v1/assistant/questions` | Return the eight available assistant prompts |
| `POST` | `/api/v1/assistant/ask` | Answer a configured prompt from stored data |
| `POST` | `/api/v1/assistant/chat` | Answer and persist a local health/posture chat |
| `GET` | `/api/v1/assistant/history` | Read persisted chat messages; supports `limit` and `before_id` |

Notification records are created when a warning crosses the configured risk-duration threshold or a previously seen device becomes offline. The Notifications page polls for new alerts; browser notifications require permission from the user.

## Environment variables

| Variable | Default | Description |
| --- | --- | --- |
| `APP_USERNAME` | `admin` | Single portal account username |
| `APP_PASSWORD` | required | Single portal account password |
| `SECRET_KEY` | development placeholder | Flask session signing key; replace before deployment |
| `SESSION_COOKIE_SECURE` | `0` | Set to `1` only when serving HTTPS |
| `HOST` | `127.0.0.1` | Web bind host; use `0.0.0.0` for LAN access |
| `PORT` | `5001` | Web app port; separate from LINE |
| `FLASK_DEBUG` | `0` | Flask debug mode; keep disabled in deployment |
| `DATABASE_URL` | `sqlite:///database/system.db` | SQLite database URL; includes assistant chat history |
| `DEVICE_API_KEY` | required | Key validated by detection and frame upload APIs |
| `WEB_API_URL` | `http://127.0.0.1:5001/api/v1/detection` | Camera report endpoint |
| `WEB_API_KEY` | same as `DEVICE_API_KEY` | Camera `X-API-Key` value |
| `DEVICE_ID` | `RASPBERRY_PI_01` | Identifier stored with each sample |
| `DEVICE_OFFLINE_THRESHOLD_SEC` | `30` | Offline transition threshold |
| `RISK_NOTIFICATION_THRESHOLD_SEC` | `10` | Warning duration that creates a notification |
| `APP_TIMEZONE` | `Asia/Bangkok` | Date grouping and display timezone |
| `USE_MOCK` | `0` | Mock mode is disabled; legacy mock files remain under `mock/` |
| `CAMERA_INDEX` | `0` | OpenCV camera index |
| `CAMERA_WIDTH` / `CAMERA_HEIGHT` | `1280` / `720` | Requested camera dimensions |
| `CAMERA_SHARPEN_STRENGTH` | `0.12` | Camera image sharpening |
| `CAMERA_HEADLESS` | `0` | Skip OpenCV windows; set to `1` when running without a desktop |
| `POSTURE_DETECTION_MODE` | `AUTO` | Uses full-body mode when landmarks are visible; otherwise falls back to upper-only |
| `POSE_LANDMARKER_MODEL` | bundled model | Optional pose model path |
| `HAND_LANDMARKER_MODEL` | bundled model | Optional hand model path |
| `POSTURE_HISTORY_FILE` | `posture_capture/posture_history.json` | Camera history JSON path |
| `POSTURE_ALERT_IMAGE` | `posture_capture/posture_alert.jpg` | Temporary LINE alert image path |
| `LINE_ACCESS_TOKEN` | empty | Enables the LINE relay when set |
| `LINE_CHANNEL_SECRET` | empty | LINE webhook signature verification |
| `LINE_CHAT_HOST` | `http://127.0.0.1:5000` | Existing LINE relay address |
| `LINE_CHAT_PORT` | `5000` | Existing LINE relay port |
| `LINE_CHAT_BIND_HOST` | `127.0.0.1` | LINE relay bind host |
| `LINE_NOTIFY_TOKEN` / `LINE_IMAGE_TOKEN` | generated if absent | Local relay authorization tokens |
| `LINE_TARGET_ID` / `LINE_CHAT_TARGET_ID` | empty | Optional LINE recipient override |
| `LINE_ADD_FRIEND_URL` | existing QR URL | LINE add-friend link |
| `LINE_PUBLIC_BASE_URL` | empty | Optional public HTTPS host for alert images |
| `LINE_PAIRING_DB` | `posture_capture/line_pairing.sqlite3` | LINE pairing database path |
| `LINE_PAIRING_CODE_TTL` | `600` | Pairing code lifetime in seconds |

## Tests

Tests use temporary SQLite databases and do not write to the existing `database/system.db`.

```bash
python -m pytest tests -q
```
