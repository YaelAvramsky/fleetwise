"""Conversation lifecycle (PER-01, API-01): create, read, correct profile
data (UIE-05), replace alternatives (UIE-04), store the rep contact (Q2),
and run one agent turn (AGENT-01..11, Phase 5). Every write recomputes the
comparison deterministically - the LLM (``POST .../messages``) never
computes a number itself, it only calls tools that do (AGENT-04).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.agent.orchestrator import run_turn, send_question_held_for_rep_contact
from app.api.compute import ComputeResult, compute
from app.api.deps import get_app_data, get_db
from app.api.errors import ApiError, conflict, not_found, unprocessable
from app.api.schemas import (
    AlternativeResponse,
    BreakdownResponse,
    CompareRequest,
    ConversationResponse,
    MessageResponse,
    PostMessageRequest,
    ProfileConsistencyResponse,
    ProfilePatchRequest,
    RepContactRequest,
    RepQuestionSummary,
    ScenarioFactsResponse,
    TodayResponse,
)
from app.api.state_schemas import (
    AlternativeChoice,
    ConversationState,
    ProfileState,
    carry_current_sources,
    carry_profile_source,
)
from app.app_data import AppData
from app.persistence.orm import Conversation, Message, RepQuestion
from app.persistence.repositories import (
    ConversationRepository,
    MessageRepository,
    NotFoundError,
    OptimisticLockError,
    RepQuestionRepository,
)
from app.settings import settings

router = APIRouter(prefix="/api/conversations", tags=["conversations"])


def _parse_state(raw: dict[str, object]) -> ConversationState:
    try:
        return ConversationState.model_validate(raw)
    except ValidationError as exc:
        # Only reachable if a row was ever written outside this API's own
        # validated PATCH/compare path - defensive, not expected in practice.
        raise unprocessable("CORRUPT_CONVERSATION_STATE", "מצב השיחה השמור אינו תקין") from exc


def _derive_status(rep_questions: RepQuestionRepository, conversation_id: uuid.UUID) -> str:
    """BR-12/AGENT-06: only a blocking (non free_text) open question waits on
    the representative; the conversation is otherwise active."""
    return "waiting_for_rep" if rep_questions.count_open_blocking(conversation_id) > 0 else "active"


def _is_busy(conversation: Conversation) -> bool:
    """PER-05: true while a turn/continuation holds the lease, or a
    continuation is still owed. The employee UI polls and disables the
    message box while this is true (UIE-06)."""
    if conversation.pending_continuation:
        return True
    if conversation.turn_lease_until is None:
        return False
    until = conversation.turn_lease_until
    if until.tzinfo is None:
        until = until.replace(tzinfo=UTC)
    return until > datetime.now(UTC)


def _question_scenario(question: RepQuestion) -> str | None:
    scenario = (question.target or {}).get("scenario")
    return scenario if isinstance(scenario, str) else None


def _rep_contact_required(conversation: Conversation, message_rows: list[Message]) -> bool:
    """Q2: the agent's ``ask_representative`` tool reports
    ``MISSING_REP_CONTACT`` when an identifying question needs the employee
    number; the UI shows its dedicated field until one is stored."""
    if conversation.rep_contact:
        return False
    return any(
        m.role == "tool"
        and m.content.get("tool") == "ask_representative"
        and isinstance(result := m.content.get("result"), dict)
        and result.get("error") == "MISSING_REP_CONTACT"
        for m in message_rows
    )


def compute_with_open_questions(
    state: ConversationState, app_data: AppData, open_questions: list[RepQuestion]
) -> ComputeResult:
    """BR-11/BR-13: the comparison as the employee may see it - an alternative
    with an open blocking question, or every verdict while a group conflict
    is with the rep, is withheld. The screen and the post-answer follow-up
    both go through here, so neither can show a net the other withholds."""
    blocking = [q for q in open_questions if q.kind != "free_text"]
    return compute(
        state,
        app_data,
        pending_choices=frozenset(
            scenario.removeprefix("alt:")
            for q in blocking
            if (scenario := _question_scenario(q)) is not None and scenario.startswith("alt:")
        ),
        profile_escalated=any(q.kind == "profile_consistency" for q in blocking),
    )


def _build_response(
    conversation: Conversation,
    app_data: AppData,
    rep_questions: RepQuestionRepository,
    messages: MessageRepository | None = None,
) -> ConversationResponse:
    state = _parse_state(conversation.state)
    open_questions = rep_questions.list_open(conversation.id)
    result = compute_with_open_questions(state, app_data, open_questions)
    message_rows = messages.list_for_conversation(conversation.id) if messages is not None else []

    today = None
    if result.comparison is not None and result.today_facts is not None:
        today = TodayResponse(
            netDisplay=result.comparison.today_net_display,
            breakdown=BreakdownResponse.of(result.comparison.today_breakdown),
            facts=ScenarioFactsResponse.of(result.today_facts),
        )

    return ConversationResponse(
        id=conversation.id,
        status=_derive_status(rep_questions, conversation.id),
        stateVersion=conversation.state_version,
        busy=_is_busy(conversation),
        profile=state.profile,
        current=state.current,
        alternatives=state.alternatives,
        missingFields=result.missing,
        profileConsistency=ProfileConsistencyResponse(
            status=result.profile_consistency.value,
            tableGroup=result.profile_consistency_table_group,
        ),
        groupBudget=result.group_budget,
        familyTrackEligible=result.family_track_eligible,
        repContactRequired=_rep_contact_required(conversation, message_rows),
        today=today,
        alternativeResults=[
            AlternativeResponse(
                choice=a.choice,
                label=a.label,
                status=a.status,
                eligible=a.eligible,
                reason=a.reason,
                netDisplay=a.net_display,
                diffDisplay=a.diff_display,
                explanation=a.explanation,
                facts=ScenarioFactsResponse.of(a.facts) if a.facts is not None else None,
                breakdown=BreakdownResponse.of(a.breakdown) if a.breakdown is not None else None,
            )
            for a in result.alternatives
        ],
        openQuestions=[
            RepQuestionSummary(
                id=q.id,
                kind=q.kind,
                questionText=q.question_text,
                status=q.status,
                createdAt=q.created_at,
                scenario=_question_scenario(q),
            )
            for q in open_questions
        ],
        messages=[
            MessageResponse(
                id=m.id,
                role=m.role,
                content=m.content,
                createdAt=m.created_at,
                continuationFor=m.continuation_for,
            )
            for m in message_rows
        ],
    )


@router.post("", response_model=ConversationResponse, status_code=201)
def create_conversation(
    db: Session = Depends(get_db), app_data: AppData = Depends(get_app_data)
) -> ConversationResponse:
    conversations = ConversationRepository(db)
    rep_questions = RepQuestionRepository(db)
    conversation = conversations.create()
    return _build_response(conversation, app_data, rep_questions, MessageRepository(db))


@router.get("/{conversation_id}", response_model=ConversationResponse)
def get_conversation(
    conversation_id: uuid.UUID,
    db: Session = Depends(get_db),
    app_data: AppData = Depends(get_app_data),
) -> ConversationResponse:
    conversations = ConversationRepository(db)
    rep_questions = RepQuestionRepository(db)
    try:
        conversation = conversations.require(conversation_id)
    except NotFoundError as exc:
        raise not_found(
            "CONVERSATION_NOT_FOUND", "השיחה לא נמצאה", conversationId=str(conversation_id)
        ) from exc
    return _build_response(conversation, app_data, rep_questions, MessageRepository(db))


def _merge_profile_patch(
    state: ConversationState, patch: ProfilePatchRequest
) -> ConversationState:
    new_profile = state.profile
    if patch.profile is not None:
        merged = new_profile.model_dump()
        merged.update(patch.profile.model_dump(exclude_unset=True, exclude={"group_source"}))
        new_profile = carry_profile_source(state.profile, ProfileState.model_validate(merged))

    new_current = state.current
    if patch.clearCurrent:
        new_current = None
    elif patch.current is not None:
        new_current = carry_current_sources(state.current, patch.current)

    return ConversationState(
        profile=new_profile, current=new_current, alternatives=state.alternatives
    )


@router.patch("/{conversation_id}/profile", response_model=ConversationResponse)
def patch_profile(
    conversation_id: uuid.UUID,
    patch: ProfilePatchRequest,
    db: Session = Depends(get_db),
    app_data: AppData = Depends(get_app_data),
) -> ConversationResponse:
    conversations = ConversationRepository(db)
    rep_questions = RepQuestionRepository(db)
    try:
        conversation = conversations.require(conversation_id)
    except NotFoundError as exc:
        raise not_found(
            "CONVERSATION_NOT_FOUND", "השיחה לא נמצאה", conversationId=str(conversation_id)
        ) from exc

    current_state = _parse_state(conversation.state)
    new_state = _merge_profile_patch(current_state, patch)
    group = new_state.profile.group
    if group is not None and group not in app_data.rules.groupOrder:
        raise unprocessable(
            "UNKNOWN_GROUP",
            f"קבוצה לא מוכרת: {group}",
            allowed=list(app_data.rules.groupOrder),
        )
    # Validates the candidate state against the engine before it is ever
    # saved (ApiError propagates as a 422/404 without touching the DB row).
    compute(new_state, app_data)

    try:
        conversation = conversations.save_state(
            conversation_id,
            expected_version=conversation.state_version,
            new_state=new_state.model_dump(mode="json"),
            new_status=_derive_status(rep_questions, conversation_id),
        )
    except OptimisticLockError as exc:
        raise conflict(
            "STATE_VERSION_CONFLICT", "השיחה השתנתה על ידי בקשה אחרת - יש לטעון מחדש ולנסות שוב"
        ) from exc
    return _build_response(conversation, app_data, rep_questions, MessageRepository(db))


@router.post("/{conversation_id}/compare", response_model=ConversationResponse)
def compare_alternatives(
    conversation_id: uuid.UUID,
    body: CompareRequest,
    db: Session = Depends(get_db),
    app_data: AppData = Depends(get_app_data),
) -> ConversationResponse:
    conversations = ConversationRepository(db)
    rep_questions = RepQuestionRepository(db)
    try:
        conversation = conversations.require(conversation_id)
    except NotFoundError as exc:
        raise not_found(
            "CONVERSATION_NOT_FOUND", "השיחה לא נמצאה", conversationId=str(conversation_id)
        ) from exc

    current_state = _parse_state(conversation.state)
    # UIR-02: a participation override exists only as a stored rep answer, so
    # it follows its choice from the saved state; a client-sent value is
    # ignored (it would otherwise be shown as the rep's).
    overrides = {a.choice: a.participation_override for a in current_state.alternatives}
    new_state = ConversationState(
        profile=current_state.profile,
        current=current_state.current,
        alternatives=[
            AlternativeChoice(choice=a.choice, participation_override=overrides.get(a.choice))
            for a in body.alternatives
        ],
    )
    # BR-16: an unknown CAR-id raises ApiError(422) here, before any save.
    compute(new_state, app_data)

    try:
        conversation = conversations.save_state(
            conversation_id,
            expected_version=conversation.state_version,
            new_state=new_state.model_dump(mode="json"),
            new_status=_derive_status(rep_questions, conversation_id),
        )
    except OptimisticLockError as exc:
        raise conflict(
            "STATE_VERSION_CONFLICT", "השיחה השתנתה על ידי בקשה אחרת - יש לטעון מחדש ולנסות שוב"
        ) from exc
    return _build_response(conversation, app_data, rep_questions, MessageRepository(db))


@router.post("/{conversation_id}/messages", response_model=ConversationResponse)
def post_message(
    conversation_id: uuid.UUID,
    body: PostMessageRequest,
    db: Session = Depends(get_db),
    app_data: AppData = Depends(get_app_data),
) -> ConversationResponse:
    """One employee turn (AGENT-01..11). PER-05 §5.5 step 1: the turn lease is
    acquired before anything is stored, and released (fenced on the token)
    before this request's single transaction commits - a lease lost to a
    concurrent request rolls back everything this call did."""
    conversations = ConversationRepository(db)
    try:
        conversations.require(conversation_id)
    except NotFoundError as exc:
        raise not_found(
            "CONVERSATION_NOT_FOUND", "השיחה לא נמצאה", conversationId=str(conversation_id)
        ) from exc

    lease = conversations.acquire_turn_lease(conversation_id, settings.turn_lease_seconds)
    db.commit()
    if not lease.acquired or lease.token is None:
        raise ApiError(409, "CONVERSATION_BUSY", "רגע, אני עוד עונה - נסה/י שוב בעוד כמה שניות")
    lease_token = lease.token

    try:
        return _run_employee_turn(
            conversation_id, body.text, lease_token, db=db, app_data=app_data
        )
    except Exception:
        # SEC-06: a failed turn stores nothing and must not leave the
        # conversation locked until the lease expires (409 for every retry).
        db.rollback()
        conversations.release_turn_lease(conversation_id, lease_token)
        db.commit()
        raise


def _run_employee_turn(
    conversation_id: uuid.UUID,
    text: str,
    lease_token: uuid.UUID,
    *,
    db: Session,
    app_data: AppData,
) -> ConversationResponse:
    conversations = ConversationRepository(db)
    rep_questions = RepQuestionRepository(db)
    messages = MessageRepository(db)

    conversation = conversations.require(conversation_id)
    current_state = _parse_state(conversation.state)
    new_state, pending_questions = run_turn(
        conversation_id,
        text,
        db=db,
        app_data=app_data,
        conversation_state=current_state,
        rep_contact=conversation.rep_contact,
    )

    for q in pending_questions:
        rep_questions.create(
            conversation_id=conversation_id,
            kind=str(q["kind"]),
            target=q["target"],  # type: ignore[arg-type]
            context=q["context"],  # type: ignore[arg-type]
            question_text=str(q["question_text"]),
        )

    try:
        conversation = conversations.save_state(
            conversation_id,
            expected_version=conversation.state_version,
            new_state=new_state.model_dump(mode="json"),
            new_status=_derive_status(rep_questions, conversation_id),
        )
    except OptimisticLockError as exc:
        raise conflict(
            "STATE_VERSION_CONFLICT", "השיחה השתנתה על ידי בקשה אחרת - יש לטעון מחדש ולנסות שוב"
        ) from exc

    released = conversations.release_turn_lease(conversation_id, lease_token)
    if not released:
        # The lease expired and was reclaimed by another worker mid-turn -
        # discard every write this request made (PER-05 step 4's fencing).
        raise conflict(
            "CONVERSATION_BUSY", "הטיפול בפנייה ארך זמן רב מהצפוי - נסה/י לשלוח את ההודעה שוב"
        )

    # save_state()'s own refresh predates this release, and Session.get()
    # would just return that same (now stale) identity-mapped instance - an
    # explicit refresh is required so the response's `busy` flag reflects
    # the lease we just cleared.
    db.refresh(conversation)
    return _build_response(conversation, app_data, rep_questions, messages)


@router.put("/{conversation_id}/rep-contact", status_code=204, response_model=None)
def set_rep_contact(
    conversation_id: uuid.UUID,
    body: RepContactRequest,
    db: Session = Depends(get_db),
    app_data: AppData = Depends(get_app_data),
) -> None:
    """Q2: write-only for the employee - never echoed back by this endpoint
    or included in ``GET .../{id}`` (SEC-08). If an identifying question was
    waiting for this number, it is sent now (see
    ``send_question_held_for_rep_contact``), so the employee does not have to
    ask again in the chat."""
    conversations = ConversationRepository(db)
    try:
        conversation = conversations.require(conversation_id)
    except NotFoundError as exc:
        raise not_found(
            "CONVERSATION_NOT_FOUND", "השיחה לא נמצאה", conversationId=str(conversation_id)
        ) from exc
    was_waiting = _rep_contact_required(
        conversation, MessageRepository(db).list_for_conversation(conversation_id)
    )
    conversations.set_rep_contact(conversation_id, {"employeeNumber": body.employeeNumber})
    db.commit()  # the number is kept whatever happens below
    if not was_waiting:
        return

    lease = conversations.acquire_turn_lease(conversation_id, settings.turn_lease_seconds)
    db.commit()
    if not lease.acquired or lease.token is None:
        # A turn is running; its agent sees the stored number and can send the question.
        return
    try:
        _send_held_question(conversation_id, lease.token, db=db, app_data=app_data)
    except Exception:
        db.rollback()
        conversations.release_turn_lease(conversation_id, lease.token)
        db.commit()
        raise


def _send_held_question(
    conversation_id: uuid.UUID, lease_token: uuid.UUID, *, db: Session, app_data: AppData
) -> None:
    conversations = ConversationRepository(db)
    rep_questions = RepQuestionRepository(db)
    conversation = conversations.require(conversation_id)
    state = _parse_state(conversation.state)
    pending = send_question_held_for_rep_contact(
        conversation_id,
        db=db,
        app_data=app_data,
        conversation_state=state,
        rep_contact=conversation.rep_contact,
    )
    for q in pending:
        rep_questions.create(
            conversation_id=conversation_id,
            kind=str(q["kind"]),
            target=q["target"],  # type: ignore[arg-type]
            context=q["context"],  # type: ignore[arg-type]
            question_text=str(q["question_text"]),
        )
    if pending:
        conversations.save_state(
            conversation_id,
            expected_version=conversation.state_version,
            new_state=state.model_dump(mode="json"),
            new_status=_derive_status(rep_questions, conversation_id),
        )
    if not conversations.release_turn_lease(conversation_id, lease_token):
        db.rollback()  # the lease was lost mid-way: send nothing (PER-05 fencing)
    db.commit()
