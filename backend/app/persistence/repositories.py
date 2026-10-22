"""Repositories: the only place that issues SQL (PER-01..05). Optimistic
locking on ``state_version`` and the turn-lease primitives are implemented as
single conditional ``UPDATE ... WHERE ... RETURNING`` statements, which
Postgres evaluates and row-locks atomically under the default READ COMMITTED
isolation - this is what makes a lease race or a double rep-answer resolve to
exactly one winner (PER-05) without needing SERIALIZABLE transactions.

None of these methods commit. A FastAPI request commits once at the end of
``app.persistence.db.session_scope``; a caller that needs an intermediate
fact to become visible to other connections immediately (for example,
"I now hold the lease") must call ``session.commit()`` itself right after.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.persistence.orm import Calculation, Conversation, Message, RepQuestion

_RESOLVED_QUESTION_IDS = select(Message.continuation_for).where(
    Message.continuation_for.is_not(None)
)


class NotFoundError(Exception):
    """No row exists for the given id."""


class OptimisticLockError(Exception):
    """``state_version`` no longer matches - another writer updated the conversation first."""


class AlreadyAnsweredError(Exception):
    """The rep question is not ``open`` any more (UIR-02: a second answer is 409)."""


@dataclass(frozen=True, slots=True)
class LeaseResult:
    acquired: bool
    token: uuid.UUID | None


class ConversationRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create(self) -> Conversation:
        conversation = Conversation(state={})
        self._session.add(conversation)
        self._session.flush()
        return conversation

    def get(self, conversation_id: uuid.UUID) -> Conversation | None:
        return self._session.get(Conversation, conversation_id)

    def require(self, conversation_id: uuid.UUID) -> Conversation:
        conversation = self.get(conversation_id)
        if conversation is None:
            raise NotFoundError(conversation_id)
        return conversation

    def save_state(
        self,
        conversation_id: uuid.UUID,
        *,
        expected_version: int,
        new_state: dict[str, Any],
        new_status: str,
    ) -> Conversation:
        """PER-05: optimistic concurrency control on the profile/scenario state."""
        stmt = (
            update(Conversation)
            .where(
                Conversation.id == conversation_id,
                Conversation.state_version == expected_version,
            )
            .values(state=new_state, state_version=expected_version + 1, status=new_status)
            .returning(Conversation.id)
        )
        row = self._session.execute(stmt).first()
        if row is None:
            if self.get(conversation_id) is None:
                raise NotFoundError(conversation_id)
            raise OptimisticLockError(conversation_id)
        # The UPDATE above is Core SQL, so an instance already in this
        # session's identity map (e.g. loaded earlier in the same request to
        # read the current version) would otherwise keep showing stale
        # attributes under expire_on_commit=False - refresh it explicitly.
        instance = self._session.get(Conversation, conversation_id)
        if instance is not None:
            self._session.refresh(instance)
        return self.require(conversation_id)

    def set_rep_contact(self, conversation_id: uuid.UUID, rep_contact: dict[str, Any]) -> None:
        stmt = (
            update(Conversation)
            .where(Conversation.id == conversation_id)
            .values(rep_contact=rep_contact)
            .returning(Conversation.id)
        )
        if self._session.execute(stmt).first() is None:
            raise NotFoundError(conversation_id)

    def acquire_turn_lease(self, conversation_id: uuid.UUID, lease_seconds: int) -> LeaseResult:
        """PER-05 step 4: an atomic conditional claim. The caller must commit
        immediately so the claim is visible to any concurrent competitor."""
        new_token = uuid.uuid4()
        now = datetime.now(UTC)
        stmt = (
            update(Conversation)
            .where(
                Conversation.id == conversation_id,
                or_(
                    Conversation.turn_lease_until.is_(None),
                    Conversation.turn_lease_until < now,
                ),
            )
            .values(
                turn_lease_token=new_token,
                turn_lease_until=now + timedelta(seconds=lease_seconds),
            )
            .returning(Conversation.id)
        )
        row = self._session.execute(stmt).first()
        if row is None:
            return LeaseResult(acquired=False, token=None)
        return LeaseResult(acquired=True, token=new_token)

    def release_turn_lease(self, conversation_id: uuid.UUID, token: uuid.UUID) -> bool:
        stmt = (
            update(Conversation)
            .where(
                Conversation.id == conversation_id,
                Conversation.turn_lease_token == token,
            )
            .values(turn_lease_token=None, turn_lease_until=None)
            .returning(Conversation.id)
        )
        return self._session.execute(stmt).first() is not None

    def set_pending_continuation(
        self,
        conversation_id: uuid.UUID,
        *,
        pending: bool,
        increment_attempts: bool = False,
        reset_attempts: bool = False,
    ) -> None:
        values: dict[str, Any] = {"pending_continuation": pending}
        if reset_attempts:
            values["continuation_attempts"] = 0
        stmt = update(Conversation).where(Conversation.id == conversation_id)
        if increment_attempts:
            stmt = stmt.values(
                pending_continuation=pending,
                continuation_attempts=Conversation.continuation_attempts + 1,
            )
        else:
            stmt = stmt.values(**values)
        if self._session.execute(stmt.returning(Conversation.id)).first() is None:
            raise NotFoundError(conversation_id)


class MessageRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def append(
        self,
        conversation_id: uuid.UUID,
        *,
        role: str,
        content: dict[str, Any],
        continuation_for: uuid.UUID | None = None,
    ) -> Message:
        # A row lock on the parent conversation serialises concurrent appenders
        # within this process/transaction, so two writers never compute the
        # same next `seq` (the UNIQUE(conversation_id, seq) index is the
        # backstop if they ever did).
        self._session.execute(
            select(Conversation.id).where(Conversation.id == conversation_id).with_for_update()
        )
        current_max = self._session.execute(
            select(Message.seq)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.seq.desc())
            .limit(1)
        ).scalar_one_or_none()
        next_seq = (current_max or 0) + 1
        message = Message(
            conversation_id=conversation_id,
            seq=next_seq,
            role=role,
            content=content,
            continuation_for=continuation_for,
        )
        self._session.add(message)
        self._session.flush()
        return message

    def list_for_conversation(self, conversation_id: uuid.UUID) -> list[Message]:
        stmt = (
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.seq)
        )
        return list(self._session.execute(stmt).scalars())


class RepQuestionRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create(
        self,
        *,
        conversation_id: uuid.UUID,
        kind: str,
        target: dict[str, Any] | None,
        context: dict[str, Any],
        question_text: str,
    ) -> RepQuestion:
        question = RepQuestion(
            conversation_id=conversation_id,
            kind=kind,
            target=target,
            context=context,
            question_text=question_text,
            status="open",
        )
        self._session.add(question)
        self._session.flush()
        return question

    def get(self, question_id: uuid.UUID) -> RepQuestion | None:
        return self._session.get(RepQuestion, question_id)

    def require(self, question_id: uuid.UUID) -> RepQuestion:
        question = self.get(question_id)
        if question is None:
            raise NotFoundError(question_id)
        return question

    def list_open(self, conversation_id: uuid.UUID) -> list[RepQuestion]:
        stmt = (
            select(RepQuestion)
            .where(RepQuestion.conversation_id == conversation_id, RepQuestion.status == "open")
            .order_by(RepQuestion.created_at)
        )
        return list(self._session.execute(stmt).scalars())

    def list(self, *, status: str | None = None) -> list[RepQuestion]:
        stmt = select(RepQuestion).order_by(RepQuestion.created_at)
        if status is not None:
            stmt = stmt.where(RepQuestion.status == status)
        return list(self._session.execute(stmt).scalars())

    def find_unresolved_answered(self, conversation_id: uuid.UUID) -> RepQuestion | None:
        """PER-05/AGENT-07: the answered question (if any) that still has no
        follow-up message. Used by the continuation sweeper to know *which*
        question a conversation's ``pending_continuation`` flag refers to,
        without a dedicated foreign-key column on ``conversations``."""
        stmt = (
            select(RepQuestion)
            .where(
                RepQuestion.conversation_id == conversation_id,
                RepQuestion.status == "answered",
                RepQuestion.kind != "free_text",
                RepQuestion.id.not_in(_RESOLVED_QUESTION_IDS),
            )
            .order_by(RepQuestion.answered_at)
            .limit(1)
        )
        return self._session.execute(stmt).scalar_one_or_none()

    def count_open_blocking(self, conversation_id: uuid.UUID) -> int:
        """BR-12/AGENT-06: a ``free_text`` question never blocks the conversation."""
        stmt = select(RepQuestion).where(
            RepQuestion.conversation_id == conversation_id,
            RepQuestion.status == "open",
            RepQuestion.kind != "free_text",
        )
        return len(list(self._session.execute(stmt).scalars()))

    def answer(
        self,
        question_id: uuid.UUID,
        *,
        answer: dict[str, Any] | None,
        answer_note: str | None,
    ) -> RepQuestion:
        """UIR-02: a conditional ``UPDATE ... WHERE status='open'``. Exactly one
        of two concurrent answer attempts wins this race (PER-05); the other
        reads back a non-open row and must report 409, never silently overwrite."""
        stmt = (
            update(RepQuestion)
            .where(RepQuestion.id == question_id, RepQuestion.status == "open")
            .values(
                status="answered",
                answer=answer,
                answer_note=answer_note,
                answered_at=datetime.now(UTC),
            )
            .returning(RepQuestion.id)
        )
        if self._session.execute(stmt).first() is not None:
            return self.require(question_id)

        existing = self.get(question_id)
        if existing is None:
            raise NotFoundError(question_id)
        raise AlreadyAnsweredError(question_id)


class CalculationRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def record(
        self,
        *,
        conversation_id: uuid.UUID,
        rules_version: str,
        inputs_hash: str,
        inputs: dict[str, Any],
        outputs: dict[str, Any],
    ) -> Calculation:
        calculation = Calculation(
            conversation_id=conversation_id,
            rules_version=rules_version,
            inputs_hash=inputs_hash,
            inputs=inputs,
            outputs=outputs,
        )
        self._session.add(calculation)
        self._session.flush()
        return calculation

    def list_for_conversation(self, conversation_id: uuid.UUID) -> list[Calculation]:
        stmt = (
            select(Calculation)
            .where(Calculation.conversation_id == conversation_id)
            .order_by(Calculation.created_at)
        )
        return list(self._session.execute(stmt).scalars())
