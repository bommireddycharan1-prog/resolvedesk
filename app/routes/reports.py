"""Reports and CSV export blueprint for administrators."""

import csv
import io
from flask import Blueprint, Response, render_template, request
from app.extensions import db
from app.models import Complaint, User
from app.services.complaint_service import apply_complaint_filters, get_report_analytics
from app.services.validation import admin_required

reports_bp = Blueprint("reports", __name__, url_prefix="/admin/reports")


@reports_bp.route("/")
@admin_required
def index():
    report = get_report_analytics()
    return render_template("admin/reports.html", report=report)


@reports_bp.route("/export")
@admin_required
def export_csv():
    """Export complaints or summary breakdowns as CSV."""
    export_type = request.args.get("type", "complaints").strip().lower()
    output = io.StringIO()
    writer = csv.writer(output)

    if export_type == "category":
        report = get_report_analytics()
        writer.writerow(["Category", "Total Complaints", "Active", "Resolved / Closed"])
        for row in report["by_category"]:
            writer.writerow([row["category_name"], row["total"], row["active"], row["completed"]])
        filename = "complaints_by_category.csv"

    elif export_type == "department":
        report = get_report_analytics()
        writer.writerow(["Department", "Total Assigned", "Completed", "Avg Resolution Hours"])
        for row in report["by_department"]:
            writer.writerow([
                row["department_name"],
                row["total"],
                row["completed"],
                row["avg_hours"] if row["avg_hours"] is not None else "N/A",
            ])
        filename = "complaints_by_department.csv"

    elif export_type == "programme":
        report = get_report_analytics()
        writer.writerow(["Code", "Programme", "Academic Level", "Department", "Total Complaints", "Completed"])
        for row in report["by_programme"]:
            writer.writerow([
                row["programme_code"],
                row["programme_name"],
                row["academic_level"],
                row["department_code"],
                row["total"],
                row["completed"],
            ])
        filename = "complaints_by_programme.csv"

    else:
        query = Complaint.query.options(
            db.joinedload(Complaint.user).joinedload(User.programme),
            db.joinedload(Complaint.category),
            db.joinedload(Complaint.department),
            db.joinedload(Complaint.assigned_admin),
        )
        query = apply_complaint_filters(
            query,
            search=request.args.get("q", "").strip(),
            status=request.args.get("status", "").strip(),
            category_id=request.args.get("category_id", "").strip(),
            priority=request.args.get("priority", "").strip(),
            department_id=request.args.get("department_id", "").strip(),
            academic_level=request.args.get("academic_level", "").strip(),
            programme_id=request.args.get("programme_id", "").strip(),
            year_of_study=request.args.get("year_of_study", "").strip(),
            sort=request.args.get("sort", "newest").strip(),
            include_user_search=True,
        )
        complaints = query.all()
        writer.writerow([
            "Reference Number",
            "Title",
            "Submitted By",
            "Roll Number",
            "User Email",
            "Academic Level",
            "Programme / Branch",
            "Year",
            "Section",
            "Category",
            "Department",
            "Accepted By",
            "Priority",
            "Status",
            "Location",
            "Submitted At",
            "Resolved At",
            "Closed At",
            "Resolution Hours",
        ])
        for c in complaints:
            if c.is_anonymous:
                submitted_by = "Anonymous Student"
                roll_no = ""
                user_email = ""
                acad_level = ""
                prog_label = ""
                year_val = ""
                section_val = ""
            else:
                prog = c.user.programme if (c.user and c.user.programme) else None
                submitted_by = c.user.full_name if c.user else ""
                roll_no = c.user.roll_number or "" if c.user else ""
                user_email = c.user.email if c.user else ""
                acad_level = prog.academic_level if prog else ""
                prog_label = f"{prog.programme_name} ({prog.programme_code})" if prog else ""
                year_val = c.user.year_of_study or "" if c.user else ""
                section_val = c.user.section or "" if c.user else ""

            writer.writerow([
                c.reference_number,
                c.title,
                submitted_by,
                roll_no,
                user_email,
                acad_level,
                prog_label,
                year_val,
                section_val,
                c.category.category_name if c.category else "",
                c.department.department_name if c.department else "Unassigned",
                c.assigned_admin.full_name if c.assigned_admin else "Unassigned",
                c.priority,
                c.status,
                c.location or "",
                c.created_at.strftime("%Y-%m-%d %H:%M") if c.created_at else "",
                c.resolved_at.strftime("%Y-%m-%d %H:%M") if c.resolved_at else "",
                c.closed_at.strftime("%Y-%m-%d %H:%M") if c.closed_at else "",
                c.resolution_hours if c.resolution_hours is not None else "",
            ])
        filename = "complaints_report.csv"

    return Response(
        output.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
