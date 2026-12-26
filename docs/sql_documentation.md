# SQL Documentation — Complaint Management System

Complete executable MySQL 8.0+ statements are maintained in:

- [`database/schema.sql`](../database/schema.sql) — Database, table definitions, PK/FK constraints, and indexes.
- [`database/sample_data.sql`](../database/sample_data.sql) — Realistic demonstration dataset.
- [`database/queries.sql`](../database/queries.sql) — All 15 mandatory and analytical SQL queries.

## Summary of SQL Concepts Demonstrated

| # | SQL Concept | Query Purpose | Where Used in Application |
|---|-------------|---------------|---------------------------|
| 1 | `INSERT` | Register users, submit complaints, create assignments & status logs | `auth.register`, `complaint_service.create_complaint`, `assign_complaint` |
| 2 | `SELECT` + `WHERE` + `ORDER BY` | Retrieve unresolved high/urgent complaints sorted by priority & age | `complaints.my_complaints`, `admin.complaints` |
| 3 | `UPDATE` | Transition complaint status, save resolution notes, edit profile | `complaint_service.update_complaint_status`, `user.profile` |
| 4 | `DELETE` | Withdraw pending complaint or remove duplicate admin record | `complaints.withdraw`, `admin.remove_complaint` |
| 5 | `INNER JOIN` | Join complaints with submitting user names and category names | `admin.complaints`, `admin.dashboard`, CSV exports |
| 6 | `LEFT JOIN` | Display all complaints including unassigned ones, and 0-count categories | `get_admin_dashboard_stats`, `get_report_analytics` |
| 7 | `COUNT()` | Count complaints per status, per category, and per user | User & Admin KPIs, Reports, `admin.users` |
| 8 | `SUM()` with `CASE` | Count active vs completed vs urgent complaints in a single table scan | `get_user_stats`, `get_admin_dashboard_stats`, `get_report_analytics` |
| 9 | `AVG()` | Calculate average resolution time in hours (`TIMESTAMPDIFF`) | Admin Dashboard & Reports |
| 10 | `GROUP BY` | Aggregate counts by status, category, priority, department, and month | All dashboard charts & report tables |
| 11 | `ORDER BY` | Sort by newest, oldest, updated date, or custom priority rank | All complaint listings & reports |
| 12 | `WHERE` | Filter records by ownership (`user_id`), status, category, priority, search | Ownership enforcement & filter toolbars |
| 13 | `HAVING` | Identify high-volume departments handling 2 or more complaints | `get_report_analytics` ("Busy Departments") |
| 14 | Subquery (`IN`) | Find distinct users who have submitted at least one complaint | `get_report_analytics` ("Active Submitters") |
| 15 | Correlated Subquery | Find resolved complaints taking longer than the overall average | `database/queries.sql` Query #12 |

## Security Against SQL Injection

Every query executed by Flask uses **SQLAlchemy bound parameters** (`:param` / ORM filters). Raw string concatenation or f-strings are **never** used to construct SQL statements with user input.

Example (safe parameterized query from `app/services/complaint_service.py`):

```python
term = f"%{search.strip()}%"
query = query.filter(
    or_(
        Complaint.reference_number.ilike(term),
        Complaint.title.ilike(term),
        Complaint.location.ilike(term),
    )
)
```

## Query Optimization Indexes

- `uq_complaints_reference` — O(log N) lookup by reference number (`CMP-2026-0001`).
- `uq_users_email` — fast login & duplicate registration enforcement.
- `idx_complaints_status_priority` — speeds up admin triage filtering and KPI aggregations.
- `idx_complaints_created_at` — accelerates chronological sorting and monthly trend queries.
- `idx_status_log_complaint_date` — instant timeline loading for complaint details pages.
