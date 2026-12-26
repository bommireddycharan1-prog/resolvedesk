-- ============================================================================
-- COMPLAINT MANAGEMENT SYSTEM (Project 13 - FSD-1 & DBMS)
-- Realistic Demonstration Sample Data (MySQL 8.0+)
--
-- WARNING: Demo passwords below are strictly for local college demonstration.
--   Admin accounts : admin@resolvedesk.local       / Admin@2026!
--                    rohan.admin@resolvedesk.local / Admin@2026!
--   User accounts  : aarav.sharma@example.edu      / Demo@2026!
--                    meera.iyer@example.edu        / Demo@2026!
--                    karthik.reddy@example.edu     / Demo@2026!
--                    ananya.verma@example.edu      / Demo@2026!
--                    siddharth.menon@example.edu   / Demo@2026!
-- Change or delete all demo credentials before any production deployment.
-- ============================================================================

USE complaint_management;

-- 1. Departments
INSERT INTO departments (department_id, department_name, description, contact_email, is_active) VALUES
(1, 'Facilities & Estate', 'Building repairs, structural work, furniture, and sanitation.', 'facilities@resolvedesk.local', 1),
(2, 'Electrical Maintenance', 'Power supply, lighting, wiring, UPS, and backup generators.', 'electrical@resolvedesk.local', 1),
(3, 'Water & Plumbing', 'Drinking water supply, leakages, pipelines, and restrooms.', 'water@resolvedesk.local', 1),
(4, 'IT & Network Services', 'Wi-Fi, Ethernet, portals, labs, and hardware support.', 'it-support@resolvedesk.local', 1),
(5, 'General Administration', 'ID cards, certificates, billing, notices, and office requests.', 'admin-desk@resolvedesk.local', 1),
(6, 'Academic Affairs', 'Timetables, classroom scheduling, lab allocation, and exam desks.', 'academics@resolvedesk.local', 1);

-- 2. Categories (linked to default departments)
INSERT INTO categories (category_id, category_name, description, default_department_id, is_active) VALUES
(1, 'Infrastructure', 'Classrooms, seating, doors, roofs, walkways, and structural issues.', 1, 1),
(2, 'Electricity', 'Power outages, flickering lights, faulty sockets, and fans/AC.', 2, 1),
(3, 'Water', 'No water supply, leaks, purifier maintenance, and drainage.', 3, 1),
(4, 'Internet', 'Wi-Fi dropouts, slow bandwidth, LAN ports, and login errors.', 4, 1),
(5, 'Maintenance', 'General carpentry, painting, housekeeping, and equipment upkeep.', 1, 1),
(6, 'Administration', 'Documentation, fee receipts, permissions, and office services.', 5, 1),
(7, 'Academics', 'Course scheduling, projectors, laboratory equipment, and exams.', 6, 1),
(8, 'Other', 'Issues that do not fall cleanly into the categories above.', 5, 1);

-- 3. Users (salted PBKDF2-SHA256 hashes generated via Werkzeug)
INSERT INTO users (user_id, full_name, email, phone, password_hash, role, department_id, is_active) VALUES
(1, 'Priya Nair', 'admin@resolvedesk.local', '9845011223',
 'pbkdf2:sha256:600000$SsyjBEnFynGfjSih$6925c3fc419df63ac01cf0da432eebfe21fddae98c474d364fc31389f05a12ae',
 'ADMIN', 5, 1),
(2, 'Rohan Kulkarni', 'rohan.admin@resolvedesk.local', '9845022334',
 'pbkdf2:sha256:600000$SsyjBEnFynGfjSih$6925c3fc419df63ac01cf0da432eebfe21fddae98c474d364fc31389f05a12ae',
 'ADMIN', 4, 1),
(3, 'Aarav Sharma', 'aarav.sharma@example.edu', '9820112233',
 'pbkdf2:sha256:600000$z1F41T6oc7q2ugRM$03fef6d94e91fc3938b65c12bfc01fc19226a965aeab04a8b9c38f6fe43014c2',
 'USER', NULL, 1),
(4, 'Meera Iyer', 'meera.iyer@example.edu', '9820445566',
 'pbkdf2:sha256:600000$z1F41T6oc7q2ugRM$03fef6d94e91fc3938b65c12bfc01fc19226a965aeab04a8b9c38f6fe43014c2',
 'USER', NULL, 1),
(5, 'Karthik Reddy', 'karthik.reddy@example.edu', '9820778899',
 'pbkdf2:sha256:600000$z1F41T6oc7q2ugRM$03fef6d94e91fc3938b65c12bfc01fc19226a965aeab04a8b9c38f6fe43014c2',
 'USER', NULL, 1),
(6, 'Ananya Verma', 'ananya.verma@example.edu', '9820334455',
 'pbkdf2:sha256:600000$z1F41T6oc7q2ugRM$03fef6d94e91fc3938b65c12bfc01fc19226a965aeab04a8b9c38f6fe43014c2',
 'USER', NULL, 1),
(7, 'Siddharth Menon', 'siddharth.menon@example.edu', '9820667788',
 'pbkdf2:sha256:600000$z1F41T6oc7q2ugRM$03fef6d94e91fc3938b65c12bfc01fc19226a965aeab04a8b9c38f6fe43014c2',
 'USER', NULL, 1);

-- 4. Complaints (spanning all categories, priorities, and statuses)
INSERT INTO complaints (
    complaint_id, reference_number, user_id, category_id, department_id, assigned_admin_id,
    title, description, location, priority, status, resolution_notes,
    created_at, updated_at, resolved_at, closed_at
) VALUES
(1, 'CMP-2026-0001', 3, 4, 4, 2,
 'Frequent Wi-Fi disconnections in library reading hall',
 'The campus wireless network disconnects every 15 minutes near the north wing study tables, interrupting online assessments.',
 'Central Library - 2nd Floor Reading Hall', 'High', 'Closed',
 'Replaced failing PoE injector on AP-LIB-04 and balanced 5GHz channel interference.',
 DATE_SUB(NOW(), INTERVAL 42 DAY), DATE_SUB(NOW(), INTERVAL 40 DAY),
 DATE_SUB(NOW(), INTERVAL 990 HOUR), DATE_SUB(NOW(), INTERVAL 972 HOUR)),

(2, 'CMP-2026-0002', 4, 2, 2, 1,
 'Main circuit breaker tripping during lab sessions',
 'Power cuts out whenever more than six oscilloscopes are switched on simultaneously in the electronics laboratory.',
 'Science Block - Room 304', 'Urgent', 'Resolved',
 'Upgraded overloaded sub-panel MCB to 63A and redistributed workbench load across two phases.',
 DATE_SUB(NOW(), INTERVAL 31 DAY), DATE_SUB(NOW(), INTERVAL 30 DAY),
 DATE_SUB(NOW(), INTERVAL 735 HOUR), NULL),

(3, 'CMP-2026-0003', 5, 3, 3, 1,
 'Continuous water leakage under drinking water cooler',
 'The inlet valve behind the water cooler has been dripping continuously since Tuesday, creating a slippery walkway.',
 'Hostel Block B - Ground Floor Corridor', 'High', 'In Progress', NULL,
 DATE_SUB(NOW(), INTERVAL 14 DAY), DATE_SUB(NOW(), INTERVAL 13 DAY), NULL, NULL),

(4, 'CMP-2026-0004', 6, 1, 1, 1,
 'Three broken foldable seats in balcony section',
 'Seats D-12, D-13, and D-14 have loose hinges and pose a safety hazard during department seminars.',
 'Main Auditorium - Balcony Row D', 'Medium', 'Assigned', NULL,
 DATE_SUB(NOW(), INTERVAL 9 DAY), DATE_SUB(NOW(), INTERVAL 8 DAY), NULL, NULL),

(5, 'CMP-2026-0005', 7, 7, 6, 2,
 'Ceiling projector HDMI port fails to detect laptops',
 'Presenters cannot connect via the lectern HDMI cable; the display shows No Signal across multiple laptops.',
 'Engineering Block - Seminar Hall 2', 'Medium', 'Pending', NULL,
 DATE_SUB(NOW(), INTERVAL 2 DAY), DATE_SUB(NOW(), INTERVAL 2 DAY), NULL, NULL),

(6, 'CMP-2026-0006', 3, 6, 5, 1,
 'Delay in issuing updated bonafide certificate',
 'Requested a corrected bonafide certificate for scholarship verification over a week ago with no status update.',
 'Academic Office - Counter 3', 'Low', 'Closed',
 'Signed certificate issued and verified for pickup at Counter 3.',
 DATE_SUB(NOW(), INTERVAL 55 DAY), DATE_SUB(NOW(), INTERVAL 52 DAY),
 DATE_SUB(NOW(), INTERVAL 1272 HOUR), DATE_SUB(NOW(), INTERVAL 1248 HOUR)),

(7, 'CMP-2026-0007', 4, 5, 1, 1,
 'Air conditioning unit emitting loud rattling noise',
 'Although serviced last week, the rear split AC unit started vibrating loudly again during afternoon batches.',
 'Computer Center - Lab 1', 'Medium', 'Reopened',
 'Initial blower alignment done; reopened after vibration returned.',
 DATE_SUB(NOW(), INTERVAL 19 DAY), DATE_SUB(NOW(), INTERVAL 16 DAY),
 DATE_SUB(NOW(), INTERVAL 432 HOUR), NULL),

(8, 'CMP-2026-0008', 5, 4, 4, 2,
 'All Ethernet ports dead on row C workstations',
 'Ten desktop machines in row C show No Network Access, blocking practical lab assignments.',
 'CS Department - Network Lab 4', 'Urgent', 'In Progress', NULL,
 DATE_SUB(NOW(), INTERVAL 4 DAY), DATE_SUB(NOW(), INTERVAL 3 DAY), NULL, NULL),

(9, 'CMP-2026-0009', 6, 2, 2, NULL,
 'Two pathway streetlights not turning on after dusk',
 'Poles 7 and 8 near the bicycle stand remain dark after 6:30 PM.',
 'Parking Lot - East Walkway', 'Low', 'Pending', NULL,
 DATE_SUB(NOW(), INTERVAL 1 DAY), DATE_SUB(NOW(), INTERVAL 1 DAY), NULL, NULL),

(10, 'CMP-2026-0010', 7, 3, 3, 1,
 'Low water pressure in wash basin taps',
 'Water flow drops to a trickle during lunch hours making handwashing inconvenient.',
 'Canteen Annex - Wash Basin Area', 'Medium', 'Resolved',
 'Cleared sediment filter and adjusted overhead tank gate valve.',
 DATE_SUB(NOW(), INTERVAL 24 DAY), DATE_SUB(NOW(), INTERVAL 23 DAY),
 DATE_SUB(NOW(), INTERVAL 562 HOUR), NULL),

(11, 'CMP-2026-0011', 3, 5, 1, 1,
 'Peeling paint and damp patch near first-floor landing',
 'Minor wall seepage noticed beside the stairwell window frame after recent rain.',
 'Arts Wing - Stairwell B', 'Low', 'Assigned', NULL,
 DATE_SUB(NOW(), INTERVAL 11 DAY), DATE_SUB(NOW(), INTERVAL 10 DAY), NULL, NULL),

(12, 'CMP-2026-0012', 4, 8, 5, 1,
 'Missing signage for wheelchair-accessible ramp',
 'First-time visitors struggle to locate the accessible entrance ramp on the south side.',
 'Main Gate - Visitor Check-in Desk', 'High', 'Resolved',
 'Installed high-contrast directional signage at the main gate and south walkway.',
 DATE_SUB(NOW(), INTERVAL 37 DAY), DATE_SUB(NOW(), INTERVAL 35 DAY),
 DATE_SUB(NOW(), INTERVAL 856 HOUR), NULL);

-- 5. Assignment history
INSERT INTO assignments (complaint_id, assigned_to, department_id, assigned_by, assignment_note, assigned_at) VALUES
(1, 2, 4, 1, 'Routed to IT & Network Services for access point inspection.', DATE_SUB(NOW(), INTERVAL 1006 HOUR)),
(2, 1, 2, 1, 'Urgent electrical safety escalation.', DATE_SUB(NOW(), INTERVAL 742 HOUR)),
(3, 1, 3, 1, 'Plumbing technician requested to inspect inlet valve.', DATE_SUB(NOW(), INTERVAL 334 HOUR)),
(4, 1, 1, 1, 'Scheduled with carpentry crew.', DATE_SUB(NOW(), INTERVAL 214 HOUR)),
(6, 1, 5, 1, 'Forwarded to Counter 3 supervisor.', DATE_SUB(NOW(), INTERVAL 1318 HOUR)),
(7, 1, 1, 1, 'HVAC vendor check required.', DATE_SUB(NOW(), INTERVAL 454 HOUR)),
(8, 2, 4, 1, 'Inspect switch port uplink on rack B.', DATE_SUB(NOW(), INTERVAL 94 HOUR)),
(10, 1, 3, 1, 'Check overhead tank supply line.', DATE_SUB(NOW(), INTERVAL 574 HOUR)),
(11, 1, 1, 1, 'Include in next stairwell maintenance cycle.', DATE_SUB(NOW(), INTERVAL 262 HOUR)),
(12, 1, 5, 1, 'Coordinate signage installation with facilities.', DATE_SUB(NOW(), INTERVAL 886 HOUR));

-- 6. Immutable status_log history
INSERT INTO status_log (complaint_id, changed_by, previous_status, new_status, note, changed_at) VALUES
(1, 3, NULL, 'Pending', 'Complaint submitted by user.', DATE_SUB(NOW(), INTERVAL 42 DAY)),
(1, 1, 'Pending', 'Assigned', 'Assigned to Rohan Kulkarni (IT & Network Services).', DATE_SUB(NOW(), INTERVAL 1006 HOUR)),
(1, 2, 'Assigned', 'In Progress', 'Inspection started on AP-LIB-04.', DATE_SUB(NOW(), INTERVAL 1003 HOUR)),
(1, 2, 'In Progress', 'Resolved', 'Replaced failing PoE injector and rebalanced channels.', DATE_SUB(NOW(), INTERVAL 990 HOUR)),
(1, 1, 'Resolved', 'Closed', 'Verified stable connectivity and closed ticket.', DATE_SUB(NOW(), INTERVAL 972 HOUR)),

(2, 4, NULL, 'Pending', 'Complaint submitted by user.', DATE_SUB(NOW(), INTERVAL 31 DAY)),
(2, 1, 'Pending', 'Assigned', 'Assigned to Priya Nair (Electrical Maintenance).', DATE_SUB(NOW(), INTERVAL 742 HOUR)),
(2, 1, 'Assigned', 'In Progress', 'Electrician testing sub-panel load distribution.', DATE_SUB(NOW(), INTERVAL 739 HOUR)),
(2, 1, 'In Progress', 'Resolved', 'Upgraded overloaded MCB to 63A.', DATE_SUB(NOW(), INTERVAL 735 HOUR)),

(3, 5, NULL, 'Pending', 'Complaint submitted by user.', DATE_SUB(NOW(), INTERVAL 14 DAY)),
(3, 1, 'Pending', 'Assigned', 'Assigned to Priya Nair (Water & Plumbing).', DATE_SUB(NOW(), INTERVAL 334 HOUR)),
(3, 1, 'Assigned', 'In Progress', 'Valve replacement underway.', DATE_SUB(NOW(), INTERVAL 330 HOUR)),

(4, 6, NULL, 'Pending', 'Complaint submitted by user.', DATE_SUB(NOW(), INTERVAL 9 DAY)),
(4, 1, 'Pending', 'Assigned', 'Assigned to Facilities & Estate.', DATE_SUB(NOW(), INTERVAL 214 HOUR)),

(5, 7, NULL, 'Pending', 'Complaint submitted by user.', DATE_SUB(NOW(), INTERVAL 2 DAY)),

(6, 3, NULL, 'Pending', 'Complaint submitted by user.', DATE_SUB(NOW(), INTERVAL 55 DAY)),
(6, 1, 'Pending', 'Assigned', 'Assigned to General Administration.', DATE_SUB(NOW(), INTERVAL 1318 HOUR)),
(6, 1, 'Assigned', 'In Progress', 'Certificate verified and queued for signature.', DATE_SUB(NOW(), INTERVAL 1312 HOUR)),
(6, 1, 'In Progress', 'Resolved', 'Signed certificate ready at Counter 3.', DATE_SUB(NOW(), INTERVAL 1272 HOUR)),
(6, 1, 'Resolved', 'Closed', 'Picked up by student.', DATE_SUB(NOW(), INTERVAL 1248 HOUR)),

(7, 4, NULL, 'Pending', 'Complaint submitted by user.', DATE_SUB(NOW(), INTERVAL 19 DAY)),
(7, 1, 'Pending', 'Assigned', 'Assigned to Facilities & Estate.', DATE_SUB(NOW(), INTERVAL 454 HOUR)),
(7, 1, 'Assigned', 'In Progress', 'Technician aligning blower assembly.', DATE_SUB(NOW(), INTERVAL 450 HOUR)),
(7, 1, 'In Progress', 'Resolved', 'Initial blower alignment done.', DATE_SUB(NOW(), INTERVAL 432 HOUR)),
(7, 1, 'Resolved', 'Reopened', 'Vibration recurred after two days; queued for vendor follow-up.', DATE_SUB(NOW(), INTERVAL 384 HOUR)),

(8, 5, NULL, 'Pending', 'Complaint submitted by user.', DATE_SUB(NOW(), INTERVAL 4 DAY)),
(8, 1, 'Pending', 'Assigned', 'Assigned to Rohan Kulkarni (IT & Network Services).', DATE_SUB(NOW(), INTERVAL 94 HOUR)),
(8, 2, 'Assigned', 'In Progress', 'Testing patch panel connections on row C.', DATE_SUB(NOW(), INTERVAL 90 HOUR)),

(9, 6, NULL, 'Pending', 'Complaint submitted by user.', DATE_SUB(NOW(), INTERVAL 1 DAY)),

(10, 7, NULL, 'Pending', 'Complaint submitted by user.', DATE_SUB(NOW(), INTERVAL 24 DAY)),
(10, 1, 'Pending', 'Assigned', 'Assigned to Water & Plumbing.', DATE_SUB(NOW(), INTERVAL 574 HOUR)),
(10, 1, 'Assigned', 'In Progress', 'Clearing sediment filter.', DATE_SUB(NOW(), INTERVAL 570 HOUR)),
(10, 1, 'In Progress', 'Resolved', 'Cleared sediment filter and adjusted gate valve.', DATE_SUB(NOW(), INTERVAL 562 HOUR)),

(11, 3, NULL, 'Pending', 'Complaint submitted by user.', DATE_SUB(NOW(), INTERVAL 11 DAY)),
(11, 1, 'Pending', 'Assigned', 'Assigned to Facilities & Estate.', DATE_SUB(NOW(), INTERVAL 262 HOUR)),

(12, 4, NULL, 'Pending', 'Complaint submitted by user.', DATE_SUB(NOW(), INTERVAL 37 DAY)),
(12, 1, 'Pending', 'Assigned', 'Assigned to General Administration.', DATE_SUB(NOW(), INTERVAL 886 HOUR)),
(12, 1, 'Assigned', 'In Progress', 'Signage printed and mounted on south walkway.', DATE_SUB(NOW(), INTERVAL 880 HOUR)),
(12, 1, 'In Progress', 'Resolved', 'Installed high-contrast directional signage.', DATE_SUB(NOW(), INTERVAL 856 HOUR));
