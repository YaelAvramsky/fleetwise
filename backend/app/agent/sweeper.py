"""PER-05 §5.5 step 5: the in-process retry sweeper. Runs every
``settings.sweep_interval_seconds`` (and once at startup, see ``app.main``)
and completes any conversation whose continuation never got a follow-up
message - either because the background task in ``app/api/routers/rep.py``
never ran, or because an earlier attempt failed and left
``pending_continuation`` set for a later retry.
"""

from __future__ import annotations

import logging
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.agent.continuation import attempt_continuation
from app.app_data import AppData
from app.persistence.orm import Conversation
from app.persistence.repositories import ConversationRepository, RepQuestionRepository

logger = logging.getLogger(__name__)


def sweep_once(session_factory: sessionmaker[Session], app_data: AppData) -> int:
    """Returns the number of conversations it attempted to resolve."""
    session = session_factory()
    try:
        pending_ids: list[uuid.UUID] = list(
            session.execute(
                select(Conversation.id).where(Conversation.pending_continuation.is_(True))
            ).scalars()
        )
    finally:
        session.close()

    attempted = 0
    for conversation_id in pending_ids:
        session = session_factory()
        try:
            question = RepQuestionRepository(session).find_unresolved_answered(conversation_id)
            if question is None:
                # Already resolved (or nothing to resolve) - clear the stale
                # flag so the sweeper stops revisiting this conversation.
                ConversationRepository(session).set_pending_continuation(
                    conversation_id, pending=False
                )
                session.commit()
                continue
            attempt_continuation(conversation_id, question.id, db=session, app_data=app_data)
            attempted += 1
        except Exception:
            logger.exception("Continuation sweep failed for conversation %s", conversation_id)
        finally:
            session.close()
    return attempted
