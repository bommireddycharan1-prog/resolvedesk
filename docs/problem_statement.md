# Problem Statement — Complaint Management System (Project 13)

## 1. Existing Problem

In educational institutions, offices, hostels, and public service campuses, complaints regarding infrastructure, electricity, water supply, internet connectivity, maintenance, administration, and academics are frequently reported through disconnected channels such as paper registers, emails, phone calls, or messaging apps.

This manual approach creates recurring operational problems:

- **Lack of centralized tracking**: Complaints are easily misplaced or forgotten without a unique reference identifier.
- **No visibility for submitters**: Users cannot check whether their issue has been read, assigned, or worked on without repeatedly visiting offices.
- **Unclear ownership**: Departments have no structured queue showing which complaints are assigned, urgent, or overdue.
- **Overwritten or missing history**: Manual registers rarely preserve who changed a status, when it changed, or why a complaint was reopened.
- **No reporting or analytics**: Management cannot accurately measure complaint volume by category, department workload, or average resolution time.

## 2. Why the System is Required

A centralized, database-backed web application enforces accountability across the entire complaint lifecycle. By storing users, complaints, assignments, and chronological status changes in a normalized relational MySQL database, both submitters and administrators operate from a single, auditable source of truth.

## 3. Proposed Solution

**ResolveDesk** is a full-stack Complaint Management System built with **HTML5, CSS3, Vanilla JavaScript, Python Flask, and MySQL**. It provides two distinct, role-protected portals sharing a single normalized database:

- **User Portal**: Registration, login, dashboard overview, complaint submission with unique reference number (`CMP-YYYY-XXXX`), search/filtering, real-time lifecycle progress tracking, and profile/password management.
- **Admin Portal**: Real-time KPI dashboard with Chart.js visualizations, complaint triage, department/staff assignment, controlled lifecycle status transitions, resolution management, user account administration, and SQL-backed reports with CSV export.

## 4. Main Objectives

1. Digitize complaint registration and generate unique tracking reference numbers automatically.
2. Provide transparent end-to-end complaint progress tracking backed by an immutable `status_log` table.
3. Enforce role-based access control so users only view their own records and only administrators manage workflows.
4. Design and implement a normalized MySQL database (up to **3NF**) with proper foreign keys, constraints, and indexes.
5. Demonstrate practical SQL proficiency including CRUD operations, `INNER JOIN`, `LEFT JOIN`, `COUNT()`, `SUM()`, `AVG()`, `GROUP BY`, `HAVING`, and subqueries.
6. Deliver a responsive, clean, accessible interface suited for desktop, tablet, and mobile devices.
