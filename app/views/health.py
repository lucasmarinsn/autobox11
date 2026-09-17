"""Health endpoints for container orchestration."""
from flask import Blueprint, jsonify
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db


health_bp = Blueprint("health", __name__)


@health_bp.get("/live")
def live():
    """Report that the web process is running without external dependencies."""
    return jsonify(status="ok")


@health_bp.get("/ready")
def ready():
    """Report whether the application can reach its database."""
    try:
        db.session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        return jsonify(status="unavailable"), 503

    return jsonify(status="ready")
