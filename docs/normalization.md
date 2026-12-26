# Database Normalization (1NF → 2NF → 3NF)

This document demonstrates how the **Complaint Management System (`complaint_management`)** schema evolves from an unnormalized flat register into **Third Normal Form (3NF)**.

## 1. Unnormalized Form (UNF) — Starting Problem

A naive single-table design stores everything in one spreadsheet-like table:

```
COMPLAINT_FLAT(
  complaint_id, ref_no, user_name, user_email, user_phone,
  category_name, category_desc, department_name, dept_email,
  title, description, priority, current_status,
  assigned_admin_name,
  status_history_list   -- e.g., "Pending@10:00 -> Assigned@12:00 -> Resolved@18:00"
  assignment_history    -- repeating groups!
)
```

Problems in UNF:
- **Update anomaly**: Changing a department's email or a user's phone requires editing every historical row.
- **Insertion anomaly**: Cannot create a new category or department without first submitting a complaint.
- **Deletion anomaly**: Deleting the last complaint in a category erases the category metadata.
- **Non-atomic columns**: `status_history_list` packs multiple events inside a single field.

## 2. First Normal Form (1NF)

**Rule**: Every column must contain atomic (indivisible) values, and there must be no repeating groups.

How our schema satisfies **1NF**:
- Every attribute (`full_name`, `email`, `phone`, `title`, `priority`, `status`, `changed_at`, etc.) stores a single atomic value.
- Repeating status changes are extracted into their own rows in **`status_log`**.
- Repeating assignment/reassignment records are extracted into their own rows in **`assignments`**.
- Every table defines a unique Primary Key (`department_id`, `category_id`, `user_id`, `complaint_id`, `assignment_id`, `log_id`).

## 3. Second Normal Form (2NF)

**Rule**: Must satisfy 1NF, and every non-key attribute must be **fully functionally dependent** on the entire primary key (no partial dependencies on part of a composite key).

How our schema satisfies **2NF**:
- Every single table uses a **single-column surrogate primary key**:
  - `departments(department_id)`
  - `categories(category_id)`
  - `users(user_id)`
  - `complaints(complaint_id)`
  - `assignments(assignment_id)`
  - `status_log(log_id)`
- Because no primary key is composite, **partial dependencies are mathematically impossible** across all six tables. Every non-key attribute depends on the full primary key of its table.

## 4. Third Normal Form (3NF)

**Rule**: Must satisfy 2NF, and no non-key attribute may be **transitively dependent** on the primary key through another non-key attribute ($A \rightarrow B \rightarrow C$).

How our schema eliminates transitive dependencies:

1. **User details separated from `complaints`**:
   - Bad: `complaint_id → user_id → (full_name, email, phone)`
   - Good: `complaints` stores only the FK `user_id`. Name, email, and phone live exclusively in `users`.
2. **Category details separated from `complaints`**:
   - Bad: `complaint_id → category_id → (category_name, description)`
   - Good: `complaints` stores only `category_id`; descriptive fields live exclusively in `categories`.
3. **Department details separated from `users`, `categories`, `complaints`, and `assignments`**:
   - Bad: `complaint_id → department_id → (department_name, contact_email)`
   - Good: `departments` is its own entity. Note that `complaints.department_id` is **not** a transitive dependency on `complaints.category_id`, because administrators may intentionally route or reassign a complaint to a different department than the category's default department (`categories.default_department_id`).
4. **Actor details separated from `status_log` and `assignments`**:
   - Bad: `log_id → changed_by → (full_name, role)`
   - Good: `status_log` stores only `changed_by` FK referencing `users.user_id`.

## 5. Verification Summary

| Table | 1NF (Atomic, no repeats) | 2NF (No partial deps) | 3NF (No transitive deps) |
|-------|--------------------------|-----------------------|--------------------------|
| `departments` | Yes | Yes | Yes |
| `categories` | Yes | Yes | Yes |
| `users` | Yes | Yes | Yes |
| `complaints` | Yes | Yes | Yes |
| `assignments` | Yes | Yes | Yes |
| `status_log` | Yes | Yes | Yes |

Result: All six tables satisfy **3NF**, ensuring minimal redundancy, strong referential integrity, and anomaly-free CRUD operations.
