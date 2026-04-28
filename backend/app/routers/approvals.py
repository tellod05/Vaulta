from __future__ import annotations

import datetime as dt
import json

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.audit import write_audit_log
from app.core.auth import get_current_user
from app.core.recipient_addresses import normalize_recipient_to_header
from app.db.deps import get_db
from app.db.models import ActionRun, ApprovalRequest, SimulatedEmail, User
from app.schemas import (
    ApprovalCreateRequest,
    ApprovalDecisionRequest,
    ApprovalRequestOut,
)

router = APIRouter()


def _normalize_email_send_payload(raw: dict) -> dict:
    to_raw = str(raw.get("to", "")).strip()
    subject = str(raw.get("subject", "")).strip()
    body = str(raw.get("body", "")).strip()
    if not to_raw or not subject or not body:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="email.send payload must include non-empty to, subject, and body",
        )
    try:
        to_header = normalize_recipient_to_header(to_raw)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    return {"to": to_header, "subject": subject[:500], "body": body}


def _to_out(row: ApprovalRequest) -> ApprovalRequestOut:
    return ApprovalRequestOut(
        id=row.id,
        created_at=row.created_at,
        requested_by_user_id=row.requested_by_user_id,
        reviewed_by_user_id=row.reviewed_by_user_id,
        action_type=row.action_type,
        action_payload_json=row.action_payload_json,
        status=row.status,
        note=row.note,
        reviewed_at=row.reviewed_at,
    )


@router.post("/approvals/request", response_model=ApprovalRequestOut)
def create_approval_request(
    payload: ApprovalCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ApprovalRequestOut:
    action_payload: dict = payload.action_payload
    if payload.action_type == "email.send":
        if not isinstance(action_payload, dict):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="action_payload must be an object")
        action_payload = _normalize_email_send_payload(action_payload)

    row = ApprovalRequest(
        requested_by_user_id=user.id,
        action_type=payload.action_type,
        action_payload_json=json.dumps(action_payload),
        status="pending",
        note=payload.note,
    )
    db.add(row)
    db.commit()
    db.refresh(row)

    write_audit_log(
        db=db,
        request=request,
        actor_user_id=user.id,
        action="approval.request.create",
        resource_type="approval_request",
        resource_id=str(row.id),
        outcome="success",
        metadata={"action_type": row.action_type},
    )

    return _to_out(row)


@router.get("/approvals", response_model=list[ApprovalRequestOut])
def list_approvals(
    status_filter: str | None = None,
    limit: int = 100,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[ApprovalRequestOut]:
    query = db.query(ApprovalRequest)

    if user.role.name not in {"admin", "manager", "auditor"}:
        query = query.filter(ApprovalRequest.requested_by_user_id == user.id)

    if status_filter:
        query = query.filter(ApprovalRequest.status == status_filter)

    rows = (
        query.order_by(ApprovalRequest.created_at.desc())
        .limit(max(1, min(limit, 500)))
        .all()
    )
    return [_to_out(r) for r in rows]


@router.post("/approvals/{approval_id}/approve", response_model=ApprovalRequestOut)
def approve_request(
    approval_id: int,
    payload: ApprovalDecisionRequest,
    request: Request,
    db: Session = Depends(get_db),
    reviewer: User = Depends(get_current_user),
) -> ApprovalRequestOut:
    row = db.query(ApprovalRequest).filter(ApprovalRequest.id == approval_id).one_or_none()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Approval request not found")

    if reviewer.id != row.requested_by_user_id and reviewer.role.name not in {"admin", "manager"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the requester or an admin/manager can approve this request",
        )

    if row.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only pending approval requests can be approved",
        )

    row.status = "approved"
    row.reviewed_by_user_id = reviewer.id
    row.reviewed_at = dt.datetime.now(dt.timezone.utc)
    if payload.note is not None:
        row.note = payload.note

    if row.action_type == "email.send":
        dup = db.query(SimulatedEmail).filter(SimulatedEmail.approval_request_id == row.id).one_or_none()
        if not dup:
            data = _normalize_email_send_payload(json.loads(row.action_payload_json))
            out = SimulatedEmail(
                sender_user_id=row.requested_by_user_id,
                to_email=data["to"],
                subject=data["subject"],
                body=data["body"],
                approval_request_id=row.id,
            )
            db.add(out)

    # Create an action run record for actions that will execute post-approval (Google integrations, etc.)
    needs_run = row.action_type.startswith("google.")
    if needs_run:
        existing = db.query(ActionRun).filter(ActionRun.approval_request_id == row.id).one_or_none()
        if not existing:
            db.add(ActionRun(approval_request_id=row.id, action_type=row.action_type, status="queued"))

    db.commit()
    db.refresh(row)

    write_audit_log(
        db=db,
        request=request,
        actor_user_id=reviewer.id,
        action="approval.request.approve",
        resource_type="approval_request",
        resource_id=str(row.id),
        outcome="success",
        metadata={"action_type": row.action_type},
    )

    if row.action_type == "email.send":
        write_audit_log(
            db=db,
            request=request,
            actor_user_id=reviewer.id,
            action="email.simulated.sent",
            resource_type="simulated_email",
            resource_id=str(row.id),
            outcome="success",
            metadata={"to": json.loads(row.action_payload_json).get("to")},
        )

    return _to_out(row)


@router.post("/approvals/{approval_id}/reject", response_model=ApprovalRequestOut)
def reject_request(
    approval_id: int,
    payload: ApprovalDecisionRequest,
    request: Request,
    db: Session = Depends(get_db),
    reviewer: User = Depends(get_current_user),
) -> ApprovalRequestOut:
    row = db.query(ApprovalRequest).filter(ApprovalRequest.id == approval_id).one_or_none()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Approval request not found")

    if reviewer.id != row.requested_by_user_id and reviewer.role.name not in {"admin", "manager"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the requester or an admin/manager can reject this request",
        )

    if row.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only pending approval requests can be rejected",
        )

    row.status = "rejected"
    row.reviewed_by_user_id = reviewer.id
    row.reviewed_at = dt.datetime.now(dt.timezone.utc)
    if payload.note is not None:
        row.note = payload.note

    db.commit()
    db.refresh(row)

    write_audit_log(
        db=db,
        request=request,
        actor_user_id=reviewer.id,
        action="approval.request.reject",
        resource_type="approval_request",
        resource_id=str(row.id),
        outcome="success",
        metadata={"action_type": row.action_type},
    )

    return _to_out(row)