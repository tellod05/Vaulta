from __future__ import annotations

import datetime as dt
from pydantic import BaseModel, EmailStr, Field


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=3)


class MeResponse(BaseModel):
    id: int
    email: EmailStr
    role: str


class AuditLogOut(BaseModel):
    id: int
    created_at: dt.datetime
    actor_user_id: int | None
    action: str
    resource_type: str
    resource_id: str | None
    outcome: str
    metadata_json: str | None


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


class Citation(BaseModel):
    source: str
    chunk_id: str


class ChatResponse(BaseModel):
    answer: str
    citations: list[Citation] = []


class UploadDocResponse(BaseModel):
    source: str
    stored_path: str
    chunks_indexed: int


class SmartNoteCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(default="", max_length=20000)


class SmartNoteUpdateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(default="", max_length=20000)


class SmartNoteOut(BaseModel):
    id: int
    created_at: dt.datetime
    updated_at: dt.datetime
    title: str
    content: str


class SmartNoteAIRequest(BaseModel):
    action: str = Field(pattern="^(summary|checklist|tasks|deadlines|priorities)$")


class SmartNoteDraftAIRequest(SmartNoteAIRequest):
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(default="", max_length=20000)


class SmartNoteAIResponse(BaseModel):
    action: str
    result: str


class ApprovalCreateRequest(BaseModel):
    action_type: str = Field(min_length=1, max_length=100)
    action_payload: dict
    note: str | None = Field(default=None, max_length=2000)


class ApprovalDecisionRequest(BaseModel):
    note: str | None = Field(default=None, max_length=2000)


class ApprovalRequestOut(BaseModel):
    id: int
    created_at: dt.datetime
    requested_by_user_id: int
    reviewed_by_user_id: int | None
    action_type: str
    action_payload_json: str
    status: str
    note: str | None
    reviewed_at: dt.datetime | None


class EmailSuggestRequest(BaseModel):
    topic: str = Field(min_length=1, max_length=2000)


class EmailDraftOut(BaseModel):
    to: str
    subject: str
    body: str


class SimulatedEmailOut(BaseModel):
    id: int
    created_at: dt.datetime
    sender_user_id: int
    to_email: str
    subject: str
    body: str
    approval_request_id: int