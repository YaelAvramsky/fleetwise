"""PER-05 §5.5 step 5: the sweeper resolves a continuation the background
task never ran for (process restart, a crashed task, ...), using exactly the
same ``attempt_continuation`` a healthy background task would have used."""

from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.agent.continuation import attempt_continuation
from app.agent.sweeper import sweep_once
from app.api.state_schemas import ConversationState, CurrentCatalogueCar, ProfileState
from app.app_data import AppData
from app.persistence.repositories import (
    ConversationRepository,
    MessageRepository,
    RepQuestionRepository,
)

pytestmark = pytest.mark.postgres

E001_STATE_NO_PARTICIPATION = ConversationState(
    profile=ProfileState(
        group="ג",
        occupation="מנהל/ת מוצר",
        base_salary=Decimal(18500),
        commissions=Decimal(0),
        bonus=Decimal(0),
        pension_rate_percent=Decimal(6),
        study_fund_rate_percent=Decimal("2.5"),
        credit_points=Decimal("2.75"),
        children_up_to_max_age=2,
    ),
    current=CurrentCatalogueCar(car_id="CAR-09", confirmed_reg_year="2025", participation=None),
)


def test_sweeper_completes_a_continuation_the_background_task_never_ran(
    pg_session_factory: sessionmaker[Session], db_session: Session, app_data: AppData
) -> None:
    conversations = ConversationRepository(db_session)
    questions = RepQuestionRepository(db_session)

    conversation = conversations.create()
    conversations.save_state(
        conversation.id,
        expected_version=0,
        new_state=E001_STATE_NO_PARTICIPATION.model_dump(mode="json"),
        new_status="waiting_for_rep",
    )
    question = questions.create(
        conversation_id=conversation.id,
        kind="participation_amount",
        target={"scenario": "today", "field": "participation"},
        context={"scenario": "today"},
        question_text="חסרה השתתפות העובד/ת ברכב הנוכחי",
    )

    # Simulate the rep answering via the real repository call (as the REST
    # endpoint does), but *without* triggering the background task - this is
    # exactly the state a crashed/never-scheduled task would leave behind.
    questions.answer(question.id, answer={"amount": "300"}, answer_note=None)
    resolved_current = CurrentCatalogueCar(
        car_id="CAR-09", confirmed_reg_year="2025", participation=Decimal(300)
    )
    updated_state = E001_STATE_NO_PARTICIPATION.model_copy(update={"current": resolved_current})
    conversations.save_state(
        conversation.id,
        expected_version=1,
        new_state=updated_state.model_dump(mode="json"),
        new_status="active",
    )
    conversations.set_pending_continuation(conversation.id, pending=True)
    db_session.commit()

    attempted = sweep_once(pg_session_factory, app_data)
    assert attempted >= 1

    messages = MessageRepository(db_session).list_for_conversation(conversation.id)
    follow_ups = [m for m in messages if m.continuation_for == question.id]
    assert len(follow_ups) == 1

    # sweep_once() wrote through a different session - this one's identity
    # map still holds the pre-sweep row, so it must be expired to re-read it.
    db_session.expire_all()
    refreshed = conversations.require(conversation.id)
    assert refreshed.pending_continuation is False


def test_sweeper_clears_a_stale_flag_with_nothing_left_to_resolve(
    pg_session_factory: sessionmaker[Session], db_session: Session, app_data: AppData
) -> None:
    conversations = ConversationRepository(db_session)
    conversation = conversations.create()
    conversations.set_pending_continuation(conversation.id, pending=True)
    db_session.commit()

    sweep_once(pg_session_factory, app_data)

    db_session.expire_all()
    refreshed = conversations.require(conversation.id)
    assert refreshed.pending_continuation is False


def test_a_second_answer_keeps_its_follow_up_owed_after_the_first_resolves(
    pg_session_factory: sessionmaker[Session], db_session: Session, app_data: AppData
) -> None:
    """AGENT-07: the rep answers two questions of one conversation back to
    back. The second answer's own attempt gives way while the first holds the
    lease; once the first follow-up lands, the flag must still be set so the
    sweeper delivers the second one - never zero follow-ups for it."""
    conversations = ConversationRepository(db_session)
    questions = RepQuestionRepository(db_session)
    conversation = conversations.create()
    state = E001_STATE_NO_PARTICIPATION.model_copy(
        update={
            "current": CurrentCatalogueCar(
                car_id="CAR-09", confirmed_reg_year="2025", participation=Decimal(300)
            )
        }
    )
    conversations.save_state(
        conversation.id,
        expected_version=0,
        new_state=state.model_dump(mode="json"),
        new_status="active",
    )
    first, second = (
        questions.create(
            conversation_id=conversation.id,
            kind="participation_amount",
            target={"scenario": scenario, "field": "participation"},
            context={"scenario": scenario},
            question_text="?",
        )
        for scenario in ("alt:CAR-10", "alt:CAR-11")
    )
    for question in (first, second):
        questions.answer(question.id, answer={"amount": "350"}, answer_note=None)
    conversations.set_pending_continuation(
        conversation.id, pending=True, increment_attempts=True
    )
    db_session.commit()

    session = pg_session_factory()
    try:
        assert attempt_continuation(conversation.id, first.id, db=session, app_data=app_data)
    finally:
        session.close()

    db_session.expire_all()
    after_first = conversations.require(conversation.id)
    assert after_first.pending_continuation is True
    assert after_first.continuation_attempts == 0

    sweep_once(pg_session_factory, app_data)

    db_session.expire_all()
    messages = MessageRepository(db_session).list_for_conversation(conversation.id)
    for question in (first, second):
        assert len([m for m in messages if m.continuation_for == question.id]) == 1
    assert conversations.require(conversation.id).pending_continuation is False
