"""Reference-data seeding for the official SASI Institute directory.

Contains:
- 11 official academic departments (with codes)
- 24 official academic programmes:
    B.Tech (10, including CIC), MBA (1), M.Tech (4), Ph.D. (5), Diploma (4)
- 8 complaint categories

NO dummy users, dummy faculty, or fake complaints are seeded.
"""

from app.extensions import db
from app.models import AcademicProgramme, Category, Department

# 11 Official Academic Department Directory entries (SASI Institute, Tadepalligudem)
OFFICIAL_SASI_DEPARTMENTS = [
    ("ASH", "Applied Sciences and Humanities", "Mathematics, Physics, Chemistry, and English."),
    ("CE", "Civil Engineering", "Civil Engineering programs and structural labs."),
    ("CSE", "Computer Science and Engineering and Allied Branches", "CSE, CSM, CSD, CIC, M.Tech CSE, Ph.D., and Diploma CSE."),
    ("CST", "Computer Science and Technology", "Computer Science and Technology department."),
    ("ECE", "Electronics and Communication Engineering", "Electronics and Communication Engineering programs."),
    ("EEE", "Electrical and Electronics Engineering", "Electrical and Electronics Engineering programs."),
    ("ECT", "Electronics and Communication Technology", "Electronics and Communication Technology department."),
    ("IT", "Information Technology", "Information Technology programs and labs."),
    ("AIML", "Artificial Intelligence and Machine Learning", "Artificial Intelligence and Machine Learning department."),
    ("ME", "Mechanical Engineering", "Mechanical Engineering programs and workshops."),
    ("MBA", "Master of Business Administration", "Management Studies and postgraduate MBA department."),
]

# 24 Official Academic Programmes (exact count: 10 + 1 + 4 + 5 + 4 = 24)
# Tuple: (programme_code, programme_name, academic_level, duration_years, department_code)
OFFICIAL_SASI_PROGRAMMES = [
    # --- B.Tech Programmes (10) ---
    ("CSE", "Computer Science and Engineering", "B.Tech", 4, "CSE"),
    ("CSM", "Computer Science and Engineering – Artificial Intelligence and Machine Learning", "B.Tech", 4, "CSE"),
    ("CSD", "Computer Science and Engineering – Data Science", "B.Tech", 4, "CSE"),
    ("CIC", "Computer Science and Engineering – Internet of Things and Cyber Security", "B.Tech", 4, "CSE"),
    ("AIM", "Artificial Intelligence and Machine Learning", "B.Tech", 4, "AIML"),
    ("INF", "Information Technology", "B.Tech", 4, "IT"),
    ("ECE", "Electronics and Communication Engineering", "B.Tech", 4, "ECE"),
    ("EEE", "Electrical and Electronics Engineering", "B.Tech", 4, "EEE"),
    ("MEC", "Mechanical Engineering", "B.Tech", 4, "ME"),
    ("CIV", "Civil Engineering", "B.Tech", 4, "CE"),
    # --- MBA Programme (1) ---
    ("MBA", "Master of Business Administration", "MBA", 2, "MBA"),
    # --- M.Tech Programmes (4) ---
    ("JKVLES", "VLSI and Embedded Systems", "M.Tech", 2, "ECE"),
    ("JKCSEG", "Computer Science", "M.Tech", 2, "CSE"),
    ("JKPWEC", "Power Electronics", "M.Tech", 2, "EEE"),
    ("JKCADM", "CAD and CAM", "M.Tech", 2, "ME"),
    # --- Ph.D. Research Programmes (5) ---
    ("PHD-PHY", "Ph.D. – Physics", "Ph.D.", None, "ASH"),
    ("PHD-CSE", "Ph.D. – Computer Science and Engineering", "Ph.D.", None, "CSE"),
    ("PHD-EEE", "Ph.D. – Electrical and Electronics Engineering", "Ph.D.", None, "EEE"),
    ("PHD-ECE", "Ph.D. – Electronics and Communication Engineering", "Ph.D.", None, "ECE"),
    ("PHD-ME", "Ph.D. – Mechanical Engineering", "Ph.D.", None, "ME"),
    # --- Diploma Programmes (4) ---
    ("DECE", "Diploma – Electronics and Communication Engineering", "Diploma", 3, "ECE"),
    ("DEEE", "Diploma – Electrical and Electronics Engineering", "Diploma", 3, "EEE"),
    ("DME", "Diploma – Mechanical Engineering", "Diploma", 3, "ME"),
    ("DCME", "Diploma – Computer Engineering", "Diploma", 3, "CSE"),
]

# Legacy department name mapping so existing department_ids are updated in-place without breaking FKs
_LEGACY_NAME_TO_CODE = {
    "Applied Sciences & Humanities (AS&H)": "ASH",
    "Civil Engineering (CE)": "CE",
    "Computer Science & Engineering (CSE)": "CSE",
    "Computer Science & Technology (CST)": "CST",
    "Electronics & Communication Engineering (ECE)": "ECE",
    "Electrical & Electronics Engineering (EEE)": "EEE",
    "Electronics & Communication Technology (ECT)": "ECT",
    "Information Technology (IT)": "IT",
    "Artificial Intelligence & Machine Learning (AI & ML)": "AIML",
    "Mechanical Engineering (ME)": "ME",
    "Management Studies (MBA)": "MBA",
}

DEFAULT_CATEGORIES = [
    ("Infrastructure", "Classrooms, seating, doors, roofs, walkways, and structural issues."),
    ("Electricity", "Power outages, flickering lights, faulty sockets, fans, and AC."),
    ("Water", "Drinking water supply, leaks, purifier maintenance, and drainage."),
    ("Internet", "Wi-Fi dropouts, slow bandwidth, LAN ports, and login errors."),
    ("Maintenance", "General carpentry, painting, housekeeping, and equipment upkeep."),
    ("Administration", "Documentation, fee receipts, permissions, and office services."),
    ("Academics", "Course scheduling, projectors, laboratory equipment, and exams."),
    ("Other", "Issues that do not fall cleanly into the categories above."),
]


def seed_reference_data() -> dict[str, int]:
    """Idempotently sync the 11 official departments, 24 programmes, and 8 categories."""
    # Step 1: Sync existing legacy department names in-place so foreign keys never break
    for old_name, code in _LEGACY_NAME_TO_CODE.items():
        legacy = Department.query.filter_by(department_name=old_name).first()
        if legacy is not None:
            match_tuple = next((t for t in OFFICIAL_SASI_DEPARTMENTS if t[0] == code), None)
            if match_tuple and Department.query.filter_by(department_name=match_tuple[1]).first() is None:
                legacy.department_code = match_tuple[0]
                legacy.department_name = match_tuple[1]
                legacy.description = match_tuple[2]
    db.session.flush()

    dept_by_code: dict[str, Department] = {}
    created_depts = 0
    for code, name, desc in OFFICIAL_SASI_DEPARTMENTS:
        dept = Department.query.filter_by(department_code=code).first()
        if dept is None:
            dept = Department.query.filter_by(department_name=name).first()
        if dept is None:
            dept = Department(
                department_code=code,
                department_name=name,
                description=desc,
                is_active=True,
            )
            db.session.add(dept)
            db.session.flush()
            created_depts += 1
        else:
            dept.department_code = code
            dept.department_name = name
            dept.description = desc
        dept_by_code[code] = dept
    db.session.flush()

    # Step 2: Seed all 24 official programmes idempotently (unique by programme_code)
    created_progs = 0
    for code, name, level, duration, dept_code in OFFICIAL_SASI_PROGRAMMES:
        dept = dept_by_code[dept_code]
        prog = AcademicProgramme.query.filter_by(programme_code=code).first()
        if prog is None:
            prog = AcademicProgramme(
                department_id=dept.department_id,
                programme_code=code,
                programme_name=name,
                academic_level=level,
                duration_years=duration,
                is_active=True,
            )
            db.session.add(prog)
            created_progs += 1
        else:
            prog.department_id = dept.department_id
            prog.programme_name = name
            prog.academic_level = level
            prog.duration_years = duration

    # Step 3: Seed complaint categories
    created_cats = 0
    for name, desc in DEFAULT_CATEGORIES:
        cat = Category.query.filter_by(category_name=name).first()
        if cat is None:
            cat = Category(
                category_name=name,
                description=desc,
                default_department_id=None,
                is_active=True,
            )
            db.session.add(cat)
            created_cats += 1

    db.session.commit()
    return {
        "departments_created": created_depts,
        "programmes_created": created_progs,
        "categories_created": created_cats,
    }
