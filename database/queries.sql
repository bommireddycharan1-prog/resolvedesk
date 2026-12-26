-- ============================================================================
-- COMPLAINT MANAGEMENT SYSTEM (Project 13 - FSD-1 & DBMS)
-- Mandatory & Analytical SQL Queries Reference (MySQL 8.0+)
-- Database: complaint_management
-- ============================================================================

USE complaint_management;

-- ----------------------------------------------------------------------------
-- 1. INSERT QUERY: Register a new complaint (parameterized example)
-- ----------------------------------------------------------------------------
-- Note: In Flask, values are always passed as bound parameters (:param).
INSERT INTO complaints (
    reference_number, user_id, category_id, department_id,
    title, description, location, priority, status
) VALUES (
    'CMP-2026-0099',
    2,
    (SELECT category_id FROM categories WHERE category_name = 'Internet'),
    (SELECT department_id FROM departments WHERE department_name = 'IT & Network Services'),
    'Intermittent Wi-Fi dropouts in Reading Hall',
    'Wireless network disconnects roughly every 15 minutes during afternoon hours.',
    'Central Library - 2nd Floor',
    'High',
    'Pending'
);

-- ----------------------------------------------------------------------------
-- 2. SELECT QUERY WITH WHERE & ORDER BY: Find unresolved high-priority issues
-- ----------------------------------------------------------------------------
SELECT
    complaint_id,
    reference_number,
    title,
    priority,
    status,
    location,
    created_at
FROM complaints
WHERE status IN ('Pending', 'Assigned', 'In Progress', 'Reopened')
  AND priority IN ('High', 'Urgent')
ORDER BY
    FIELD(priority, 'Urgent', 'High', 'Medium', 'Low'),
    created_at ASC;

-- ----------------------------------------------------------------------------
-- 3. UPDATE QUERY: Transition a complaint to Resolved and record timestamp
-- ----------------------------------------------------------------------------
UPDATE complaints
SET
    status = 'Resolved',
    resolution_notes = 'Replaced defective access point PoE injector and verified stable throughput.',
    resolved_at = NOW(),
    updated_at = NOW()
WHERE reference_number = 'CMP-2026-0099'
  AND status IN ('Assigned', 'In Progress', 'Reopened');

-- ----------------------------------------------------------------------------
-- 4. DELETE QUERY: Remove a test/draft record safely (cascades log & assignments)
-- ----------------------------------------------------------------------------
-- In production, operational records use soft deactivation or Closed status.
DELETE FROM complaints
WHERE reference_number = 'CMP-2026-0099';

-- ----------------------------------------------------------------------------
-- 5. INNER JOIN: Display all complaints with submitter name and category name
-- ----------------------------------------------------------------------------
SELECT
    c.complaint_id,
    c.reference_number,
    c.title,
    u.full_name AS submitted_by,
    u.email AS user_email,
    cat.category_name,
    c.priority,
    c.status,
    c.created_at
FROM complaints c
INNER JOIN users u ON c.user_id = u.user_id
INNER JOIN categories cat ON c.category_id = cat.category_id
ORDER BY c.created_at DESC;

-- ----------------------------------------------------------------------------
-- 6. LEFT JOIN: Display ALL complaints including unassigned ones with dept/admin
-- ----------------------------------------------------------------------------
SELECT
    c.reference_number,
    c.title,
    c.status,
    COALESCE(d.department_name, 'Unassigned') AS department_name,
    COALESCE(a.full_name, 'Unassigned') AS assigned_admin,
    c.updated_at
FROM complaints c
LEFT JOIN departments d ON c.department_id = d.department_id
LEFT JOIN users a ON c.assigned_admin_id = a.user_id
ORDER BY c.updated_at DESC;

-- ----------------------------------------------------------------------------
-- 7. COUNT() & GROUP BY: Count complaints by status
-- ----------------------------------------------------------------------------
SELECT
    status,
    COUNT(*) AS complaint_count
FROM complaints
GROUP BY status
ORDER BY complaint_count DESC;

-- ----------------------------------------------------------------------------
-- 8. COUNT() & LEFT JOIN: Count complaints by category (including 0-count cats)
-- ----------------------------------------------------------------------------
SELECT
    cat.category_name,
    COUNT(c.complaint_id) AS total_complaints,
    SUM(CASE WHEN c.status IN ('Pending', 'Assigned', 'In Progress', 'Reopened') THEN 1 ELSE 0 END) AS active_complaints,
    SUM(CASE WHEN c.status IN ('Resolved', 'Closed') THEN 1 ELSE 0 END) AS completed_complaints
FROM categories cat
LEFT JOIN complaints c ON cat.category_id = c.category_id
GROUP BY cat.category_id, cat.category_name
ORDER BY total_complaints DESC, cat.category_name ASC;

-- ----------------------------------------------------------------------------
-- 9. SUM() & AVG(): Overall resolution metrics and average resolution hours
-- ----------------------------------------------------------------------------
SELECT
    COUNT(*) AS total_complaints,
    SUM(CASE WHEN priority = 'Urgent' THEN 1 ELSE 0 END) AS urgent_count,
    SUM(CASE WHEN priority IN ('High', 'Urgent') THEN 1 ELSE 0 END) AS high_or_urgent_count,
    SUM(CASE WHEN status IN ('Resolved', 'Closed') THEN 1 ELSE 0 END) AS resolved_or_closed_count,
    ROUND(
        AVG(
            CASE
                WHEN resolved_at IS NOT NULL
                THEN TIMESTAMPDIFF(MINUTE, created_at, resolved_at) / 60.0
                ELSE NULL
            END
        ),
        2
    ) AS avg_resolution_hours
FROM complaints;

-- ----------------------------------------------------------------------------
-- 10. HAVING CLAUSE: Find departments handling 2 or more complaints
-- ----------------------------------------------------------------------------
SELECT
    d.department_name,
    COUNT(c.complaint_id) AS assigned_count,
    SUM(CASE WHEN c.status IN ('Resolved', 'Closed') THEN 1 ELSE 0 END) AS resolved_count
FROM departments d
INNER JOIN complaints c ON d.department_id = c.department_id
GROUP BY d.department_id, d.department_name
HAVING COUNT(c.complaint_id) >= 2
ORDER BY assigned_count DESC;

-- ----------------------------------------------------------------------------
-- 11. SUBQUERY (IN): Find users who have submitted at least one complaint
-- ----------------------------------------------------------------------------
SELECT
    u.user_id,
    u.full_name,
    u.email,
    u.phone,
    u.created_at
FROM users u
WHERE u.role = 'USER'
  AND u.user_id IN (SELECT DISTINCT user_id FROM complaints)
ORDER BY u.full_name ASC;

-- ----------------------------------------------------------------------------
-- 12. CORRELATED SUBQUERY: Find complaints taking longer than average to resolve
-- ----------------------------------------------------------------------------
SELECT
    c.reference_number,
    c.title,
    cat.category_name,
    ROUND(TIMESTAMPDIFF(MINUTE, c.created_at, c.resolved_at) / 60.0, 2) AS resolution_hours
FROM complaints c
INNER JOIN categories cat ON c.category_id = cat.category_id
WHERE c.resolved_at IS NOT NULL
  AND TIMESTAMPDIFF(MINUTE, c.created_at, c.resolved_at) > (
      SELECT AVG(TIMESTAMPDIFF(MINUTE, c2.created_at, c2.resolved_at))
      FROM complaints c2
      WHERE c2.resolved_at IS NOT NULL
  )
ORDER BY resolution_hours DESC;

-- ----------------------------------------------------------------------------
-- 13. MULTI-TABLE JOIN: Display complete chronological status history
-- ----------------------------------------------------------------------------
SELECT
    c.reference_number,
    c.title,
    sl.previous_status,
    sl.new_status,
    u.full_name AS changed_by_name,
    u.role AS changed_by_role,
    sl.note,
    sl.changed_at
FROM status_log sl
INNER JOIN complaints c ON sl.complaint_id = c.complaint_id
INNER JOIN users u ON sl.changed_by = u.user_id
WHERE c.reference_number = 'CMP-2026-0001'
ORDER BY sl.changed_at ASC, sl.log_id ASC;

-- ----------------------------------------------------------------------------
-- 14. TIME-SERIES AGGREGATION: Monthly complaint trend (GROUP BY year-month)
-- ----------------------------------------------------------------------------
SELECT
    DATE_FORMAT(created_at, '%Y-%m') AS month_key,
    COUNT(*) AS submitted_count,
    SUM(CASE WHEN status IN ('Resolved', 'Closed') THEN 1 ELSE 0 END) AS resolved_count
FROM complaints
GROUP BY DATE_FORMAT(created_at, '%Y-%m')
ORDER BY month_key ASC;

-- ----------------------------------------------------------------------------
-- 15. DEPARTMENT AVERAGE RESOLUTION TIME: GROUP BY + LEFT JOIN + AVG + HAVING
-- ----------------------------------------------------------------------------
SELECT
    d.department_name,
    COUNT(c.complaint_id) AS total_assigned,
    SUM(CASE WHEN c.status IN ('Resolved', 'Closed') THEN 1 ELSE 0 END) AS completed,
    ROUND(
        AVG(
            CASE
                WHEN c.resolved_at IS NOT NULL
                THEN TIMESTAMPDIFF(MINUTE, c.created_at, c.resolved_at) / 60.0
            END
        ),
        2
    ) AS avg_hours
FROM departments d
LEFT JOIN complaints c ON d.department_id = c.department_id
GROUP BY d.department_id, d.department_name
ORDER BY total_assigned DESC, d.department_name ASC;
