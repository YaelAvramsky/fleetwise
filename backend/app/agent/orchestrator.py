"""The agent turn loop (AGENT-01..11, PLAN.md §5.5 step 1). One employee
message in, zero or more tool calls (each persisted as it happens), one final
assistant message out - guarded (SEC-07) before it is ever written.

Concurrency (PER-05) is the caller's job: ``app.api.routers.conversations``
acquires the turn lease before calling :func:`run_turn` and releases it
(fenced on the token) after, inside the same request transaction.
"""

from __future__ import annotations

import json
import logging
import uuid
from decimal import Decimal
from time import monotonic

from sqlalchemy.orm import Session

from app.agent.amount_format import format_shekel_amounts
from app.agent.guard import (
    check_output_text,
    extract_numbers,
    fields_stated_as_none,
    rules_grounded_numbers,
)
from app.agent.llm_factory import get_llm_provider
from app.agent.llm_port import LLMError, LLMMessage, LLMPort, LLMResponse, ToolCall
from app.agent.prompts import system_prompt_he
from app.agent.redaction import redact
from app.agent.tools import (
    TOOL_SPECS,
    ToolContext,
    execute_tool,
    failed_vehicle_search_from_history,
    vehicle_keys_from_history,
)
from app.api.state_schemas import ConversationState
from app.app_data import AppData
from app.persistence.orm import Message
from app.persistence.repositories import MessageRepository, RepQuestionRepository
from app.settings import settings

logger = logging.getLogger(__name__)

# An `event` row the rep-answer endpoint appends (§5.5 step 3): shown to the
# employee as the rep's own words, and replayed to the LLM labelled as such.
REP_ANSWER_EVENT = "rep_answer"
REP_ANSWER_LLM_PREFIX = "תשובת הנציג/ה"

STEP_CAP_FALLBACK_TEXT = "אני צריכה עוד רגע עם זה - אפשר לשאול שוב בניסוח אחר או מפורט יותר?"
GUARD_FALLBACK_TEXT = (
    "אני לא יכולה לאשר את התשובה הזו באופן אוטומטי כרגע. אם חסר לי נתון, ספר/י לי אותו ואני אבדוק."
)
# SEC-06: the LLM failed, timed out or sent an unusable reply. Whatever the
# turn's tools already saved stays saved, and the screen's own controls
# (profile, current car, alternatives) recompute without the LLM.
LLM_UNAVAILABLE_TEXT = (
    "שירות השיחה אינו זמין כרגע. הנתונים שמסרת נשמרו, ואפשר להמשיך לעדכן אותם "
    "ולחשב השוואה ישירות מהמסך. נסה/י לכתוב שוב בעוד רגע."
)
# AGENT-12: the turn used up settings.agent_turn_budget_seconds.
TURN_BUDGET_FALLBACK_TEXT = (
    "זה לוקח לי יותר זמן מהרגיל. מה שכבר עודכן נשמר ומופיע במסך - אפשר לשלוח את השאלה שוב."
)
# Q2: the employee number arrived and the question it was holding back was sent.
REP_CONTACT_SENT_TEXT = (
    "תודה, מספר העובד/ת נשמר ושלחתי את השאלה לנציג/ה. "
    "בינתיים הנה המצב הנוכחי שלך, וההשוואה תתעדכן כאן כשתגיע תשובה."
)


def _message_text(row: Message) -> str:
    content = row.content
    if row.role in ("user", "event"):
        return str(content.get("text", ""))
    if row.role == "assistant" and "tool" not in content:
        return str(content.get("text", ""))
    return ""


def _rows_to_llm_messages(rows: list[Message]) -> list[LLMMessage]:
    out: list[LLMMessage] = []
    for row in rows:
        content = row.content
        if row.role == "event" and content.get("type") == REP_ANSWER_EVENT:
            text = f"[{REP_ANSWER_LLM_PREFIX}] {content.get('text', '')}"
            out.append(LLMMessage(role="user", content=text))
        elif row.role in ("user", "event"):
            out.append(LLMMessage(role="user", content=str(content.get("text", ""))))
        elif row.role == "assistant":
            if "tool" in content:
                out.append(
                    LLMMessage(
                        role="assistant",
                        tool_call=ToolCall(
                            id=str(content["callId"]),
                            name=str(content["tool"]),
                            arguments=dict(content.get("args", {})),
                        ),
                    )
                )
            else:
                out.append(LLMMessage(role="assistant", content=str(content.get("text", ""))))
        elif row.role == "tool":
            out.append(
                LLMMessage(
                    role="tool",
                    tool_call_id=str(content.get("callId")),
                    tool_name=str(content.get("tool")),
                    content=json.dumps(content.get("result", {}), ensure_ascii=False),
                )
            )
    return out


def _employee_text(rows: list[Message]) -> str:
    return "\n".join(_message_text(r) for r in rows if r.role == "user")


def _grounded_numbers(rows: list[Message]) -> set[Decimal]:
    fragments: list[str] = []
    for row in rows:
        if row.role in ("user", "event"):
            fragments.append(_message_text(row))
        elif row.role == "tool":
            fragments.append(json.dumps(row.content.get("result", {}), ensure_ascii=False))
    return extract_numbers("\n".join(fragments))


def _tool_context(
    conversation_id: uuid.UUID,
    history_rows: list[Message],
    *,
    db: Session,
    app_data: AppData,
    conversation_state: ConversationState,
    rep_contact: dict[str, object] | None,
    latest_employee_text: str = "",
) -> ToolContext:
    ctx = ToolContext(
        app_data=app_data,
        state=conversation_state,
        employee_text=_employee_text(history_rows),
        latest_employee_text=latest_employee_text,
        rep_contact=rep_contact,
        open_questions=[
            (q.kind, (q.target or {}).get("scenario"))
            for q in RepQuestionRepository(db).list_open(conversation_id)
        ],
    )
    records = [(r.role, r.content) for r in history_rows]
    ctx.seen_vehicle_keys = vehicle_keys_from_history(records)
    failed_search = failed_vehicle_search_from_history(records)
    if failed_search is not None:
        ctx.blocked_evidence["vehicle_identification"] = True
        ctx.failed_vehicle_search = failed_search
    return ctx


def _question_held_for_rep_contact(history_rows: list[Message]) -> dict[str, object] | None:
    """The arguments of the latest ``ask_representative`` call the tool
    refused with ``MISSING_REP_CONTACT``, if any."""
    calls: dict[str, dict[str, object]] = {}
    held: dict[str, object] | None = None
    for row in history_rows:
        content = row.content
        if content.get("tool") != "ask_representative":
            continue
        if row.role == "assistant" and isinstance(content.get("args"), dict):
            calls[str(content.get("callId"))] = content["args"]
        elif row.role == "tool":
            result = content.get("result")
            if isinstance(result, dict) and result.get("error") == "MISSING_REP_CONTACT":
                held = calls.get(str(content.get("callId")))
    return held


def send_question_held_for_rep_contact(
    conversation_id: uuid.UUID,
    *,
    db: Session,
    app_data: AppData,
    conversation_state: ConversationState,
    rep_contact: dict[str, object] | None,
) -> list[dict[str, object]]:
    """Q2: an identifying question waits for the employee number. Once it is
    stored, the waiting question is sent at once instead of the employee
    asking again in the chat. No LLM call: the same ``ask_representative``
    tool re-checks it deterministically - it is sent only if it is still
    blocked and not already open - and a fixed message tells the employee.
    Returns the rep-question specs to create, like :func:`run_turn`; the
    caller holds the turn lease."""
    messages_repo = MessageRepository(db)
    history_rows = messages_repo.list_for_conversation(conversation_id)
    held_args = _question_held_for_rep_contact(history_rows)
    if held_args is None:
        return []

    ctx = _tool_context(
        conversation_id,
        history_rows,
        db=db,
        app_data=app_data,
        conversation_state=conversation_state,
        rep_contact=rep_contact,
    )
    result = execute_tool("ask_representative", dict(held_args), ctx)
    outcome = result.llm_view.get("status") or result.llm_view.get("error") or "-"
    logger.info("rep_contact_resend conversation=%s outcome=%s", conversation_id, outcome)
    if result.llm_view.get("status") != "created":
        return []

    call_id = f"rep-contact-{uuid.uuid4().hex[:12]}"
    call_record = {"tool": "ask_representative", "args": held_args, "callId": call_id}
    messages_repo.append(conversation_id, role="assistant", content=call_record)
    result_record = {"tool": "ask_representative", "callId": call_id, "result": result.llm_view}
    messages_repo.append(conversation_id, role="tool", content=result_record)
    messages_repo.append(conversation_id, role="assistant", content={"text": REP_CONTACT_SENT_TEXT})
    return [
        {"kind": q.kind, "target": q.target, "context": q.context, "question_text": q.question_text}
        for q in ctx.pending_rep_questions
    ]


def run_turn(
    conversation_id: uuid.UUID,
    employee_text_raw: str,
    *,
    db: Session,
    app_data: AppData,
    conversation_state: ConversationState,
    rep_contact: dict[str, object] | None,
) -> tuple[ConversationState, list[dict[str, object]]]:
    """Runs one employee turn. Returns the (possibly updated) conversation
    state and the list of rep-question specs the agent decided to create
    (``[{"kind", "target", "context", "question_text"}, ...]``) - the caller
    persists both in the same transaction that releases the turn lease."""
    llm: LLMPort = get_llm_provider(app_data)
    system_prompt = system_prompt_he(app_data.rules)
    messages_repo = MessageRepository(db)

    redacted_text = redact(employee_text_raw)
    messages_repo.append(conversation_id, role="user", content={"text": redacted_text})

    history_rows = messages_repo.list_for_conversation(conversation_id)
    llm_messages = _rows_to_llm_messages(history_rows)
    ctx = _tool_context(
        conversation_id,
        history_rows,
        db=db,
        app_data=app_data,
        conversation_state=conversation_state,
        rep_contact=rep_contact,
        latest_employee_text=redacted_text,
    )

    started = monotonic()
    llm_calls = 0
    tool_names: list[str] = []
    violation_kinds: list[str] = []

    def out_of_time() -> bool:
        return monotonic() - started >= settings.agent_turn_budget_seconds

    def complete() -> LLMResponse:
        nonlocal llm_calls
        llm_calls += 1
        try:
            return llm.complete(system=system_prompt, messages=llm_messages, tools=TOOL_SPECS)
        except LLMError as exc:
            _log_llm_error(conversation_id, exc)
            raise

    final_text = STEP_CAP_FALLBACK_TEXT
    outcome = "step_cap"
    for _step in range(settings.agent_max_tool_steps):
        if out_of_time():
            final_text, outcome = TURN_BUDGET_FALLBACK_TEXT, "time_budget"
            break
        try:
            response = complete()
        except LLMError:
            final_text, outcome = LLM_UNAVAILABLE_TEXT, "llm_unavailable"
            break

        if response.tool_call is None:
            candidate_text = response.text or ""
            if not candidate_text.strip():
                final_text, outcome = LLM_UNAVAILABLE_TEXT, "empty_reply"
                break
            grounded = _grounded_numbers_from_messages(llm_messages) | rules_grounded_numbers(
                app_data.rules
            )
            violations = check_output_text(candidate_text, grounded)
            if not violations:
                final_text, outcome = candidate_text, "reply"
                break
            violation_kinds.extend(_violation_kinds(violations))
            # SEC-07: regenerate once with a correction instruction baked
            # into a synthetic message, then fall back to a template.
            final_text, outcome = GUARD_FALLBACK_TEXT, "guard_fallback"
            if out_of_time():
                break
            correction = (
                f"[מערכת: הטקסט נדחה - {violations}. "
                "נסה שוב והשתמש רק בנתונים שכבר הופיעו.]"
            )
            llm_messages.append(LLMMessage(role="user", content=correction))
            try:
                retry = complete()
            except LLMError:
                break
            retry_text = retry.text or ""
            retry_violations = check_output_text(retry_text, grounded)
            if retry.tool_call is None and retry_text.strip() and not retry_violations:
                final_text, outcome = retry_text, "guard_retry_ok"
            else:
                violation_kinds.extend(_violation_kinds(retry_violations))
            break

        call = response.tool_call
        tool_names.append(call.name)
        result = execute_tool(call.name, call.arguments, ctx)
        call_record = {"tool": call.name, "args": call.arguments, "callId": call.id}
        messages_repo.append(conversation_id, role="assistant", content=call_record)
        result_record = {"tool": call.name, "callId": call.id, "result": result.llm_view}
        messages_repo.append(conversation_id, role="tool", content=result_record)
        llm_messages.append(LLMMessage(role="assistant", tool_call=call))
        llm_messages.append(
            LLMMessage(
                role="tool",
                tool_call_id=call.id,
                tool_name=call.name,
                content=json.dumps(result.llm_view, ensure_ascii=False),
            )
        )

    final_text = format_shekel_amounts(final_text)
    messages_repo.append(conversation_id, role="assistant", content={"text": final_text})
    # SEC-04: IDs, counts and event types only - never message text or amounts.
    logger.info(
        "agent_turn conversation=%s outcome=%s llm_calls=%d tools=%s guard_violations=%s "
        "duration_ms=%d",
        conversation_id,
        outcome,
        llm_calls,
        ",".join(tool_names) or "-",
        ",".join(violation_kinds) or "-",
        round((monotonic() - started) * 1000),
    )

    pending_questions: list[dict[str, object]] = [
        {"kind": q.kind, "target": q.target, "context": q.context, "question_text": q.question_text}
        for q in ctx.pending_rep_questions
    ]
    return ctx.state, pending_questions


def _violation_kinds(violations: list[str]) -> list[str]:
    """``"ungrounded_number:11100"`` -> ``"ungrounded_number"``: the kind is
    logged, the rejected value is not (SEC-04, SEC-07)."""
    return [v.split(":", 1)[0] for v in violations]


def _log_llm_error(conversation_id: uuid.UUID, exc: LLMError) -> None:
    # The exception text can echo provider error bodies, so only types are logged.
    cause = exc.__cause__
    logger.warning(
        "agent_llm_error conversation=%s error=%s cause=%s",
        conversation_id,
        type(exc).__name__,
        type(cause).__name__ if cause is not None else "-",
    )


def _grounded_numbers_from_messages(llm_messages: list[LLMMessage]) -> set[Decimal]:
    """Grounding sources, per SEC-07(1): the employee's own messages and any
    tool result - never the model's own prior free text (that would let a
    fabricated number "launder" itself by being repeated)."""
    fragments = [m.content or "" for m in llm_messages if m.role in ("user", "tool")]
    grounded = extract_numbers("\n".join(fragments))
    employee_text = "\n".join(m.content or "" for m in llm_messages if m.role == "user")
    if fields_stated_as_none(employee_text):
        grounded.add(Decimal(0))
    return grounded
