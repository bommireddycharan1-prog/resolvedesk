"""User portal blueprint: dashboard and profile management."""

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user
from app.extensions import db
from app.models import ACADEMIC_LEVELS, AcademicProgramme, Complaint, Department, YEARS_BY_LEVEL
from app.services.complaint_service import get_user_stats
from app.services.validation import user_required, validate_name, validate_password, validate_phone

user_bp = Blueprint("user", __name__, url_prefix="/user")


@user_bp.route("/dashboard")
@user_required
def dashboard():
    if current_user.is_faculty:
        return redirect(url_for("faculty.dashboard"))
    stats = get_user_stats(current_user.user_id)
    recent_complaints = (
        Complaint.query.options(
            db.joinedload(Complaint.category),
            db.joinedload(Complaint.department),
            db.joinedload(Complaint.assigned_admin),
        )
        .filter_by(user_id=current_user.user_id)
        .order_by(Complaint.created_at.desc())
        .limit(6)
        .all()
    )
    return render_template(
        "user/dashboard.html",
        stats=stats,
        recent_complaints=recent_complaints,
    )


@user_bp.route("/profile", methods=["GET", "POST"])
@user_required
def profile():
    errors: dict[str, str] = {}
    action = request.form.get("action", "profile")
    departments = Department.query.filter_by(is_active=True).order_by(Department.department_name).all()
    programmes = (
        AcademicProgramme.query.options(db.joinedload(AcademicProgramme.department))
        .filter_by(is_active=True)
        .order_by(AcademicProgramme.academic_level.asc(), AcademicProgramme.programme_name.asc())
        .all()
    )

    if request.method == "POST":
        if action == "profile":
            full_name = request.form.get("full_name", "").strip()
            phone = request.form.get("phone", "").strip()
            roll_number = request.form.get("roll_number", "").strip().upper()
            academic_level = request.form.get("academic_level", "").strip()
            programme_raw = request.form.get("academic_programme_id", "").strip()
            year_of_study = request.form.get("year_of_study", "").strip()
            section = request.form.get("section", "").strip().upper()
            department_raw = request.form.get("department_id", "").strip()

            if err := validate_name(full_name):
                errors["full_name"] = err
            if err := validate_phone(phone, required=False):
                errors["phone"] = err
            if roll_number and (len(roll_number) < 4 or len(roll_number) > 30):
                errors["roll_number"] = "Roll number must be between 4 and 30 characters."
            if section and len(section) > 10:
                errors["section"] = "Section must be 10 characters or fewer."

            dept_id = current_user.department_id
            prog_id = current_user.academic_programme_id
            new_year = current_user.year_of_study

            if current_user.is_student and (programme_raw or academic_level):
                if academic_level and academic_level not in ACADEMIC_LEVELS:
                    errors["academic_level"] = "Please select a valid academic level."
                if programme_raw:
                    if not programme_raw.isdigit():
                        errors["academic_programme_id"] = "Please select a valid programme."
                    else:
                        prog = db.session.get(AcademicProgramme, int(programme_raw))
                        if prog is None or not prog.is_active:
                            errors["academic_programme_id"] = "Selected programme is not available."
                        elif academic_level and prog.academic_level != academic_level:
                            errors["academic_programme_id"] = (
                                f"Selected programme does not belong to {academic_level}."
                            )
                        else:
                            prog_id = prog.id
                            dept_id = prog.department_id
                            if year_of_study:
                                valid_years = YEARS_BY_LEVEL.get(prog.academic_level, ())
                                if valid_years and year_of_study not in valid_years:
                                    errors["year_of_study"] = "Selected year is invalid for this programme."
                                else:
                                    new_year = year_of_study
            elif department_raw:
                if not department_raw.isdigit():
                    errors["department_id"] = "Please select a valid department."
                else:
                    dept = db.session.get(Department, int(department_raw))
                    if dept is None or not dept.is_active:
                        errors["department_id"] = "Selected department is not available."
                    else:
                        dept_id = dept.department_id

            if not errors:
                current_user.full_name = full_name
                current_user.phone = phone or None
                if current_user.is_student:
                    current_user.roll_number = roll_number or None
                    current_user.academic_programme_id = prog_id
                    current_user.year_of_study = new_year
                    current_user.section = section or None
                current_user.department_id = dept_id
                db.session.commit()
                flash("Your profile details have been updated.", "success")
                return redirect(url_for("user.profile"))
            flash("Please correct the errors in your profile details.", "danger")

        elif action == "password":
            current_password = request.form.get("current_password", "")
            new_password = request.form.get("new_password", "")
            confirm_password = request.form.get("confirm_password", "")

            if not current_user.check_password(current_password):
                errors["current_password"] = "Your current password is incorrect."
            if err := validate_password(new_password, confirm_password):
                errors["new_password"] = err
            elif new_password == current_password:
                errors["new_password"] = "New password must be different from your current password."

            if not errors:
                current_user.set_password(new_password)
                db.session.commit()
                flash("Your password has been updated securely.", "success")
                return redirect(url_for("user.profile"))
            flash("Unable to update password. Please check the errors below.", "danger")

    stats = get_user_stats(current_user.user_id)
    return render_template(
        "user/profile.html",
        errors=errors,
        active_action=action,
        stats=stats,
        departments=departments,
        academic_levels=ACADEMIC_LEVELS,
        years_by_level=YEARS_BY_LEVEL,
        all_programmes=[p.to_dict() for p in programmes],
    )
