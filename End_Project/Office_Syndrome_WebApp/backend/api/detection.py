"""Authenticated endpoint for camera detection uploads."""

import hmac

from flask import Blueprint, current_app, jsonify, request

from backend.services.device_service import record_device_seen
from backend.services.detection_service import save_detection
from backend.services.notification_service import handle_detection_notification
from backend.utils.validators import validate_detection_payload

bp = Blueprint("detection", __name__, url_prefix="/api/v1")


@bp.post("/detection")
def receive_detection():
    supplied_key = request.headers.get("X-API-Key", "")
    expected_key = current_app.config["DEVICE_API_KEY"]
    if not supplied_key or not hmac.compare_digest(supplied_key, expected_key):
        return jsonify(error="invalid API key"), 401

    try:
        payload = validate_detection_payload(request.get_json(silent=True))
    except ValueError as exc:
        return jsonify(error=str(exc)), 400

    record = save_detection(payload)
    handle_detection_notification(record)
    record_device_seen(record["device_id"], record["timestamp"])
    return jsonify(status="ok", data=record), 201
