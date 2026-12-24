"""Notification listing and read-state API."""

from flask import Blueprint, jsonify, request

from backend.services.notification_service import (
    get_notifications,
    mark_notification_read,
)
from backend.utils.validators import parse_positive_integer

bp = Blueprint("notifications_api", __name__, url_prefix="/api/v1")


@bp.get("/notifications")
def notifications():
    try:
        after_id_text = request.args.get("after_id")
        after_id = None
        if after_id_text is not None:
            after_id = int(after_id_text)
            if after_id < 0:
                raise ValueError("after_id must be a non-negative integer")
        limit = parse_positive_integer(
            request.args.get("limit"), "limit", 100, 500
        )
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    return jsonify(get_notifications(after_id, limit))


@bp.post("/notifications/<int:notification_id>/read")
def mark_read(notification_id):
    if not mark_notification_read(notification_id):
        return jsonify(error="notification not found"), 404
    return jsonify(status="ok", id=notification_id, is_read=True)
