"""PER-05/AGENT-07, PLAN.md §5.5 steps 4-5: the one-time follow-up after a
representative answers, plus its retry/fallback machinery. A conditional
turn-lease claim means at most one process ever executes the follow-up for a
given attempt; the UNIQUE ``messages.continuation_for`` index (``app/
persistence/orm.py``) is the real backstop guaranteeing *at most one* such
message ever exists for a question, even if this module's own logic had a
bug.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.agent.guard import check_output_text, extract_numbers
from app.agent.llm_factory import get_llm_provider
from app.agent.llm_port import LLMError, LLMMessage
from app.agent.orchestrator import _rows_to_llm_messages
from app.agent.prompts import SYSTEM_PROMPT_HE
from app.api.compute import compute
from app.api.routers.conversations import _parse_state
from app.app_data import AppData
from app.persistence.orm import RepQuestion
from app.persistence.repositories import (
    ConversationRepository,
    MessageRepository,
    NotFoundError,
    RepQuestionRepository,
)
from app.settings import settings

FALLBACK_TEMPLATE_TEXT = (
    "הנציג/ה השיב/ה והעדכון בוצע. ההשוואה המחושבת מחדש מופיעה כאן למעלה - "
    "אפשר לבדוק את הטבלה, ואם עדיין יש שאלה אני כאן."
)


def _event_text(question: RepQuestion, state_dict: dict[str, object], app_data: AppData) -> str:
    state = _parse_state(state_dict)
    result = compute(state, app_data)

    if question.kind == "participation_amount":
        amount = (question.answer or {}).get("amount")
        base = f"הנציג/ה השיב/ה: סכום ההשתתפות עודכן ל-{amount} ₪."
    elif question.kind == "vehicle_identification":
        base = "הנציג/ה זיהה/תה את הרכב במדויק והנתון עודכן."
    elif question.kind == "profile_consistency":
        group = (question.answer or {}).get("group")
        base = f"הנציג/ה אישר/ה שקבוצת הזכאות היא {group}."
    else:
        base = f"הנציג/ה השיב/ה: {question.answer_note or ''}"

    if result.today_net_display is not None:
        base += f" ההשוואה המחושבת מחדש: היום נטו {result.today_net_display} ₪."
    for alt in result.alternatives:
        if alt.net_display is not None:
            base += f" {alt.label}: נטו {alt.net_display} ₪ (הפרש {alt.diff_display:+d} ₪)."
        elif alt.reason:
            base += f" {alt.label or alt.choice}: {alt.reason}"
    return base


def attempt_continuation(
    conversation_id: uuid.UUID, question_id: uuid.UUID, *, db: Session, app_data: AppData
) -> bool:
    """Returns True when this attempt resolved the continuation (a real
    follow-up or, after exhausting attempts, the deterministic fallback).
    False means it should be retried later (lease held elsewhere, or a
    transient failure that has not yet hit the attempt cap)."""
    conversations = ConversationRepository(db)
    messages_repo = MessageRepository(db)
    rep_questions = RepQuestionRepository(db)

    lease = conversations.acquire_turn_lease(conversation_id, settings.turn_lease_seconds)
    db.commit()
    if not lease.acquired:
        return False

    try:
        conversation = conversations.require(conversation_id)
        question = rep_questions.require(question_id)

        event_text = _event_text(question, conversation.state, app_data)
        history_rows = messages_repo.list_for_conversation(conversation_id)
        llm_messages = _rows_to_llm_messages(history_rows)
        llm_messages.append(LLMMessage(role="user", content=event_text))

        llm = get_llm_provider(app_data)
        final_text: str | None = None
        try:
            response = llm.complete(system=SYSTEM_PROMPT_HE, messages=llm_messages, tools=[])
            candidate = response.text or ""
            grounded = extract_numbers(event_text) | extract_numbers(
                "\n".join(m.content or "" for m in llm_messages if m.role in ("user", "tool"))
            )
            if not check_output_text(candidate, grounded):
                final_text = candidate
        except LLMError:
            final_text = None

        attempts = conversation.continuation_attempts + 1
        if final_text is None and attempts >= settings.max_continuation_attempts:
            final_text = FALLBACK_TEMPLATE_TEXT

        if final_text is None:
            conversations.set_pending_continuation(
                conversation_id, pending=True, increment_attempts=True
            )
            db.commit()
            return False

        messages_repo.append(conversation_id, role="event", content={"text": event_text})
        messages_repo.append(
            conversation_id,
            role="assistant",
            content={"text": final_text},
            continuation_for=question_id,
        )
        conversations.set_pending_continuation(conversation_id, pending=False)
        db.commit()
        return True
    except NotFoundError:
        db.rollback()
        return True
    finally:
        conversations.release_turn_lease(conversation_id, lease.token)  # type: ignore[arg-type]
        db.commit()
