from __future__ import annotations

import datetime as dt

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Role(Base):
    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(50), unique=True, index=True)

    users: Mapped[list["User"]] = relationship(back_populates="role")


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime, default=lambda: dt.datetime.now(dt.timezone.utc)
    )

    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id"))
    role: Mapped["Role"] = relationship(back_populates="users")

    requested_approvals: Mapped[list["ApprovalRequest"]] = relationship(
        back_populates="requester",
        foreign_keys="ApprovalRequest.requested_by_user_id",
    )
    reviewed_approvals: Mapped[list["ApprovalRequest"]] = relationship(
        back_populates="reviewer",
        foreign_keys="ApprovalRequest.reviewed_by_user_id",
    )
    simulated_emails: Mapped[list["SimulatedEmail"]] = relationship(back_populates="sender")
    google_tokens: Mapped["GoogleOAuthToken | None"] = relationship(back_populates="user", uselist=False)
    smart_notes: Mapped[list["SmartNote"]] = relationship(back_populates="user", cascade="all, delete-orphan")


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime, default=lambda: dt.datetime.now(dt.timezone.utc), index=True
    )
    actor_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(100), index=True)
    resource_type: Mapped[str] = mapped_column(String(100), default="system")
    resource_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    outcome: Mapped[str] = mapped_column(String(20), default="success")
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)
    metadata_json: Mapped[str | None] = mapped_column(Text, nullable=True)


class SmartNote(Base):
    __tablename__ = "smart_notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime, default=lambda: dt.datetime.now(dt.timezone.utc), index=True
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime,
        default=lambda: dt.datetime.now(dt.timezone.utc),
        onupdate=lambda: dt.datetime.now(dt.timezone.utc),
        index=True,
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text)

    user: Mapped["User"] = relationship(back_populates="smart_notes")


class ApprovalRequest(Base):
    __tablename__ = "approval_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime, default=lambda: dt.datetime.now(dt.timezone.utc), index=True
    )

    requested_by_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
        index=True,
    )
    reviewed_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"),
        nullable=True,
        index=True,
    )

    action_type: Mapped[str] = mapped_column(String(100), index=True)
    action_payload_json: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)

    requester: Mapped["User"] = relationship(
        back_populates="requested_approvals",
        foreign_keys=[requested_by_user_id],
    )
    reviewer: Mapped["User | None"] = relationship(
        back_populates="reviewed_approvals",
        foreign_keys=[reviewed_by_user_id],
    )


class SimulatedEmail(Base):
    """Recorded when an `email.send` approval is approved (simulated outbox — no real SMTP)."""

    __tablename__ = "simulated_emails"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime, default=lambda: dt.datetime.now(dt.timezone.utc), index=True
    )
    sender_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    to_email: Mapped[str] = mapped_column(Text)
    subject: Mapped[str] = mapped_column(String(500))
    body: Mapped[str] = mapped_column(Text)
    approval_request_id: Mapped[int] = mapped_column(
        ForeignKey("approval_requests.id"),
        unique=True,
        index=True,
    )

    sender: Mapped["User"] = relationship(back_populates="simulated_emails")


class GoogleOAuthState(Base):
    """Short-lived OAuth state for tying callback to a user session."""

    __tablename__ = "google_oauth_states"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=lambda: dt.datetime.now(dt.timezone.utc))
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime, index=True)

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    state: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    redirect_to: Mapped[str | None] = mapped_column(String(500), nullable=True)


class GoogleOAuthToken(Base):
    """Stored per-user Google OAuth tokens for Calendar/Gmail/Sheets."""

    __tablename__ = "google_oauth_tokens"
    __table_args__ = (UniqueConstraint("user_id", name="uq_google_oauth_tokens_user_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=lambda: dt.datetime.now(dt.timezone.utc))
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime, default=lambda: dt.datetime.now(dt.timezone.utc), onupdate=lambda: dt.datetime.now(dt.timezone.utc)
    )

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    user: Mapped["User"] = relationship(back_populates="google_tokens")

    access_token: Mapped[str] = mapped_column(Text)
    refresh_token: Mapped[str | None] = mapped_column(Text, nullable=True)
    token_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    expires_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    scope_json: Mapped[str | None] = mapped_column(Text, nullable=True)


class ActionRun(Base):
    """Execution record for an approved action (Calendar/Gmail/Sheets/etc)."""

    __tablename__ = "action_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=lambda: dt.datetime.now(dt.timezone.utc))

    approval_request_id: Mapped[int] = mapped_column(
        ForeignKey("approval_requests.id"),
        unique=True,
        index=True,
    )
    action_type: Mapped[str] = mapped_column(String(100), index=True)

    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    started_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)

    result_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)