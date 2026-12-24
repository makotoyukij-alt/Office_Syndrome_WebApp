"""Background reporter that sends camera posture detections to the Flask web app."""

import json
import os
import queue
import threading
import time
from datetime import datetime
from urllib.parse import urlsplit, urlunsplit
from zoneinfo import ZoneInfo

import cv2

try:
    import requests
except ImportError:
    requests = None


THAILAND_TZ = ZoneInfo("Asia/Bangkok")
MAX_ATTEMPTS = 3
CAMERA_FRAME_JPEG_QUALITY = 72
_camera_frame_queue = queue.Queue(maxsize=1)
_camera_frame_worker_lock = threading.Lock()
_camera_frame_worker_thread = None
_camera_frame_error_lock = threading.Lock()
_last_camera_frame_error_at = 0.0


def send_detection(posture_status, body_status, head_angle, risk_duration):
    """Send one detection in a daemon thread; configuration failures are silent."""
    api_url = os.getenv("WEB_API_URL", "").strip()
    api_key = os.getenv("WEB_API_KEY", "").strip()
    if not api_url or not api_key:
        return

    payload = {
        "device_id": os.getenv("DEVICE_ID", "RASPBERRY_PI_01"),
        "posture_status": posture_status,
        "body_status": body_status,
        "head_angle": head_angle,
        "risk_duration": int(max(0, risk_duration)),
        "timestamp": datetime.now(THAILAND_TZ).isoformat(timespec="seconds"),
    }

    thread = threading.Thread(
        target=_send_with_retries,
        args=(api_url, api_key, payload),
        daemon=True,
        name="web-detection-reporter",
    )
    thread.start()


def send_camera_frame(frame):
    """Queue only the newest processed frame; never wait for network I/O."""
    api_url = os.getenv("WEB_API_URL", "").strip()
    api_key = os.getenv("WEB_API_KEY", "").strip()
    if not api_url or not api_key:
        return

    parsed_url = urlsplit(api_url)
    if not parsed_url.scheme or not parsed_url.netloc:
        return
    api_prefix = parsed_url.path.rstrip("/").rsplit("/", 1)[0]
    frame_url = urlunsplit(
        (parsed_url.scheme, parsed_url.netloc, f"{api_prefix}/camera/frame", "", "")
    )
    queued_frame = (frame_url, api_key, frame.copy())
    try:
        _camera_frame_queue.put_nowait(queued_frame)
    except queue.Full:
        try:
            _camera_frame_queue.get_nowait()
        except queue.Empty:
            pass
        _camera_frame_queue.put_nowait(queued_frame)

    global _camera_frame_worker_thread
    with _camera_frame_worker_lock:
        if (
            _camera_frame_worker_thread is None
            or not _camera_frame_worker_thread.is_alive()
        ):
            _camera_frame_worker_thread = threading.Thread(
                target=_camera_frame_upload_worker,
                daemon=True,
                name="web-camera-frame-reporter",
            )
            _camera_frame_worker_thread.start()


def _camera_frame_upload_worker():
    while True:
        frame_url, api_key, frame = _camera_frame_queue.get()
        try:
            success, encoded_frame = cv2.imencode(
                ".jpg",
                frame,
                [cv2.IMWRITE_JPEG_QUALITY, CAMERA_FRAME_JPEG_QUALITY],
            )
            if not success:
                raise RuntimeError("OpenCV could not encode the camera frame")
            jpeg_data = encoded_frame.tobytes()
            headers = {
                "Content-Type": "image/jpeg",
                "X-API-Key": api_key,
            }
            if requests is not None:
                response = requests.post(
                    frame_url,
                    data=jpeg_data,
                    headers=headers,
                    timeout=2,
                )
                response.raise_for_status()
            else:
                import urllib.request

                request = urllib.request.Request(
                    frame_url,
                    data=jpeg_data,
                    headers=headers,
                    method="POST",
                )
                with urllib.request.urlopen(request, timeout=2):
                    pass
        except Exception as exc:
            _report_camera_frame_error(exc)
        finally:
            _camera_frame_queue.task_done()


def _report_camera_frame_error(error):
    global _last_camera_frame_error_at
    now = time.monotonic()
    with _camera_frame_error_lock:
        if now - _last_camera_frame_error_at < 10:
            return
        _last_camera_frame_error_at = now
    print(f"[WEB CAMERA] Frame upload failed: {error}", flush=True)


def _send_with_retries(api_url, api_key, payload):
    headers = {
        "Content-Type": "application/json",
        "X-API-Key": api_key,
    }

    for attempt in range(MAX_ATTEMPTS):
        try:
            if requests is not None:
                response = requests.post(
                    api_url,
                    json=payload,
                    headers=headers,
                    timeout=5,
                )
                if 200 <= response.status_code < 300:
                    return
            else:
                import urllib.request

                request = urllib.request.Request(
                    api_url,
                    data=json.dumps(payload).encode("utf-8"),
                    headers=headers,
                    method="POST",
                )
                with urllib.request.urlopen(request, timeout=5) as response:
                    if 200 <= response.status < 300:
                        return
        except Exception:
            pass

        if attempt + 1 < MAX_ATTEMPTS:
            time.sleep(0.5 * (attempt + 1))
