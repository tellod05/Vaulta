from __future__ import annotations

import base64
import datetime as dt
import json
from email import policy
from email.message import EmailMessage

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, status
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from sqlalchemy.orm import Session

from app.core.audit import write_audit_log
from app.core.auth import get_current_user
from app.core.google import authorized_http, format_google_http_error, get_google_credentials, parse_granted_scope_set
from app.core.recipient_addresses import normalize_recipient_to_header
from app.db.deps import get_db
from app.db.models import ActionRun, ApprovalRequest, GoogleOAuthToken, User

router = APIRouter()

GMAIL_SEND_SCOPE = "https://www.googleapis.com/auth/gmail.send"


def _google_sender_email(creds) -> str:
    """Resolve the Gmail address for the connected account (From must match this user)."""
    with httpx.Client(timeout=15.0) as client:
        r = client.get(
            "https://www.googleapis.com/oauth2/v2/userinfo",
            headers={"Authorization": f"Bearer {creds.token}"},
        )
        r.raise_for_status()
        data = r.json()
    email = (data.get("email") or "").strip()
    if not email:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not resolve Google account email from userinfo",
        )
    return email


def _build_gmail_raw(*, from_email: str, to_email: str, subject: str, body: str) -> str:
    """RFC 2822 message as base64url (no padding), as required by users.messages.send."""
    msg = EmailMessage(policy=policy.SMTP)
    msg["From"] = from_email
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.set_content(body if body else " ", subtype="plain", charset="utf-8")
    raw_bytes = msg.as_bytes()
    # Match Google samples: urlsafe base64 as ASCII; keep padding (differs from some JS snippets that strip '=').
    return base64.urlsafe_b64encode(raw_bytes).decode("ascii")


def _normalize_gmail_payload(payload: dict) -> dict:
    to_raw = str(payload.get("to") or "").strip()
    subject = str(payload.get("subject") or "").strip()
    body = str(payload.get("body") or "").strip()

    if not to_raw or not subject or not body:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="to, subject, body are required")

    try:
        to_header = normalize_recipient_to_header(to_raw)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e

    return {"to": to_header, "subject": subject[:500], "body": body}


def _require_gmail_send_scope(db: Session, *, user_id: int) -> None:
    tok_row = db.query(GoogleOAuthToken).filter(GoogleOAuthToken.user_id == user_id).one_or_none()
    if tok_row:
        granted_set = parse_granted_scope_set(tok_row.scope_json)
        if GMAIL_SEND_SCOPE not in granted_set:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "This Google connection does not include Gmail send permission. "
                    "In the app, disconnect Google under Integrations, then connect again "
                    "(your GCP OAuth client must request the gmail.send scope)."
                ),
            )


def _send_gmail_for_user(db: Session, *, user_id: int, payload: dict) -> dict:
    _require_gmail_send_scope(db, user_id=user_id)
    creds = get_google_credentials(db, user_id=user_id)
    from_email = _google_sender_email(creds)
    http = authorized_http(creds)
    svc = build("gmail", "v1", http=http, cache_discovery=False)

    raw = _build_gmail_raw(
        from_email=from_email,
        to_email=payload["to"],
        subject=payload["subject"],
        body=payload["body"],
    )
    sent = svc.users().messages().send(userId="me", body={"raw": raw}).execute()
    return {"message_id": sent.get("id"), "thread_id": sent.get("threadId"), "from": from_email, "to": payload["to"]}


@router.post("/google/gmail/send")
def send_gmail_now(
    payload: dict,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    action_payload = _normalize_gmail_payload(payload)

    try:
        result = _send_gmail_for_user(db, user_id=user.id, payload=action_payload)
    except HttpError as e:
        err_txt = format_google_http_error(e)
        write_audit_log(
            db=db,
            request=request,
            actor_user_id=user.id,
            action="google.gmail.send",
            resource_type="gmail_message",
            outcome="error",
            metadata={"error": err_txt, "to": action_payload.get("to")},
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Gmail API rejected the send: {err_txt}",
        ) from e

    write_audit_log(
        db=db,
        request=request,
        actor_user_id=user.id,
        action="google.gmail.send",
        resource_type="gmail_message",
        resource_id=str(result.get("message_id") or ""),
        outcome="success",
        metadata={"message_id": result.get("message_id"), "to": action_payload.get("to"), "human_approved": True},
    )
    return {"ok": True, "status": "succeeded", "result": result}


@router.post("/google/gmail/request-send")
def request_gmail_send(
    payload: dict,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """Backward-compatible route: browser confirmation is human approval, so send immediately."""
    action_payload = _normalize_gmail_payload(payload)

    try:
        result = _send_gmail_for_user(db, user_id=user.id, payload=action_payload)
    except HttpError as e:
        err_txt = format_google_http_error(e)
        write_audit_log(
            db=db,
            request=request,
            actor_user_id=user.id,
            action="google.gmail.send",
            resource_type="gmail_message",
            outcome="error",
            metadata={"error": err_txt, "to": action_payload.get("to"), "legacy_route": True},
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Gmail API rejected the send: {err_txt}",
        ) from e

    write_audit_log(
        db=db,
        request=request,
        actor_user_id=user.id,
        action="google.gmail.send",
        resource_type="gmail_message",
        resource_id=str(result.get("message_id") or ""),
        outcome="success",
        metadata={"message_id": result.get("message_id"), "to": action_payload.get("to"), "human_approved": True, "legacy_route": True},
    )
    return {"ok": True, "status": "succeeded", "result": result}


@router.post("/google/gmail/execute-approved/{approval_id}")
def execute_approved_gmail_action(
    approval_id: int,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> dict:
    approval = db.query(ApprovalRequest).filter(ApprovalRequest.id == approval_id).one_or_none()
    if not approval:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Approval request not found")
    if actor.id != approval.requested_by_user_id and actor.role.name not in {"admin", "manager"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the requester or an admin/manager can run this approved Gmail action",
        )
    if approval.status != "approved":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Approval request not approved")
    if approval.action_type != "google.gmail.send":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported action type")

    run = db.query(ActionRun).filter(ActionRun.approval_request_id == approval.id).one_or_none()
    if not run:
        run = ActionRun(approval_request_id=approval.id, action_type=approval.action_type, status="queued")
        db.add(run)
        db.commit()
        db.refresh(run)

    if run.status == "succeeded":
        return {"ok": True, "status": "succeeded", "result": json.loads(run.result_json or "{}")}

    run.status = "running"
    run.started_at = dt.datetime.now(dt.timezone.utc)
    db.commit()

    try:
        payload = json.loads(approval.action_payload_json)
        sent = _send_gmail_for_user(db, user_id=approval.requested_by_user_id, payload=payload)

        run.status = "succeeded"
        run.finished_at = dt.datetime.now(dt.timezone.utc)
        run.result_json = json.dumps({"message_id": sent.get("message_id"), "thread_id": sent.get("thread_id")})
        run.error = None
        db.commit()

        write_audit_log(
            db=db,
            request=request,
            actor_user_id=actor.id,
            action="google.gmail.send",
            resource_type="approval_request",
            resource_id=str(approval.id),
            outcome="success",
            metadata={"message_id": sent.get("message_id"), "to": payload.get("to")},
        )
        return {"ok": True, "status": "succeeded", "result": json.loads(run.result_json)}

    except HTTPException as e:
        run.status = "failed"
        run.finished_at = dt.datetime.now(dt.timezone.utc)
        run.error = str(e.detail) if e.detail is not None else str(e)
        db.commit()
        raise

    except HttpError as e:
        err_txt = format_google_http_error(e)
        run.status = "failed"
        run.finished_at = dt.datetime.now(dt.timezone.utc)
        run.error = err_txt[:2000]
        db.commit()
        write_audit_log(
            db=db,
            request=request,
            actor_user_id=actor.id,
            action="google.gmail.send",
            resource_type="approval_request",
            resource_id=str(approval.id),
            outcome="error",
            metadata={"error": run.error},
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Gmail API rejected the send: {run.error}",
        ) from e

    except Exception as e:
        run.status = "failed"
        run.finished_at = dt.datetime.now(dt.timezone.utc)
        run.error = str(e)
        db.commit()
        write_audit_log(
            db=db,
            request=request,
            actor_user_id=actor.id,
            action="google.gmail.send",
            resource_type="approval_request",
            resource_id=str(approval.id),
            outcome="error",
            metadata={"error": str(e)},
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Gmail send failed: {e!s}",
        ) from e

