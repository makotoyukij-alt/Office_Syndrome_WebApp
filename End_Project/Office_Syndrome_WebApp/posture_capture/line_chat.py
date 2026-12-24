"""ไฟล์นี้ทำหน้าที่เป็น relay service ของ LINE

ภาพรวมการทำงาน:
- รับ request จาก camera.py ผ่าน HTTP POST มาที่ endpoint `/notify`
- ส่งข้อความไปยัง LINE user ที่จับคู่กับเครื่อง หรือปลายทางสำรอง
- ส่งข้อความต่อไปยัง LINE Messaging API เพื่อ push ข้อความให้ผู้ใช้

พารามิเตอร์ที่จำเป็น:
- LINE_ACCESS_TOKEN: token ของ LINE bot
- LINE_CHANNEL_SECRET: ใช้ตรวจลายเซ็น webhook

การไหลของข้อมูล:
- camera.py -> HTTP POST /notify -> line_chat.py -> LINE API -> LINE user/group
"""

# ==================== Imports and service configuration ====================
# Flask รับคำขอจากกล้องและ webhook; requests เรียก LINE Messaging API
# Flask: ใช้สร้าง HTTP server และจัดการ endpoint
# os: อ่านค่าตัวแปร environment ที่เก็บ token และ target id
# requests: ใช้ส่ง HTTP request ไปยัง LINE API
from flask import Flask, request, jsonify, send_file
import base64
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import os
import re
import requests
import secrets
import sqlite3
import threading
import time
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

# สร้าง Flask application ที่ประกาศ HTTP endpoints ด้านล่าง
# ตัวแปรนี้เป็นตัวแทนของ web server ที่จะรอรับ request จาก camera.py
app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024

# ==================== LINE credentials and persistent paths ====================
# อ่าน token/ปลายทางและตำแหน่งไฟล์จาก environment โดยไม่ฝังค่า credential ใน source
# LINE_ACCESS_TOKEN ต้องมีค่าเสมอ หากไม่มี จะไม่สามารถส่งข้อความไป LINE ได้
# LINE_TARGET_ID หรือ LINE_CHAT_TARGET_ID เป็นปลายทางสำรองสำหรับการตั้งค่าแบบเดิม
LINE_TOKEN = os.environ.get("LINE_ACCESS_TOKEN", "")
LINE_NOTIFY_TOKEN = os.environ.get("LINE_NOTIFY_TOKEN", "")
LINE_IMAGE_TOKEN = os.environ.get("LINE_IMAGE_TOKEN", "")
if LINE_NOTIFY_TOKEN and (not LINE_NOTIFY_TOKEN.isascii() or len(LINE_NOTIFY_TOKEN) < 32):
    raise ValueError("LINE_NOTIFY_TOKEN must be ASCII and contain at least 32 characters")
if LINE_IMAGE_TOKEN and (not LINE_IMAGE_TOKEN.isascii() or len(LINE_IMAGE_TOKEN) < 32):
    raise ValueError("LINE_IMAGE_TOKEN must be ASCII and contain at least 32 characters")
LINE_TARGET_ID = os.environ.get("LINE_CHAT_TARGET_ID", "") or os.environ.get("LINE_TARGET_ID", "")
CAPTURE_DIR = Path(__file__).resolve().parent


def _capture_path(environment_name, default_name):
    configured_path = os.environ.get(environment_name, "").strip()
    path = Path(configured_path) if configured_path else CAPTURE_DIR / default_name
    if not path.is_absolute():
        path = CAPTURE_DIR / path
    return str(path)


LINE_API_URL = "https://api.line.me/v2/bot/message/push"
LINE_HEADERS = {
    "Content-Type": "application/json",
    "Authorization": f"Bearer {LINE_TOKEN}",
}
ALERT_IMAGE_PATH = _capture_path("POSTURE_ALERT_IMAGE", "posture_alert.jpg")
LINE_REPLY_API_URL = "https://api.line.me/v2/bot/message/reply"
LINE_HEADERS["Authorization"] = f"Bearer {LINE_TOKEN}"
PAIRING_DB_PATH = _capture_path("LINE_PAIRING_DB", "line_pairing.sqlite3")
POSTURE_HISTORY_PATH = _capture_path(
    "POSTURE_HISTORY_FILE", "posture_history.json"
)
PAIRING_CODE_TTL_SECONDS = int(os.environ.get("LINE_PAIRING_CODE_TTL", "600"))
if PAIRING_CODE_TTL_SECONDS < 60:
    raise ValueError("LINE_PAIRING_CODE_TTL must be at least 60 seconds")

_PAIRING_LOCK = threading.Lock()
# เก็บรหัสจริงไว้ในหน่วยความจำสำหรับจอเท่านั้น; SQLite เก็บเฉพาะ hash ของรหัส
_PAIRING_CODE = None
_PAIRING_CODE_EXPIRES_AT = None
_PAIRING_ROTATION_STARTED = False

# หากไม่มี LINE_ACCESS_TOKEN ให้หยุดโปรแกรมทันที
# เพราะไม่มี token ไม่สามารถเรียก LINE API ได้
if not LINE_TOKEN:
    raise SystemExit("Missing LINE_ACCESS_TOKEN environment variable. Set it before starting line_chat.py.")


def _read_posture_history(path):
    try:
        with open(path, "r", encoding="utf-8") as history_file:
            history = json.load(history_file)
    except FileNotFoundError:
        return {}
    if not isinstance(history, dict):
        raise ValueError("Posture history must contain a JSON object")
    return history


def _issue_label(issue):
    normalized = issue.strip().casefold()
    if normalized.startswith(("severe slouch", "starting to slouch", "slouch", "หลังค่อม", "หลังเริ่มค่อม")):
        return "หลังค่อม"
    if normalized.startswith(("forward head", "forward neck", "คอยื่น")):
        return "คอยื่น"
    if normalized.startswith(("shoulder tilt", "uneven shoulders", "ไหล่เอียง")):
        return "ไหล่เอียง"
    return issue.split("(", 1)[0].strip() or "อื่น ๆ"


def _count_issues(issue_counts, issues):
    for label in {_issue_label(issue) for issue in issues if isinstance(issue, str)}:
        issue_counts[label] = issue_counts.get(label, 0) + 1


def _format_duration(seconds):
    total_minutes = max(0, int(seconds // 60))
    hours, minutes = divmod(total_minutes, 60)
    return f"{hours} ชั่วโมง {minutes} นาที" if hours else f"{minutes} นาที"


def summarize_day(path, day_key):
    history = _read_posture_history(path)
    sessions = history.get(day_key, [])
    if not isinstance(sessions, list):
        raise ValueError(f"Posture history for {day_key} must be a list")

    bad_seconds = 0.0
    issue_counts = {}
    sessions_without_issues = 0
    for session in sessions:
        if not isinstance(session, dict):
            continue
        duration = session.get("duration_seconds", 0)
        if isinstance(duration, (int, float)):
            bad_seconds += max(0, duration)
        issues = session.get("issues")
        if not isinstance(issues, list) or not issues:
            sessions_without_issues += 1
        else:
            _count_issues(issue_counts, issues)

    daily_stats = history.get("_daily_stats", {})
    if not isinstance(daily_stats, dict):
        raise ValueError("Posture history _daily_stats must be an object")
    day_stats = daily_stats.get(day_key, {})
    if not isinstance(day_stats, dict):
        raise ValueError(f"Posture history stats for {day_key} must be an object")
    has_good_time = "good_posture_seconds" in day_stats
    good_seconds = day_stats.get("good_posture_seconds", 0)
    if not isinstance(good_seconds, (int, float)):
        raise ValueError(f"Good-posture time for {day_key} must be numeric")

    active_session = day_stats.get("active_bad_session")
    if isinstance(active_session, dict):
        try:
            updated_at = datetime.fromisoformat(active_session["updated_at_utc"])
            active_age = (datetime.now(timezone.utc) - updated_at).total_seconds()
        except (KeyError, TypeError, ValueError):
            active_age = float("inf")
        if 0 <= active_age <= 15:
            sessions = [*sessions, active_session]
            duration = active_session.get("duration_seconds", 0)
            if isinstance(duration, (int, float)):
                bad_seconds += max(0, duration)
            issues = active_session.get("issues")
            if isinstance(issues, list) and issues:
                _count_issues(issue_counts, issues)
            else:
                sessions_without_issues += 1

    lines = [
        f"สรุปการนั่งวันนี้ ({day_key})",
        f"นั่งผิด: {len(sessions)} ครั้ง",
        (
            f"เวลาที่ตรวจพบว่านั่งท่าดี: {_format_duration(good_seconds)}"
            if has_good_time
            else "เวลาที่ตรวจพบว่านั่งท่าดี: ยังไม่มีข้อมูล"
        ),
        f"เวลานั่งผิดรวม: {_format_duration(bad_seconds)}",
    ]
    if issue_counts:
        lines.append("จุดที่พบว่าผิด:")
        lines.extend(
            f"- {label}: {count} ครั้ง"
            for label, count in sorted(issue_counts.items())
        )
    elif sessions:
        lines.append("ประวัติเก่ายังไม่มีข้อมูลจุดที่ผิด")
    else:
        lines.append("วันนี้ยังไม่พบช่วงท่านั่งผิด")
    if sessions_without_issues and issue_counts:
        lines.append(f"หมายเหตุ: อีก {sessions_without_issues} ครั้งไม่มีข้อมูลจุดที่ผิด")
    return "\n".join(lines)


def _connect_pairing_db():
    """เปิดฐานข้อมูลผู้ใช้ที่จับคู่กับเครื่อง."""
    os.makedirs(os.path.dirname(PAIRING_DB_PATH), exist_ok=True)
    connection = sqlite3.connect(PAIRING_DB_PATH, timeout=10)
    connection.execute("PRAGMA busy_timeout = 10000")
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS pairing (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            user_id TEXT,
            code_hash TEXT,
            expires_at TEXT,
            failed_attempts INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    columns = {row[1] for row in connection.execute("PRAGMA table_info(pairing)")}
    if "failed_attempts" not in columns:
        connection.execute(
            "ALTER TABLE pairing ADD COLUMN failed_attempts INTEGER NOT NULL DEFAULT 0"
        )
    connection.execute(
        "INSERT OR IGNORE INTO pairing (id, user_id, code_hash, expires_at) VALUES (1, NULL, NULL, NULL)"
    )
    connection.commit()
    return connection


@contextmanager
def _pairing_connection():
    connection = _connect_pairing_db()
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def get_paired_user_id():
    """คืน LINE user ID ที่จับคู่กับเครื่อง หรือ None ถ้ายังไม่มี."""
    with _pairing_connection() as connection:
        row = connection.execute("SELECT user_id FROM pairing WHERE id = 1").fetchone()
    return row[0] if row else None


def get_pairing_code():
    """คืนรหัสที่ใช้แสดงบนจอเครื่อง พร้อมเวลาหมดอายุ."""
    global _PAIRING_CODE, _PAIRING_CODE_EXPIRES_AT

    with _PAIRING_LOCK:
        with _pairing_connection() as connection:
            row = connection.execute(
                "SELECT user_id, code_hash, expires_at FROM pairing WHERE id = 1"
            ).fetchone()
            if row and row[0]:
                return None

            now = datetime.now(timezone.utc)
            if (
                row
                and row[1]
                and row[2]
                and _PAIRING_CODE
                and _PAIRING_CODE_EXPIRES_AT
                and _PAIRING_CODE_EXPIRES_AT > now
            ):
                return {
                    "code": _PAIRING_CODE,
                    "expires_at": _PAIRING_CODE_EXPIRES_AT.isoformat(),
                }

            code = f"{secrets.randbelow(1_000_000):06d}"
            expires_at = now + timedelta(seconds=PAIRING_CODE_TTL_SECONDS)
            code_hash = hashlib.sha256(code.encode("ascii")).hexdigest()
            connection.execute(
                "UPDATE pairing SET code_hash = ?, expires_at = ?, failed_attempts = 0 WHERE id = 1",
                (code_hash, expires_at.isoformat()),
            )
            _PAIRING_CODE = code
            _PAIRING_CODE_EXPIRES_AT = expires_at
            return {"code": code, "expires_at": expires_at.isoformat()}


def _pair_user(user_id, code):
    """จับคู่ผู้ใช้เมื่อรหัสยังถูกต้องและยังไม่หมดอายุ."""
    global _PAIRING_CODE, _PAIRING_CODE_EXPIRES_AT

    supplied_hash = hashlib.sha256(code.encode("ascii")).hexdigest()
    with _PAIRING_LOCK:
        with _pairing_connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT user_id, code_hash, expires_at, failed_attempts FROM pairing WHERE id = 1"
            ).fetchone()
            if not row or row[0] or not row[1] or not row[2]:
                return False

            expires_at = datetime.fromisoformat(row[2])
            if expires_at <= datetime.now(timezone.utc):
                return False
            if not hmac.compare_digest(row[1], supplied_hash):
                attempts = row[3] + 1
                if attempts >= 5:
                    connection.execute(
                        "UPDATE pairing SET code_hash = NULL, expires_at = NULL, failed_attempts = 0 WHERE id = 1"
                    )
                    _PAIRING_CODE = None
                    _PAIRING_CODE_EXPIRES_AT = None
                else:
                    connection.execute(
                        "UPDATE pairing SET failed_attempts = ? WHERE id = 1",
                        (attempts,),
                    )
                return False

            connection.execute(
                "UPDATE pairing SET user_id = ?, code_hash = NULL, expires_at = NULL, "
                "failed_attempts = 0 WHERE id = 1",
                (user_id,),
            )
            _PAIRING_CODE = None
            _PAIRING_CODE_EXPIRES_AT = None
            return True


def _unlink_user(user_id):
    """ยกเลิกการจับคู่ได้เฉพาะผู้ใช้ที่ผูกอยู่กับเครื่อง."""
    with _pairing_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        cursor = connection.execute(
            "UPDATE pairing SET user_id = NULL, code_hash = NULL, expires_at = NULL, "
            "failed_attempts = 0 WHERE id = 1 AND user_id = ?",
            (user_id,),
        )
        return cursor.rowcount == 1


def _pairing_code_rotation_loop():
    """ตรวจอายุรหัสเป็นระยะและสร้างรหัสใหม่เมื่อหมดอายุ."""
    while True:
        time.sleep(2)
        if get_paired_user_id():
            continue

        with _PAIRING_LOCK:
            expired = (
                _PAIRING_CODE_EXPIRES_AT is None
                or _PAIRING_CODE_EXPIRES_AT <= datetime.now(timezone.utc)
            )
        if expired:
            pairing = get_pairing_code()
            if pairing:
                print(
                    f"[LINE PAIRING] รหัสใหม่: {pairing['code']} "
                    f"(หมดอายุใน {PAIRING_CODE_TTL_SECONDS // 60} นาที)",
                    flush=True,
                )


def start_pairing_code_rotation():
    """สร้างรหัสเริ่มต้นและหมุนรหัสใหม่เมื่อหมดอายุ."""
    global _PAIRING_ROTATION_STARTED

    with _PAIRING_LOCK:
        if _PAIRING_ROTATION_STARTED:
            return
        _PAIRING_ROTATION_STARTED = True

    pairing = get_pairing_code()
    if pairing:
        print(
            f"[LINE PAIRING] รหัสจับคู่: {pairing['code']} "
            f"(หมดอายุใน {PAIRING_CODE_TTL_SECONDS // 60} นาที)",
            flush=True,
        )
    else:
        print("[LINE PAIRING] มีผู้ใช้ LINE จับคู่กับเครื่องแล้ว", flush=True)

    threading.Thread(target=_pairing_code_rotation_loop, daemon=True).start()


def _reply_line(reply_token, message):
    """ส่งข้อความตอบกลับผู้ใช้ผ่าน reply token ของ LINE webhook."""
    response = requests.post(
        LINE_REPLY_API_URL,
        json={
            "replyToken": reply_token,
            "messages": [{"type": "text", "text": message}],
        },
        headers=LINE_HEADERS,
        timeout=10,
    )
    response.raise_for_status()


def _handle_line_event(event):
    """จัดการเพิ่มเพื่อน คำสั่งยกเลิก และรหัสจับคู่จาก LINE."""
    reply_token = event.get("replyToken")
    source = event.get("source") or {}
    user_id = source.get("userId")
    if not reply_token or source.get("type") != "user" or not user_id:
        return

    # Event follow เกิดเมื่อเพิ่มเพื่อน/ปลดบล็อก จึงส่งคำต้อนรับตามสถานะการจับคู่
    if event.get("type") == "follow":
        paired_user_id = get_paired_user_id()
        welcome_message = (
            "ยินดีต้อนรับสู่ Posture Guard! 🎉\n"
            "ขอบคุณที่เพิ่มเพื่อนบอทครับ"
        )
        if paired_user_id == user_id:
            welcome_message += (
                "\nบัญชีนี้เชื่อมต่อกับเครื่องแล้ว คุณจะได้รับการแจ้งเตือนท่าทาง"
                "\nพิมพ์ `สรุปวันนี้` เพื่อดูสถิติการนั่ง"
            )
        elif paired_user_id:
            welcome_message += "\nเครื่องนี้เชื่อมต่อกับบัญชี LINE อื่นอยู่ กรุณายกเลิกการจับคู่จากบัญชีเดิมก่อน"
        else:
            welcome_message += (
                "\nดูรหัส 6 หลักบนหน้าจอเครื่อง แล้วส่งรหัสในแชตนี้เพื่อเชื่อมต่อ "
                "และรับการแจ้งเตือนท่าทาง"
            )
        _reply_line(reply_token, welcome_message)
        return

    message = event.get("message") or {}
    is_text_message = message.get("type") == "text" and isinstance(message.get("text"), str)
    text = message["text"].strip() if is_text_message else None
    # จำกัดข้อมูลสรุปไว้เฉพาะบัญชีที่จับคู่กับเครื่องนี้
    if text in {"สรุปวันนี้", "สรุปการนั่ง", "ข้อมูลการนั่ง"}:
        if get_paired_user_id() != user_id:
            _reply_line(reply_token, "กรุณาจับคู่ LINE กับเครื่องก่อน จึงจะดูข้อมูลการนั่งได้")
        else:
            today = datetime.now(ZoneInfo("Asia/Bangkok")).date().isoformat()
            _reply_line(reply_token, summarize_day(POSTURE_HISTORY_PATH, today))
        return

    if text == "ยกเลิกการจับคู่":
        if _unlink_user(user_id):
            _reply_line(reply_token, "ยกเลิกการจับคู่แล้ว ดูรหัสใหม่ที่แสดงบนเครื่องเพื่อเชื่อมต่ออีกครั้ง")
            pairing = get_pairing_code()
            if pairing:
                print(f"[LINE PAIRING] รหัสจับคู่ใหม่: {pairing['code']}", flush=True)
        else:
            _reply_line(reply_token, "บัญชีนี้ยังไม่ได้จับคู่กับเครื่อง")
        return

    if text is not None and re.fullmatch(r"[0-9]{6}", text):
        if _pair_user(user_id, text):
            _reply_line(
                reply_token,
                "จับคู่กับเครื่องสำเร็จแล้ว คุณจะได้รับการแจ้งเตือนท่าทางทาง LINE "
                "พิมพ์ `สรุปวันนี้` เพื่อดูสถิติการนั่ง",
            )
            print("[LINE PAIRING] จับคู่ผู้ใช้สำเร็จ", flush=True)
        else:
            _reply_line(reply_token, "รหัสไม่ถูกต้องหรือหมดอายุ กรุณาใช้รหัสล่าสุดที่แสดงบนเครื่อง")
        return

    # ข้อความอื่น ๆ ตอบด้วยคำแนะนำการใช้งาน; คำสั่งที่รู้จักยังใช้คำตอบเฉพาะด้านบน
    greeting = (
        "สวัสดีครับ ผมคือ Posture Guard ผู้ช่วยติดตามท่านั่งของคุณ 😊\n"
        "พิมพ์ “สรุปวันนี้” เพื่อดูสถิติการนั่ง "
        "หรือตรวจรหัส 6 หลักบนหน้าจอเครื่องเพื่อเชื่อมต่อ"
    )
    _reply_line(reply_token, greeting)


# ฟังก์ชันนี้ทำหน้าที่ส่งข้อความให้ LINE
# Input:
#   to      -> user/group id ที่ต้องการส่งถึง
#   message -> ข้อความที่ต้องการส่ง
# Output:
#   JSON response จาก LINE API

def send_line_push(to, message, image_url=None):
    """ส่งข้อความไปยัง LINE Messaging API แบบ push message."""
    # ถ้า token ว่าง ให้ยก exception ทันที
    if not LINE_TOKEN:
        raise ValueError("LINE_ACCESS_TOKEN is not configured")

    # ถ้าไม่มี target id ให้ยก exception เพราะไม่รู้ว่าจะส่งถึงใคร
    if not to:
        raise ValueError("Target ID is required to send LINE message")

    # สร้าง payload ตามรูปแบบของ LINE Messaging API
    # payload = {
    #   "to": "Uxxxxxxxx",
    #   "messages": [{"type": "text", "text": "hello"}]
    # }
    messages = [
        {
            "type": "text",
            "text": message,
        }
    ]
    if image_url:
        messages.append(
            {
                "type": "image",
                "originalContentUrl": image_url,
                "previewImageUrl": image_url,
            }
        )
    payload = {
        "to": to,
        "messages": messages,
    }

    # ส่ง request แบบ POST ไปที่ LINE API ด้วย Authorization header
    resp = requests.post(LINE_API_URL, json=payload, headers=LINE_HEADERS, timeout=10)
    resp.raise_for_status()
    return resp.json()


# Endpoint สำหรับรับแจ้งเตือนจาก camera.py
# HTTP method: POST
# ตัวอย่าง request body:
# ตัว relay จะส่งถึงบัญชีที่จับคู่ไว้ หรือ LINE_TARGET_ID ที่ตั้งค่าไว้

# ==================== Local camera-to-LINE endpoint ====================
@app.route("/notify", methods=["POST"])
def notify():
    """จุดรับคำสั่งแจ้งเตือนจาก camera.py"""
    if not LINE_NOTIFY_TOKEN:
        return jsonify({"error": "Notification relay is not configured"}), 503
    authorization = request.headers.get("Authorization", "")
    expected_authorization = f"Bearer {LINE_NOTIFY_TOKEN}"
    if not authorization.isascii() or not hmac.compare_digest(
        authorization, expected_authorization
    ):
        return jsonify({"error": "Unauthorized"}), 401

    body = request.get_data(cache=True)
    if len(body) > 16 * 1024:
        return jsonify({"error": "Request body is too large"}), 413
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Expected a JSON object"}), 400
    message = data.get("message")
    if not isinstance(message, str) or not message.strip() or len(message) > 5000:
        return jsonify({"error": "Message must be a non-empty string of at most 5000 characters"}), 400
    image_url = data.get("image_url")
    if image_url is not None:
        if not isinstance(image_url, str) or len(image_url) > 2048:
            return jsonify({"error": "Invalid image URL"}), 400
        try:
            parsed_image_url = urlparse(image_url)
            image_hostname = parsed_image_url.hostname
        except ValueError:
            return jsonify({"error": "Invalid image URL"}), 400
        if (
            parsed_image_url.scheme != "https"
            or not image_hostname
            or parsed_image_url.username
            or parsed_image_url.password
            or image_url != image_url.strip()
        ):
            return jsonify({"error": "Image URL must use HTTPS"}), 400

    # Never allow callers to override the paired recipient through this relay.
    to = get_paired_user_id() or LINE_TARGET_ID
    if not to:
        return jsonify({"error": "No LINE user is paired with this device"}), 400

    try:
        send_line_push(to, message, image_url)
        return jsonify({"success": True}), 200
    except Exception:
        app.logger.exception("Failed to send LINE notification")
        return jsonify({"error": "Failed to send LINE notification"}), 502


# ==================== LINE webhook and device endpoints ====================
@app.route("/webhook", methods=["POST"])
def line_webhook():
    """รับ webhook จาก LINE และตรวจสอบลายเซ็นก่อนอ่าน event."""
    channel_secret = os.environ.get("LINE_CHANNEL_SECRET", "")
    if not channel_secret:
        return jsonify({"error": "LINE_CHANNEL_SECRET is not configured"}), 503

    body = request.get_data()
    signature = request.headers.get("X-Line-Signature", "")
    # ลายเซ็นคำนวณจาก raw request body ตามที่ LINE ส่งมา ก่อน parse JSON
    expected_signature = base64.b64encode(
        hmac.new(channel_secret.encode("utf-8"), body, hashlib.sha256).digest()
    ).decode("ascii")
    if (
        not signature
        or not signature.isascii()
        or not hmac.compare_digest(signature, expected_signature)
    ):
        return jsonify({"error": "Invalid LINE webhook signature"}), 401

    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        return jsonify({"error": "Invalid JSON payload"}), 400
    if not isinstance(payload, dict) or not isinstance(payload.get("events"), list):
        return jsonify({"error": "Missing events list"}), 400

    for event in payload["events"]:
        if isinstance(event, dict):
            _handle_line_event(event)
    return jsonify({"success": True}), 200


# Endpoint สำหรับเช็กว่าบริการยังทำงานอยู่หรือไม่
# ใช้สำหรับ health check หรือการทดสอบเริ่มต้นของ server
@app.route("/healthz", methods=["GET"])
def health():
    """ตรวจสอบสถานะ service ว่ายังทำงานอยู่หรือไม่"""
    return jsonify({"status": "ok"}), 200


@app.route("/posture-alert.jpg", methods=["GET"])
def posture_alert_image():
    """Serve the latest annotated posture frame for LINE image messages."""
    supplied_token = request.args.get("token", "")
    if (
        not LINE_IMAGE_TOKEN
        or not supplied_token.isascii()
        or not hmac.compare_digest(supplied_token, LINE_IMAGE_TOKEN)
    ):
        return jsonify({"error": "Not found"}), 404
    if not os.path.isfile(ALERT_IMAGE_PATH):
        return jsonify({"error": "Alert image is not ready"}), 404
    return send_file(ALERT_IMAGE_PATH, mimetype="image/jpeg", max_age=0)


# ส่วนนี้ทำงานเฉพาะเมื่อรันไฟล์นี้ตรง ๆ ด้วย `python line_chat.py`
# ถ้า import file นี้ไปใช้ในไฟล์อื่น จะไม่รัน server ขึ้นมาเอง
if __name__ == "__main__":
    # อ่าน host และ port จาก environment variable
    # ค่าเริ่มต้น: host = 127.0.0.1 (รับเฉพาะการเชื่อมต่อในเครื่อง)
    # port = 5000
    host = os.environ.get("LINE_CHAT_BIND_HOST", "127.0.0.1")
    port = int(os.environ.get("LINE_CHAT_PORT", 5000))

    # แสดงข้อความให้เห็นว่า service กำลังเริ่มต้น
    print(f"Starting line_chat service on {host}:{port}")
    start_pairing_code_rotation()

    # เรียก app.run เพื่อเปิด Flask server จริง
    app.run(host=host, port=port)
