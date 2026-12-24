"""Filtered detection history API."""

from flask import Blueprint, jsonify, request

from backend.services.detection_service import get_detection_history
from backend.utils.validators import (
    parse_history_filters,
    parse_positive_integer,
)

bp = Blueprint("history_api", __name__, url_prefix="/api/v1")


@bp.get("/history")
def history():
    event_type = request.args.get("event_type", "ALL").upper()
    try:
        selected_date, start, end, event_type = parse_history_filters(
            request.args.get("date"), event_type
        )
        limit = parse_positive_integer(
            request.args.get("limit"), "limit", 200, 500
        )
    except ValueError as exc:
        return jsonify(error=str(exc)), 400

    items = get_detection_history(start, end, event_type, limit)
    return jsonify(
        date=selected_date.isoformat(),
        event_type=event_type,
        count=len(items),
        items=items,
    )
