# User Manual — ResolveDesk Complaint Management System

## 1. For Standard Users

### Creating an Account (`@sasi.ac.in` + Email OTP)
1. Open the homepage and click **Register**.
2. Enter your full name, official **`@sasi.ac.in`** college email address, password (minimum 8 characters, at least one letter and one number), and confirm password.
3. Click **Send Verification Code**. Open your college inbox and copy the 6-digit OTP (valid for **5 minutes**, max **5 attempts**, **60s resend cooldown**).
4. Enter or paste the 6-digit code on the verification screen and click **Verify Code** to activate your account.

### Signing In & Password Recovery
1. Click **Sign in**, enter your registered email and password (**no OTP required for normal login**), and click **Sign in**.
2. If you forget your password, click **Forgot password?**, enter your registered email, verify the 6-digit OTP sent to your inbox, and set a new password. All previously active sessions are signed out automatically.

### Submitting a Complaint
1. Click **Submit Complaint** in the sidebar or **New Complaint** in the top bar.
2. Fill in the **Title**, **Category**, **Priority**, optional **Location / Department**, and a detailed **Description** (minimum 15 characters).
3. Click **Submit Complaint**. A unique reference number (e.g., `CMP-2026-0013`) is generated and displayed immediately.

### Tracking Progress & History
1. Open **My Complaints** to search by reference ID or title, filter by status/category, and sort results.
2. Click **View** on any row to see the visual **Progress Tracker**, ticket details, assigned department/officer, resolution notes (once added), and the complete **Status History** log.
3. Complaints that are still **Pending** can be withdrawn using the **Withdraw Complaint** button if submitted by mistake.

### Managing Your Profile
1. Open **Profile & Security** in the sidebar.
2. Update your full name or phone number and click **Save Changes**.
3. To change your password, enter your current password, choose a strong new password, confirm it, and click **Update Password**.

---

## 2. For Administrators

### Accessing the Admin Portal
Administrators sign in through the standard `/login` page using credentials provisioned securely via `flask create-admin`. Public admin registration is disabled.

### Admin Dashboard
View live totals (`Total`, `Pending`, `Assigned`, `In Progress`, `Resolved`, `High Priority`), category distribution chart, status doughnut chart, monthly submission vs. resolution trend chart, and the latest submissions.

### Managing & Assigning Complaints
1. Open **Complaints** to search by reference ID, title, user name, or email, and filter by status, category, or priority.
2. Click **Open** on a ticket to view the full description, submitter contact info, status history, and assignment history.
3. Under **Assign Complaint**, select a **Department** and/or **Assigned Administrator**, add an optional note, and click **Save Assignment**. Pending tickets automatically transition to `Assigned` and record an audit log entry.

### Updating Status & Resolution
1. Under **Update Status**, select the next valid lifecycle state:
   - `Pending` → `Assigned`, `In Progress`, or `Closed`
   - `Assigned` → `In Progress`, `Resolved`, `Pending`, or `Closed`
   - `In Progress` → `Resolved`, `Assigned`, or `Closed`
   - `Resolved` → `Closed` or `Reopened`
   - `Closed` → `Reopened`
   - `Reopened` → `Assigned`, `In Progress`, `Resolved`, or `Closed`
2. When selecting **Resolved**, enter clear **Resolution Notes** describing the fix.
3. Optionally enter a short **Status note** explaining the transition for the immutable `status_log`.
4. To delete a duplicate/invalid record permanently, click **Delete Record** and confirm in the modal dialog.

### Managing Departments
1. Open **Departments** in the Admin sidebar to view all operational units with staff counts, complaint counts, and active status.
2. Add new departments using the **Add Department** form or activate/deactivate existing ones.

### Managing Users
1. Open **Users** to search registered accounts or filter by role (`USER` / `ADMIN`).
2. Click **View** to inspect a user's contact information, email verification status, and full complaint history.
3. For migrated legacy accounts awaiting verification, use **Verify Email** explicitly after confirming ownership.
4. Use **Deactivate / Activate** to disable or restore login access without deleting historical complaint records.

### Reports & CSV Exports
1. Open **Reports** to review category breakdowns, priority breakdowns, department workloads, average resolution hours, active submitter counts, and high-volume departments (`HAVING COUNT >= 2`).
2. Click **Export All CSV**, **Category CSV**, or **Department CSV** to download spreadsheet-ready reports.
