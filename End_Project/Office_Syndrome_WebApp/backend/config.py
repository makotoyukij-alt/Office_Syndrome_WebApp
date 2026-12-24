"""ค่าตั้งค่าทั้งระบบ — อ่านจาก environment variable / ไฟล์ .env"""
import os
from pathlib import Path
from zoneinfo import ZoneInfo

BASE_DIR = Path(__file__).resolve().parent.parent

try:
    from dotenv import load_dotenv
    load_dotenv(BASE_DIR / ".env")
except ImportError:  # ไม่มี python-dotenv ก็ยังรันได้
    pass


class Config:
    PROJECT_ROOT = BASE_DIR
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-change-me")
    DEBUG = os.getenv("FLASK_DEBUG", "1") == "1"
    HOST = os.getenv("HOST", "127.0.0.1")
    PORT = int(os.getenv("PORT", "5001"))
    APP_USERNAME = os.getenv("APP_USERNAME", "admin")
    APP_PASSWORD = os.getenv("APP_PASSWORD", "")
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.getenv("SESSION_COOKIE_SECURE", "0") == "1"

    # ฐานข้อมูล: SQLite ช่วงพัฒนา (เปลี่ยนเป็น PostgreSQL ได้ที่บรรทัดนี้)
    DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{BASE_DIR / 'database' / 'system.db'}")

    # API Key สำหรับให้ Raspberry Pi ส่งข้อมูลเข้ามา (ใช้ในขั้นตอน API)
    DEVICE_API_KEY = os.getenv("DEVICE_API_KEY", "change-me")

    # เปิด Mock Data ระหว่างยังไม่มี Raspberry Pi จริง
    USE_MOCK = os.getenv("USE_MOCK", "0") == "1"
    DEVICE_OFFLINE_THRESHOLD_SEC = int(
        os.getenv("DEVICE_OFFLINE_THRESHOLD_SEC", "30")
    )
    RISK_NOTIFICATION_THRESHOLD_SEC = int(
        os.getenv("RISK_NOTIFICATION_THRESHOLD_SEC", "10")
    )
    APP_TIMEZONE = ZoneInfo(os.getenv("APP_TIMEZONE", "Asia/Bangkok"))

    TEMPLATE_FOLDER = str(BASE_DIR / "frontend" / "templates")
    STATIC_FOLDER = str(BASE_DIR / "frontend" / "static")
