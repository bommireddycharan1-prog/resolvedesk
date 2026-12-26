"""Helper for recording immutable administrator audit log entries."""

import logging
from app.extensions import db
from app.models import AdminAuditLog, User

logger = logging.getLogger("complaint_management.audit")


def record_admin_action(
    actor: User | None,
    action: str,
    target_type: str,
    target_label: str,
    details: str | None = None,
) -> None:
    """Persist an admin audit event without breaking the caller if logging fails."""
    try:
        db.session.add(
            AdminAuditLog(
                actor_id=actor.user_id if actor else None,
                actor_name=(actor.full_name if actor else "System")[:120],
                action=action[:80],
                target_type=target_type[:40],
                target_label=target_label[:200],
                details=details[:500] if details else None,
            )
        )
        db.session.commit()
    except Exception as exc:
        db.session.rollback()
        logger.warning("Failed to record admin audit log: %s", type(exc).__name__)
