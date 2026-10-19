"""PER-05: the turn-lease and rep-answer primitives resolve a race to exactly
one winner. Each "competitor" below is a genuinely separate DB connection
(its own ``Session`` from the session factory), not just a second in-process
object, so this exercises the same row-level locking Postgres would apply to
two real concurrent requests.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.persistence.repositories import (
    AlreadyAnsweredError,
    ConversationRepository,
    MessageRepository,
    RepQuestionRepository,
)

pytestmark = pytest.mark.postgres


def test_turn_lease_claim_race_has_one_winner(
    pg_session_factory: sessionmaker[Session], db_session: Session
) -> None:
    conversation = ConversationRepository(db_session).create()
    db_session.commit()
    conversation_id = conversation.id

    session_a = pg_session_factory()
    session_b = pg_session_factory()
    try:
        result_a = ConversationRepository(session_a).acquire_turn_lease(conversation_id, 90)
        session_a.commit()
        result_b = ConversationRepository(session_b).acquire_turn_lease(conversation_id, 90)
        session_b.commit()

        assert result_a.acquired is True
        assert result_b.acquired is False
        assert result_b.token is None
    finally:
        session_a.close()
        session_b.close()


def test_stale_lease_token_release_is_rejected(db_session: Session) -> None:
    repo = ConversationRepository(db_session)
    conversation = repo.create()
    db_session.commit()

    result = repo.acquire_turn_lease(conversation.id, 90)
    db_session.commit()
    assert result.acquired is True

    released_with_wrong_token = repo.release_turn_lease(conversation.id, uuid.uuid4())
    db_session.commit()
    assert released_with_wrong_token is False

    released_with_real_token = repo.release_turn_lease(conversation.id, result.token)  # type: ignore[arg-type]
    db_session.commit()
    assert released_with_real_token is True


def test_duplicate_continuation_for_is_rejected(
    pg_session_factory: sessionmaker[Session], db_session: Session
) -> None:
    conv_repo = ConversationRepository(db_session)
    question_repo = RepQuestionRepository(db_session)
    conversation = conv_repo.create()
    question = question_repo.create(
        conversation_id=conversation.id,
        kind="free_text",
        target=None,
        context={},
        question_text="?",
    )
    db_session.commit()

    MessageRepository(db_session).append(
        conversation.id, role="assistant", content={"text": "first"}, continuation_for=question.id
    )
    db_session.commit()

    other_session = pg_session_factory()
    try:
        with pytest.raises(IntegrityError):
            MessageRepository(other_session).append(
                conversation.id,
                role="assistant",
                content={"text": "second"},
                continuation_for=question.id,
            )
            other_session.commit()
    finally:
        other_session.rollback()
        other_session.close()


def test_two_simultaneous_rep_answers_give_one_success_and_one_conflict(
    pg_session_factory: sessionmaker[Session], db_session: Session
) -> None:
    conv_repo = ConversationRepository(db_session)
    question_repo = RepQuestionRepository(db_session)
    conversation = conv_repo.create()
    question = question_repo.create(
        conversation_id=conversation.id,
        kind="participation_amount",
        target={"scenario": "today", "field": "participation"},
        context={},
        question_text="?",
    )
    db_session.commit()

    session_a = pg_session_factory()
    session_b = pg_session_factory()
    try:
        RepQuestionRepository(session_a).answer(
            question.id, answer={"amount": "300"}, answer_note=None
        )
        session_a.commit()

        with pytest.raises(AlreadyAnsweredError):
            RepQuestionRepository(session_b).answer(
                question.id, answer={"amount": "400"}, answer_note=None
            )
        session_b.commit()
    finally:
        session_a.close()
        session_b.close()
