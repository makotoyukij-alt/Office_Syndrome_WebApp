"""Authenticated live camera stream and local capture controls."""

import hmac

from flask import Blueprint, Response, current_app, jsonify, request

from backend.services.camera_service import (
    MAX_CAMERA_FRAME_BYTES,
    get_camera_status,
    iter_mjpeg_frames,
    start_camera_process,
    stop_camera_process,
    store_camera_frame,
)


bp = Blueprint("camera_api", __name__, url_prefix="/api/v1/camera")


@bp.post("/frame")
def receive_camera_frame():
    supplied_key = request.headers.get("X-API-Key", "")
    expected_key = current_app.config["DEVICE_API_KEY"]
    if not supplied_key or not hmac.compare_digest(supplied_key, expected_key):
        return jsonify(error="invalid API key"), 401
    if request.mimetype != "image/jpeg":
        return jsonify(error="Content-Type must be image/jpeg"), 415

    frame = request.get_data(cache=False)
    if not frame or len(frame) > MAX_CAMERA_FRAME_BYTES:
        return jsonify(error="camera frame is empty or too large"), 413
    if not frame.startswith(b"\xff\xd8") or not frame.endswith(b"\xff\xd9"):
        return jsonify(error="invalid JPEG frame"), 400

    store_camera_frame(frame)
    return jsonify(status="ok"), 202


@bp.get("/status")
def camera_status():
    return jsonify(get_camera_status())


@bp.get("/stream")
def camera_stream():
    return Response(
        iter_mjpeg_frames(),
        mimetype="multipart/x-mixed-replace; boundary=frame",
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate",
            "X-Accel-Buffering": "no",
        },
    )


@bp.post("/control")
def camera_control():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or payload.get("action") not in {
        "start",
        "stop",
    }:
        return jsonify(error="action must be start or stop"), 400

    try:
        status = (
            start_camera_process()
            if payload["action"] == "start"
            else stop_camera_process()
        )
    except OSError:
        current_app.logger.exception("Unable to control posture capture")
        return jsonify(error=f"unable to {payload['action']} camera"), 503
    return jsonify(status=status)
