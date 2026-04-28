from __future__ import annotations

import datetime as dt
import json

from fastapi import APIRouter, Depends, HTTPException, Request, status
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from sqlalchemy.orm import Session

from app.core.audit import write_audit_log
from app.core.auth import get_current_user
from app.core.config import settings
from app.core.google import authorized_http, format_google_http_error, get_google_credentials, missing_exact_https_scopes
from app.db.deps import get_db
from app.db.models import ActionRun, ApprovalRequest, GoogleOAuthToken, User

router = APIRouter()

_CAL_SCOPE = "https://www.googleapis.com/auth/calendar"


def _normalize_calendar_payload(payload: dict) -> dict:
    cal_id = str(payload.get("calendar_id") or "primary").strip()
    summary = str(payload.get("summary") or "").strip()
    description = str(payload.get("description") or "").strip()
    start_iso = str(payload.get("start_iso") or "").strip()
    end_iso = str(payload.get("end_iso") or "").strip()
    attendees = payload.get("attendees") or []

    if not summary or not start_iso or not end_iso:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="summary, start_iso, end_iso are required")
    if attendees and not isinstance(attendees, list):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="attendees must be a list")

    return {
        "calendar_id": cal_id[:255],
        "summary": summary[:500],
        "description": description[:2000],
        "start_iso": start_iso[:64],
        "end_iso": end_iso[:64],
        "attendees": [str(a).strip()[:255] for a in attendees if str(a).strip()],
    }


def _require_calendar_scope(db: Session, *, user_id: int) -> None:
    tok_row = db.query(GoogleOAuthToken).filter(GoogleOAuthToken.user_id == user_id).one_or_none()
    if not tok_row:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Google account not connected")
    missing = missing_exact_https_scopes(tok_row.scope_json, settings.google_scopes_list())
    if _CAL_SCOPE in missing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Your Google token is missing Calendar access the app requires "
                f"(`{_CAL_SCOPE}`). Open Integrations -> Disconnect -> Connect Google again. "
                f"Missing from saved token: {', '.join(missing)}"
            ),
        )


def _create_calendar_event_for_user(db: Session, *, user_id: int, payload: dict) -> dict:
    _require_calendar_scope(db, user_id=user_id)
    creds = get_google_credentials(db, user_id=user_id)
    http = authorized_http(creds)
    svc = build("calendar", "v3", http=http, cache_discovery=False)

    event = {
        "summary": payload.get("summary"),
        "description": payload.get("description") or None,
        "start": {"dateTime": payload.get("start_iso")},
        "end": {"dateTime": payload.get("end_iso")},
    }
    attendees = payload.get("attendees") or []
    if attendees:
        event["attendees"] = [{"email": e} for e in attendees]

    created = (
        svc.events()
        .insert(calendarId=payload.get("calendar_id") or "primary", body=event, sendUpdates="all")
        .execute()
    )
    return {
        "event_id": created.get("id"),
        "htmlLink": created.get("htmlLink"),
        "summary": created.get("summary"),
    }


@router.get("/google/calendar/calendars")
def list_calendars(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[dict]:
    tok_row = db.query(GoogleOAuthToken).filter(GoogleOAuthToken.user_id == user.id).one_or_none()
    if not tok_row:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Google account not connected")
    missing = missing_exact_https_scopes(tok_row.scope_json, settings.google_scopes_list())
    if _CAL_SCOPE in missing:
        return [
            {
                "id": "primary",
                "summary": "Primary calendar",
                "primary": True,
                "scope_note": (
                    "Your saved Google token does not actually include full Calendar access "
                    f"(`{_CAL_SCOPE}`). The app used to match scopes with a substring check, so "
                    "`…/calendar.events` was mistaken for `…/calendar`. "
                    "Disconnect Google → Connect again, accept Calendar, or remove this app under "
                    "Google Account → Security → Third-party access and try again. "
                    f"Missing from token: {', '.join(missing)}"
                ),
            }
        ]

    try:
        creds = get_google_credentials(db, user_id=user.id)
        http = authorized_http(creds)
        svc = build("calendar", "v3", http=http, cache_discovery=False)
        items = svc.calendarList().list(maxResults=50).execute().get("items", [])
        return [{"id": c.get("id"), "summary": c.get("summary"), "primary": bool(c.get("primary"))} for c in items]
    except HttpError as e:
        detail_txt = format_google_http_error(e)
        # calendarList needs Calendar scope; httplib2/google sometimes surface status oddly — key off body.
        if "insufficient" in detail_txt.lower():
            return [
                {
                    "id": "primary",
                    "summary": "Primary calendar",
                    "primary": True,
                    "scope_note": (
                        "Google rejected calendar list with insufficient scopes. "
                        "Disconnect Google on Integrations, connect again, and accept Calendar access "
                        "(`https://www.googleapis.com/auth/calendar`). "
                        "You can still try scheduling on your primary calendar below."
                    ),
                }
            ]
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Google Calendar API error: {detail_txt}",
        ) from e


@router.post("/google/calendar/create-event")
def create_event_now(
    payload: dict,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    action_payload = _normalize_calendar_payload(payload)

    try:
        result = _create_calendar_event_for_user(db, user_id=user.id, payload=action_payload)
    except HttpError as e:
        err_txt = format_google_http_error(e)
        write_audit_log(
            db=db,
            request=request,
            actor_user_id=user.id,
            action="google.calendar.create_event",
            resource_type="google_calendar_event",
            outcome="error",
            metadata={"error": err_txt, "calendar_id": action_payload.get("calendar_id")},
        )
        hint = ""
        if "insufficient" in err_txt.lower():
            hint = (
                " Your Google token is missing Calendar scope. On Integrations: Disconnect, "
                "Connect again, and approve `https://www.googleapis.com/auth/calendar`."
            )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Google Calendar API error: {err_txt}.{hint}",
        ) from e

    write_audit_log(
        db=db,
        request=request,
        actor_user_id=user.id,
        action="google.calendar.create_event",
        resource_type="google_calendar_event",
        resource_id=str(result.get("event_id") or ""),
        outcome="success",
        metadata={"event_id": result.get("event_id"), "calendar_id": action_payload.get("calendar_id"), "human_approved": True},
    )
    return {"ok": True, "status": "succeeded", "result": result}


@router.post("/google/calendar/request-create-event")
def request_create_event(
    payload: dict,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """Backward-compatible route: browser confirmation is human approval, so create immediately."""
    return create_event_now(payload=payload, request=request, db=db, user=user)


@router.post("/google/calendar/execute-approved/{approval_id}")
def execute_approved_calendar_action(
    approval_id: int,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> dict:
    """
    Executes an approved google.calendar.create_event request.
    The requester can run their own human-approved action; admins/managers can still supervise.
    """
    approval = db.query(ApprovalRequest).filter(ApprovalRequest.id == approval_id).one_or_none()
    if not approval:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Approval request not found")
    if actor.id != approval.requested_by_user_id and actor.role.name not in {"admin", "manager"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the requester or an admin/manager can run this approved Calendar action",
        )
    if approval.status != "approved":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Approval request not approved")
    if approval.action_type != "google.calendar.create_event":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported action type")

    run = db.query(ActionRun).filter(ActionRun.approval_request_id == approval.id).one_or_none()
    if not run:
        run = ActionRun(approval_request_id=approval.id, action_type=approval.action_type, status="queued")
        db.add(run)
        db.commit()
        db.refresh(run)

    if run.status == "succeeded":
        return {"ok": True, "status": "succeeded", "result": json.loads(run.result_json or "{}")}

    _require_calendar_scope(db, user_id=approval.requested_by_user_id)

    run.status = "running"
    run.started_at = dt.datetime.now(dt.timezone.utc)
    db.commit()

    try:
        payload = json.loads(approval.action_payload_json)
        created = _create_calendar_event_for_user(db, user_id=approval.requested_by_user_id, payload=payload)

        run.status = "succeeded"
        run.finished_at = dt.datetime.now(dt.timezone.utc)
        run.result_json = json.dumps(
            {
                "event_id": created.get("event_id"),
                "htmlLink": created.get("htmlLink"),
                "summary": created.get("summary"),
            }
        )
        run.error = None
        db.commit()

        write_audit_log(
            db=db,
            request=request,
            actor_user_id=actor.id,
            action="google.calendar.create_event",
            resource_type="approval_request",
            resource_id=str(approval.id),
            outcome="success",
            metadata={"event_id": created.get("event_id")},
        )
        return {"ok": True, "status": "succeeded", "result": json.loads(run.result_json)}

    except HTTPException:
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
            action="google.calendar.create_event",
            resource_type="approval_request",
            resource_id=str(approval.id),
            outcome="error",
            metadata={"error": run.error},
        )
        hint = ""
        if "insufficient" in err_txt.lower():
            hint = (
                " Requester’s Google token is missing Calendar scope. On Integrations: Disconnect, "
                "Connect again, and approve `https://www.googleapis.com/auth/calendar`."
            )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Google Calendar API error: {err_txt}.{hint}",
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
            action="google.calendar.create_event",
            resource_type="approval_request",
            resource_id=str(approval.id),
            outcome="error",
            metadata={"error": str(e)},
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Calendar event failed: {e!s}",
        ) from e

