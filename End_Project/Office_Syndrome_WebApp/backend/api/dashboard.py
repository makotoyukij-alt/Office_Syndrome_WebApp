"""Dashboard summary API."""

from flask import Blueprint, jsonify

from backend.services.detection_service import get_dashboard_summary

bp = Blueprint("dashboard_api", __name__, url_prefix="/api/v1")


@bp.get("/dashboard")
def dashboard():
    return jsonify(get_dashboard_summary())
