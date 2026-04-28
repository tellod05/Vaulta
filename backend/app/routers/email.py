from __future__ import annotations

import json
import re

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.audit import write_audit_log
from app.core.auth import get_current_user
from app.core.ollama import OllamaClient
from app.db.deps import get_db
from app.db.models import SimulatedEmail, User
from app.schemas import EmailDraftOut, EmailSuggestRequest, SimulatedEmailOut

router = APIRouter()


def _draft_from_dict(obj: dict) -> EmailDraftOut:
    if not isinstance(obj, dict):
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Draft JSON was not an object")
    to = str(obj.get("to", "")).strip()
    subject = str(obj.get("subject", "")).strip()
    body = str(obj.get("body", "")).strip()
    if not to or not subject or not body:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Model draft missing to, subject, or body",
        )
    return EmailDraftOut(to=to[:8000], subject=subject[:500], body=body)


@router.post("/email/suggest-draft", response_model=EmailDraftOut)
async def suggest_draft(
    payload: EmailSuggestRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> EmailDraftOut:
    ollama = OllamaClient()
    raw = await ollama.chat(
        messages=[
            {
                "role": "system",
                "content": (
                    "You draft short professional workplace emails. "
                    "Reply with ONLY a single JSON object (no markdown, no code fences) "
                    'with keys exactly: "to", "subject", "body". '
                    "Use example.org or example.com addresses only. "
                    "Keep the body under 120 words."
                ),
            },
            {"role": "user", "content": f"Draft an email for this request:\n{payload.topic}"},
        ],
        options={
            "temperature": 0.2,
            "num_predict": 220,
            "num_ctx": 1024,
        },
        keep_alive="10m",
    )
    m = re.search(r"\{[\s\S]*\}", raw)
    if not m:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Model did not return parseable JSON",
        )
    try:
        obj = json.loads(m.group())
    except json.JSONDecodeError as e:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Invalid JSON from model: {e}",
        ) from e

    draft = _draft_from_dict(obj)

    write_audit_log(
        db=db,
        request=request,
        actor_user_id=user.id,
        action="email.draft.suggest",
        resource_type="email",
        outcome="success",
        metadata={"topic_chars": len(payload.topic)},
    )

    return draft


@router.get("/email/sent", response_model=list[SimulatedEmailOut])
def list_sent_emails(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    limit: int = 100,
) -> list[SimulatedEmailOut]:
    q = db.query(SimulatedEmail).order_by(SimulatedEmail.created_at.desc())
    if user.role.name not in {"admin", "manager", "auditor"}:
        q = q.filter(SimulatedEmail.sender_user_id == user.id)

    rows = q.limit(max(1, min(limit, 200))).all()
    return [
        SimulatedEmailOut(
            id=r.id,
            created_at=r.created_at,
            sender_user_id=r.sender_user_id,
            to_email=r.to_email,
            subject=r.subject,
            body=r.body,
            approval_request_id=r.approval_request_id,
        )
        for r in rows
    ]
