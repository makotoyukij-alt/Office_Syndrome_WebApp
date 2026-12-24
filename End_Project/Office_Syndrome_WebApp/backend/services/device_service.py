"""Device last-seen tracking and offline transition detection."""

from datetime import datetime

from flask import current_app

from database.database import get_connection
from backend.models.device import DeviceStatus
from backend.services.detection_service import get_latest_detections
from backend.services.notification_service import (
    create_device_offline_notification,
)


def record_device_seen(device_id, timestamp):
    now_text = datetime.now(current_app.config["APP_TIMEZONE"]).isoformat(
        timespec="seconds"
    )
    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO device_states (device_id, is_offline, last_seen, updated_at)
            VALUES (?, 0, ?, ?)
            ON CONFLICT(device_id) DO UPDATE SET
                is_offline = 0,
                last_seen = excluded.last_seen,
                updated_at = excluded.updated_at
            WHERE julianday(excluded.last_seen) >=
                  julianday(device_states.last_seen)
            """,
            (device_id, timestamp, now_text),
        )


def get_device_status():
    timezone = current_app.config["APP_TIMEZONE"]
    now = datetime.now(timezone)
    offline_after = current_app.config["DEVICE_OFFLINE_THRESHOLD_SEC"]
    latest_records = get_latest_detections()
    statuses = []

    with get_connection() as connection:
        for record in latest_records:
            last_seen = datetime.fromisoformat(record["timestamp"])
            if last_seen.tzinfo is None:
                last_seen = last_seen.replace(tzinfo=timezone)
            seconds_since_last_seen = max(
                0, int((now - last_seen).total_seconds())
            )
            is_offline = seconds_since_last_seen > offline_after
            previous = connection.execute(
                "SELECT is_offline FROM device_states WHERE device_id = ?",
                (record["device_id"],),
            ).fetchone()
            now_text = now.isoformat(timespec="seconds")

            if previous is None:
                connection.execute(
                    """
                    INSERT INTO device_states (
                        device_id, is_offline, last_seen, updated_at
                    ) VALUES (?, ?, ?, ?)
                    """,
                    (
                        record["device_id"],
                        int(is_offline),
                        record["timestamp"],
                        now_text,
                    ),
                )
                if is_offline:
                    create_device_offline_notification(
                        connection,
                        record["device_id"],
                        record["timestamp"],
                        now_text,
                    )
            elif bool(previous["is_offline"]) != is_offline:
                connection.execute(
                    """
                    UPDATE device_states
                    SET is_offline = ?, last_seen = ?, updated_at = ?
                    WHERE device_id = ?
                    """,
                    (
                        int(is_offline),
                        record["timestamp"],
                        now_text,
                        record["device_id"],
                    ),
                )
                if is_offline:
                    create_device_offline_notification(
                        connection,
                        record["device_id"],
                        record["timestamp"],
                        now_text,
                    )
            else:
                connection.execute(
                    "UPDATE device_states SET last_seen = ? WHERE device_id = ?",
                    (record["timestamp"], record["device_id"]),
                )

            statuses.append(
                DeviceStatus(
                    device_id=record["device_id"],
                    status="OFFLINE" if is_offline else "ONLINE",
                    online=not is_offline,
                    last_seen=record["timestamp"],
                    seconds_since_last_seen=seconds_since_last_seen,
                ).to_dict()
            )

    online_count = sum(1 for device in statuses if device["online"])
    offline_count = len(statuses) - online_count
    if not statuses:
        overall_status = "UNKNOWN"
    elif offline_count:
        overall_status = "OFFLINE"
    else:
        overall_status = "ONLINE"
    return {
        "status": overall_status,
        "devices": statuses,
        "online_count": online_count,
        "offline_count": offline_count,
        "threshold_seconds": offline_after,
    }
