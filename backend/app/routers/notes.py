from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.audit import write_audit_log
from app.core.auth import get_current_user
from app.core.ollama import OllamaClient
from app.db.deps import get_db
from app.db.models import SmartNote, User
from app.schemas import (
    SmartNoteAIRequest,
    SmartNoteAIResponse,
    SmartNoteCreateRequest,
    SmartNoteDraftAIRequest,
    SmartNoteOut,
    SmartNoteUpdateRequest,
)


router = APIRouter()

_ACTION_INSTRUCTIONS = {
    "summary": "Summarize this note in 3 concise bullet points.",
    "checklist": "Turn this note into a practical checklist. Use short checkbox-style lines.",
    "tasks": "Extract clear action items. Include owner only if the note names one.",
    "deadlines": "Extract deadlines, dates, and follow-up reminders. If none are present, say that clearly.",
    "priorities": "Suggest priority labels for the work in this note: High, Medium, or Low, with brief reasons.",
}


def _note_to_out(note: SmartNote) -> SmartNoteOut:
    return SmartNoteOut(
        id=note.id,
        created_at=note.created_at,
        updated_at=note.updated_at,
        title=note.title,
        content=note.content,
    )


def _get_owned_note(db: Session, *, note_id: int, user_id: int) -> SmartNote:
    note = db.query(SmartNote).filter(SmartNote.id == note_id, SmartNote.user_id == user_id).one_or_none()
    if not note:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Note not found")
    return note


async def _run_ai_action(*, title: str, content: str, action: str) -> str:
    instruction = _ACTION_INSTRUCTIONS[action]
    note_text = f"Title: {title}\n\nNote:\n{content[:12000]}"

    try:
        result = await OllamaClient().chat(
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a workplace productivity assistant. "
                        "Use only the note content. Be practical, concise, and do not invent dates or facts."
                    ),
                },
                {"role": "user", "content": f"{instruction}\n\n{note_text}"},
            ],
            options={
                "temperature": 0.2,
                "num_ctx": 2048,
                "num_predict": 360,
            },
            keep_alive="10m",
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Local model could not process the note. Is Ollama running? {e!s}",
        ) from e

    return result.strip()


@router.get("/notes", response_model=list[SmartNoteOut])
def list_notes(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[SmartNoteOut]:
    notes = db.query(SmartNote).filter(SmartNote.user_id == user.id).order_by(SmartNote.updated_at.desc()).all()
    return [_note_to_out(note) for note in notes]


@router.post("/notes", response_model=SmartNoteOut)
def create_note(
    payload: SmartNoteCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> SmartNoteOut:
    note = SmartNote(user_id=user.id, title=payload.title.strip(), content=payload.content)
    db.add(note)
    db.commit()
    db.refresh(note)

    write_audit_log(
        db=db,
        request=request,
        actor_user_id=user.id,
        action="notes.create",
        resource_type="smart_note",
        resource_id=str(note.id),
        metadata={"content_chars": len(note.content)},
    )
    return _note_to_out(note)


@router.put("/notes/{note_id}", response_model=SmartNoteOut)
def update_note(
    note_id: int,
    payload: SmartNoteUpdateRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> SmartNoteOut:
    note = _get_owned_note(db, note_id=note_id, user_id=user.id)
    note.title = payload.title.strip()
    note.content = payload.content
    note.updated_at = dt.datetime.now(dt.timezone.utc)
    db.add(note)
    db.commit()
    db.refresh(note)

    write_audit_log(
        db=db,
        request=request,
        actor_user_id=user.id,
        action="notes.update",
        resource_type="smart_note",
        resource_id=str(note.id),
        metadata={"content_chars": len(note.content)},
    )
    return _note_to_out(note)


@router.delete("/notes/{note_id}")
def delete_note(
    note_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    note = _get_owned_note(db, note_id=note_id, user_id=user.id)
    db.delete(note)
    db.commit()

    write_audit_log(
        db=db,
        request=request,
        actor_user_id=user.id,
        action="notes.delete",
        resource_type="smart_note",
        resource_id=str(note_id),
    )
    return {"ok": True}


@router.post("/notes/ai", response_model=SmartNoteAIResponse)
async def run_draft_note_ai_action(
    payload: SmartNoteDraftAIRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> SmartNoteAIResponse:
    result = await _run_ai_action(title=payload.title.strip(), content=payload.content, action=payload.action)

    write_audit_log(
        db=db,
        request=request,
        actor_user_id=user.id,
        action=f"notes.ai.draft.{payload.action}",
        resource_type="smart_note",
        metadata={"content_chars": len(payload.content)},
    )
    return SmartNoteAIResponse(action=payload.action, result=result)


@router.post("/notes/{note_id}/ai", response_model=SmartNoteAIResponse)
async def run_note_ai_action(
    note_id: int,
    payload: SmartNoteAIRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> SmartNoteAIResponse:
    note = _get_owned_note(db, note_id=note_id, user_id=user.id)
    result = await _run_ai_action(title=note.title, content=note.content, action=payload.action)

    write_audit_log(
        db=db,
        request=request,
        actor_user_id=user.id,
        action=f"notes.ai.{payload.action}",
        resource_type="smart_note",
        resource_id=str(note.id),
        metadata={"content_chars": len(note.content)},
    )
    return SmartNoteAIResponse(action=payload.action, result=result)
