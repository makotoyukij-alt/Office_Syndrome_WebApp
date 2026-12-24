# ============================================================================
# Posture Guard — ตรวจจับการนั่งหลังค่อม ป้องกัน Office Syndrome
# ใช้ MediaPipe Pose Tasks API (v0.10+)
#
# ติดตั้ง: pip install opencv-python mediapipe pygame requests
# เปิดทั้งระบบจากโฟลเดอร์โปรเจกต์ด้วย: python main.py
#
# ครั้งแรกจะดาวน์โหลดโมเดล pose_landmarker_lite.task (~28MB) อัตโนมัติ
#
# Landmark ที่ใช้:
#   0  = nose         (จมูก)
#   7  = left_ear      (หูซ้าย)
#   8  = right_ear     (หูขวา)
#   11 = left_shoulder
#   12 = right_shoulder
#   23 = left_hip
#   24 = right_hip
#
# แก้ไข: เชื่อมต่อกับ line_chat.py service เพื่อส่งข้อความแจ้งเตือนเข้า LINE
#         ในเวอร์ชันนี้ camera.py จะ POST ข้อความไปยัง Flask service
#         ส่วน line_chat.py จะเป็น service ที่รับคำสั่งและเรียก LINE Messaging API
# แก้ไข: เพิ่มจุดข้อต่อกระดูกสันหลังแบบเส้นโค้ง (Catmull-Rom spline) ละเอียดขึ้นมาก
# แก้ไข: แยกค่าตั้งเวลาแจ้งเตือนออกเป็น "โซน" ชัดเจน คอมเมนต์ทั้งบล็อกได้ง่าย
# ============================================================================

import cv2                                              # ใช้วาดภาพ/แสดงผลกล้อง (OpenCV)
import json
import math                                             # ใช้คำนวณมุมและระยะทาง (acos, hypot)
import numpy as np
try:
    import pygame
except ImportError:
    pygame = None
import time                                              # ใช้จับเวลา session และ cooldown ของการแจ้งเตือน
import threading                                        # แก้ไข: ใช้รันการส่ง LINE แบบ background ไม่ให้ภาพกระตุก
import tempfile
import urllib.request                                    # ใช้ดาวน์โหลดโมเดล pose จากอินเทอร์เน็ต
from urllib.parse import urlencode, urlparse
import os                                                # ใช้เช็คว่าไฟล์โมเดลมีอยู่แล้วหรือยัง
import zipfile                                             # ใช้ตรวจว่าไฟล์โมเดลดาวน์โหลดครบและเปิดได้
from datetime import datetime, timezone                   # ใช้จับเวลาและแสดงเวลาไทย
from pathlib import Path
from zoneinfo import ZoneInfo                              # ใช้แปลงเวลาเป็นเวลาไทย
from types import SimpleNamespace

if __package__:
    from .person_counter import create_face_detectors, detect_people, draw_people
else:
    from person_counter import create_face_detectors, detect_people, draw_people
try:
    import requests                                    # ใช้ส่ง POST ไปยัง line_chat service
except ImportError:
    requests = None
import mediapipe as mp                                   # ไลบรารีตรวจจับท่าทางร่างกาย (Pose Landmarker)
from mediapipe.tasks import python as mp_python           # โมดูลย่อยสำหรับตั้งค่า BaseOptions ของโมเดล
from mediapipe.tasks.python import vision as mp_vision    # โมดูลย่อยสำหรับ PoseLandmarker (vision tasks)
from mediapipe.tasks.python.vision import PoseLandmarksConnections  # เส้นเชื่อมจุด landmark มาตรฐานของ MediaPipe
try:
    from .web_reporter import send_camera_frame, send_detection
except ImportError:
    try:
        from web_reporter import send_camera_frame, send_detection
    except ImportError:
        send_camera_frame = None
        send_detection = None

WEB_REPORT_INTERVAL_SEC = 2
CAMERA_STREAM_INTERVAL_SEC = 0.25

# ==================== USER CONFIGURATION ====================
# ปรับค่ากล้อง
# CAMERA_INDEX: เลือกหมายเลขกล้อง; เปลี่ยนเป็น 1, 2 ฯลฯ หากต้องการใช้กล้องตัวอื่น
# CAMERA_WIDTH / CAMERA_HEIGHT: เพิ่มเพื่อภาพละเอียดขึ้นแต่ใช้ทรัพยากรมากขึ้น; ลดเพื่อให้เครื่องทำงานเบาลง
CAMERA_INDEX = int(os.environ.get("CAMERA_INDEX", "0"))
CAMERA_WIDTH = min(max(int(os.environ.get("CAMERA_WIDTH", "1280")), 1), 1280)
CAMERA_HEIGHT = min(max(int(os.environ.get("CAMERA_HEIGHT", "720")), 1), 720)
# แก้ไข: ปิดหน้าต่าง OpenCV สำหรับบริการ Raspberry Pi แบบ headless;
# ภาพและปุ่มควบคุมยังใช้งานผ่านเว็บได้ โดยค่าเริ่มต้นคงพฤติกรรมเดิม
CAMERA_HEADLESS = os.environ.get("CAMERA_HEADLESS", "0").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}
# เพิ่มความคมให้มากขึ้น; ลดเป็น 0 เพื่อปิด (ค่ามากอาจเน้น noise และใช้ CPU เพิ่ม)
CAMERA_SHARPEN_STRENGTH = min(
    max(float(os.environ.get("CAMERA_SHARPEN_STRENGTH", "0.12")), 0.0),
    0.3,
)
SHARPEN_KERNEL = np.array(
    [
        [0, -CAMERA_SHARPEN_STRENGTH, 0],
        [
            -CAMERA_SHARPEN_STRENGTH,
            1 + 4 * CAMERA_SHARPEN_STRENGTH,
            -CAMERA_SHARPEN_STRENGTH,
        ],
        [0, -CAMERA_SHARPEN_STRENGTH, 0],
    ],
    dtype=np.float32,
)

# ปรับความถี่และความนุ่มนวลของการตรวจจับ
# เพิ่ม interval = ตรวจห่างขึ้น/ใช้ทรัพยากรน้อยลงแต่ตอบสนองช้าลง; ลด interval = ตรวจถี่ขึ้นแต่ใช้ CPU มากขึ้น
POSE_INFERENCE_INTERVAL = 2
HAND_INFERENCE_INTERVAL = 4
FACE_DETECTION_INTERVAL = 10
# เพิ่ม alpha = ตามการเคลื่อนไหวไวขึ้นแต่อาจสั่น; ลด alpha = ภาพนิ่งขึ้นแต่อาจหน่วง
LANDMARK_SMOOTHING_ALPHA = 0.65
# เพิ่มจำนวนจุด = วาดแขนละเอียดขึ้นเท่านั้น ไม่เปลี่ยนการตรวจจับ
ARM_POINTS_PER_SEGMENT = 6

# ปรับเกณฑ์การตรวจจับท่าทาง (มุมเป็นองศา, visibility อยู่ระหว่าง 0 ถึง 1)
# เพิ่ม GOOD = เตือนหลังค่อมง่าย/ไวขึ้น; ลด GOOD = ต้องค่อมมากขึ้นจึงเตือน (Full mode)
SPINE_ANGLE_GOOD = 170
# เพิ่ม WARN = เส้นเปลี่ยนเป็นแดงได้ง่ายขึ้น; ลด WARN = ต้องค่อมมากขึ้นจึงเป็นสีแดง (มีผลกับสี)
SPINE_ANGLE_WARN = 140
# แก้ไข: Full mode ใช้สัดส่วนระยะหู-ไหล่ต่อความกว้างไหล่ ไม่ขึ้นกับขนาดคนในเฟรม
HEAD_FORWARD_THRESH = 0.25
# แก้ไข: ป้องกัน shoulder width ที่แคบมากในมุมด้านข้างขยาย noise จนเกินจริง
MIN_SHOULDER_WIDTH_RATIO = 0.08
# ลด threshold = ไวต่อคอเอียง/ยื่นมากขึ้น; เพิ่ม threshold = ต้องเอียงมากขึ้นจึงเตือน (Upper-only mode)
UPPER_ONLY_NECK_ANGLE_THRESH = 20.0
# แก้ไข: AUTO ใช้ FULL เมื่อสะโพกชัด มิฉะนั้น fallback เป็น UPPER_ONLY
POSTURE_DETECTION_MODE = os.environ.get(
    "POSTURE_DETECTION_MODE", "AUTO"
).strip().upper()
if POSTURE_DETECTION_MODE not in {"UPPER_ONLY", "AUTO"}:
    raise ValueError("POSTURE_DETECTION_MODE must be UPPER_ONLY or AUTO")
# แก้ไข: ต้องเห็นโหมดใหม่ต่อเนื่องตามเวลานี้ โดยนับเฉพาะผล pose inference ใหม่
POSTURE_MODE_SWITCH_SEC = 0.5
# ลด threshold = ไวต่อไหล่เอียงมากขึ้น; เพิ่ม threshold = ต้องเอียงมากขึ้นจึงเตือน (ทั้งสองโหมดเมื่อเห็นไหล่ครบ)
SHOULDER_TILT_THRESH = 20
# ลด visibility = ยอมรับจุดที่โมเดลมั่นใจน้อย (อาจสั่น/คลาดเคลื่อน); เพิ่ม = เข้มงวดขึ้นและอาจไม่เข้าโหมดตรวจ
MIN_LANDMARK_VISIBILITY = 0.5

# ปรับรายละเอียดการวาดเส้นและจุด
# เพิ่มจำนวนจุด = เส้นหลังละเอียดขึ้นเท่านั้น ไม่เปลี่ยนการตรวจจับ
SPINE_POINTS_PER_SEGMENT = 8
# เพิ่มจำนวนจุดไหล่ (ใช้จำนวนคี่) = จุดตามแนวไหล่ถี่ขึ้นเท่านั้น
SHOULDER_JOINT_COUNT = 7
# เพิ่มรัศมี = จุดไหล่แสดงใหญ่ขึ้น
SHOULDER_JOINT_RADIUS = 5

# ปรับระยะเวลาแจ้งเตือน (วินาที)
# เพิ่ม grace = ทนต่อการหลุด landmark/ค่าท่าดีชั่วคราวนานขึ้น; ลด = รีเซ็ตช่วงเสี่ยงเร็วขึ้น
POSE_LOSS_GRACE_SEC = 1.0
POSTURE_RECOVERY_GRACE_SEC = 0.5
# ลดเวลา = แจ้งบนภาพและ Beep เร็วขึ้น; เพิ่มเวลา = ต้องค้างท่าเสี่ยงนานขึ้น
BAD_DURATION_TRIGGER = 3
# เพิ่มเวลา = คงข้อความเตือนบนภาพนานขึ้น
ALERT_DISPLAY_SEC = 3
# ลดเวลา = แจ้ง Terminal/LINE เร็วขึ้น; เพิ่มเวลา = ต้องค้างท่าเสี่ยงนานขึ้น
LINE_ALERT_DURATION_TRIGGER = 10
# ลด cooldown = ส่ง LINE ซ้ำได้ถี่ขึ้น; เพิ่ม = เว้นช่วงนานขึ้น
LINE_ALERT_COOLDOWN_SEC = 300
# ลด retry = ลองส่งใหม่เร็วขึ้นหลังส่งล้มเหลว; เพิ่ม = เว้นก่อนลองใหม่นานขึ้น
LINE_ALERT_RETRY_SEC = 30

# ==================== LINE, pairing, and history configuration ====================
# camera.py ส่งแจ้งเตือนผ่าน relay ในเครื่อง ส่วน LINE webhook อ่านการจับคู่จากฐานข้อมูลเดียวกัน
# camera.py จะส่ง POST ไปยัง service ที่รันโดย line_chat.py
# โดยค่าเริ่มต้นจะเป็น http://127.0.0.1:5000/notify
LINE_CHAT_HOST = os.environ.get("LINE_CHAT_HOST", "http://127.0.0.1:5000")
LINE_CHAT_NOTIFY_URL = f"{LINE_CHAT_HOST.rstrip('/')}/notify"
LINE_NOTIFY_TOKEN = os.environ.get("LINE_NOTIFY_TOKEN", "")
LINE_ACCESS_TOKEN = os.environ.get("LINE_ACCESS_TOKEN", "")
LINE_ADD_FRIEND_URL = os.environ.get(
    "LINE_ADD_FRIEND_URL", "https://lin.ee/y4FLrji"
).strip()
LINE_PUBLIC_BASE_URL = os.environ.get("LINE_PUBLIC_BASE_URL", "").rstrip("/")
LINE_IMAGE_TOKEN = os.environ.get("LINE_IMAGE_TOKEN", "")
LINE_MODULE_AVAILABLE = requests is not None                        # มีไลบรารี requests อยู่หรือไม่
CAPTURE_DIR = Path(__file__).resolve().parent


def _capture_path(environment_name, default_name):
    configured_path = os.environ.get(environment_name, "").strip()
    path = Path(configured_path) if configured_path else CAPTURE_DIR / default_name
    if not path.is_absolute():
        path = CAPTURE_DIR / path
    return str(path)


HISTORY_FILE = _capture_path("POSTURE_HISTORY_FILE", "posture_history.json")
_HISTORY_LOCK = threading.Lock()
_DAILY_STATS_KEY = "_daily_stats"
THAILAND_TZ = ZoneInfo("Asia/Bangkok")
ALERT_IMAGE_PATH = _capture_path("POSTURE_ALERT_IMAGE", "posture_alert.jpg")
if LINE_PUBLIC_BASE_URL:
    public_image_base = urlparse(LINE_PUBLIC_BASE_URL)
    if (
        public_image_base.scheme != "https"
        or not public_image_base.hostname
        or public_image_base.username
        or public_image_base.password
        or public_image_base.query
        or public_image_base.fragment
    ):
        raise ValueError("LINE_PUBLIC_BASE_URL must be an HTTPS base URL without credentials, query, or fragment")
PAIRING_CODE_PROVIDER = None
PAIRING_CODE_TTL_SECONDS = int(os.environ.get("LINE_PAIRING_CODE_TTL", "600"))
if LINE_ACCESS_TOKEN:
    if __package__:
        from .line_chat import get_pairing_code, get_paired_user_id
    else:
        from line_chat import get_pairing_code, get_paired_user_id

    PAIRING_CODE_PROVIDER = (get_pairing_code, get_paired_user_id)


def create_line_qr_image():
    """สร้าง QR สำหรับลิงก์เพิ่มเพื่อน LINE Official Account."""
    if not LINE_ADD_FRIEND_URL:
        return None

    friend_url = urlparse(LINE_ADD_FRIEND_URL)
    if friend_url.scheme != "https" or not friend_url.netloc:
        raise ValueError("LINE_ADD_FRIEND_URL must be a valid HTTPS URL")

    qr = cv2.QRCodeEncoder_create().encode(LINE_ADD_FRIEND_URL)
    qr = cv2.copyMakeBorder(qr, 4, 4, 4, 4, cv2.BORDER_CONSTANT, value=255)
    qr = cv2.resize(qr, (320, 320), interpolation=cv2.INTER_NEAREST)
    return cv2.cvtColor(qr, cv2.COLOR_GRAY2BGR)


def create_pairing_screen(qr_image, pairing_code, paired):
    """สร้างหน้าต่างแนะนำการเชื่อมต่อ LINE สำหรับทดสอบบนคอมพิวเตอร์."""
    screen = np.full((560, 460, 3), 255, dtype=np.uint8)
    cv2.putText(screen, "POSTURE GUARD", (105, 34),
                cv2.FONT_HERSHEY_DUPLEX, 0.8, (35, 45, 55), 2, cv2.LINE_AA)
    cv2.putText(screen, "Welcome! Connect your LINE account", (34, 65),
                cv2.FONT_HERSHEY_SIMPLEX, 0.48, (75, 85, 95), 1, cv2.LINE_AA)

    if qr_image is not None:
        screen[82:402, 70:390] = qr_image
        cv2.putText(screen, "Scan QR to add the LINE bot", (88, 428),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (65, 75, 85), 1, cv2.LINE_AA)
    else:
        cv2.putText(screen, "Set LINE_ADD_FRIEND_URL", (100, 220),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.58, (0, 100, 180), 2, cv2.LINE_AA)
        cv2.putText(screen, "to show your LINE QR code", (91, 250),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (75, 85, 95), 1, cv2.LINE_AA)

    if paired:
        cv2.putText(screen, "LINE CONNECTED", (133, 472),
                    cv2.FONT_HERSHEY_DUPLEX, 0.62, (35, 150, 65), 2, cv2.LINE_AA)
        cv2.putText(screen, "Posture alerts will arrive in LINE", (76, 505),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.45, (75, 85, 95), 1, cv2.LINE_AA)
    elif pairing_code:
        cv2.putText(screen, "Send this one-time code in LINE:", (68, 472),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.48, (65, 75, 85), 1, cv2.LINE_AA)
        cv2.putText(screen, pairing_code, (175, 520),
                    cv2.FONT_HERSHEY_DUPLEX, 1.05, (30, 95, 190), 2, cv2.LINE_AA)
        cv2.putText(screen, f"Code expires in {PAIRING_CODE_TTL_SECONDS // 60} minutes",
                    (125, 548), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (110, 120, 130), 1, cv2.LINE_AA)
    else:
        cv2.putText(screen, "Set LINE_ACCESS_TOKEN to enable pairing", (50, 490),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.44, (0, 100, 180), 1, cv2.LINE_AA)
    return screen


def send_line_alert(message, image_url=None):                        # ส่งข้อความและภาพไปที่ line_chat service
    """ส่งคำสั่งแจ้งเตือนไปยัง line_chat service แบบ HTTP POST."""
    if requests is None:                                              # ถ้าไม่มี requests ให้ข้ามการส่ง
        return False
    if not LINE_NOTIFY_TOKEN:
        print("[LINE_CHAT] LINE_NOTIFY_TOKEN is not configured; notification was not sent")
        return False
    payload = {"message": message}
    if image_url:
        payload["image_url"] = image_url

    for attempt in range(3):
        try:
            response = requests.post(
                LINE_CHAT_NOTIFY_URL,
                json=payload,
                headers={"Authorization": f"Bearer {LINE_NOTIFY_TOKEN}"},
                timeout=3,
            )
            response.raise_for_status()
            return True
        except requests.exceptions.RequestException as exc:
            response = getattr(exc, "response", None)
            status_code = getattr(response, "status_code", None)
            retryable = status_code is None or status_code == 429 or status_code >= 500
            if not retryable or attempt == 2:
                print(
                    f"[LINE_CHAT] failed to send alert after "
                    f"{attempt + 1} attempt(s): {exc}"
                )
                return False
            time.sleep(0.5 * (2 ** attempt))


def line_is_configured():
    """ตรวจสอบว่าสามารถส่งข้อความผ่าน line_chat service ได้หรือไม่."""
    return LINE_MODULE_AVAILABLE and bool(LINE_ACCESS_TOKEN) and bool(LINE_NOTIFY_TOKEN)


def notify_terminal(message):
    """แสดงข้อความแจ้งเตือนใน terminal โดยไม่พึ่งพา LINE."""
    print(f"[POSTURE ALERT] {message}", flush=True)


def posture_alert_message(
    alert_time, spine_angle, shoulder_tilt, head_forward, bad_elapsed, issues, tips,
    upper_neck_angle=None,
):
    """Build an English alert with readable measurements and limits."""
    details = []
    if any(issue.startswith(("หลังค่อม", "หลังเริ่มค่อม")) for issue in issues):
        details.append(
            f"- Back angle: {spine_angle:.0f}° "
            f"(target: {SPINE_ANGLE_GOOD}° or higher)"
        )
    if any(issue.startswith("คอยื่น") for issue in issues):
        if upper_neck_angle is not None:
            details.append(
                f"- Neck angle from vertical: {upper_neck_angle:.0f}° "
                f"(limit: {UPPER_ONLY_NECK_ANGLE_THRESH:.0f}°)"
            )
        else:
            details.append(
                f"- Head forward: {head_forward:.0%} of shoulder width "
                f"(limit: {HEAD_FORWARD_THRESH:.0%})"
            )
    if any(issue.startswith("ไหล่เอียง") for issue in issues):
        details.append(
            f"- Shoulder tilt: {shoulder_tilt:.0f}° "
            f"(limit: {SHOULDER_TILT_THRESH}°)"
        )
    corrections = "\n".join(f"- {tip}" for tip in tips)
    return (
        "POSTURE ALERT\n"
        f"Time: {alert_time}\n"
        f"Risk duration: {bad_elapsed:.0f} seconds\n"
        "Detected:\n"
        f"{chr(10).join(details) or '- Posture risk detected'}\n\n"
        f"What to do:\n{corrections or '- Sit upright'}"
    )


def format_duration(seconds):
    """แปลงวินาทีเป็นรูปแบบอ่านง่ายสำหรับ UI และ LINE."""
    total_seconds = max(0, int(seconds))
    minutes, seconds = divmod(total_seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"


def utc_now_text(value=None):
    """คืนเวลาไทย (UTC+7) สำหรับ UI, ประวัติ และ LINE."""
    current = value or datetime.now(THAILAND_TZ)
    return current.astimezone(THAILAND_TZ).strftime("%Y-%m-%d %H:%M:%S ICT")


def _read_history(path):
    try:
        with open(path, "r", encoding="utf-8") as history_file:
            history = json.load(history_file)
    except FileNotFoundError:
        return {}
    if not isinstance(history, dict):
        raise ValueError("Posture history must contain a JSON object")
    return history


def _write_history(path, history):
    absolute_path = os.path.abspath(path)
    directory = os.path.dirname(absolute_path)
    os.makedirs(directory, exist_ok=True)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=directory,
            prefix=".posture-history-",
            suffix=".tmp",
            delete=False,
        ) as history_file:
            temporary_path = history_file.name
            json.dump(history, history_file, ensure_ascii=False, indent=2)
            history_file.flush()
            os.fsync(history_file.fileno())
        os.replace(temporary_path, absolute_path)
    except Exception:
        if temporary_path and os.path.exists(temporary_path):
            os.unlink(temporary_path)
        raise


def record_bad_session(day_key, record):
    with _HISTORY_LOCK:
        history = _read_history(HISTORY_FILE)
        sessions = history.setdefault(day_key, [])
        if not isinstance(sessions, list):
            raise ValueError(f"Posture history for {day_key} must be a list")
        sessions.append(record)
        daily_stats = history.setdefault(_DAILY_STATS_KEY, {})
        if not isinstance(daily_stats, dict):
            raise ValueError("Posture history _daily_stats must be an object")
        day_stats = daily_stats.setdefault(day_key, {})
        if not isinstance(day_stats, dict):
            raise ValueError(f"Posture history stats for {day_key} must be an object")
        day_stats.pop("active_bad_session", None)
        _write_history(HISTORY_FILE, history)


def update_active_bad_session(started_at, duration, issues):
    day_key = started_at.date().isoformat()
    with _HISTORY_LOCK:
        history = _read_history(HISTORY_FILE)
        daily_stats = history.setdefault(_DAILY_STATS_KEY, {})
        if not isinstance(daily_stats, dict):
            raise ValueError("Posture history _daily_stats must be an object")
        day_stats = daily_stats.setdefault(day_key, {})
        if not isinstance(day_stats, dict):
            raise ValueError(f"Posture history stats for {day_key} must be an object")
        day_stats["active_bad_session"] = {
            "start_utc": started_at.isoformat(),
            "duration_seconds": round(max(0, duration), 1),
            "issues": list(issues),
            "updated_at_utc": datetime.now(timezone.utc).isoformat(),
        }
        _write_history(HISTORY_FILE, history)


def add_good_posture_seconds(day_key, seconds):
    if seconds <= 0:
        return
    with _HISTORY_LOCK:
        history = _read_history(HISTORY_FILE)
        daily_stats = history.setdefault(_DAILY_STATS_KEY, {})
        if not isinstance(daily_stats, dict):
            raise ValueError("Posture history _daily_stats must be an object")
        day_stats = daily_stats.setdefault(day_key, {})
        if not isinstance(day_stats, dict):
            raise ValueError(f"Posture history stats for {day_key} must be an object")
        current_seconds = day_stats.get("good_posture_seconds", 0)
        if not isinstance(current_seconds, (int, float)):
            raise ValueError(f"Good-posture time for {day_key} must be numeric")
        day_stats["good_posture_seconds"] = round(current_seconds + seconds, 1)
        _write_history(HISTORY_FILE, history)


def save_bad_session(started_at, ended_at, duration, issues=None):
    """บันทึกเซ็ตท่าผิดลงไฟล์ JSON แยกตามวันที่ไทย."""
    record = {
        "start_utc": utc_now_text(started_at),
        "end_utc": utc_now_text(ended_at),
        "duration_seconds": round(duration, 1),
        "issues": list(issues or []),
    }
    day_key = started_at.astimezone(THAILAND_TZ).date().isoformat()
    record_bad_session(day_key, record)


def flush_good_posture_time(pending_seconds):
    """Persist measured good-posture time accumulated since the last checkpoint."""
    for day_key, seconds in list(pending_seconds.items()):
        add_good_posture_seconds(day_key, seconds)
        del pending_seconds[day_key]


def send_daily_summary(session_started_at, sessions, total_bad_seconds):
    """ส่งสรุปเซ็ตท่าผิดของ session ปัจจุบันเข้า LINE."""
    if not sessions:
        return
    lines = [
        "Posture Guard - Daily Summary",
        f"System start: {utc_now_text(session_started_at)}",
        f"Total bad posture time: {format_duration(total_bad_seconds)}",
        f"Completed sets: {len(sessions)}",
        "",
    ]
    for index, session in enumerate(sessions, start=1):
        lines.append(
            f"เซ็ต {index}: {format_duration(session['duration'])} "
            f"({session['start_utc']} - {session['end_utc']})"
        )
    notify_line_async("\n".join(lines))

def smooth_pose_landmarks(previous, current):
    if not current or not previous or len(previous) != len(current):
        return current
    if any(len(old) != len(new) for old, new in zip(previous, current)):
        return current

    alpha = LANDMARK_SMOOTHING_ALPHA
    return [
        [
            SimpleNamespace(
                x=alpha * new.x + (1 - alpha) * old.x,
                y=alpha * new.y + (1 - alpha) * old.y,
                z=alpha * new.z + (1 - alpha) * old.z,
                visibility=getattr(new, "visibility", 1.0),
                presence=getattr(new, "presence", 1.0),
            )
            for old, new in zip(old_pose, new_pose)
        ]
        for old_pose, new_pose in zip(previous, current)
    ]


def sharpen_frame(frame):
    """เพิ่มความคมของภาพด้วย kernel ขนาดเล็กหนึ่งรอบต่อเฟรม."""
    if CAMERA_SHARPEN_STRENGTH == 0:
        return frame
    return cv2.filter2D(frame, -1, SHARPEN_KERNEL)


face_detection_lock = threading.Lock()
face_detection_running = False
cached_face_boxes = []


def schedule_face_detection(frame, face_detector, profile_face_detector):
    global face_detection_running

    frame_copy = frame.copy()
    with face_detection_lock:
        if face_detection_running:
            return
        face_detection_running = True

    def update_face_boxes():
        global cached_face_boxes, face_detection_running
        try:
            detected_faces = detect_people(
                frame_copy, face_detector, profile_face_detector
            )
            with face_detection_lock:
                cached_face_boxes = detected_faces
        finally:
            with face_detection_lock:
                face_detection_running = False

    thread = threading.Thread(target=update_face_boxes, daemon=True)
    try:
        thread.start()
    except RuntimeError:
        with face_detection_lock:
            face_detection_running = False
        raise


def get_cached_face_boxes():
    with face_detection_lock:
        return list(cached_face_boxes)


# ==================== ดาวน์โหลดโมเดล ====================
MODEL_PATH = _capture_path(
    "POSE_LANDMARKER_MODEL", "pose_landmarker_lite.task"
)
MODEL_URL  = (                                             # URL ต้นทางของโมเดล (Google Cloud Storage)
    "https://storage.googleapis.com/mediapipe-models/"     # ส่วนโดเมนของ URL
    "pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task"  # ส่วน path ของไฟล์โมเดล
)
if not os.path.exists(MODEL_PATH) or not zipfile.is_zipfile(MODEL_PATH):
    print("กำลังดาวน์โหลดโมเดล pose ใหม่...")
    temp_model_path = f"{MODEL_PATH}.download"
    urllib.request.urlretrieve(MODEL_URL, temp_model_path)
    if not zipfile.is_zipfile(temp_model_path):
        os.remove(temp_model_path)
        raise RuntimeError("Downloaded pose model is invalid or incomplete")
    os.replace(temp_model_path, MODEL_PATH)
    print("ดาวน์โหลดและตรวจสอบโมเดลสำเร็จ!")

HAND_MODEL_PATH = _capture_path(
    "HAND_LANDMARKER_MODEL", "hand_landmarker.task"
)
HAND_MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/"
    "hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task"
)
if not os.path.exists(HAND_MODEL_PATH) or not zipfile.is_zipfile(HAND_MODEL_PATH):
    print("กำลังดาวน์โหลดโมเดลตรวจจับมือและนิ้ว...")
    temp_hand_model_path = f"{HAND_MODEL_PATH}.download"
    try:
        with urllib.request.urlopen(HAND_MODEL_URL, timeout=30) as response:
            with open(temp_hand_model_path, "wb") as hand_model_file:
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    hand_model_file.write(chunk)
        if not zipfile.is_zipfile(temp_hand_model_path):
            raise RuntimeError("Downloaded hand landmark model is invalid or incomplete")
        os.replace(temp_hand_model_path, HAND_MODEL_PATH)
        print("ดาวน์โหลดและตรวจสอบโมเดลมือสำเร็จ!")
    except Exception as exc:
        if os.path.exists(temp_hand_model_path):
            os.remove(temp_hand_model_path)
        print(f"[HANDS] Hand/finger tracking disabled: {exc}")

# ==================== Landmark index ====================
LEFT_EAR       = 7                                          # index ของจุดหูซ้าย
RIGHT_EAR      = 8                                          # index ของจุดหูขวา
LEFT_SHOULDER  = 11                                         # index ของจุดไหล่ซ้าย
RIGHT_SHOULDER = 12                                         # index ของจุดไหล่ขวา
LEFT_HIP       = 23                                         # index ของจุดสะโพกซ้าย
RIGHT_HIP      = 24                                         # index ของจุดสะโพกขวา

CONNECTIONS = PoseLandmarksConnections.POSE_LANDMARKS        # เส้นเชื่อมจุด landmark ทั้งหมดของ MediaPipe (โครงกระดูกเต็มตัว)
HAND_CONNECTIONS = mp_vision.HandLandmarksConnections.HAND_CONNECTIONS


# ==================== ฟังก์ชันคำนวณและวาดภาพ ====================
def angle_3pts(a, b, c):                                    # ฟังก์ชันคำนวณมุม ABC จาก 3 จุด (x, y)
    """คำนวณมุม ABC (หน่วย องศา) จาก 3 จุด (x, y)"""          # คำอธิบาย docstring ของฟังก์ชัน
    ax, ay = a[0]-b[0], a[1]-b[1]                             # เวกเตอร์จาก B ไป A (แกน x, y)
    cx, cy = c[0]-b[0], c[1]-b[1]                             # เวกเตอร์จาก B ไป C (แกน x, y)
    dot   = ax*cx + ay*cy                                     # ผลคูณจุด (dot product) ของสองเวกเตอร์
    mag_a = math.hypot(ax, ay)                                 # ความยาวเวกเตอร์ B->A
    mag_c = math.hypot(cx, cy)                                 # ความยาวเวกเตอร์ B->C
    if mag_a * mag_c == 0:                                     # กันหารด้วยศูนย์ (จุดซ้อนทับกัน)
        return 180.0                                            # คืนมุม 180 องศา (ถือว่าตรง) เป็นค่า fallback
    return math.degrees(math.acos(max(-1, min(1, dot / (mag_a * mag_c)))))  # คำนวณมุมจาก cos แล้วแปลงเป็นองศา


def midpoint(a, b):                                           # ฟังก์ชันหาจุดกึ่งกลางระหว่างสองจุด
    return ((a[0]+b[0])//2, (a[1]+b[1])//2)                    # คืนค่าพิกัด (x, y) กึ่งกลางแบบ integer


def lerp_point(a, b, t):                                       # ฟังก์ชันสอดแทรกจุดเชิงเส้น (linear interpolation)
    """สอดแทรกจุดระหว่าง a กับ b ตามสัดส่วน t (0.0 - 1.0)"""      # อธิบายว่า t=0 คือจุด a, t=1 คือจุด b
    return (int(a[0] + (b[0]-a[0]) * t), int(a[1] + (b[1]-a[1]) * t))  # คำนวณพิกัดใหม่ตามสัดส่วน t


def catmull_rom_point(p0, p1, p2, p3, t):
    # แก้ไข: ฟังก์ชันใหม่ — คำนวณจุดบนเส้นโค้ง Catmull-Rom spline ที่พารามิเตอร์ t (0-1)
    # ใช้ 4 จุดควบคุม (p0,p1,p2,p3) เพื่อสร้างจุดบนเส้นโค้งช่วง p1->p2 ที่ "โค้งนุ่ม"
    # ต่างจาก lerp_point ที่ได้แค่เส้นตรง Catmull-Rom จะทำให้แนวกระดูกสันหลังดูโค้งสมจริง
    t2 = t * t                                                  # t ยกกำลังสอง (ใช้ในสูตร cubic)
    t3 = t2 * t                                                 # t ยกกำลังสาม (ใช้ในสูตร cubic)
    x = 0.5 * (                                                 # สูตร Catmull-Rom สำหรับแกน x
        (2 * p1[0]) +                                            # เทอมที่ 1: 2*P1
        (-p0[0] + p2[0]) * t +                                   # เทอมที่ 2: (-P0+P2)*t
        (2*p0[0] - 5*p1[0] + 4*p2[0] - p3[0]) * t2 +              # เทอมที่ 3: สัมประสิทธิ์ความโค้ง * t^2
        (-p0[0] + 3*p1[0] - 3*p2[0] + p3[0]) * t3                # เทอมที่ 4: สัมประสิทธิ์ปลายเส้น * t^3
    )
    y = 0.5 * (                                                 # สูตร Catmull-Rom สำหรับแกน y (สมมาตรกับแกน x)
        (2 * p1[1]) +                                            # เทอมที่ 1: 2*P1
        (-p0[1] + p2[1]) * t +                                   # เทอมที่ 2: (-P0+P2)*t
        (2*p0[1] - 5*p1[1] + 4*p2[1] - p3[1]) * t2 +              # เทอมที่ 3: สัมประสิทธิ์ความโค้ง * t^2
        (-p0[1] + 3*p1[1] - 3*p2[1] + p3[1]) * t3                # เทอมที่ 4: สัมประสิทธิ์ปลายเส้น * t^3
    )
    return (int(x), int(y))                                     # คืนค่าพิกัดจุดบนเส้นโค้งแบบ integer


def build_spine_points(ear_mid, sh_mid, hip_mid, points_per_segment=6):
    # แก้ไข: ฟังก์ชันนี้ปรับปรุงใหม่ทั้งหมด — จากเดิมสร้างแค่ 6 จุดตรง ๆ (lerp)
    # ตอนนี้เปลี่ยนมาใช้ Catmull-Rom spline สุ่มจุดถี่ขึ้นมาก (ปรับ points_per_segment ได้)
    # ทำให้เห็นจุดข้อต่อกระดูกสันหลังละเอียดเหมือนมีหลายปล้อง (vertebrae) จริง ๆ
    """
    สร้างจุดข้อต่อกระดูกสันหลังละเอียด โดยใช้เส้นโค้ง Catmull-Rom
    ผ่าน "จุดควบคุม" หลัก 4 จุด: หู -> คอ -> ไหล่ -> เอว -> สะโพก
    แล้วสุ่มจุดย่อยถี่ ๆ ระหว่างแต่ละคู่จุดควบคุมตาม points_per_segment
    """
    neck    = lerp_point(ear_mid, sh_mid, 0.4)                   # จุดควบคุมที่โคนคอ (40% ระหว่างหู-ไหล่)
    waist   = lerp_point(sh_mid, hip_mid, 0.55)                  # จุดควบคุมที่เอว (55% ระหว่างไหล่-สะโพก)

    control_pts = [ear_mid, neck, sh_mid, waist, hip_mid]         # ลิสต์จุดควบคุมหลักตามแนวสันหลัง (บนลงล่าง)

    # แก้ไข: เพิ่มจุดหลอก (phantom point) หัว-ท้าย เพื่อให้ Catmull-Rom คำนวณช่วงปลายได้
    # (สูตร Catmull-Rom ต้องการจุดก่อนหน้าและจุดถัดไปเสมอ แม้แต่ที่ปลายเส้น)
    ext_pts = [control_pts[0]] + control_pts + [control_pts[-1]]  # เติมจุดซ้ำที่หัวและท้ายลิสต์

    # แก้ไข: เพิ่ม major_indices ใหม่ — เก็บตำแหน่ง index ใน fine_points ที่ตรงกับ "จุดข้อต่อหลัก"
    # (หู, คอ, ไหล่, เอว, สะโพก) ไว้ต่างหาก เพื่อให้วาดจุดพวกนี้ด้วยขนาดเดิม (เท่าเวอร์ชันก่อนหน้า)
    # ส่วนจุดย่อยที่แทรกเพิ่มจาก Catmull-Rom จะถูกวาดเล็กกว่า เพื่อให้เห็นเส้นโค้งละเอียดแต่จุดคอไม่เปลี่ยนขนาด
    fine_points   = []                                            # ลิสต์เก็บจุดข้อต่อละเอียดที่จะคืนค่า
    major_indices = []                                            # ลิสต์เก็บ index ของจุดข้อต่อหลัก (หู/คอ/ไหล่/เอว/สะโพก)
    for i in range(1, len(ext_pts) - 2):                          # วนตามแต่ละช่วง (segment) ระหว่างจุดควบคุม
        p0, p1, p2, p3 = ext_pts[i-1], ext_pts[i], ext_pts[i+1], ext_pts[i+2]  # ดึง 4 จุดควบคุมของช่วงนี้
        steps = points_per_segment if i < len(ext_pts) - 3 else points_per_segment + 1  # ช่วงสุดท้ายเผื่อจุดปลาย
        for s in range(steps):                                    # วนสุ่มจุดย่อยถี่ ๆ ภายในช่วงนี้
            t = s / points_per_segment                            # คำนวณค่า t (0 ถึงเกือบ 1) ตามตำแหน่งย่อย
            if s == 0:                                            # แก้ไข: t=0 คือจุดที่ตรงกับจุดควบคุมหลักพอดี (p1)
                major_indices.append(len(fine_points))             # แก้ไข: บันทึก index นี้ไว้เป็นจุดข้อต่อหลัก
            fine_points.append(catmull_rom_point(p0, p1, p2, p3, t))  # คำนวณจุดบนเส้นโค้งแล้วเพิ่มเข้าลิสต์

    major_indices.append(len(fine_points))                        # แก้ไข: จุดสะโพก (hip_mid) ที่เติมท้ายก็เป็นจุดหลักด้วย
    fine_points.append(hip_mid)                                   # เติมจุดสุดท้าย (สะโพก) ให้ครบเส้นพอดี
    return fine_points, major_indices                             # คืนทั้งจุดข้อต่อละเอียด และ index ของจุดหลัก


def lm_px(lm, w, h):                                              # ฟังก์ชันแปลงพิกัด normalized -> pixel
    """แปลง NormalizedLandmark → pixel"""                          # อธิบายหน้าที่ฟังก์ชัน
    return (int(lm.x * w), int(lm.y * h))                          # คูณค่า x,y (0-1) ด้วยความกว้าง/สูงจริง


def landmark_is_visible_in_frame(landmark):
    """Return whether a landmark is confident and inside the normalized frame."""
    return (
        getattr(landmark, "visibility", 0.0) >= MIN_LANDMARK_VISIBILITY
        and 0.0 <= landmark.x <= 1.0
        and 0.0 <= landmark.y <= 1.0
    )


def select_posture_landmarks(landmarks):
    """Choose head-and-shoulder landmarks, using hips only in AUTO mode."""
    if landmarks is None or len(landmarks) <= RIGHT_SHOULDER:
        return "WAITING", None

    full_candidates = []
    upper_candidates = []
    for side, ear_index, shoulder_index, hip_index in (
        ("LEFT", LEFT_EAR, LEFT_SHOULDER, LEFT_HIP),
        ("RIGHT", RIGHT_EAR, RIGHT_SHOULDER, RIGHT_HIP),
    ):
        ear = landmarks[ear_index]
        shoulder = landmarks[shoulder_index]
        if not (
            landmark_is_visible_in_frame(ear)
            and landmark_is_visible_in_frame(shoulder)
        ):
            continue

        upper_score = (
            getattr(ear, "visibility", 0.0)
            + getattr(shoulder, "visibility", 0.0)
        ) / 2
        upper_candidates.append((upper_score, side, ear, shoulder, None))

        hip = landmarks[hip_index] if hip_index < len(landmarks) else None
        if (
            POSTURE_DETECTION_MODE == "AUTO"
            and hip is not None
            and landmark_is_visible_in_frame(hip)
        ):
            full_score = (
                getattr(ear, "visibility", 0.0)
                + getattr(shoulder, "visibility", 0.0)
                + getattr(hip, "visibility", 0.0)
            ) / 3
            full_candidates.append((full_score, side, ear, shoulder, hip))

    if POSTURE_DETECTION_MODE == "UPPER_ONLY" and upper_candidates:
        _, side, ear, shoulder, _ = max(
            upper_candidates, key=lambda item: item[0]
        )
        return "UPPER_ONLY", (side, ear, shoulder, None)
    if full_candidates:
        _, side, ear, shoulder, hip = max(full_candidates, key=lambda item: item[0])
        return "FULL", (side, ear, shoulder, hip)
    if upper_candidates:
        _, side, ear, shoulder, _ = max(upper_candidates, key=lambda item: item[0])
        return "UPPER_ONLY", (side, ear, shoulder, None)
    return "WAITING", None


def update_stable_posture_mode(
    target_mode,
    active_mode,
    pending_mode,
    pending_since,
    now,
):
    """แก้ไข: เปลี่ยน FULL/UPPER_ONLY เมื่อผล inference ยืนยันครบช่วงเวลา."""
    if target_mode == "WAITING":
        return active_mode, None, None
    if active_mode is None:
        return target_mode, None, None
    if target_mode == active_mode:
        return active_mode, None, None
    if pending_mode != target_mode or pending_since is None:
        return active_mode, target_mode, now
    if now - pending_since >= POSTURE_MODE_SWITCH_SEC:
        return target_mode, None, None
    return active_mode, pending_mode, pending_since


def draw_skeleton(
    frame,
    lms,
    w,
    h,
    color=(200, 200, 200),
    spine_angle=None,
    head_forward=None,
    shoulder_tilt=None,
    upper_body_only=False,
):
    """Draw tracking lines in color and highlight posture-risk landmarks."""
    tracked = (
        spine_angle is not None
        and head_forward is not None
        and shoulder_tilt is not None
    )
    tracking_color = (255, 180, 0) if tracked else color
    spine_color = (
        spine_color_for_angle(spine_angle) if spine_angle is not None else color
    )
    neck_color = (
        (0, 80, 255)
        if head_forward is not None and head_forward > HEAD_FORWARD_THRESH
        else tracking_color
    )
    shoulder_color = (
        (0, 80, 255)
        if shoulder_tilt is not None and shoulder_tilt > SHOULDER_TILT_THRESH
        else tracking_color
    )
    back_connections = {(11, 23), (12, 24), (23, 24)}
    neck_connections = {(3, 7), (6, 8)}
    upper_body_landmarks = {0, 3, 6, 7, 8, 11, 12, 13, 14, 15, 16}
    points = [lm_px(lm, w, h) for lm in lms]
    for connection in CONNECTIONS:
        start, end = connection.start, connection.end
        if start >= len(points) or end >= len(points):
            continue
        if upper_body_only and (
            start not in upper_body_landmarks or end not in upper_body_landmarks
        ):
            continue
        pair = tuple(sorted((start, end)))
        line_color = tracking_color
        if pair in back_connections:
            line_color = spine_color
        elif pair == (11, 12):
            line_color = shoulder_color
        elif pair in neck_connections:
            line_color = neck_color
        cv2.line(
            frame,
            points[start],
            points[end],
            line_color,
            2,
            cv2.LINE_AA,
        )

    highlighted = {13, 14, 15, 16, 25, 26, 27, 28}
    back_landmarks = {11, 12, 23, 24}
    neck_landmarks = {3, 6, 7, 8}
    shoulder_landmarks = {11, 12}
    for index, (x, y) in enumerate(points):
        if upper_body_only and index not in upper_body_landmarks:
            continue
        radius = 7 if index in highlighted else 4
        marker_color = tracking_color
        if index in back_landmarks:
            marker_color = spine_color
        if index in neck_landmarks:
            marker_color = neck_color
        if index in shoulder_landmarks:
            marker_color = shoulder_color
        cv2.circle(frame, (x, y), radius, marker_color, -1, cv2.LINE_AA)
        if index in highlighted:
            cv2.circle(frame, (x, y), radius, (255, 255, 255), 1)

    for shoulder_index, elbow_index, wrist_index in ((11, 13, 15), (12, 14, 16)):
        arm_points = [points[shoulder_index], points[elbow_index], points[wrist_index]]
        for start, end in zip(arm_points, arm_points[1:]):
            for step in range(1, ARM_POINTS_PER_SEGMENT):
                point = lerp_point(
                    start, end, step / ARM_POINTS_PER_SEGMENT
                )
                cv2.circle(frame, point, 2, tracking_color, -1, cv2.LINE_AA)


def draw_spine_line(frame, spine_points, major_indices, color):
    """วาดเส้นโค้งกระดูกสันหลังและเน้นเฉพาะจุดข้อต่อหลัก."""
    n = len(spine_points)                                            # นับจำนวนจุดข้อต่อทั้งหมดที่จะวาด
    major_set = set(major_indices)                                   # แก้ไข: แปลงเป็น set เพื่อเช็ค index ได้เร็วขึ้น

    if n < 2:
        return
    curve = np.asarray(spine_points, dtype=np.int32).reshape((-1, 1, 2))
    cv2.polylines(frame, [curve], False, color, 2, cv2.LINE_AA)

    for i, pt in enumerate(spine_points):                            # วนวาดจุดข้อต่อทีละจุด
        if i in major_set:
            is_endpoint = i == 0 or i == n - 1
            radius = 8 if is_endpoint else 6
        else:
            radius = 3
        cv2.circle(frame, pt, radius, color, -1)                       # วาดวงกลมทึบสีตามสถานะท่าทาง
        cv2.circle(frame, pt, radius, (255, 255, 255), 1)              # วาดขอบขาวบาง ๆ ให้จุดข้อต่อดูเด่นขึ้น


def spine_color_for_angle(spine_angle):
    if spine_angle < SPINE_ANGLE_WARN:
        return (0, 80, 255)
    if spine_angle < SPINE_ANGLE_GOOD:
        return (0, 165, 255)
    return (0, 220, 80)


def draw_hand_landmarks(frame, hand_landmarks, handedness, width, height):
    """Draw all 21 detected hand joints and their finger connections."""
    for hand_index, landmarks in enumerate(hand_landmarks):
        labels = handedness[hand_index] if hand_index < len(handedness) else []
        label = labels[0].category_name.casefold() if labels else ""
        color = (255, 180, 0) if label == "left" else (0, 220, 255)
        points = [lm_px(landmark, width, height) for landmark in landmarks]

        for connection in HAND_CONNECTIONS:
            cv2.line(
                frame,
                points[connection.start],
                points[connection.end],
                color,
                2,
                cv2.LINE_AA,
            )
        for index, point in enumerate(points):
            radius = 4 if index == 0 or index in (4, 8, 12, 16, 20) else 3
            cv2.circle(frame, point, radius, color, -1, cv2.LINE_AA)
            cv2.circle(frame, point, radius, (255, 255, 255), 1, cv2.LINE_AA)


def draw_uncertain_spine(frame, landmarks, width, height):
    """Draw uncertain landmarks neutrally without implying an evaluated posture."""
    if POSTURE_DETECTION_MODE == "UPPER_ONLY":
        draw_skeleton(
            frame, landmarks, width, height, upper_body_only=True
        )
        return

    draw_skeleton(frame, landmarks, width, height)
    ear_mid = midpoint(
        lm_px(landmarks[LEFT_EAR], width, height),
        lm_px(landmarks[RIGHT_EAR], width, height),
    )
    shoulder_mid = midpoint(
        lm_px(landmarks[LEFT_SHOULDER], width, height),
        lm_px(landmarks[RIGHT_SHOULDER], width, height),
    )
    hip_mid = midpoint(
        lm_px(landmarks[LEFT_HIP], width, height),
        lm_px(landmarks[RIGHT_HIP], width, height),
    )
    spine_points, major_indices = build_spine_points(
        ear_mid, shoulder_mid, hip_mid, points_per_segment=SPINE_POINTS_PER_SEGMENT
    )
    uncertain_color = (145, 145, 145)
    draw_spine_line(frame, spine_points, major_indices, uncertain_color)

    left_shoulder = lm_px(landmarks[LEFT_SHOULDER], width, height)
    right_shoulder = lm_px(landmarks[RIGHT_SHOULDER], width, height)
    draw_shoulder_joints(
        frame, left_shoulder, shoulder_mid, right_shoulder, uncertain_color
    )


def build_shoulder_joint_points(left_shoulder, shoulder_mid, right_shoulder, joint_count):
    """สร้างจุดไหล่เรียงจากซ้ายไปขวาตามจำนวนที่ตั้งไว้ใน config."""
    joint_count = max(3, joint_count | 1)
    points = []
    half_count = joint_count // 2
    for index in range(half_count + 1):
        ratio = index / half_count
        points.append(lerp_point(left_shoulder, shoulder_mid, ratio))
    for index in range(1, half_count + 1):
        ratio = index / half_count
        points.append(lerp_point(shoulder_mid, right_shoulder, ratio))
    return points


def draw_shoulder_joints(frame, left_shoulder, shoulder_mid, right_shoulder, color):
    """วาดเส้นและจุดข้อต่อไหล่หลายจุดเพื่อดูไหล่ตกได้ชัดขึ้น."""
    points = build_shoulder_joint_points(
        left_shoulder, shoulder_mid, right_shoulder, SHOULDER_JOINT_COUNT
    )
    for start, end in zip(points, points[1:]):
        cv2.line(frame, start, end, color, 3, cv2.LINE_AA)
    for index, point in enumerate(points):
        radius = 8 if index in (0, len(points) - 1) else SHOULDER_JOINT_RADIUS
        cv2.circle(frame, point, radius, color, -1)
        cv2.circle(frame, point, radius, (255, 255, 255), 1)


def notify_line_async(message, image_url=None):                      # ฟังก์ชันส่งข้อความ LINE แบบ background
    # แก้ไข: ฟังก์ชันใหม่ — ส่งข้อความไป line_chat service ในเธรดแยก
    """ส่งข้อความไป LINE ผ่าน line_chat service ในเธรดแยกเพื่อไม่ให้ภาพจากกล้องกระตุก"""
    if not LINE_MODULE_AVAILABLE or not line_is_configured():          # เช็คว่า requests พร้อมและค่า target ถูกตั้ง
        return                                                          # ถ้ายังไม่พร้อม ออกจากฟังก์ชันทันที ไม่ส่ง
    global _line_alert_pending
    with _line_alert_lock:
        if _line_alert_pending:
            return
        _line_alert_pending = True

    def send_and_record_result():
        global _line_alert_pending, _last_line_attempt_t, last_line_alert_t
        sent = False
        try:
            sent = send_line_alert(message, image_url)
        finally:
            completed_at = time.monotonic()
            with _line_alert_lock:
                _last_line_attempt_t = completed_at
                if sent:
                    last_line_alert_t = completed_at
                _line_alert_pending = False

    thread = threading.Thread(target=send_and_record_result, daemon=True)
    try:
        thread.start()
    except RuntimeError:
        with _line_alert_lock:
            _line_alert_pending = False
        raise


def line_alert_retry_ready(now):
    with _line_alert_lock:
        return (
            not _line_alert_pending
            and (
                last_line_alert_t == 0
                or now - last_line_alert_t > LINE_ALERT_COOLDOWN_SEC
            )
            and (
                _last_line_attempt_t == 0
                or now - _last_line_attempt_t > LINE_ALERT_RETRY_SEC
            )
        )


def create_posture_beep():
    if pygame is None:
        print("[AUDIO] pygame is not installed; beep alerts are unavailable.")
        return None

    try:
        sample_rate = 44100
        sample_count = int(sample_rate * 0.18)
        time_axis = np.arange(sample_count, dtype=np.float32) / sample_rate
        fade_out = np.linspace(1.0, 0.0, sample_count, dtype=np.float32)
        samples = (
            np.sin(2 * np.pi * 880 * time_axis) * fade_out * 0.35 * 32767
        ).astype(np.int16)
        pygame.mixer.init(
            frequency=sample_rate, size=-16, channels=1, buffer=512
        )
        return pygame.mixer.Sound(buffer=samples.tobytes())
    except pygame.error as exc:
        print(f"[AUDIO] Unable to initialize pygame beep: {exc}")
        return None


def play_posture_beep(sound):
    if sound is None or pygame is None:
        return
    try:
        sound.play()
    except pygame.error as exc:
        print(f"[AUDIO] Unable to play posture beep: {exc}")


def fit_ui_text(text, max_width, font, scale, thickness):
    ellipsis = "..."
    while text and cv2.getTextSize(text + ellipsis, font, scale, thickness)[0][0] > max_width:
        text = text[:-1]
    return text + ellipsis if text else ellipsis


def draw_posture_alert(frame, now, alert_until, alert_msg):
    if now >= alert_until or not alert_msg:
        return

    height, width = frame.shape[:2]
    heading = "POSTURE ALERT - ADJUST THESE AREAS"
    heading_font = cv2.FONT_HERSHEY_DUPLEX
    heading_scale = max(0.55, min(0.8, width / 1400))
    (_, heading_height), _ = cv2.getTextSize(
        heading, heading_font, heading_scale, 2
    )
    padding = 18
    panel_x = 12
    panel_y = 12
    line_height = 26
    panel_width = width - 2 * panel_x
    panel_height = padding + heading_height + 12 + line_height * len(alert_msg) + 10
    panel_y2 = min(height - 1, panel_y + panel_height)
    panel = frame[panel_y:panel_y2, panel_x:panel_x + panel_width]
    if panel.size:
        overlay = panel.copy()
        cv2.rectangle(
            overlay, (0, 0), (panel_width - 1, panel_y2 - panel_y - 1),
            (15, 15, 15), -1,
        )
        cv2.addWeighted(overlay, 0.82, panel, 0.18, 0, panel)

    x = panel_x + padding
    y = panel_y + padding + heading_height
    cv2.putText(
        frame, heading, (x, y), heading_font, heading_scale,
        (70, 90, 255), 2, cv2.LINE_AA,
    )

    detail_font = cv2.FONT_HERSHEY_SIMPLEX
    detail_scale = max(0.42, min(0.55, width / 2200))
    for line in alert_msg:
        y += line_height
        detail = fit_ui_text(
            line, panel_width - 2 * padding, detail_font, detail_scale, 1
        )
        cv2.putText(
            frame, detail, (x, y), detail_font, detail_scale,
            (245, 245, 245), 1, cv2.LINE_AA,
        )


def draw_posture_mode(frame, mode):
    labels = {
        "FULL": "MODE: FULL",
        "UPPER_ONLY": "MODE: UPPER BODY - HEAD + SHOULDERS",
        "WAITING": "MODE: WAITING FOR HEAD + SHOULDERS",
    }
    label = labels.get(mode, labels["WAITING"])
    height, width = frame.shape[:2]
    font = cv2.FONT_HERSHEY_SIMPLEX
    scale = 0.55
    thickness = 1
    padding = 8
    (text_width, text_height), baseline = cv2.getTextSize(
        label, font, scale, thickness
    )
    x = 12
    y = height - 12
    cv2.rectangle(
        frame,
        (x - padding, y - text_height - padding),
        (
            min(width - 1, x + text_width + padding),
            min(height - 1, y + baseline + padding),
        ),
        (15, 15, 15),
        -1,
    )
    color = (0, 220, 80) if mode == "FULL" else (0, 165, 255)
    cv2.putText(
        frame, label, (x, y), font, scale, color, thickness, cv2.LINE_AA
    )


def is_pose_loss_within_grace(bad_start, last_valid_pose_time, now):
    return (
        bad_start is not None
        and last_valid_pose_time is not None
        and now - last_valid_pose_time <= POSE_LOSS_GRACE_SEC
    )


def is_posture_recovery_within_grace(bad_start, last_bad_pose_time, now):
    return (
        bad_start is not None
        and last_bad_pose_time is not None
        and now - last_bad_pose_time <= POSTURE_RECOVERY_GRACE_SEC
    )


# ==================== เริ่มโมเดลและกล้อง ====================
# ส่วนนี้ทำงานตอน import โมดูล จึงเริ่มโมเดล/หน้าต่างทันทีเมื่อ main.py โหลด camera
options = mp_vision.PoseLandmarkerOptions(                             # สร้าง object เก็บค่าตั้งค่าโมเดล pose
    base_options=mp_python.BaseOptions(model_asset_path=MODEL_PATH),    # ระบุ path ไฟล์โมเดลที่จะโหลด
    running_mode=mp_vision.RunningMode.VIDEO,                           # ตั้งโหมดวิดีโอ (ประมวลผลทีละเฟรมต่อเนื่อง)
    min_pose_detection_confidence=0.5,                                  # ความมั่นใจขั้นต่ำที่จะถือว่า "เจอคน"
    min_pose_presence_confidence=0.5,                                   # ความมั่นใจขั้นต่ำว่า pose ยังอยู่ในเฟรม
    min_tracking_confidence=0.5,                                        # ความมั่นใจขั้นต่ำในการติดตามท่าทางต่อเนื่อง
)
detector = mp_vision.PoseLandmarker.create_from_options(options)        # สร้างตัวตรวจจับ pose จริงจากค่าตั้งค่าด้านบน
hand_detector = None
if os.path.isfile(HAND_MODEL_PATH) and zipfile.is_zipfile(HAND_MODEL_PATH):
    try:
        hand_options = mp_vision.HandLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=HAND_MODEL_PATH),
            running_mode=mp_vision.RunningMode.VIDEO,
            num_hands=2,
            min_hand_detection_confidence=0.5,
            min_hand_presence_confidence=0.5,
            min_tracking_confidence=0.5,
        )
        hand_detector = mp_vision.HandLandmarker.create_from_options(hand_options)
    except Exception as exc:
        print(f"[HANDS] Hand/finger tracking disabled: {exc}")
else:
    print("[HANDS] Hand landmark model is unavailable; arm joint markers remain enabled.")

face_detector, profile_face_detector = create_face_detectors()

# ==================== เปิดกล้อง ====================
cap = cv2.VideoCapture(CAMERA_INDEX)                                    # เปิดกล้องตาม index ที่ตั้งไว้
cap.set(cv2.CAP_PROP_FRAME_WIDTH, CAMERA_WIDTH)                          # ตั้งความกว้างภาพให้เหมาะกับ Raspberry Pi
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, CAMERA_HEIGHT)                        # ตั้งความสูงภาพให้เหมาะกับ Raspberry Pi
if not cap.isOpened():
    cap.release()
    detector.close()
    if hand_detector is not None:
        hand_detector.close()
    raise RuntimeError(
        f"Unable to open camera index {CAMERA_INDEX}; check CAMERA_INDEX and camera permissions."
    )
WINDOW_NAME = "Posture Guard - Office Syndrome Prevention"
if not CAMERA_HEADLESS:
    cv2.namedWindow(WINDOW_NAME, cv2.WINDOW_NORMAL)
    display_scale = min(1280 / CAMERA_WIDTH, 720 / CAMERA_HEIGHT, 1.0)
    cv2.resizeWindow(
        WINDOW_NAME,
        int(CAMERA_WIDTH * display_scale),
        int(CAMERA_HEIGHT * display_scale),
    )

PAIRING_WINDOW_NAME = "Posture Guard - LINE Setup"
PAIRING_UI_ENABLED = bool(LINE_ACCESS_TOKEN)
PAIRING_QR_IMAGE = create_line_qr_image() if PAIRING_UI_ENABLED else None
pairing_code = None
pairing_connected = False
pairing_screen = None
next_pairing_refresh = 0
if PAIRING_UI_ENABLED and not CAMERA_HEADLESS:
    cv2.namedWindow(PAIRING_WINDOW_NAME, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(PAIRING_WINDOW_NAME, 460, 560)
    pairing_screen = create_pairing_screen(PAIRING_QR_IMAGE, None, False)

beep_sound = create_posture_beep()

if CAMERA_HEADLESS:
    print("โหมด headless: ใช้หน้าเว็บควบคุมและดูภาพกล้อง")
else:
    print("กด Q / ESC เพื่อออก  |  กด R เพื่อ reset baseline")               # แจ้งคีย์ลัดให้ผู้ใช้ทราบตอนเริ่มโปรแกรม
if not LINE_ACCESS_TOKEN:
    print("[LINE] ไม่ได้ตั้งค่า LINE_ACCESS_TOKEN — ปิด LINE; ระบบตรวจท่าทางยังทำงาน")
elif LINE_MODULE_AVAILABLE and line_is_configured():                    # กรณีมีโมดูล LINE และตั้งค่าครบแล้ว
    print("[LINE] เชื่อมต่อระบบแจ้งเตือน LINE พร้อมใช้งาน")               # แจ้งว่า LINE พร้อมใช้งาน
elif LINE_MODULE_AVAILABLE:
    print("[LINE] ตั้งค่า LINE_ACCESS_TOKEN และ LINE_NOTIFY_TOKEN เพื่อเปิดการแจ้งเตือน")
else:                                                                     # กรณีไม่พบไฟล์โมดูลเลย
    print("[LINE] ไม่พบ requests — ระบบแจ้งเตือน LINE ถูกปิดใช้งาน")

timestamp_ms  = 0                                                        # ตัวนับเวลา (ms) ป้อนให้ MediaPipe VIDEO mode
frame_number = 0
cached_pose_landmarks = None
cached_hand_landmarks = ([], [])
bad_start     = None                                                     # เวลาที่เริ่มนั่งท่าไม่ดี (None = ยังไม่เริ่ม)
alert_msg     = []                                                       # รายการจุดผิดที่จะแสดงบนภาพ
alert_until   = 0                                                        # เวลาที่จะซ่อนคำเตือนบนภาพ
bad_alert_sent = False                                                    # กันคำเตือนซ้ำภายในเซ็ตท่าผิดเดียวกัน

# แก้ไข: ตัวแปรใหม่สำหรับคุมการส่งแจ้งเตือนไป LINE แยกจากการเตือนบนจอ (คนละ cooldown กัน)
_line_alert_lock = threading.Lock()
_line_alert_pending = False
_last_line_attempt_t = 0
last_line_alert_t = 0                                                    # เวลาที่ส่งข้อความ LINE สำเร็จครั้งล่าสุด
last_terminal_alert_t = 0                                                 # เวลาที่แจ้งเตือนใน terminal ครั้งล่าสุด

# สถิติ session
session_start_utc = datetime.now(THAILAND_TZ)                             # เวลาเริ่มระบบในรูปแบบเวลาไทย
total_bad_sec = 0.0                                                       # เวลารวมทั้งหมดที่นั่งท่าไม่ดี (วินาที)
previous_frame_time = time.monotonic()                                    # เวลาเฟรมก่อนหน้า ใช้สะสมเวลาจริงของท่าผิด
bad_sessions = []                                                         # ประวัติเซ็ตท่าผิดของ session นี้
pending_good_seconds = {}
last_good_checkpoint = time.monotonic()
active_bad_start_utc = None                                               # เวลาไทยที่เริ่มเซ็ตท่าผิดปัจจุบัน
active_bad_issues = []                                                     # ปัญหาที่พบตอนเริ่มเซ็ตปัจจุบัน
last_valid_pose_time = None
last_bad_pose_time = None
last_web_report_time = 0.0
last_camera_stream_time = 0.0
# แก้ไข: เก็บโหมดที่ยืนยันแล้วและ candidate ไว้ในลูปกล้อง เพื่อกันโหมดสลับจาก visibility แกว่ง
stable_posture_mode = None
pending_posture_mode = None
pending_posture_mode_since = None
active_full_side = None
# ==================== ลูปตรวจจับและวาดหน้าจอ ====================
while cap.isOpened():                                                     # ลูปหลัก: ทำงานตราบเท่าที่กล้องยังเปิดอยู่
    ok, frame = cap.read()                                                 # อ่านเฟรมภาพปัจจุบันจากกล้อง
    if not ok:                                                             # ถ้าอ่านภาพไม่สำเร็จ (กล้องหลุด/ปิด)
        break                                                               # ออกจากลูปหลักทันที

    frame = cv2.flip(frame, 1)                                             # กลับภาพซ้าย-ขวา ให้เหมือนกระจกเงา
    H, W = frame.shape[:2]                                                 # ดึงความสูง (H) และความกว้าง (W) ของเฟรม
    now  = time.monotonic()                                                # ใช้ monotonic clock สำหรับจับเวลาระยะเวลา

    timestamp_ms += 33                                                     # เพิ่มตัวนับเวลา ~33ms ต่อเฟรม (ประมาณ 30fps)
    frame_number += 1
    if frame_number == 1 or frame_number % FACE_DETECTION_INTERVAL == 0:
        schedule_face_detection(
            frame, face_detector, profile_face_detector
        )

    run_pose_inference = (
        frame_number == 1 or frame_number % POSE_INFERENCE_INTERVAL == 0
    )
    run_hand_inference = (
        hand_detector is not None
        and frame_number % HAND_INFERENCE_INTERVAL == 0
    )
    if run_pose_inference or run_hand_inference:
        # Convert the full-resolution frame only when a detector will consume it.
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        if run_pose_inference:
            result = detector.detect_for_video(mp_img, timestamp_ms)
            cached_pose_landmarks = smooth_pose_landmarks(
                cached_pose_landmarks, result.pose_landmarks
            )
        if run_hand_inference and hand_detector is not None:
            pose_for_hands = cached_pose_landmarks[0] if cached_pose_landmarks else None
            wrists_in_frame = pose_for_hands is not None and any(
                0 <= wrist.x <= 1 and 0 <= wrist.y <= 1
                for wrist in (pose_for_hands[15], pose_for_hands[16])
            )
            if wrists_in_frame:
                hand_result = hand_detector.detect_for_video(mp_img, timestamp_ms)
                cached_hand_landmarks = (
                    hand_result.hand_landmarks,
                    hand_result.handedness,
                )
            else:
                cached_hand_landmarks = ([], [])
    hand_landmarks, hand_handedness = cached_hand_landmarks
    pose_landmarks = cached_pose_landmarks
    frame = sharpen_frame(frame)

    posture_ok   = True                                                    # ตั้งค่าเริ่มต้นว่าท่าทางโอเคไว้ก่อน
    issues       = []                                                      # ลิสต์เก็บข้อความสั้นสำหรับกล่อง metrics
    tips         = []                                                      # แก้ไข: ลิสต์เก็บคำแนะนำเต็ม ๆ สำหรับกล่องเตือน
    alert_details = []
    spine_angle  = None                                                    # ตัวแปรมุมกระดูกสันหลัง (ยังไม่คำนวณ)
    head_forward = None                                                    # ตัวแปรระยะคอยื่น (ยังไม่คำนวณ)
    shoulder_tilt = None                                                   # ตัวแปรองศาไหล่เอียง (ยังไม่คำนวณ)
    upper_neck_angle = None
    raw_lms = pose_landmarks[0] if pose_landmarks else None
    lms = raw_lms
    body_detected = bool(pose_landmarks)
    target_posture_mode, target_selected_side = select_posture_landmarks(raw_lms)
    if run_pose_inference:
        (
            stable_posture_mode,
            pending_posture_mode,
            pending_posture_mode_since,
        ) = update_stable_posture_mode(
            target_posture_mode,
            stable_posture_mode,
            pending_posture_mode,
            pending_posture_mode_since,
            now,
        )

    if target_posture_mode == "WAITING":
        posture_mode, selected_side = "WAITING", None
    else:
        posture_mode = stable_posture_mode or target_posture_mode
        selected_side = target_selected_side
        if posture_mode == "FULL":
            if target_posture_mode == "FULL":
                active_full_side = target_selected_side[0]
            else:
                # แก้ไข: ระหว่างยืนยันการเปลี่ยนเป็น Upper-only ใช้ hip ปัจจุบันชั่วคราว
                side = active_full_side or target_selected_side[0]
                if side == "LEFT":
                    ear_index, shoulder_index, hip_index = (
                        LEFT_EAR,
                        LEFT_SHOULDER,
                        LEFT_HIP,
                    )
                else:
                    ear_index, shoulder_index, hip_index = (
                        RIGHT_EAR,
                        RIGHT_SHOULDER,
                        RIGHT_HIP,
                    )
                ear = raw_lms[ear_index]
                shoulder = raw_lms[shoulder_index]
                if not (
                    landmark_is_visible_in_frame(ear)
                    and landmark_is_visible_in_frame(shoulder)
                ):
                    side, ear, shoulder, _ = target_selected_side
                    hip_index = LEFT_HIP if side == "LEFT" else RIGHT_HIP
                selected_side = (side, ear, shoulder, raw_lms[hip_index])
                active_full_side = side
        elif posture_mode == "UPPER_ONLY":
            active_full_side = None

    pose_detected = selected_side is not None

    if pose_detected:
        last_valid_pose_time = now

    if body_detected and not pose_detected:
        draw_uncertain_spine(frame, raw_lms, W, H)

    if hand_landmarks:
        draw_hand_landmarks(frame, hand_landmarks, hand_handedness, W, H)

    if pose_detected:                                                      # ถ้าโมเดลตรวจพบคนและ landmark น่าเชื่อถือ

        # ---- ดึงจุดสำคัญ ----
        l_sh  = lm_px(lms[LEFT_SHOULDER],  W, H)                            # พิกัดพิกเซลของไหล่ซ้าย
        r_sh  = lm_px(lms[RIGHT_SHOULDER], W, H)                            # พิกัดพิกเซลของไหล่ขวา
        _, ear_landmark, shoulder_landmark, hip_landmark = selected_side
        selected_ear_px = lm_px(ear_landmark, W, H)
        selected_shoulder_px = lm_px(shoulder_landmark, W, H)
        shoulders_visible = (
            landmark_is_visible_in_frame(lms[LEFT_SHOULDER])
            and landmark_is_visible_in_frame(lms[RIGHT_SHOULDER])
        )
        # แก้ไข: ประเมินไหล่เอียงร่วมกันทั้ง FULL และ UPPER_ONLY เมื่อเห็นไหล่ครบสองข้าง
        if shoulders_visible:
            shoulder_tilt = abs(
                math.degrees(
                    math.atan2(
                        r_sh[1] - l_sh[1],
                        r_sh[0] - l_sh[0],
                    )
                )
            )

        if posture_mode == "FULL":
            l_ear = lm_px(lms[LEFT_EAR], W, H)
            r_ear = lm_px(lms[RIGHT_EAR], W, H)
            l_hip = lm_px(lms[LEFT_HIP], W, H)
            r_hip = lm_px(lms[RIGHT_HIP], W, H)
            ear_mid = midpoint(l_ear, r_ear)
            sh_mid = midpoint(l_sh, r_sh)
            hip_mid = midpoint(l_hip, r_hip)
            selected_hip_px = lm_px(hip_landmark, W, H)
            spine_angle = angle_3pts(
                selected_ear_px, selected_shoulder_px, selected_hip_px
            )
            # แก้ไข: normalize คอยื่นด้วยความกว้างไหล่ และกันค่าขยายจากไหล่ที่ซ้อนกัน
            shoulder_width_ratio = abs(
                lms[LEFT_SHOULDER].x - lms[RIGHT_SHOULDER].x
            )
            head_forward = abs(
                ear_landmark.x - shoulder_landmark.x
            ) / max(shoulder_width_ratio, MIN_SHOULDER_WIDTH_RATIO)

            if spine_angle < SPINE_ANGLE_WARN:
                posture_ok = False
                issues.append(f"หลังค่อมมาก (มุมหลัง {spine_angle:.0f}°)")
                tips.append("Sit upright and lean against the backrest.")
                alert_details.append(
                    f"Back angle: {spine_angle:.0f}° "
                    f"(target: {SPINE_ANGLE_GOOD}° or higher)"
                )
            elif spine_angle < SPINE_ANGLE_GOOD:
                posture_ok = False
                issues.append(f"หลังเริ่มค่อม (มุมหลัง {spine_angle:.0f}°)")
                tips.append("Move your hips back and straighten your back.")
                alert_details.append(
                    f"Back angle: {spine_angle:.0f}° "
                    f"(target: {SPINE_ANGLE_GOOD}° or higher)"
                )

            if head_forward > HEAD_FORWARD_THRESH:
                posture_ok = False
                issues.append(f"คอยื่น (ค่าที่วัด {head_forward:.3f})")
                tips.append("Tuck your chin slightly and raise the screen to eye level.")
                alert_details.append(
                    f"Head forward: {head_forward:.0%} of shoulder width "
                    f"(limit: {HEAD_FORWARD_THRESH:.0%})"
                )

            if shoulder_tilt is not None and shoulder_tilt > SHOULDER_TILT_THRESH:
                posture_ok = False
                issues.append(f"ไหล่เอียง ({shoulder_tilt:.1f}°)")
                tips.append("Relax your shoulders and keep them level.")
                alert_details.append(
                    f"Shoulder tilt: {shoulder_tilt:.0f}° "
                    f"(limit: {SHOULDER_TILT_THRESH}°)"
                )
        else:
            # คำนวณระยะเป็นพิกเซลแยกแกน เพื่อชดเชยอัตราส่วนภาพของเฟรม
            dx = (ear_landmark.x - shoulder_landmark.x) * W
            dy = (ear_landmark.y - shoulder_landmark.y) * H
            upper_neck_angle = math.degrees(math.atan2(abs(dx), abs(dy)))
            if upper_neck_angle > UPPER_ONLY_NECK_ANGLE_THRESH:
                posture_ok = False
                issues.append(f"คอยื่น (มุมคอ {upper_neck_angle:.0f}°)")
                tips.append("Tuck your chin slightly and raise the screen to eye level.")
                alert_details.append(
                    f"Neck angle from vertical: {upper_neck_angle:.0f}° "
                    f"(limit: {UPPER_ONLY_NECK_ANGLE_THRESH:.0f}°)"
                )
            if shoulder_tilt is not None and shoulder_tilt > SHOULDER_TILT_THRESH:
                posture_ok = False
                issues.append(f"ไหล่เอียง ({shoulder_tilt:.1f}°)")
                tips.append("Relax your shoulders and keep them level.")
                alert_details.append(
                    f"Shoulder tilt: {shoulder_tilt:.0f}° "
                    f"(limit: {SHOULDER_TILT_THRESH}°)"
                )

        draw_skeleton(
            frame, lms, W, H, spine_angle=spine_angle,
            head_forward=head_forward, shoulder_tilt=shoulder_tilt,
            upper_body_only=posture_mode == "UPPER_ONLY",
        )
        if posture_mode == "UPPER_ONLY":
            neck_color = (
                (0, 80, 255)
                if upper_neck_angle > UPPER_ONLY_NECK_ANGLE_THRESH
                else (0, 220, 80)
            )
            cv2.line(
                frame, selected_ear_px, selected_shoulder_px,
                neck_color, 3, cv2.LINE_AA,
            )

        posture_recovery_grace = posture_ok and is_posture_recovery_within_grace(
            bad_start, last_bad_pose_time, now
        )
        if posture_ok and not posture_recovery_grace:
            good_elapsed = min(max(0.0, now - previous_frame_time), 1.0)
            good_day = datetime.now(THAILAND_TZ).date().isoformat()
            pending_good_seconds[good_day] = pending_good_seconds.get(good_day, 0.0) + good_elapsed
        bad_session_started = not posture_ok and bad_start is None
        if bad_session_started:
            bad_start = now
            active_bad_start_utc = datetime.now(THAILAND_TZ)
        if not posture_ok:
            last_bad_pose_time = now
        if not posture_ok and not active_bad_issues:
            active_bad_issues = list(issues)
        elif not posture_ok:
            for issue in issues:
                if issue not in active_bad_issues:
                    active_bad_issues.append(issue)
        if not posture_ok and bad_session_started:
            update_active_bad_session(
                active_bad_start_utc,
                0,
                active_bad_issues,
            )

        if posture_mode == "FULL":
            color_spine = spine_color_for_angle(spine_angle)
            spine_points, major_indices = build_spine_points(
                ear_mid,
                sh_mid,
                hip_mid,
                points_per_segment=SPINE_POINTS_PER_SEGMENT,
            )
            draw_spine_line(frame, spine_points, major_indices, color_spine)

        if shoulders_visible:
            if shoulder_tilt is None:
                shoulder_color = (145, 145, 145)
            else:
                shoulder_color = (
                    (0, 80, 255)
                    if shoulder_tilt > SHOULDER_TILT_THRESH
                    else (0, 220, 80)
                )
            shoulder_mid = (
                sh_mid if posture_mode == "FULL" else midpoint(l_sh, r_sh)
            )
            draw_shoulder_joints(
                frame, l_sh, shoulder_mid, r_sh, shoulder_color
            )
        elif posture_mode == "FULL":
            draw_shoulder_joints(
                frame, l_sh, midpoint(l_sh, r_sh), r_sh, (145, 145, 145)
            )

        # ---- จับเวลา บันทึกข้อมูล และส่งการเตือน ----
        if not posture_ok:                                                  # ถ้าท่าทางตอนนี้ไม่โอเค
            bad_elapsed = now - bad_start                                    # คำนวณระยะเวลาที่นั่งไม่ดีต่อเนื่องมา
            if not bad_session_started:
                total_bad_sec += max(0.0, now - previous_frame_time)

            if bad_elapsed >= BAD_DURATION_TRIGGER:
                alert_msg = alert_details
                alert_until = now + ALERT_DISPLAY_SEC
                if not bad_alert_sent:
                    play_posture_beep(beep_sound)
                    bad_alert_sent = True

            # Terminal และ LINE ใช้เกณฑ์ 10 วินาทีแยกจากคำเตือนบนภาพ
            if (bad_elapsed >= LINE_ALERT_DURATION_TRIGGER
                    and (
                        last_terminal_alert_t == 0
                        or now - last_terminal_alert_t > LINE_ALERT_COOLDOWN_SEC
                    )):
                terminal_msg = (
                    f"Posture risk for {bad_elapsed:.0f} seconds. "
                    f"Please check: {'; '.join(alert_details)}"
                )
                notify_terminal(terminal_msg)
                last_terminal_alert_t = now

            if (bad_elapsed >= LINE_ALERT_DURATION_TRIGGER
                    and line_is_configured()
                    and line_alert_retry_ready(now)):
                alert_image_url = None
                if (
                    LINE_PUBLIC_BASE_URL
                    and LINE_IMAGE_TOKEN
                    and cv2.imwrite(ALERT_IMAGE_PATH, frame)
                ):
                    image_query = urlencode({"token": LINE_IMAGE_TOKEN})
                    alert_image_url = (
                        f"{LINE_PUBLIC_BASE_URL}/posture-alert.jpg?{image_query}"
                    )
                line_msg = posture_alert_message(
                    utc_now_text(active_bad_start_utc), spine_angle,
                    shoulder_tilt or 0.0, head_forward or 0.0,
                    bad_elapsed, issues, tips,
                    upper_neck_angle=upper_neck_angle,
                )
                notify_line_async(line_msg, alert_image_url)

        else:
            if posture_recovery_grace:
                total_bad_sec += max(0.0, now - previous_frame_time)
                if alert_msg:
                    alert_until = now + ALERT_DISPLAY_SEC
            else:
                alert_msg = []
                alert_until = now
                if bad_start is not None and active_bad_start_utc is not None:
                    total_bad_sec += max(0.0, now - previous_frame_time)
                    session_duration = now - bad_start
                    session_record = {
                        "duration": session_duration,
                        "start_utc": utc_now_text(active_bad_start_utc),
                        "end_utc": utc_now_text(datetime.now(THAILAND_TZ)),
                    }
                    session_record["issues"] = list(active_bad_issues)
                    bad_sessions.append(session_record)
                    save_bad_session(
                        active_bad_start_utc,
                        datetime.now(THAILAND_TZ),
                        session_duration,
                        active_bad_issues,
                    )
                bad_start = None
                active_bad_start_utc = None
                active_bad_issues = []
                bad_alert_sent = False
                last_bad_pose_time = None
    else:                                                                     # ถ้าไม่มี landmark ที่เชื่อถือได้
        if is_pose_loss_within_grace(bad_start, last_valid_pose_time, now):
            total_bad_sec += max(0.0, now - previous_frame_time)
            if alert_msg:
                alert_until = now + ALERT_DISPLAY_SEC
        else:
            alert_msg = []
            alert_until = now
            if bad_start is not None and active_bad_start_utc is not None:
                total_bad_sec += max(0.0, now - previous_frame_time)
                session_duration = now - bad_start
                session_end_utc = datetime.now(THAILAND_TZ)
                bad_sessions.append({
                    "duration": session_duration,
                    "start_utc": utc_now_text(active_bad_start_utc),
                    "end_utc": utc_now_text(session_end_utc),
                    "issues": list(active_bad_issues),
                })
                save_bad_session(
                    active_bad_start_utc,
                    session_end_utc,
                    session_duration,
                    active_bad_issues,
                )
            bad_start = None                                                  # รีเซ็ตเมื่อหายจากกล้องเกินช่วงผ่อนผัน
            active_bad_start_utc = None
            active_bad_issues = []
            bad_alert_sent = False
            last_valid_pose_time = None
            last_bad_pose_time = None

    if (
        send_detection is not None
        and now - last_web_report_time >= WEB_REPORT_INTERVAL_SEC
    ):
        if not pose_detected:
            web_posture_status = "NO_PERSON"
            web_body_status = "UNKNOWN"
            web_risk_duration = 0
            web_head_angle = None
        elif posture_ok:
            web_posture_status = "GOOD"
            web_body_status = "UPRIGHT"
            web_risk_duration = 0
            web_head_angle = (
                round(float(upper_neck_angle), 1)
                if posture_mode == "UPPER_ONLY" and upper_neck_angle is not None
                else None
            )
        else:
            web_posture_status = "WARNING"
            web_body_status = "HUNCHING"
            web_risk_duration = (
                int(max(0.0, now - bad_start))
                if bad_start is not None
                else 0
            )
            web_head_angle = (
                round(float(upper_neck_angle), 1)
                if posture_mode == "UPPER_ONLY" and upper_neck_angle is not None
                else None
            )

        send_detection(
            web_posture_status,
            web_body_status,
            web_head_angle,
            web_risk_duration,
        )
        last_web_report_time = now

    previous_frame_time = now                                                  # เก็บเวลาเฟรมนี้ไว้คำนวณเฟรมถัดไป
    if time.monotonic() - last_good_checkpoint >= 5:
        flush_good_posture_time(pending_good_seconds)
        if bad_start is not None and active_bad_start_utc is not None:
            update_active_bad_session(
                active_bad_start_utc,
                now - bad_start,
                active_bad_issues,
            )
        last_good_checkpoint = time.monotonic()
    current_faces = get_cached_face_boxes()
    draw_people(frame, current_faces)
    draw_posture_alert(frame, now, alert_until, alert_msg)
    draw_posture_mode(frame, posture_mode)
    if (
        send_camera_frame is not None
        and now - last_camera_stream_time >= CAMERA_STREAM_INTERVAL_SEC
    ):
        send_camera_frame(frame)
        last_camera_stream_time = now

    if PAIRING_UI_ENABLED and now >= next_pairing_refresh:
        if PAIRING_CODE_PROVIDER:
            get_pairing_code, get_paired_user_id = PAIRING_CODE_PROVIDER
            pairing = get_pairing_code()
            pairing_code = pairing["code"] if pairing else None
            pairing_connected = bool(get_paired_user_id())
        pairing_screen = create_pairing_screen(
            PAIRING_QR_IMAGE, pairing_code, pairing_connected
        )
        next_pairing_refresh = now + 2
    if CAMERA_HEADLESS:
        key = -1
    else:
        if pairing_screen is not None:
            cv2.imshow(PAIRING_WINDOW_NAME, pairing_screen)

        cv2.imshow(WINDOW_NAME, frame)                                           # แสดงภาพในหน้าต่างขนาดปกติ
        key = cv2.waitKey(1) & 0xFF                                            # อ่านค่าปุ่มที่ผู้ใช้กด (รอ 1ms)
    if key in (ord("q"), ord("Q"), 27):                                        # ถ้ากด Q, q หรือ ESC (27)
        break                                                                   # ออกจากลูปหลัก จบโปรแกรม
    elif key in (ord("r"), ord("R")):                                          # ถ้ากด R หรือ r
        flush_good_posture_time(pending_good_seconds)
        if bad_start is not None and active_bad_start_utc is not None:
            reset_utc = datetime.now(THAILAND_TZ)
            save_bad_session(
                active_bad_start_utc,
                reset_utc,
                max(0.0, now - bad_start),
                active_bad_issues,
            )
        bad_start     = None                                                    # รีเซ็ตจุดเริ่มนั่งไม่ดี
        active_bad_start_utc = None                                             # รีเซ็ตเวลาเริ่มเซ็ตปัจจุบัน
        active_bad_issues = []
        bad_alert_sent = False
        last_bad_pose_time = None
        alert_msg = []
        alert_until = 0
        total_bad_sec = 0.0                                                     # รีเซ็ตเวลาสะสมท่าไม่ดีเป็นศูนย์
        bad_sessions.clear()                                                    # ล้างรายการเซ็ตบนหน้าจอ
        session_start_utc = datetime.now(THAILAND_TZ)                           # รีเซ็ตเวลาเริ่มระบบไทย
        with _line_alert_lock:
            last_line_alert_t = 0
            _last_line_attempt_t = 0
        last_terminal_alert_t = 0
        print("Reset สถิติแล้ว")                                                # แจ้งผู้ใช้ว่า reset สำเร็จ

if bad_start is not None and active_bad_start_utc is not None:
    final_now = time.monotonic()
    final_utc = datetime.now(THAILAND_TZ)
    total_bad_sec += max(0.0, final_now - previous_frame_time)
    final_duration = final_now - bad_start
    final_issues = list(active_bad_issues)
    bad_sessions.append({
        "duration": final_duration,
        "start_utc": utc_now_text(active_bad_start_utc),
        "end_utc": utc_now_text(final_utc),
        "issues": final_issues,
    })
    save_bad_session(active_bad_start_utc, final_utc, final_duration, final_issues)

flush_good_posture_time(pending_good_seconds)
send_daily_summary(session_start_utc, bad_sessions, total_bad_sec)
cap.release()                                                                    # คืนอุปกรณ์กล้องกลับให้ระบบ
if not CAMERA_HEADLESS:
    cv2.destroyAllWindows()                                                      # ปิดหน้าต่างแสดงผลทั้งหมดของ OpenCV
detector.close()                                                                 # ปิดตัวตรวจจับ pose ของ MediaPipe
if hand_detector is not None:
    hand_detector.close()
if pygame is not None and pygame.mixer.get_init() is not None:
    pygame.mixer.quit()
print(f"จบ session  |  นั่งไม่ดีรวม {total_bad_sec:.0f} วินาที")                  # สรุปผลรวมเวลาที่นั่งไม่ดีตอนจบโปรแกรม