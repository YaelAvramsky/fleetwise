"""Representative screen endpoints (UIR-01..05). Every route requires the
shared rep token (SEC-03); the rep payload exposes only the allow-listed
``context`` the question was created with plus, for the two kinds that need
identification, the employee's rep-contact number (Q2) - never salary data.
"""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Query
from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session, sessionmaker

from app.agent.continuation import attempt_continuation
from app.agent.orchestrator import REP_ANSWER_EVENT
from app.api.deps import get_app_data, get_db, get_session_factory, require_rep_token
from app.api.errors import conflict, not_found, unprocessable
from app.api.routers.conversations import _derive_status, _parse_state
from app.api.schemas import RepAnswerRequest, RepQuestionDetailResponse, RepQuestionSummary
from app.api.state_schemas import (
    AlternativeChoice,
    ConversationState,
    CurrentCatalogueCar,
    CurrentResolvedVehicle,
)
from app.app_data import AppData
from app.data.vou_csv import VehicleNotFound
from app.domain.rep_answers import (
    ApplyResult,
    FreeTextAnswer,
    NoteOnly,
    ParticipationAmountAnswer,
    ParticipationResolved,
    ProfileConsistencyAnswer,
    ProfileResolved,
    UnknownGroupError,
    UnknownOccupationError,
    VehicleIdentificationAnswer,
    VehicleResolved,
    apply_rep_answer,
    describe_rep_answer,
)
from app.persistence.orm import RepQuestion
from app.persistence.repositories import (
    AlreadyAnsweredError,
    ConversationRepository,
    MessageRepository,
    NotFoundError,
    OptimisticLockError,
    RepQuestionRepository,
)

router = APIRouter(prefix="/api/rep/questions", tags=["rep"])

_ANSWER_MODELS: dict[str, type[BaseModel]] = {
    "participation_amount": ParticipationAmountAnswer,
    "vehicle_identification": VehicleIdentificationAnswer,
    "profile_consistency": ProfileConsistencyAnswer,
    "free_text": FreeTextAnswer,
}

_IDENTIFYING_KINDS = ("profile_consistency", "vehicle_identification")


def _run_continuation_in_background(
    conversation_id: uuid.UUID,
    question_id: uuid.UUID,
    session_factory: sessionmaker[Session],
    app_data: AppData,
) -> None:
    """Runs after the rep's HTTP response is sent, on its own session - the
    request's own ``db`` session is closed by then (PER-05 §5.5 step 5)."""
    session = session_factory()
    try:
        attempt_continuation(conversation_id, question_id, db=session, app_data=app_data)
    finally:
        session.close()


def _scenario(q: RepQuestion) -> str | None:
    scenario = (q.target or {}).get("scenario")
    return scenario if isinstance(scenario, str) else None


def _summary(q: RepQuestion) -> RepQuestionSummary:
    return RepQuestionSummary(
        id=q.id,
        kind=q.kind,
        questionText=q.question_text,
        status=q.status,
        createdAt=q.created_at,
        scenario=_scenario(q),
        answeredAt=q.answered_at,
    )


def _detail(q: RepQuestion, rep_contact: dict[str, object] | None) -> RepQuestionDetailResponse:
    return RepQuestionDetailResponse(
        id=q.id,
        conversationId=q.conversation_id,
        kind=q.kind,
        context=q.context,
        questionText=q.question_text,
        status=q.status,
        createdAt=q.created_at,
        answeredAt=q.answered_at,
        repContact=rep_contact if q.kind in _IDENTIFYING_KINDS else None,
        scenario=_scenario(q),
        answer=q.answer,
        answerNote=q.answer_note,
    )


@router.get("", response_model=list[RepQuestionSummary])
def list_questions(
    status: Literal["open", "answered", "cancelled"] = Query(default="open"),
    db: Session = Depends(get_db),
    _rep: None = Depends(require_rep_token),
) -> list[RepQuestionSummary]:
    questions = RepQuestionRepository(db)
    return [_summary(q) for q in questions.list(status=status)]


@router.get("/{question_id}", response_model=RepQuestionDetailResponse)
def get_question(
    question_id: uuid.UUID,
    db: Session = Depends(get_db),
    _rep: None = Depends(require_rep_token),
) -> RepQuestionDetailResponse:
    questions = RepQuestionRepository(db)
    conversations = ConversationRepository(db)
    try:
        question = questions.require(question_id)
    except NotFoundError as exc:
        raise not_found(
            "REP_QUESTION_NOT_FOUND", "השאלה לא נמצאה", questionId=str(question_id)
        ) from exc
    conversation = conversations.get(question.conversation_id)
    rep_contact = conversation.rep_contact if conversation is not None else None
    return _detail(question, rep_contact)


def _apply_resolved_to_state(
    state: ConversationState, target: dict[str, object], resolved: ApplyResult
) -> ConversationState:
    scenario = target.get("scenario")
    field = target.get("field")

    if isinstance(resolved, ParticipationResolved):
        if scenario == "today" and field == "participation":
            if not isinstance(state.current, CurrentCatalogueCar | CurrentResolvedVehicle):
                raise unprocessable(
                    "INVALID_QUESTION_TARGET", "אין רכב נוכחי להחיל עליו את ההשתתפות"
                )
            updated_current = state.current.model_copy(
                update={"participation": resolved.amount, "participation_source": "rep_answer"}
            )
            return ConversationState(
                profile=state.profile, current=updated_current, alternatives=state.alternatives
            )
        if isinstance(scenario, str) and scenario.startswith("alt:") and field == "participation":
            choice = scenario.removeprefix("alt:")
            new_alternatives: list[AlternativeChoice] = [
                (
                    a.model_copy(update={"participation_override": resolved.amount})
                    if a.choice == choice
                    else a
                )
                for a in state.alternatives
            ]
            return ConversationState(
                profile=state.profile, current=state.current, alternatives=new_alternatives
            )
        raise unprocessable("INVALID_QUESTION_TARGET", f"מטרה לא נתמכת: {target}")

    if isinstance(resolved, VehicleResolved):
        row = resolved.row
        existing = (
            state.current
            if isinstance(state.current, CurrentCatalogueCar | CurrentResolvedVehicle)
            else None
        )
        new_current = CurrentResolvedVehicle(
            reg_year=row.reg_year,
            vehicle_type_code=row.vehicle_type_code,
            manufacturer_code=row.manufacturer_code,
            model_code=row.model_code,
            participation=existing.participation if existing is not None else None,
            participation_source=(
                existing.participation_source if existing is not None else "employee"
            ),
            identification_source="rep_answer",
        )
        return ConversationState(
            profile=state.profile, current=new_current, alternatives=state.alternatives
        )

    if isinstance(resolved, ProfileResolved):
        update: dict[str, object] = {"group": resolved.group, "group_source": "rep_answer"}
        if resolved.occupation is not None:
            update["occupation"] = resolved.occupation.name
        new_profile = state.profile.model_copy(update=update)
        return ConversationState(
            profile=new_profile, current=state.current, alternatives=state.alternatives
        )

    raise unprocessable("INVALID_QUESTION_TARGET", f"תוצאה לא נתמכת: {resolved!r}")


@router.post("/{question_id}/answer", response_model=RepQuestionDetailResponse)
def answer_question(
    question_id: uuid.UUID,
    body: RepAnswerRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    app_data: AppData = Depends(get_app_data),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    _rep: None = Depends(require_rep_token),
) -> RepQuestionDetailResponse:
    questions = RepQuestionRepository(db)
    conversations = ConversationRepository(db)

    try:
        question = questions.require(question_id)
    except NotFoundError as exc:
        raise not_found(
            "REP_QUESTION_NOT_FOUND", "השאלה לא נמצאה", questionId=str(question_id)
        ) from exc

    if body.kind != question.kind:
        raise unprocessable(
            "WRONG_QUESTION_KIND",
            f"השאלה היא מסוג {question.kind}, לא {body.kind}",
            expectedKind=question.kind,
        )

    model_cls = _ANSWER_MODELS[question.kind]
    payload: dict[str, object] = {"kind": body.kind, **body.answer}
    if question.kind == "free_text" and "note" not in payload and body.note is not None:
        payload["note"] = body.note
    try:
        answer = model_cls.model_validate(payload)
    except ValidationError as exc:
        raise unprocessable(
            "INVALID_ANSWER", "התשובה אינה תקינה עבור סוג השאלה", errors=exc.errors()
        ) from exc

    try:
        resolved = apply_rep_answer(
            answer,  # type: ignore[arg-type]
            tax_year=str(app_data.rules.valueOfUse.taxYear),
            vou_index=app_data.vou_index,
            group_order=app_data.rules.groupOrder,
            occupations=app_data.occupations,
        )
    except VehicleNotFound as exc:
        raise unprocessable(
            "VEHICLE_NOT_FOUND", "המפתח שסופק אינו קיים במאגר רשות המסים", key=list(exc.key)
        ) from exc
    except UnknownGroupError as exc:
        raise unprocessable("UNKNOWN_GROUP", f"קבוצה לא מוכרת: {exc}") from exc
    except UnknownOccupationError as exc:
        raise unprocessable("UNKNOWN_OCCUPATION", f"עיסוק לא מוכר: {exc}") from exc

    if isinstance(resolved, ProfileResolved) and resolved.occupation is None:
        # BR-13: keeping an occupation that is not in the table would leave the
        # conflict unresolvable - only a table occupation can settle it.
        conversation_now = conversations.get(question.conversation_id)
        stated = (
            _parse_state(conversation_now.state).profile.occupation
            if conversation_now is not None
            else None
        )
        if not any(o.name == stated for o in app_data.occupations):
            raise unprocessable(
                "OCCUPATION_REQUIRED",
                "העיסוק שנמסר אינו בטבלת העיסוקים - יש לבחור עיסוק מהטבלה",
            )

    try:
        question = questions.answer(
            question_id,
            answer=None if isinstance(resolved, NoteOnly) else answer.model_dump(mode="json"),
            answer_note=body.note if not isinstance(resolved, NoteOnly) else resolved.note,
        )
    except AlreadyAnsweredError as exc:
        raise conflict("REP_QUESTION_ALREADY_ANSWERED", "השאלה נענתה כבר") from exc

    # §5.5 step 3 / X20: the employee sees the rep's answer (and note) in the
    # conversation as soon as it commits - before, and independent of, any
    # LLM follow-up. A free_text note reaches the employee only this way.
    MessageRepository(db).append(
        question.conversation_id,
        role="event",
        content={
            "type": REP_ANSWER_EVENT,
            "questionId": str(question.id),
            "kind": question.kind,
            "text": describe_rep_answer(
                resolved, None if isinstance(resolved, NoteOnly) else body.note
            ),
        },
    )

    if not isinstance(resolved, NoteOnly) and question.target is not None:
        try:
            conversation = conversations.require(question.conversation_id)
        except NotFoundError as exc:
            raise not_found("CONVERSATION_NOT_FOUND", "השיחה לא נמצאה") from exc
        state = _parse_state(conversation.state)
        new_state = _apply_resolved_to_state(state, question.target, resolved)
        try:
            conversations.save_state(
                question.conversation_id,
                expected_version=conversation.state_version,
                new_state=new_state.model_dump(mode="json"),
                new_status=_derive_status(questions, question.conversation_id),
            )
        except OptimisticLockError as exc:
            raise conflict(
                "STATE_VERSION_CONFLICT", "השיחה השתנתה על ידי בקשה אחרת - יש לנסות שוב"
            ) from exc

        # AGENT-07/PER-05 §5.5 steps 3-5: a structured (blocking) answer owes
        # the employee exactly one follow-up message. `pending_continuation`
        # is set here so the sweeper can still find this conversation even if
        # the background task below never runs (process restart, etc.); the
        # background task is the fast path, not the only path.
        conversations.set_pending_continuation(question.conversation_id, pending=True)
        background_tasks.add_task(
            _run_continuation_in_background,
            question.conversation_id,
            question.id,
            session_factory,
            app_data,
        )

    conversation_after = conversations.get(question.conversation_id)
    rep_contact = conversation_after.rep_contact if conversation_after is not None else None
    return _detail(question, rep_contact)
