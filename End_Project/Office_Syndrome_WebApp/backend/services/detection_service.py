"""Persistence and summaries for posture detection records."""

from datetime import datetime, timedelta

from flask import current_app

from database.database import get_connection
from backend.models.detection import Detection


def save_detection(payload):
    with get_connection() as connection:
        cursor = connection.execute(
            """
            INSERT INTO detections (
                device_id, posture_status, body_status,
                head_angle, risk_duration, timestamp
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                payload["device_id"],
                payload["posture_status"],
                payload["body_status"],
                payload["head_angle"],
                payload["risk_duration"],
                payload["timestamp"],
            ),
        )
        row = connection.execute(
            "SELECT * FROM detections WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
    return Detection.from_row(row).to_dict()


def _today_range():
    timezone = current_app.config["APP_TIMEZONE"]
    today = datetime.now(timezone).date()
    start = datetime.combine(today, datetime.min.time(), tzinfo=timezone)
    return today, start.isoformat(), (start + timedelta(days=1)).isoformat()


def _risk_episode_summary(records):
    warning_count = 0
    risk_seconds = 0
    active_episode_max = None
    previous_risk_duration = None

    for record in records:
        if record["posture_status"] != "WARNING":
            if active_episode_max is not None:
                risk_seconds += active_episode_max
            active_episode_max = None
            previous_risk_duration = None
            continue

        risk_duration = record["risk_duration"]
        if (
            active_episode_max is None
            or (
                previous_risk_duration is not None
                and risk_duration < previous_risk_duration
            )
        ):
            if active_episode_max is not None:
                risk_seconds += active_episode_max
            warning_count += 1
            active_episode_max = risk_duration
        else:
            active_episode_max = max(active_episode_max, risk_duration)
        previous_risk_duration = risk_duration

    if active_episode_max is not None:
        risk_seconds += active_episode_max
    return warning_count, risk_seconds


def get_dashboard_summary():
    today, start, end = _today_range()
    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT * FROM detections
            WHERE julianday(timestamp) >= julianday(?)
              AND julianday(timestamp) < julianday(?)
            ORDER BY julianday(timestamp), id
            """,
            (start, end),
        ).fetchall()

    records = [Detection.from_row(row).to_dict() for row in rows]
    warning_count, risk_seconds = _risk_episode_summary(records)
    latest = records[-1] if records else None
    return {
        "date": today.isoformat(),
        "latest_status": latest["posture_status"] if latest else None,
        "latest_detection": latest,
        "warning_count": warning_count,
        "risk_duration_seconds": risk_seconds,
        "last_updated": latest["timestamp"] if latest else None,
        "detection_count": len(records),
    }


def get_detection_history(start, end, event_type, limit):
    query = """
        SELECT * FROM detections
        WHERE julianday(timestamp) >= julianday(?)
          AND julianday(timestamp) < julianday(?)
    """
    parameters = [start, end]
    if event_type != "ALL":
        query += " AND posture_status = ?"
        parameters.append(event_type)
    query += " ORDER BY julianday(timestamp) DESC, id DESC LIMIT ?"
    parameters.append(limit)

    with get_connection() as connection:
        rows = connection.execute(query, parameters).fetchall()
    return [Detection.from_row(row).to_dict() for row in rows]


def get_latest_detections():
    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT detections.*
            FROM detections
            WHERE detections.id = (
                SELECT sample.id
                FROM detections AS sample
                WHERE sample.device_id = detections.device_id
                ORDER BY julianday(sample.timestamp) DESC, sample.id DESC
                LIMIT 1
            )
            ORDER BY detections.device_id
            """
        ).fetchall()
    return [Detection.from_row(row).to_dict() for row in rows]
