"""Application factory, security middleware, error handlers, and CLI commands."""

import getpass
import logging
import os
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))


def to_ist(dt: datetime | None) -> datetime | None:
    """Convert a naive UTC or aware datetime to Indian Standard Time (UTC+05:30)."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(IST)
import click
from flask import Flask, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, logout_user
from flask_wtf.csrf import CSRFError
from sqlalchemy.exc import OperationalError, SQLAlchemyError

from config import CONFIG_MAP
from app.extensions import csrf, db, login_manager, migrate


def create_app(config_name: str | None = None) -> Flask:
    env = config_name or os.getenv("FLASK_ENV", "development")
    config_cls = CONFIG_MAP.get(env, CONFIG_MAP["development"])

    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.config.from_object(config_cls)

    # Configure structured logging
    if not app.logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter("[%(asctime)s] %(levelname)s in %(module)s: %(message)s")
        )
        app.logger.addHandler(handler)
    app.logger.setLevel(logging.INFO)

    # Initialize extensions
    db.init_app(app)
    migrate.init_app(app, db)
    csrf.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please sign in to access that page."
    login_manager.login_message_category = "warning"

    from app.models import Complaint, ComplaintRecipient, User

    @login_manager.user_loader
    def load_user(user_id: str):
        if user_id and user_id.isdigit():
            return db.session.get(User, int(user_id))
        return None

    # Register blueprints
    from app.routes.public import public_bp
    from app.routes.auth import auth_bp
    from app.routes.user import user_bp
    from app.routes.complaints import complaints_bp
    from app.routes.faculty import faculty_bp
    from app.routes.admin import admin_bp
    from app.routes.reports import reports_bp
    from app.routes.support import support_bp
    from app.routes.notifications import notifications_bp
    from app.routes.assistant import assistant_bp

    app.register_blueprint(public_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(user_bp)
    app.register_blueprint(complaints_bp)
    app.register_blueprint(faculty_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(reports_bp)
    app.register_blueprint(support_bp)
    app.register_blueprint(notifications_bp)
    app.register_blueprint(assistant_bp)

    # Enforce session_version revocation (e.g., after password reset)
    @app.before_request
    def enforce_session_version():
        if current_user.is_authenticated:
            sess_ver = session.get("session_version")
            user_ver = current_user.session_version or 1
            if sess_ver is not None and sess_ver != user_ver:
                session.clear()
                logout_user()
                flash("Your session expired after a password change. Please sign in again.", "warning")
                return redirect(url_for("auth.login"))
            if not current_user.is_active:
                session.clear()
                logout_user()
                flash("Your account has been deactivated.", "danger")
                return redirect(url_for("auth.login"))

    # Security headers
    @app.after_request
    def apply_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    @app.template_filter("ist")
    def format_ist(dt, fmt="%d %b %Y, %I:%M %p"):
        local_dt = to_ist(dt)
        return local_dt.strftime(fmt) if local_dt else ""

    # Global template helpers
    @app.context_processor
    def inject_globals():
        from app.models import Notification
        pending_count = 0
        faculty_pending_count = 0
        unread_notifications = 0
        pending_faculty_approvals = 0
        try:
            if current_user.is_authenticated:
                unread_notifications = Notification.query.filter_by(
                    user_id=current_user.user_id, is_read=False
                ).count()
                if current_user.is_admin:
                    pending_count = Complaint.query.filter_by(status="Pending").count()
                    pending_faculty_approvals = User.query.filter_by(
                        role="FACULTY", is_faculty_approved=False
                    ).count()
                elif current_user.is_faculty:
                    faculty_pending_count = (
                        ComplaintRecipient.query.join(
                            Complaint, ComplaintRecipient.complaint_id == Complaint.complaint_id
                        )
                        .filter(
                            ComplaintRecipient.faculty_id == current_user.user_id,
                            ComplaintRecipient.response_status == "Pending",
                            Complaint.assigned_admin_id.is_(None),
                            Complaint.status == "Pending",
                        )
                        .count()
                    )
        except Exception:
            db.session.rollback()
        return {
            "current_year": datetime.now(timezone.utc).year,
            "admin_pending_count": pending_count,
            "faculty_pending_count": faculty_pending_count,
            "unread_notifications_count": unread_notifications,
            "pending_faculty_approvals_count": pending_faculty_approvals,
            "allowed_email_domain": app.config.get("ALLOWED_EMAIL_DOMAIN", "sasi.ac.in"),
        }

    # Custom error handlers (never leak raw tracebacks or DB credentials)
    @app.errorhandler(403)
    def forbidden(_err):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(_err):
        return render_template("errors/404.html"), 404

    @app.errorhandler(CSRFError)
    def handle_csrf_error(_err):
        flash("Your session token expired or was invalid. Please submit the form again.", "warning")
        return redirect(request.referrer or url_for("public.index"))

    @app.errorhandler(OperationalError)
    def handle_db_connection_error(err):
        db.session.rollback()
        app.logger.error("Database operational error: %s", err)
        return render_template("errors/500.html", db_error=True), 503

    @app.errorhandler(SQLAlchemyError)
    def handle_db_error(err):
        db.session.rollback()
        app.logger.error("Database error: %s", err)
        return render_template("errors/500.html", db_error=True), 500

    @app.errorhandler(500)
    def internal_error(err):
        db.session.rollback()
        app.logger.error("Internal server error: %s", err)
        return render_template("errors/500.html", db_error=False), 500

    # Register Flask CLI management commands
    _register_cli(app)

    return app


def _register_cli(app: Flask) -> None:
    from app.models import User
    from app.seed import seed_reference_data
    from app.services.validation import validate_email, validate_password

    @app.cli.command("init-db")
    def init_db_cmd():
        """Create database tables and seed default departments/categories."""
        db.create_all()
        summary = seed_reference_data()
        click.echo(
            f"Database initialized. Created {summary['departments_created']} departments "
            f"and {summary['categories_created']} categories."
        )

    @app.cli.command("create-admin")
    def create_admin_cmd():
        """Securely create or promote an initial administrator account."""
        db.create_all()
        seed_reference_data()

        full_name = os.getenv("ADMIN_NAME") or click.prompt("Administrator full name", default="System Administrator")
        email = (os.getenv("ADMIN_EMAIL") or click.prompt("Administrator email")).strip().lower()
        phone = os.getenv("ADMIN_PHONE") or click.prompt("Administrator phone", default="9876543210")

        if err := validate_email(email):
            raise click.ClickException(err)

        password = os.getenv("ADMIN_PASSWORD", "")
        if not password:
            password = getpass.getpass("Administrator password (min 8 chars, letter + number): ")
            confirm = getpass.getpass("Confirm password: ")
            if err := validate_password(password, confirm):
                raise click.ClickException(err)
        else:
            if err := validate_password(password):
                raise click.ClickException(f"ADMIN_PASSWORD invalid: {err}")

        existing = User.query.filter_by(email=email).first()
        if existing:
            existing.full_name = full_name
            existing.phone = phone
            existing.role = "ADMIN"
            existing.is_active = True
            existing.set_password(password)
            db.session.commit()
            click.echo(f"Updated existing administrator account: {email}")
        else:
            admin = User(
                full_name=full_name,
                email=email,
                phone=phone,
                role="ADMIN",
                is_active=True,
                email_verified=True,
                email_verified_at=datetime.now(timezone.utc).replace(tzinfo=None),
                session_version=1,
            )
            admin.set_password(password)
            db.session.add(admin)
            db.session.commit()
            click.echo(f"Created administrator account: {email}")

    @app.cli.command("verify-user")
    @click.argument("email")
    def verify_user_cmd(email):
        """Explicitly mark a legacy user's email address as verified."""
        normalized = email.strip().lower()
        user = User.query.filter_by(email=normalized).first()
        if user is None:
            raise click.ClickException(f"No user found with email: {normalized}")
        user.email_verified = True
        user.email_verified_at = datetime.now(timezone.utc).replace(tzinfo=None)
        db.session.commit()
        click.echo(f"Marked {normalized} as verified.")

    @app.cli.command("cleanup-auth")
    def cleanup_auth_cmd():
        """Remove expired pending registrations and stale OTP token rows."""
        from app.services.otp_service import cleanup_expired_auth_records
        result = cleanup_expired_auth_records()
        click.echo(
            f"Cleanup complete: removed {result['pending_deleted']} pending registrations "
            f"and {result['otp_deleted']} stale OTP tokens."
        )

    @app.cli.command("check-sla")
    def check_sla_cmd():
        """Flag overdue open complaints and alert administrators via notification + Resend."""
        from app.models import Complaint
        from app.services.notification_service import notify_sla_overdue
        open_items = Complaint.query.filter(
            Complaint.status.in_(("Pending", "Assigned", "In Progress", "Reopened"))
        ).all()
        overdue = [c for c in open_items if c.is_overdue]
        notified = notify_sla_overdue(overdue)
        click.echo(f"Found {len(overdue)} overdue complaint(s). Alerted {notified} administrator(s).")
