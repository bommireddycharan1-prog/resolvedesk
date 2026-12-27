"""Authentication blueprint: @sasi.ac.in OTP registration, password-only login,
and OTP-based password recovery.

Authentication policy:
- New registration: @sasi.ac.in domain + 6-digit email OTP verification REQUIRED.
- Normal login: email + password ONLY (no OTP on normal login).
- Forgot password: 6-digit email OTP verification REQUIRED + single-use reset token.
- Public administrator registration: strictly disabled.
"""

from datetime import datetime, timedelta, timezone
from flask import (
    Blueprint,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_login import current_user, login_required, login_user, logout_user
from werkzeug.security import generate_password_hash
from app.extensions import db
from app.models import (
    ACADEMIC_LEVELS,
    AcademicProgramme,
    Department,
    PendingRegistration,
    User,
    YEARS_BY_LEVEL,
)
from app.services.email_service import (
    EmailConfigurationError,
    EmailDeliveryError,
    is_email_configured,
)
from app.services.notification_service import notify_faculty_pending_approval
from app.services.rate_limiter import check_rate_limit
from app.services.otp_service import (
    OtpRateLimitError,
    OtpVerificationError,
    cleanup_expired_auth_records,
    consume_reset_token,
    get_resend_cooldown_remaining,
    issue_and_send_otp,
    mask_email,
    validate_reset_token,
    verify_otp,
)
from app.services.validation import (
    is_college_email,
    is_safe_redirect,
    validate_college_email,
    validate_email,
    validate_name,
    validate_password,
)

auth_bp = Blueprint("auth", __name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _client_ip() -> str | None:
    forwarded = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
    return forwarded or request.remote_addr


def _collect_otp_input() -> str:
    """Support either a single hidden/text `otp` input or 6 individual digit boxes."""
    single = request.form.get("otp", "").strip()
    if single:
        return single.replace(" ", "")
    digits = [request.form.get(f"d{i}", "").strip() for i in range(1, 7)]
    return "".join(digits)


@auth_bp.route("/api/programmes")
def programmes_api():
    """Public non-sensitive JSON endpoint for dependent academic dropdowns."""
    level = request.args.get("level", "").strip()
    query = AcademicProgramme.query.options(
        db.joinedload(AcademicProgramme.department)
    ).filter_by(is_active=True)

    if level:
        if level not in ACADEMIC_LEVELS:
            return jsonify({"programmes": [], "years": []}), 400
        query = query.filter_by(academic_level=level)

    rows = query.order_by(AcademicProgramme.programme_name.asc()).all()
    years = list(YEARS_BY_LEVEL.get(level, ())) if level else []
    return jsonify(
        {
            "level": level,
            "years": years,
            "programmes": [p.to_dict() for p in rows],
        }
    )


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("public.dashboard_redirect"))

    allowed_domain = current_app.config.get("ALLOWED_EMAIL_DOMAIN", "sasi.ac.in")
    email_ready = is_email_configured()
    departments = Department.query.filter_by(is_active=True).order_by(Department.department_name).all()
    all_programmes = (
        AcademicProgramme.query.options(db.joinedload(AcademicProgramme.department))
        .filter_by(is_active=True)
        .order_by(AcademicProgramme.academic_level.asc(), AcademicProgramme.programme_name.asc())
        .all()
    )
    form_data = {
        "account_type": "student",
        "full_name": "",
        "email": "",
        "roll_number": "",
        "academic_level": "",
        "academic_programme_id": "",
        "year_of_study": "",
        "section": "",
        "department_id": "",
    }
    errors: dict[str, str] = {}

    if request.method == "POST":
        allowed, retry_after = check_rate_limit(
            f"register:{_client_ip() or 'unknown'}", limit=30, window_seconds=900
        )
        if not allowed:
            flash(f"Too many registration attempts. Please try again in {retry_after} seconds.", "danger")
            return render_template(
                "auth/register.html",
                form_data=form_data,
                errors=errors,
                departments=departments,
                academic_levels=ACADEMIC_LEVELS,
                years_by_level=YEARS_BY_LEVEL,
                all_programmes=[p.to_dict() for p in all_programmes],
                allowed_domain=allowed_domain,
                email_ready=email_ready,
            ), 429

        cleanup_expired_auth_records()

        account_type = request.form.get("account_type", "student").strip().lower()
        if account_type not in ("student", "faculty"):
            account_type = "student"
        target_role = "FACULTY" if account_type == "faculty" else "USER"

        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        roll_number = request.form.get("roll_number", "").strip().upper()
        academic_level = request.form.get("academic_level", "").strip()
        programme_raw = request.form.get("academic_programme_id", "").strip()
        year_of_study = request.form.get("year_of_study", "").strip()
        section = request.form.get("section", "").strip().upper()
        department_raw = request.form.get("department_id", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        form_data = {
            "account_type": account_type,
            "full_name": full_name,
            "email": email,
            "roll_number": roll_number,
            "academic_level": academic_level,
            "academic_programme_id": programme_raw,
            "year_of_study": year_of_study,
            "section": section,
            "department_id": department_raw,
        }

        if err := validate_name(full_name):
            errors["full_name"] = err
        if err := validate_college_email(email, allowed_domain):
            errors["email"] = err
        if err := validate_password(password, confirm_password):
            errors["password"] = err

        department_id = None
        academic_programme_id = None

        if account_type == "student":
            if academic_level not in ACADEMIC_LEVELS:
                errors["academic_level"] = "Please select a valid academic level."

            if not programme_raw.isdigit():
                errors["academic_programme_id"] = "Please select your branch / programme."
            else:
                prog = db.session.get(AcademicProgramme, int(programme_raw))
                if prog is None or not prog.is_active:
                    errors["academic_programme_id"] = "Selected programme is not available."
                elif academic_level in ACADEMIC_LEVELS and prog.academic_level != academic_level:
                    errors["academic_programme_id"] = (
                        f"Selected programme does not belong to {academic_level}."
                    )
                else:
                    academic_programme_id = prog.id
                    department_id = prog.department_id

            valid_years = YEARS_BY_LEVEL.get(academic_level, ())
            if not year_of_study or (valid_years and year_of_study not in valid_years):
                errors["year_of_study"] = "Please select a valid year of study for the chosen level."

            if section and len(section) > 10:
                errors["section"] = "Section must be 10 characters or fewer."

            if not roll_number or len(roll_number) < 4 or len(roll_number) > 30:
                errors["roll_number"] = "Please enter your valid roll number."
        else:
            if not department_raw.isdigit():
                errors["department_id"] = "Please select your department."
            else:
                dept = db.session.get(Department, int(department_raw))
                if dept is None or not dept.is_active:
                    errors["department_id"] = "Selected department is not available."
                else:
                    department_id = dept.department_id

        if not errors:
            existing_user = User.query.filter_by(email=email).first()
            if existing_user is not None:
                if existing_user.email_verified:
                    errors["email"] = "Unable to register with this email address. If you already have an account, please sign in."
                else:
                    errors["email"] = "An account with this email already exists and awaits verification. Use Verify Email or contact the administrator."

        if not errors:
            if not email_ready:
                flash(
                    "Email OTP delivery is not configured on this server yet. "
                    "Please configure RESEND_API_KEY and MAIL_FROM in .env (see docs/email_otp_setup.md) before registering.",
                    "warning",
                )
                return render_template(
                    "auth/register.html",
                    form_data=form_data,
                    errors=errors,
                    departments=departments,
                    academic_levels=ACADEMIC_LEVELS,
                    years_by_level=YEARS_BY_LEVEL,
                    all_programmes=[p.to_dict() for p in all_programmes],
                    allowed_domain=allowed_domain,
                    email_ready=email_ready,
                ), 503

            try:
                issue_and_send_otp(
                    email=email,
                    purpose="REGISTER",
                    request_ip=_client_ip(),
                    recipient_name=full_name,
                )

                now = _utcnow()
                ttl_hours = int(current_app.config.get("PENDING_REGISTRATION_HOURS", 24))
                pending = PendingRegistration.query.filter_by(email=email).first()
                pw_hash = generate_password_hash(password, method="pbkdf2:sha256:600000")
                if pending is None:
                    pending = PendingRegistration(
                        full_name=full_name,
                        email=email,
                        phone=None,
                        roll_number=(roll_number if account_type == "student" else None),
                        password_hash=pw_hash,
                        role=target_role,
                        department_id=department_id,
                        academic_programme_id=academic_programme_id,
                        year_of_study=(year_of_study if account_type == "student" else None),
                        section=(section or None if account_type == "student" else None),
                        created_at=now,
                        expires_at=now + timedelta(hours=ttl_hours),
                    )
                    db.session.add(pending)
                else:
                    pending.full_name = full_name
                    pending.roll_number = (roll_number if account_type == "student" else None)
                    pending.password_hash = pw_hash
                    pending.role = target_role
                    pending.department_id = department_id
                    pending.academic_programme_id = academic_programme_id
                    pending.year_of_study = (year_of_study if account_type == "student" else None)
                    pending.section = (section or None if account_type == "student" else None)
                    pending.created_at = now
                    pending.expires_at = now + timedelta(hours=ttl_hours)
                db.session.commit()

                session["otp_pending_email"] = email
                session["otp_pending_purpose"] = "REGISTER"
                flash(
                    "A 6-digit verification code has been sent to your college email address.",
                    "success",
                )
                return redirect(url_for("auth.verify_email"))

            except OtpRateLimitError as exc:
                flash(str(exc), "warning")
            except EmailConfigurationError as exc:
                flash(str(exc), "warning")
            except EmailDeliveryError as exc:
                flash(str(exc), "danger")
        else:
            flash("Please review the highlighted fields and try again.", "danger")

    return render_template(
        "auth/register.html",
        form_data=form_data,
        errors=errors,
        departments=departments,
        academic_levels=ACADEMIC_LEVELS,
        years_by_level=YEARS_BY_LEVEL,
        all_programmes=[p.to_dict() for p in all_programmes],
        allowed_domain=allowed_domain,
        email_ready=email_ready,
    )


@auth_bp.route("/verify-email", methods=["GET", "POST"])
def verify_email():
    if current_user.is_authenticated:
        return redirect(url_for("public.dashboard_redirect"))

    email = session.get("otp_pending_email", "").strip().lower()
    purpose = session.get("otp_pending_purpose", "")
    if not email or purpose != "REGISTER":
        flash("Please start registration or email verification first.", "warning")
        return redirect(url_for("auth.register"))

    # Confirm either a pending registration or an existing unverified @sasi.ac.in account exists
    pending = PendingRegistration.query.filter_by(email=email).first()
    existing_user = User.query.filter_by(email=email).first()
    if pending is None and (existing_user is None or existing_user.email_verified):
        session.pop("otp_pending_email", None)
        session.pop("otp_pending_purpose", None)
        flash("Your registration session has expired. Please register again.", "warning")
        return redirect(url_for("auth.register"))

    error_msg = None
    if request.method == "POST":
        submitted_otp = _collect_otp_input()
        try:
            verify_otp(email=email, purpose="REGISTER", submitted_otp=submitted_otp)
            now = _utcnow()

            if pending is not None:
                if pending.is_expired:
                    db.session.delete(pending)
                    db.session.commit()
                    session.pop("otp_pending_email", None)
                    session.pop("otp_pending_purpose", None)
                    flash("This registration expired. Please register again.", "warning")
                    return redirect(url_for("auth.register"))

                target_role = pending.role or "USER"
                user = User(
                    full_name=pending.full_name,
                    email=pending.email,
                    phone=pending.phone,
                    roll_number=pending.roll_number,
                    password_hash=pending.password_hash,
                    role=target_role,
                    department_id=pending.department_id,
                    academic_programme_id=pending.academic_programme_id,
                    year_of_study=pending.year_of_study,
                    section=pending.section,
                    is_active=True,
                    is_faculty_approved=(target_role != "FACULTY"),
                    email_verified=True,
                    email_verified_at=now,
                    session_version=1,
                )
                db.session.add(user)
                db.session.delete(pending)
                db.session.commit()
                if target_role == "FACULTY":
                    notify_faculty_pending_approval(user)
                    session.pop("otp_pending_email", None)
                    session.pop("otp_pending_purpose", None)
                    flash(
                        "Your college email is verified! Because this is a Faculty account, an administrator must approve it before you can log in.",
                        "info",
                    )
                    return redirect(url_for("auth.login"))
            elif existing_user is not None:
                existing_user.email_verified = True
                existing_user.email_verified_at = now
                db.session.commit()

            session.pop("otp_pending_email", None)
            session.pop("otp_pending_purpose", None)
            flash(
                "Your college email has been verified. You can now sign in with your email and password.",
                "success",
            )
            return redirect(url_for("auth.login"))

        except OtpVerificationError as exc:
            error_msg = str(exc)

    cooldown = get_resend_cooldown_remaining(email, "REGISTER")
    return render_template(
        "auth/verify_otp.html",
        masked_email=mask_email(email),
        purpose="REGISTER",
        cooldown_remaining=cooldown,
        expiry_minutes=current_app.config.get("OTP_EXPIRY_MINUTES", 5),
        error_msg=error_msg,
        form_action=url_for("auth.verify_email"),
        resend_action=url_for("auth.resend_register_otp"),
        back_url=url_for("auth.register"),
        back_label="Back to registration",
    )


@auth_bp.route("/verify-email/resend", methods=["POST"])
def resend_register_otp():
    email = session.get("otp_pending_email", "").strip().lower()
    purpose = session.get("otp_pending_purpose", "")
    if not email or purpose != "REGISTER":
        flash("No active verification session found.", "warning")
        return redirect(url_for("auth.register"))

    pending = PendingRegistration.query.filter_by(email=email).first()
    existing_user = User.query.filter_by(email=email).first()
    recipient_name = (
        pending.full_name if pending else (existing_user.full_name if existing_user else None)
    )
    if pending is None and (existing_user is None or existing_user.email_verified):
        session.pop("otp_pending_email", None)
        session.pop("otp_pending_purpose", None)
        flash("Verification session expired. Please register again.", "warning")
        return redirect(url_for("auth.register"))

    try:
        issue_and_send_otp(
            email=email,
            purpose="REGISTER",
            request_ip=_client_ip(),
            recipient_name=recipient_name,
        )
        flash("A fresh 6-digit verification code has been sent to your email.", "success")
    except (OtpRateLimitError, EmailConfigurationError) as exc:
        flash(str(exc), "warning")
    except EmailDeliveryError as exc:
        flash(str(exc), "danger")

    return redirect(url_for("auth.verify_email"))


@auth_bp.route("/verify-existing", methods=["GET", "POST"])
def verify_existing():
    """Allow unverified legacy @sasi.ac.in users to request an email verification OTP."""
    if current_user.is_authenticated:
        return redirect(url_for("public.dashboard_redirect"))

    allowed_domain = current_app.config.get("ALLOWED_EMAIL_DOMAIN", "sasi.ac.in")
    email_value = request.args.get("email", "").strip().lower()

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        email_value = email
        if err := validate_college_email(email, allowed_domain):
            flash(err, "danger")
            return render_template("auth/verify_existing.html", email_value=email_value, allowed_domain=allowed_domain)

        if not is_email_configured():
            flash(
                "Email delivery is not configured on this server yet. "
                "Please configure RESEND_API_KEY and MAIL_FROM in .env or ask an administrator to verify your account.",
                "warning",
            )
            return render_template("auth/verify_existing.html", email_value=email_value, allowed_domain=allowed_domain), 503

        user = User.query.filter_by(email=email).first()
        if user is not None and user.is_active and not user.email_verified:
            try:
                issue_and_send_otp(
                    email=email,
                    purpose="REGISTER",
                    request_ip=_client_ip(),
                    recipient_name=user.full_name,
                )
            except OtpRateLimitError as exc:
                flash(str(exc), "warning")
                return render_template("auth/verify_existing.html", email_value=email_value, allowed_domain=allowed_domain)
            except EmailDeliveryError as exc:
                flash(str(exc), "danger")
                return render_template("auth/verify_existing.html", email_value=email_value, allowed_domain=allowed_domain)

            session["otp_pending_email"] = email
            session["otp_pending_purpose"] = "REGISTER"
            flash("If your account requires verification, a 6-digit code has been sent to your email.", "info")
            return redirect(url_for("auth.verify_email"))

        flash("If your account requires verification, a 6-digit code has been sent to your email.", "info")
        return redirect(url_for("auth.login"))

    return render_template("auth/verify_existing.html", email_value=email_value, allowed_domain=allowed_domain)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """Simple login using email + password ONLY (no OTP, role tabs, roll no, or department).

    Automatically routes authenticated users to the Student, Faculty, or Admin
    dashboard based on their account role in MySQL. Academic/profile details
    (roll number, department, branch, year, section) are collected during Sign up
    and managed in Profile.
    """
    if current_user.is_authenticated:
        return redirect(url_for("public.dashboard_redirect"))

    allowed_domain = current_app.config.get("ALLOWED_EMAIL_DOMAIN", "sasi.ac.in")
    form_data = {"email": ""}
    unverified_sasi_email = None

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        remember = request.form.get("remember") == "on"
        form_data = {"email": email}

        allowed, retry_after = check_rate_limit(
            f"login:{_client_ip() or 'unknown'}:{email}", limit=10, window_seconds=300
        )
        if not allowed:
            flash(f"Too many login attempts. Please wait {retry_after} seconds and try again.", "danger")
            return render_template(
                "auth/login.html",
                form_data=form_data,
                allowed_domain=allowed_domain,
            ), 429

        if not email or not password:
            flash("Please enter both your email address and password.", "danger")
            return render_template(
                "auth/login.html",
                form_data=form_data,
                allowed_domain=allowed_domain,
            ), 400

        user = User.query.filter_by(email=email).first()
        if user is None or not user.check_password(password):
            flash("Invalid email address or password.", "danger")
            return render_template(
                "auth/login.html",
                form_data=form_data,
                allowed_domain=allowed_domain,
            ), 401

        if not user.is_active:
            flash("This account has been deactivated. Contact an administrator for assistance.", "danger")
            return render_template(
                "auth/login.html",
                form_data=form_data,
                allowed_domain=allowed_domain,
            ), 403

        if user.is_faculty and not user.is_faculty_approved:
            flash(
                "Your Faculty account is verified and awaiting administrator approval. Please check back once approved.",
                "warning",
            )
            return render_template(
                "auth/login.html",
                form_data=form_data,
                allowed_domain=allowed_domain,
            ), 403

        # Standard USER / FACULTY accounts MUST have a verified email address.
        if not user.is_admin and not user.email_verified:
            if is_college_email(user.email, allowed_domain):
                unverified_sasi_email = user.email
                flash(
                    "Your college email address is not verified yet. Please complete email OTP verification before logging in.",
                    "warning",
                )
            else:
                flash(
                    "This account has not been email-verified yet. Please contact the system administrator.",
                    "warning",
                )
            return render_template(
                "auth/login.html",
                form_data=form_data,
                unverified_sasi_email=unverified_sasi_email,
                allowed_domain=allowed_domain,
            ), 403

        # Regenerate session state cleanly & store session_version for revocation support
        session.clear()
        login_user(user, remember=remember)
        session["session_version"] = user.session_version or 1
        session.permanent = True

        next_page = request.args.get("next")
        if is_safe_redirect(next_page):
            return redirect(next_page)

        flash(f"Welcome back, {user.full_name}.", "success")
        if user.is_admin:
            return redirect(url_for("admin.dashboard"))
        if user.is_faculty:
            return redirect(url_for("faculty.dashboard"))
        return redirect(url_for("user.dashboard"))

    return render_template(
        "auth/login.html",
        form_data=form_data,
        allowed_domain=allowed_domain,
    )


@auth_bp.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if current_user.is_authenticated:
        return redirect(url_for("public.dashboard_redirect"))

    email_ready = is_email_configured()
    allowed_domain = current_app.config.get("ALLOWED_EMAIL_DOMAIN", "sasi.ac.in")
    email_value = ""

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        email_value = email

        if err := validate_email(email):
            flash(err, "danger")
            return render_template(
                "auth/forgot_password.html",
                email_value=email_value,
                email_ready=email_ready,
                allowed_domain=allowed_domain,
            ), 400

        if not email_ready:
            flash(
                "Email delivery is not configured on this server yet. "
                "Please configure RESEND_API_KEY and MAIL_FROM in .env (see docs/email_otp_setup.md) to enable password recovery.",
                "warning",
            )
            return render_template(
                "auth/forgot_password.html",
                email_value=email_value,
                email_ready=email_ready,
                allowed_domain=allowed_domain,
            ), 503

        # Always store session email and redirect to avoid revealing account existence
        user = User.query.filter_by(email=email, is_active=True).first()
        if user is not None:
            try:
                issue_and_send_otp(
                    email=email,
                    purpose="RESET",
                    request_ip=_client_ip(),
                    recipient_name=user.full_name,
                )
            except OtpRateLimitError as exc:
                flash(str(exc), "warning")
                return render_template(
                    "auth/forgot_password.html",
                    email_value=email_value,
                    email_ready=email_ready,
                    allowed_domain=allowed_domain,
                ), 429
            except EmailDeliveryError as exc:
                flash(str(exc), "danger")
                return render_template(
                    "auth/forgot_password.html",
                    email_value=email_value,
                    email_ready=email_ready,
                    allowed_domain=allowed_domain,
                ), 502

        session["reset_email"] = email
        session.pop("reset_token", None)
        flash(
            "If an active account exists for that email address, a 6-digit password reset code has been sent.",
            "info",
        )
        return redirect(url_for("auth.verify_reset_otp"))

    return render_template(
        "auth/forgot_password.html",
        email_value=email_value,
        email_ready=email_ready,
        allowed_domain=allowed_domain,
    )


@auth_bp.route("/forgot-password/verify", methods=["GET", "POST"])
def verify_reset_otp():
    if current_user.is_authenticated:
        return redirect(url_for("public.dashboard_redirect"))

    email = session.get("reset_email", "").strip().lower()
    if not email:
        flash("Please enter your registered email address first.", "warning")
        return redirect(url_for("auth.forgot_password"))

    error_msg = None
    if request.method == "POST":
        submitted_otp = _collect_otp_input()
        try:
            _token_row, raw_reset_token = verify_otp(
                email=email, purpose="RESET", submitted_otp=submitted_otp
            )
            session["reset_token"] = raw_reset_token
            flash("Verification successful. Please create a new password.", "success")
            return redirect(url_for("auth.reset_password"))
        except OtpVerificationError as exc:
            error_msg = str(exc)

    cooldown = get_resend_cooldown_remaining(email, "RESET")
    return render_template(
        "auth/verify_otp.html",
        masked_email=mask_email(email),
        purpose="RESET",
        cooldown_remaining=cooldown,
        expiry_minutes=current_app.config.get("OTP_EXPIRY_MINUTES", 5),
        error_msg=error_msg,
        form_action=url_for("auth.verify_reset_otp"),
        resend_action=url_for("auth.resend_reset_otp"),
        back_url=url_for("auth.forgot_password"),
        back_label="Use a different email",
    )


@auth_bp.route("/forgot-password/resend", methods=["POST"])
def resend_reset_otp():
    email = session.get("reset_email", "").strip().lower()
    if not email:
        flash("Please enter your email address first.", "warning")
        return redirect(url_for("auth.forgot_password"))

    user = User.query.filter_by(email=email, is_active=True).first()
    if user is not None:
        try:
            issue_and_send_otp(
                email=email,
                purpose="RESET",
                request_ip=_client_ip(),
                recipient_name=user.full_name,
            )
        except (OtpRateLimitError, EmailConfigurationError) as exc:
            flash(str(exc), "warning")
            return redirect(url_for("auth.verify_reset_otp"))
        except EmailDeliveryError as exc:
            flash(str(exc), "danger")
            return redirect(url_for("auth.verify_reset_otp"))

    flash("If an active account exists for that email, a fresh 6-digit code has been sent.", "info")
    return redirect(url_for("auth.verify_reset_otp"))


@auth_bp.route("/reset-password", methods=["GET", "POST"])
def reset_password():
    if current_user.is_authenticated:
        return redirect(url_for("public.dashboard_redirect"))

    email = session.get("reset_email", "").strip().lower()
    raw_token = session.get("reset_token", "")
    token_row = validate_reset_token(email, raw_token)
    if token_row is None:
        session.pop("reset_token", None)
        flash("Your password reset session is invalid or has expired. Please start again.", "warning")
        return redirect(url_for("auth.forgot_password"))

    errors: dict[str, str] = {}
    if request.method == "POST":
        new_password = request.form.get("new_password", "")
        confirm_password = request.form.get("confirm_password", "")

        if err := validate_password(new_password, confirm_password):
            errors["new_password"] = err

        if not errors:
            user = User.query.filter_by(email=email, is_active=True).first()
            if user is None:
                consume_reset_token(token_row)
                session.pop("reset_email", None)
                session.pop("reset_token", None)
                flash("Unable to complete password reset. Please try again.", "danger")
                return redirect(url_for("auth.forgot_password"))

            user.set_password(new_password)
            # Increment session_version to immediately invalidate ALL existing sessions!
            user.session_version = (user.session_version or 1) + 1
            consume_reset_token(token_row)

            session.clear()
            flash(
                "Your password has been reset securely. All previous sessions were signed out. Please sign in with your new password.",
                "success",
            )
            return redirect(url_for("auth.login"))

        flash("Please review the highlighted password requirements.", "danger")

    return render_template("auth/reset_password.html", masked_email=mask_email(email), errors=errors)


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    # Clear custom session keys first so Flask-Login's remember-cookie clearing flag is preserved
    session.clear()
    logout_user()
    flash("You have been signed out safely.", "success")
    return redirect(url_for("public.index"))
