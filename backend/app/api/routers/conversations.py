"""Conversation lifecycle (PER-01, API-01): create, read, correct profile
data (UIE-05), replace alternatives (UIE-04), and store the rep contact
(Q2). Every write recomputes the comparison deterministically - no LLM call
exists yet (Phase 5).
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.api.compute import ComputeResult, compute
from app.api.deps import get_app_data, get_db
from app.api.errors import conflict, not_found, unprocessable
from app.api.schemas import (
    AlternativeResponse,
    BreakdownResponse,
    CompareRequest,
    ConversationResponse,
    ProfileConsistencyResponse,
    ProfilePatchRequest,
    RepContactRequest,
    RepQuestionSummary,
    TodayResponse,
)
from app.api.state_schemas import ConversationState
from app.app_data import AppData
from app.persistence.orm import Conversation
from app.persistence.repositories import (
    ConversationRepository,
    NotFoundError,
    OptimisticLockError,
    RepQuestionRepository,
)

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


def _build_response(
    conversation: Conversation, app_data: AppData, rep_questions: RepQuestionRepository
) -> ConversationResponse:
    state = _parse_state(conversation.state)
    result: ComputeResult = compute(state, app_data)
    open_questions = [
        q
        for q in rep_questions.list()
        if q.conversation_id == conversation.id and q.status == "open"
    ]

    today = None
    if result.comparison is not None:
        today = TodayResponse(
            netDisplay=result.comparison.today_net_display,
            breakdown=BreakdownResponse.of(result.comparison.today_breakdown),
        )

    return ConversationResponse(
        id=conversation.id,
        status=_derive_status(rep_questions, conversation.id),
        stateVersion=conversation.state_version,
        busy=False,
        profile=state.profile,
        current=state.current,
        alternatives=state.alternatives,
        missingFields=result.missing,
        profileConsistency=ProfileConsistencyResponse(
            status=result.profile_consistency.value,
            tableGroup=result.profile_consistency_table_group,
        ),
        today=today,
        alternativeResults=[
            AlternativeResponse(
                choice=a.choice,
                label=a.label,
                eligible=a.eligible,
                reason=a.reason,
                netDisplay=a.net_display,
                diffDisplay=a.diff_display,
                explanation=a.explanation,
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
            )
            for q in open_questions
        ],
    )


@router.post("", response_model=ConversationResponse, status_code=201)
def create_conversation(
    db: Session = Depends(get_db), app_data: AppData = Depends(get_app_data)
) -> ConversationResponse:
    conversations = ConversationRepository(db)
    rep_questions = RepQuestionRepository(db)
    conversation = conversations.create()
    return _build_response(conversation, app_data, rep_questions)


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
    return _build_response(conversation, app_data, rep_questions)


def _merge_profile_patch(
    state: ConversationState, patch: ProfilePatchRequest
) -> ConversationState:
    new_profile = state.profile
    if patch.profile is not None:
        merged = new_profile.model_dump()
        merged.update(patch.profile.model_dump(exclude_unset=True))
        new_profile = type(new_profile).model_validate(merged)

    new_current = state.current
    if patch.clearCurrent:
        new_current = None
    elif patch.current is not None:
        new_current = patch.current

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
    return _build_response(conversation, app_data, rep_questions)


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
    new_state = ConversationState(
        profile=current_state.profile,
        current=current_state.current,
        alternatives=body.alternatives,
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
    return _build_response(conversation, app_data, rep_questions)


@router.put("/{conversation_id}/rep-contact", status_code=204, response_model=None)
def set_rep_contact(
    conversation_id: uuid.UUID,
    body: RepContactRequest,
    db: Session = Depends(get_db),
) -> None:
    """Q2: write-only for the employee - never echoed back by this endpoint
    or included in ``GET .../{id}`` (SEC-08)."""
    conversations = ConversationRepository(db)
    try:
        conversations.set_rep_contact(conversation_id, {"employeeNumber": body.employeeNumber})
    except NotFoundError as exc:
        raise not_found(
            "CONVERSATION_NOT_FOUND", "השיחה לא נמצאה", conversationId=str(conversation_id)
        ) from exc
