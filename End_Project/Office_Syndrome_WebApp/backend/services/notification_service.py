"""Create and retrieve persistent posture/device notifications."""

from flask import current_app

from database.database import get_connection
from backend.models.notification import Notification


def insert_notification(connection, notification_type, message, severity, created_at):
    cursor = connection.execute(
        """
        INSERT INTO notifications (type, message, severity, created_at)
        VALUES (?, ?, ?, ?)
        """,
        (notification_type, message, severity, created_at),
    )
    return cursor.lastrowid


def handle_detection_notification(record):
    threshold = current_app.config["RISK_NOTIFICATION_THRESHOLD_SEC"]
    if record["posture_status"] != "WARNING" or record["risk_duration"] < threshold:
        return None

    with get_connection() as connection:
        previous = connection.execute(
            """
            SELECT posture_status, risk_duration
            FROM detections
            WHERE device_id = ? AND id < ?
            ORDER BY id DESC
            LIMIT 1
            """,
            (record["device_id"], record["id"]),
        ).fetchone()

        threshold_crossed = (
            previous is None
            or previous["posture_status"] != "WARNING"
            or previous["risk_duration"] < threshold
            or record["risk_duration"] < previous["risk_duration"]
        )
        if not threshold_crossed:
            return None

        severity = (
            "critical"
            if record["risk_duration"] >= threshold * 2
            else "warning"
        )
        message = (
            f"{record['device_id']} has been in a risky posture for "
            f"{record['risk_duration']} seconds."
        )
        return insert_notification(
            connection,
            "risk_duration",
            message,
            severity,
            record["timestamp"],
        )


def create_device_offline_notification(connection, device_id, last_seen, now_text):
    return insert_notification(
        connection,
        "device_offline",
        f"{device_id} has been offline for more than "
        f"{current_app.config['DEVICE_OFFLINE_THRESHOLD_SEC']} seconds. "
        f"Last seen: {last_seen}.",
        "warning",
        now_text,
    )


def get_notifications(after_id=None, limit=100):
    with get_connection() as connection:
        unread_count = connection.execute(
            "SELECT COUNT(*) FROM notifications WHERE is_read = 0"
        ).fetchone()[0]
        if after_id is None:
            rows = connection.execute(
                """
                SELECT * FROM notifications
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        else:
            rows = connection.execute(
                """
                SELECT * FROM notifications
                WHERE id > ?
                ORDER BY id ASC
                LIMIT ?
                """,
                (after_id, limit),
            ).fetchall()
    return {
        "items": [Notification.from_row(row).to_dict() for row in rows],
        "unread_count": unread_count,
    }


def mark_notification_read(notification_id):
    with get_connection() as connection:
        cursor = connection.execute(
            "UPDATE notifications SET is_read = 1 WHERE id = ?",
            (notification_id,),
        )
    return cursor.rowcount > 0
