"""SQLAlchemy 2.0 ORM models for the schema in PLAN.md §5.4.

Enum-like columns use a plain ``String`` plus a ``CHECK`` constraint rather
than a native Postgres ``ENUM`` type, so adding a new status/kind later is a
single-column migration instead of an ``ALTER TYPE``.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Every timestamp column is explicitly `DateTime(timezone=True)` (Postgres
# `timestamptz`): the turn-lease comparisons (persistence/repositories.py)
# bind an aware `datetime.now(timezone.utc)`, and only `timestamptz` compares
# that correctly - SQLAlchemy's bare default for `datetime` is naive.


class Base(DeclarativeBase):
    pass


def _nullable_jsonb() -> JSONB:
    """A JSONB type that binds Python ``None`` to a real SQL NULL, not the
    JSON value ``null`` (SQLAlchemy's own default - see the columns below).
    ``JSON.__init__`` ships with no type annotations at all, so mypy flags
    this call as untyped regardless of this project's non-strict default;
    that is a third-party annotation gap, like the openpyxl one documented
    in README "Troubleshooting", not a defect in this call."""
    return JSONB(none_as_null=True)  # type: ignore[no-untyped-call]


CONVERSATION_STATUSES = ("active", "waiting_for_rep", "closed")
MESSAGE_ROLES = ("user", "assistant", "tool", "event")
REP_QUESTION_KINDS = (
    "participation_amount",
    "vehicle_identification",
    "profile_consistency",
    "free_text",
)
REP_QUESTION_STATUSES = ("open", "answered", "cancelled")


class Conversation(Base):
    """PER-01: profile + scenario state, as validated JSON (``app.api.state_schemas``)."""

    __tablename__ = "conversations"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    status: Mapped[str] = mapped_column(default="active")
    state: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    # Q2: the employee number. Write-only for the employee; never part of the
    # LLM view; shown to the rep only for the kinds that need it (UIR-05).
    rep_contact: Mapped[dict[str, Any] | None] = mapped_column(_nullable_jsonb(), nullable=True)
    # PER-05: optimistic lock on the state, independent of the turn lease below.
    state_version: Mapped[int] = mapped_column(default=0, nullable=False)
    pending_continuation: Mapped[bool] = mapped_column(default=False, nullable=False)
    continuation_attempts: Mapped[int] = mapped_column(default=0, nullable=False)
    turn_lease_token: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    turn_lease_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "status in " + str(CONVERSATION_STATUSES), name="ck_conversations_status"
        ),
    )


class Message(Base):
    """PER-01: the conversation transcript, including tool calls and system events."""

    __tablename__ = "messages"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False
    )
    seq: Mapped[int] = mapped_column(nullable=False)
    role: Mapped[str] = mapped_column(nullable=False)
    content: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    # Set on the one follow-up message that answers a rep question (AGENT-07,
    # PER-05). The UNIQUE index below guarantees at most one such message per
    # question even under concurrent retries.
    continuation_for: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rep_questions.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint("role in " + str(MESSAGE_ROLES), name="ck_messages_role"),
        Index("ix_messages_conversation_seq", "conversation_id", "seq", unique=True),
        Index(
            "ix_messages_continuation_for_unique",
            "continuation_for",
            unique=True,
            postgresql_where="continuation_for is not null",
        ),
    )


class RepQuestion(Base):
    """PER-02: an escalation to the representative (UIR-01/02)."""

    __tablename__ = "rep_questions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(nullable=False)
    # Which scenario and field the answer fills, e.g. {"scenario": "today",
    # "field": "vehicle"}. NULL only for free_text (nothing to fill). Both
    # CHECK constraints below depend on a Python None becoming a real SQL
    # NULL (see ``_nullable_jsonb``).
    target: Mapped[dict[str, Any] | None] = mapped_column(_nullable_jsonb(), nullable=True)
    # Allow-listed per kind (UIR-05) - never salary fields.
    context: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    question_text: Mapped[str] = mapped_column(nullable=False)
    status: Mapped[str] = mapped_column(default="open", nullable=False)
    answer: Mapped[dict[str, Any] | None] = mapped_column(_nullable_jsonb(), nullable=True)
    answer_note: Mapped[str | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint("kind in " + str(REP_QUESTION_KINDS), name="ck_rep_questions_kind"),
        CheckConstraint("status in " + str(REP_QUESTION_STATUSES), name="ck_rep_questions_status"),
        CheckConstraint(
            "(kind = 'free_text') = (target is null)",
            name="ck_rep_questions_target_null_iff_free_text",
        ),
        CheckConstraint(
            "status <> 'answered' or ("
            "answered_at is not null and ("
            "(kind = 'free_text' and answer_note is not null and answer_note <> '') "
            "or (kind <> 'free_text' and answer is not null)"
            "))",
            name="ck_rep_questions_answered_is_complete",
        ),
        Index("ix_rep_questions_status_created_at", "status", "created_at"),
    )


class Calculation(Base):
    """PER-04: an audit row per computed comparison - inputs, rules version, outputs."""

    __tablename__ = "calculations"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False
    )
    rules_version: Mapped[str] = mapped_column(nullable=False)
    inputs_hash: Mapped[str] = mapped_column(nullable=False)
    inputs: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    outputs: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (Index("ix_calculations_conversation_id", "conversation_id"),)
