from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.auth import require_roles
from app.db.deps import get_db
from app.db.models import AuditLog, User
from app.schemas import AuditLogOut


router = APIRouter()


@router.get("/audit-logs", response_model=list[AuditLogOut])
def list_audit_logs(
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("admin", "auditor")),
    limit: int = 100,
) -> list[AuditLogOut]:
    rows = (
        db.query(AuditLog)
        .order_by(AuditLog.created_at.desc())
        .limit(max(1, min(limit, 500)))
        .all()
    )
    return [
        AuditLogOut(
            id=r.id,
            created_at=r.created_at,
            actor_user_id=r.actor_user_id,
            action=r.action,
            resource_type=r.resource_type,
            resource_id=r.resource_id,
            outcome=r.outcome,
            metadata_json=r.metadata_json,
        )
        for r in rows
    ]

