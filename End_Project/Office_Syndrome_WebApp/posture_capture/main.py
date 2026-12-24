"""Start the posture-capture process and its optional LINE relay.

To start the complete website, camera, and optional LINE service, run
``python main.py`` from the Office_Syndrome_WebApp project root instead.
"""

# Import ส่วนที่จำเป็นสำหรับโปรแกรม
# os: ใช้อ่านค่า environment variables และข้อมูลต่าง ๆ จากระบบ
# threading: ใช้สร้างเธรด (background thread) ให้ line_chat ทำงานแยกจาก main programพ
# time: ใช้รอ health check ของบริการก่อนเริ่ม camera.py
import os
import importlib
import secrets
import threading
import time
from pathlib import Path
from urllib.parse import urlparse
from urllib.error import URLError
from urllib.request import urlopen

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")


# ฟังก์ชันนี้เป็นตัวเริ่ม Flask service จากไฟล์ line_chat.py
# โดยจะทำงานแบบ background thread เพื่อไม่ให้โปรแกรมหลักถูกบล็อก
# เนื่องจาก camera.py เป็นลูปภาพถ่ายจากกล้อง จึงควรให้ line_chat วิ่งแยกไว้ก่อน
# แล้วค่อยให้ camera.py เริ่มทำงานต่อ

def line_chat_address():
    """อ่าน host และ port จาก LINE_CHAT_HOST และตัวแปร bind."""
    configured_url = os.environ.get("LINE_CHAT_HOST", "http://127.0.0.1:5000")
    parsed_host = urlparse(configured_url if "://" in configured_url else f"//{configured_url}")
    host = os.environ.get("LINE_CHAT_BIND_HOST", "127.0.0.1")
    port = int(os.environ.get("LINE_CHAT_PORT", str(parsed_host.port or 5000)))
    return host, port


def run_line_chat():
    """เริ่ม Flask service ของ line_chat.py ใน background thread."""
    if __package__:
        from .line_chat import app, start_pairing_code_rotation
    else:
        from line_chat import app, start_pairing_code_rotation
    start_pairing_code_rotation()
    host, port = line_chat_address()

    # แสดงข้อความตอนเริ่มต้นเพื่อตรวจสอบว่า service เริ่มทำงานแล้วหรือยัง
    print(f"Starting line_chat service on {host}:{port}...")

    # เรียก app.run เพื่อเปิด Flask server
    # threaded=True อนุญาตให้รับ request พร้อมกันหลาย request
    # use_reloader=False ปิดโหมด auto-reload เพื่อป้องกันการเริ่มโปรแกรมซ้ำซ้อน
    app.run(host=host, port=port, threaded=True, use_reloader=False)


# ฟังก์ชัน main เป็นจุดเริ่มของโปรแกรมทั้งหมด
# จะทำงานตามลำดับดังนี้:
# 1) ถ้าตั้งค่า LINE ให้เปิด service และรอ health check
# 2) import camera.py เพื่อเริ่มตรวจจับท่าทางเสมอ

def main():
    """เริ่มกล้องเสมอ และเปิด line_chat เมื่อมี LINE credentials."""
    if os.environ.get("LINE_ACCESS_TOKEN"):
        # Share process-local secrets with camera.py and line_chat.py.
        if not os.environ.get("LINE_NOTIFY_TOKEN"):
            os.environ["LINE_NOTIFY_TOKEN"] = secrets.token_urlsafe(32)
        if not os.environ.get("LINE_IMAGE_TOKEN"):
            os.environ["LINE_IMAGE_TOKEN"] = secrets.token_urlsafe(32)

        thread = threading.Thread(target=run_line_chat, daemon=True)
        thread.start()

        bind_host, port = line_chat_address()
        probe_host = "127.0.0.1" if bind_host in {"0.0.0.0", "::"} else bind_host
        if ":" in probe_host and not probe_host.startswith("["):
            probe_host = f"[{probe_host}]"
        health_url = f"http://{probe_host}:{port}/healthz"
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            try:
                with urlopen(health_url, timeout=0.5) as response:
                    if response.status == 200:
                        break
            except (OSError, URLError):
                time.sleep(0.1)
        else:
            raise RuntimeError(f"line_chat service did not become ready at {health_url}")
    else:
        print("[LINE] LINE_ACCESS_TOKEN is not set; running posture detection without LINE.")

    print("Starting camera posture detector...")

    # Import นี้ตั้งใจใช้ side effect เพื่อเริ่มลูปกล้องที่ระดับ module
    camera_module = (
        f"{__package__}.camera" if __package__ else "camera"
    )
    importlib.import_module(camera_module)


# เงื่อนไขนี้ทำให้ส่วนกล้องเริ่มทำงานเฉพาะเมื่อเรียกเป็นโปรแกรม
# ถ้า import main.py ไปใช้ในไฟล์อื่น จะไม่ทำงานทันที
if __name__ == "__main__":
    main()
