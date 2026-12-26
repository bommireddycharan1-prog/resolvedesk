"""Validation helpers and role-based access control decorators."""

import re
from functools import wraps
from flask import abort, flash, redirect, request, url_for
from flask_login import current_user, logout_user

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
PHONE_RE = re.compile(r"^\+?[0-9\-\s()]{7,20}$")


def validate_email(email: str) -> str | None:
    if not email:
        return "Email address is required."
    if len(email) > 150 or not EMAIL_RE.match(email):
        return "Please enter a valid email address."
    return None


def is_college_email(email: str, allowed_domain: str = "sasi.ac.in") -> bool:
    """Case-insensitive strict domain match rejecting subdomains or lookalikes."""
    cleaned = (email or "").strip().lower()
    if "@" not in cleaned:
        return False
    parts = cleaned.split("@")
    if len(parts) != 2:
        return False
    local, domain = parts
    return bool(local) and domain == allowed_domain.strip().lower().lstrip("@")


def validate_college_email(email: str, allowed_domain: str = "sasi.ac.in") -> str | None:
    """Validate format AND enforce the official institutional email domain."""
    if err := validate_email(email):
        return err
    domain = allowed_domain.strip().lower().lstrip("@")
    if not is_college_email(email, domain):
        return f"Only official @{domain} college email addresses are permitted to register."
    return None


def validate_phone(phone: str, required: bool = True) -> str | None:
    if not phone:
        return "Phone number is required." if required else None
    digits = re.sub(r"\D", "", phone)
    if not PHONE_RE.match(phone) or len(digits) < 7 or len(digits) > 15:
        return "Please enter a valid phone number (7–15 digits)."
    return None


def validate_name(name: str, label: str = "Full name") -> str | None:
    if not name:
        return f"{label} is required."
    if len(name) < 2:
        return f"{label} must be at least 2 characters."
    if len(name) > 120:
        return f"{label} must not exceed 120 characters."
    return None


def validate_password(password: str, confirm: str | None = None) -> str | None:
    if not password:
        return "Password is required."
    if len(password) < 8:
        return "Password must be at least 8 characters long."
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        return "Password must include at least one letter and one number."
    if confirm is not None and password != confirm:
        return "Passwords do not match."
    return None


def user_required(view):
    """Require an active authenticated user (USER or ADMIN)."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated:
            flash("Please sign in to continue.", "warning")
            return redirect(url_for("auth.login", next=request.path))
        if not current_user.is_active:
            logout_user()
            flash("Your account has been deactivated. Please contact an administrator.", "danger")
            return redirect(url_for("auth.login"))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    """Require an active authenticated administrator."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated:
            flash("Administrator sign-in is required to access that page.", "warning")
            return redirect(url_for("auth.login", next=request.path))
        if not current_user.is_active:
            logout_user()
            flash("Your account has been deactivated.", "danger")
            return redirect(url_for("auth.login"))
        if not current_user.is_admin:
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def faculty_required(view):
    """Require an active authenticated faculty member (or admin)."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated:
            flash("Faculty sign-in is required to access that page.", "warning")
            return redirect(url_for("auth.login", next=request.path))
        if not current_user.is_active:
            logout_user()
            flash("Your account has been deactivated.", "danger")
            return redirect(url_for("auth.login"))
        if not (current_user.is_faculty or current_user.is_admin):
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def is_safe_redirect(target: str | None) -> bool:
    """Prevent open redirect attacks by allowing only local relative paths."""
    if not target:
        return False
    return target.startswith("/") and not target.startswith("//") and "\\" not in target
