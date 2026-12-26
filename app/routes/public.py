"""Public landing page blueprint."""

from flask import Blueprint, current_app, jsonify, redirect, render_template, send_from_directory, url_for
from flask_login import current_user
from sqlalchemy import text
from app.extensions import db
from app.models import Category, Complaint, Department

public_bp = Blueprint("public", __name__)


@public_bp.route("/")
def index():
    """Render the public service landing page with live non-sensitive counts."""
    try:
        total_categories = Category.query.filter_by(is_active=True).count()
        total_departments = Department.query.filter_by(is_active=True).count()
        resolved_count = Complaint.query.filter(
            Complaint.status.in_(("Resolved", "Closed"))
        ).count()
        categories = (
            Category.query.options(db.joinedload(Category.default_department))
            .filter_by(is_active=True)
            .order_by(Category.category_name.asc())
            .all()
        )
    except Exception:
        db.session.rollback()
        total_categories = 8
        total_departments = 6
        resolved_count = 0
        categories = []

    return render_template(
        "public/index.html",
        total_categories=total_categories,
        total_departments=total_departments,
        resolved_count=resolved_count,
        categories=categories,
    )


@public_bp.route("/dashboard")
def dashboard_redirect():
    """Convenience redirect to the appropriate portal dashboard."""
    if not current_user.is_authenticated:
        return redirect(url_for("auth.login"))
    if current_user.is_admin:
        return redirect(url_for("admin.dashboard"))
    if current_user.is_faculty:
        return redirect(url_for("faculty.dashboard"))
    return redirect(url_for("user.dashboard"))


@public_bp.route("/health")
def health():
    """Lightweight health check endpoint for Render / UptimeRobot."""
    try:
        db.session.execute(text("SELECT 1"))
        return jsonify({"status": "ok", "database": "connected"}), 200
    except Exception:
        db.session.rollback()
        return jsonify({"status": "degraded", "database": "unavailable"}), 503


@public_bp.route("/sw.js")
def service_worker():
    """Serve the Web Push service worker from root scope `/`."""
    resp = send_from_directory(current_app.static_folder, "sw.js", mimetype="application/javascript")
    resp.headers["Service-Worker-Allowed"] = "/"
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@public_bp.route("/manifest.json")
def pwa_manifest():
    """Serve the PWA manifest from root scope `/`."""
    return send_from_directory(current_app.static_folder, "manifest.json", mimetype="application/manifest+json")


@public_bp.route("/privacy")
def privacy():
    """Render the public Privacy Policy page."""
    return render_template("public/privacy.html")


@public_bp.route("/terms")
def terms():
    """Render the public Terms of Use page."""
    return render_template("public/terms.html")
