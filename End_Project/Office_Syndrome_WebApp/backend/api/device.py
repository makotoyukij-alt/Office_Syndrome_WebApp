"""Device connectivity status API."""

from flask import Blueprint, jsonify

from backend.services.device_service import get_device_status

bp = Blueprint("device_api", __name__, url_prefix="/api/v1")


@bp.get("/device/status")
def device_status():
    return jsonify(get_device_status())
