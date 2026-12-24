"""Thread-safe camera frame store and capture-process controls."""

import os
import subprocess
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
CAMERA_FRAME_MAX_AGE_SEC = 3.0
MAX_CAMERA_FRAME_BYTES = 2 * 1024 * 1024

_frame_condition = threading.Condition()
_latest_frame = None
_frame_version = 0
_frame_received_at = None
_capture_lock = threading.RLock()
_capture_process = None


def store_camera_frame(frame_bytes):
    """Keep only the newest JPEG frame received from the capture device."""
    global _latest_frame, _frame_version, _frame_received_at

    with _frame_condition:
        _latest_frame = bytes(frame_bytes)
        _frame_version += 1
        _frame_received_at = datetime.now(timezone.utc).isoformat(
            timespec="seconds"
        )
        _frame_condition.notify_all()


def clear_camera_frame():
    """Hide the last image after capture stops."""
    global _latest_frame, _frame_version, _frame_received_at

    with _frame_condition:
        _latest_frame = None
        _frame_received_at = None
        _frame_version += 1
        _frame_condition.notify_all()


def iter_mjpeg_frames():
    """Yield newly received JPEGs as an MJPEG stream."""
    version = 0
    while True:
        with _frame_condition:
            _frame_condition.wait_for(
                lambda: _frame_version != version,
                timeout=15,
            )
            if _frame_version == version:
                continue
            version = _frame_version
            frame = _latest_frame

        if frame is None:
            continue
        yield (
            b"--frame\r\n"
            b"Content-Type: image/jpeg\r\n"
            + f"Content-Length: {len(frame)}\r\n\r\n".encode("ascii")
            + frame
            + b"\r\n"
        )


def get_camera_status():
    with _frame_condition:
        received_at = _frame_received_at
        if received_at is None:
            stream_age = None
        else:
            timestamp = datetime.fromisoformat(received_at)
            stream_age = max(
                0.0,
                (datetime.now(timezone.utc) - timestamp).total_seconds(),
            )

    with _capture_lock:
        process = _capture_process
        if process is None:
            capture_status = "stopped"
            exit_code = None
        else:
            exit_code = process.poll()
            capture_status = "running" if exit_code is None else "stopped"

    return {
        "capture_status": capture_status,
        "capture_exit_code": exit_code,
        "stream_online": (
            stream_age is not None
            and stream_age <= CAMERA_FRAME_MAX_AGE_SEC
        ),
        "last_frame_at": received_at,
        "seconds_since_last_frame": (
            round(stream_age, 1) if stream_age is not None else None
        ),
    }


def start_camera_process():
    """Start the posture capture child process unless it is already running."""
    global _capture_process

    with _capture_lock:
        if _capture_process is not None and _capture_process.poll() is None:
            return get_camera_status()
        environment = os.environ.copy()
        environment["PYTHONIOENCODING"] = "utf-8"
        _capture_process = subprocess.Popen(
            [sys.executable, "-m", "posture_capture.main"],
            cwd=PROJECT_ROOT,
            env=environment,
            stdin=subprocess.DEVNULL,
        )
    return get_camera_status()


def stop_camera_process():
    """Stop only the posture capture process; leave Flask running."""
    global _capture_process

    with _capture_lock:
        process = _capture_process
        if process is None or process.poll() is not None:
            clear_camera_frame()
            return get_camera_status()
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        clear_camera_frame()
    return get_camera_status()
