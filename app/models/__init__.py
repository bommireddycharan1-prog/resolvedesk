"""SQLAlchemy models package for the Complaint Management System."""

from app.models.department import Department
from app.models.academic_programme import AcademicProgramme, ACADEMIC_LEVELS, YEARS_BY_LEVEL
from app.models.category import Category
from app.models.user import User
from app.models.complaint import Complaint, PRIORITIES, STATUSES, ALLOWED_TRANSITIONS
from app.models.assignment import Assignment
from app.models.status_log import StatusLog
from app.models.pending_registration import PendingRegistration
from app.models.email_otp import EmailOtpToken
from app.models.complaint_recipient import ComplaintRecipient
from app.models.complaint_comment import ComplaintComment
from app.models.complaint_call import ComplaintCallSession, ComplaintCallIce
from app.models.notification import Notification
from app.models.push_subscription import PushSubscription
from app.models.admin_audit_log import AdminAuditLog
from app.models.user_ai_setting import UserAiSetting

__all__ = [
    "Department",
    "AcademicProgramme",
    "ACADEMIC_LEVELS",
    "YEARS_BY_LEVEL",
    "Category",
    "User",
    "Complaint",
    "Assignment",
    "StatusLog",
    "PendingRegistration",
    "EmailOtpToken",
    "ComplaintRecipient",
    "ComplaintComment",
    "ComplaintCallSession",
    "ComplaintCallIce",
    "Notification",
    "PushSubscription",
    "AdminAuditLog",
    "UserAiSetting",
    "PRIORITIES",
    "STATUSES",
    "ALLOWED_TRANSITIONS",
]
