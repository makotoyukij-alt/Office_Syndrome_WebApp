"""Input validation shared by the API endpoints."""

import math
from datetime import date, datetime, time, timedelta

from flask import current_app


POSTURE_STATUSES = {"GOOD", "WARNING", "NO_PERSON"}
BODY_STATUSES = {"UPRIGHT", "HUNCHING", "UNKNOWN"}
HISTORY_EVENT_TYPES = POSTURE_STATUSES | {"ALL"}
MAX_SQLITE_INTEGER = (1 << 63) - 1


def validate_detection_payload(payload):
    if not isinstance(payload, dict):
        raise ValueError("JSON body must be an object")

    required = {
        "device_id",
        "posture_status",
        "body_status",
        "head_angle",
        "risk_duration",
        "timestamp",
    }
    missing = sorted(required - payload.keys())
    if missing:
        raise ValueError(f"missing fields: {', '.join(missing)}")

    device_id = payload["device_id"]
    if not isinstance(device_id, str) or not device_id.strip():
        raise ValueError("device_id must be a non-empty string")
    posture_status = payload["posture_status"]
    if not isinstance(posture_status, str) or posture_status not in POSTURE_STATUSES:
        raise ValueError("invalid posture_status")
    body_status = payload["body_status"]
    if not isinstance(body_status, str) or body_status not in BODY_STATUSES:
        raise ValueError("invalid body_status")

    head_angle = payload["head_angle"]
    if head_angle is not None:
        if isinstance(head_angle, bool) or not isinstance(head_angle, (int, float)):
            raise ValueError("head_angle must be a finite number or null")
        try:
            is_finite_head_angle = math.isfinite(head_angle)
        except OverflowError:
            is_finite_head_angle = False
        if not is_finite_head_angle:
            raise ValueError("head_angle must be a finite number or null")

    risk_duration = payload["risk_duration"]
    if (
        isinstance(risk_duration, bool)
        or not isinstance(risk_duration, int)
        or risk_duration < 0
        or risk_duration > MAX_SQLITE_INTEGER
    ):
        raise ValueError("risk_duration must be a non-negative SQLite integer")

    timestamp = payload["timestamp"]
    if not isinstance(timestamp, str):
        raise ValueError("timestamp must be an ISO 8601 string")
    try:
        parsed_timestamp = datetime.fromisoformat(timestamp)
    except ValueError as exc:
        raise ValueError("timestamp must be an ISO 8601 string") from exc
    if parsed_timestamp.tzinfo is None:
        raise ValueError("timestamp must include a timezone")

    return {
        "device_id": device_id.strip(),
        "posture_status": posture_status,
        "body_status": body_status,
        "head_angle": head_angle,
        "risk_duration": risk_duration,
        "timestamp": parsed_timestamp.isoformat(),
    }


def parse_history_filters(date_text, event_type):
    timezone = current_app.config["APP_TIMEZONE"]
    selected_date = (
        datetime.now(timezone).date()
        if not date_text
        else date.fromisoformat(date_text)
    )
    if event_type not in HISTORY_EVENT_TYPES:
        raise ValueError("event_type must be ALL, GOOD, WARNING, or NO_PERSON")

    start = datetime.combine(selected_date, time.min, tzinfo=timezone)
    end = start + timedelta(days=1)
    return selected_date, start.isoformat(), end.isoformat(), event_type


def parse_positive_integer(value, name, default, maximum):
    if value is None:
        return default
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a positive integer") from exc
    if parsed < 1 or parsed > maximum:
        raise ValueError(f"{name} must be between 1 and {maximum}")
    return parsed
