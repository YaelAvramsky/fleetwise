"""AGENT-09/D1: a deterministic, offline provider for tests and demos. It
"replays" a fixed set of Hebrew phrasings into tool calls via keyword/regex
matching - it is not a general NLU engine, and is not meant to understand
arbitrary free text the way the live Anthropic provider does. Its only job is
to drive the orchestrator loop (tool calls -> results -> more calls -> final
text) the same way a real model would, deterministically and with no network
call, so the agent/orchestrator/guard/redaction machinery can be tested and
demoed without an API key (AGENT-09, PLAN.md §5.6).
"""

from __future__ import annotations

import json
import re
import uuid
from decimal import Decimal, InvalidOperation

from app.agent.llm_port import LLMMessage, LLMResponse, ToolCall, ToolSpec
from app.app_data import AppData
from app.data.catalogue import CatalogueCar, cars_named_in
from app.data.occupations import occupation_name_forms

_ESTIMATE_TRIGGERS = (
    "תעריכי",
    "תעריך",
    "נחשי",
    "נחש ",
    "בקירוב",
    "סתם מספר",
    "רק הערכה",
    "בערך תגידי",
)

_FIELD_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("base_salary", re.compile(r"בסיס[^0-9]{0,12}([\d,]+)")),
    ("commissions", re.compile(r"עמלות[^0-9]{0,12}([\d,]+)")),
    ("bonus", re.compile(r"בונוס[^0-9]{0,12}([\d,]+)")),
    ("pension_rate_percent", re.compile(r"פנסי[^0-9%]{0,12}([\d.]+)\s*%")),
    ("study_fund_rate_percent", re.compile(r"קרן השתלמות[^0-9%]{0,12}([\d.]+)\s*%")),
    ("credit_points", re.compile(r"([\d.]+)\s*נקוד(?:ות|ת) זיכוי")),
    ("children_up_to_max_age", re.compile(r"([\d]+)\s*ילדים")),
)
_GROUP_PATTERN = re.compile(r"קבוצה\s*([אבגד])")
_MAINTENANCE_PATTERN = re.compile(r"אחזקת?\s*רכב[^0-9]{0,10}([\d,]+)")
_PARTICIPATION_PATTERN = re.compile(r"השתתפות[^0-9]{0,10}([\d,]+)")
_REG_YEAR_PATTERN = re.compile(r"\b(20\d{2})\b")

_MISSING_FIELD_QUESTIONS: dict[str, str] = {
    "group": "באיזו קבוצת זכאות את/ה (א-ד)?",
    "occupation": "מה העיסוק שלך?",
    "base_salary": "מה שכר הבסיס החודשי שלך?",
    "commissions": "יש עמלות החודש? אם לא, אפשר לכתוב 0.",
    "bonus": "יש בונוס החודש? אם לא, אפשר לכתוב 0.",
    "pension_rate_percent": "כמה אחוז פנסיה מופרש מהשכר שלך?",
    "study_fund_rate_percent": "כמה אחוז קרן השתלמות מופרש מהשכר שלך? אם אין, אפשר לכתוב 0.",
    "credit_points": "כמה נקודות זיכוי יש לך?",
    "children_up_to_max_age": "כמה ילדים עד גיל {child_max_age} יש לך?",
    "current_situation": "מה הרכב שלך היום (תוצר, דגם, שנת רישום), או שאין לך רכב / יש לך ויתור?",
    "current_participation": "כמה את/ה משתתפ/ת היום בעלות הרכב?",
}

_FAMILY_CAR_NAMES = {"CARNIVAL": "CAR-19", "SANTA FE": "CAR-20"}

# A kind of car without a model name (SPEC script: "אני שוקל לעבור לרכב חשמלי").
# It is answered with the matching catalogue list and a question - never by
# picking a car for the employee.
_KIND_REQUESTS: tuple[tuple[str, dict[str, object]], ...] = (
    ("חשמלי", {"electricOnly": True}),
    ("ברוכת ילדים", {"includeFamily": True}),
    ("מסלול משפחתי", {"includeFamily": True}),
    ("רכב אחר", {}),
)

_NARROWING_ATTRIBUTE_LABELS: dict[str, str] = {
    "modelDescription": "תאור הדגם",
    "listPrice": "מחיר המחירון",
    "valueOfUse": "שווי השימוש מהתלוש",
}


def _new_call(name: str, arguments: dict[str, object]) -> ToolCall:
    return ToolCall(id=uuid.uuid4().hex[:8], name=name, arguments=arguments)


def _last_user_text(messages: list[LLMMessage]) -> str:
    for message in reversed(messages):
        if message.role == "user":
            return message.content or ""
    return ""


def _calls_since_last_user(messages: list[LLMMessage]) -> list[ToolCall]:
    calls: list[ToolCall] = []
    for message in reversed(messages):
        if message.role == "user":
            break
        if message.role == "assistant" and message.tool_call is not None:
            calls.append(message.tool_call)
    return calls


def _last_tool_result(messages: list[LLMMessage], name: str) -> dict[str, object] | None:
    for i in range(len(messages) - 1, -1, -1):
        message = messages[i]
        if (
            message.role == "assistant"
            and message.tool_call is not None
            and message.tool_call.name == name
        ):
            for j in range(i + 1, len(messages)):
                if messages[j].role == "tool" and messages[j].tool_call_id == message.tool_call.id:
                    content = messages[j].content or "{}"
                    result: dict[str, object] = json.loads(content)
                    return result
    return None


def _extract_profile_fields(text: str) -> dict[str, object]:
    fields: dict[str, object] = {}
    group_match = _GROUP_PATTERN.search(text)
    if group_match:
        fields["group"] = group_match.group(1)
    for field_name, pattern in _FIELD_PATTERNS:
        match = pattern.search(text)
        if match:
            raw = match.group(1).replace(",", "")
            try:
                value: object = int(raw) if field_name == "children_up_to_max_age" else float(raw)
            except ValueError:
                continue
            fields[field_name] = value
    return fields


def _match_occupation(text: str, app_data: AppData) -> str | None:
    for occupation in sorted(app_data.occupations, key=lambda o: -len(o.name)):
        forms = {occupation.name} | occupation_name_forms(occupation.name)
        if any(form in text for form in forms):
            return occupation.name
    return None


def _match_catalogue_car(text: str, app_data: AppData) -> CatalogueCar | None:
    upper = text.upper()
    for car in sorted(app_data.catalogue, key=lambda c: -len(c.model_name)):
        if car.model_name.upper() in upper:
            return car
    return None


def _extract_decimal(pattern: re.Pattern[str], text: str) -> Decimal | None:
    match = pattern.search(text)
    if not match:
        return None
    try:
        return Decimal(match.group(1).replace(",", ""))
    except InvalidOperation:
        return None


class ScriptedProvider:
    """Implements ``LLMPort`` structurally (see ``llm_port.py``)."""

    def __init__(self, app_data: AppData) -> None:
        self._app_data = app_data

    def complete(
        self, *, system: str, messages: list[LLMMessage], tools: list[ToolSpec]
    ) -> LLMResponse:
        del system  # the scripted provider does not need the system prompt
        text = _last_user_text(messages)

        if not tools:
            # Continuation calls (app/agent/continuation.py) offer no tools -
            # there is nothing left to compute, only a follow-up to write.
            # The "user" message is actually the deterministic event
            # description continuation.py built, already fully grounded, so
            # relaying it is both correct and trivially guard-safe.
            return LLMResponse(text=text)

        calls_this_turn = {c.name for c in _calls_since_last_user(messages)}
        app_data = self._app_data

        if any(trigger in text for trigger in _ESTIMATE_TRIGGERS) and not calls_this_turn:
            return LLMResponse(
                text=(
                    "אני לא מעריכה ולא מנחשת סכומים - אני יכולה לחשב רק לפי נתונים אמיתיים. "
                    "אפשר למלא את הפרטים החסרים ואז אני אחשב בדיוק?"
                )
            )

        # 1. Profile fields (salary components, occupation, group).
        fields = _extract_profile_fields(text)
        occupation = _match_occupation(text, app_data)
        if occupation:
            fields["occupation"] = occupation
        if fields and "update_profile" not in calls_this_turn:
            return LLMResponse(tool_call=_new_call("update_profile", fields))

        # 2. Current-situation statements ("today").
        if (
            "set_current_situation" not in calls_this_turn
            and "resolve_current_vehicle" not in calls_this_turn
        ):
            today_call = self._today_situation_call(text)
            if today_call is not None:
                return LLMResponse(tool_call=today_call)

        # 3. "Can't identify my car" -> escalate, only if a resolution this
        #    conversation already came back ambiguous/not_found.
        if ("לא יודע" in text or "לא זוכר" in text or "אין לי את הפרטים" in text) and (
            "ask_representative" not in calls_this_turn
        ):
            last_resolution = _last_tool_result(messages, "resolve_current_vehicle")
            if last_resolution and last_resolution.get("status") in ("ambiguous", "not_found"):
                return LLMResponse(
                    tool_call=_new_call(
                        "ask_representative",
                        {
                            "kind": "vehicle_identification",
                            "target": {"scenario": "today", "field": "vehicle"},
                        },
                    )
                )

        # 3b. Explicitly asking to escalate a still-missing current-car
        #     participation (never guessed, BR-12/AGENT-06).
        ask_rep_phrases = ("תשאלי את הנציג", "תשאל את הנציג", "אין לי את הסכום")
        if any(p in text for p in ask_rep_phrases) and "ask_representative" not in calls_this_turn:
            return LLMResponse(
                tool_call=_new_call(
                    "ask_representative",
                    {
                        "kind": "participation_amount",
                        "target": {"scenario": "today", "field": "participation"},
                    },
                )
            )

        # 4. Explicit "keep the conflicting group" -> escalate profile_consistency.
        if ("תשאירו" in text or "זה נכון" in text or "אני שומר" in text) and (
            "ask_representative" not in calls_this_turn
        ):
            last_compare = _last_tool_result(messages, "compare") or _last_tool_result(
                messages, "update_profile"
            )
            if last_compare and last_compare.get("profileConsistency") in (
                "mismatch",
                "not_in_table",
            ):
                return LLMResponse(
                    tool_call=_new_call(
                        "ask_representative",
                        {
                            "kind": "profile_consistency",
                            "target": {"scenario": "today", "field": "group"},
                        },
                    )
                )

        # 5. Disputing a participation amount already shown.
        if ("לא נכונה" in text or "טעות" in text) and "השתתפות" in text and (
            "ask_representative" not in calls_this_turn
        ):
            last_compare_call = next(
                (
                    c
                    for c in reversed(messages)
                    if c.role == "assistant" and c.tool_call and c.tool_call.name == "compare"
                ),
                None,
            )
            choices = (
                last_compare_call.tool_call.arguments.get("choices", [])
                if last_compare_call and last_compare_call.tool_call
                else []
            )
            if choices:
                return LLMResponse(
                    tool_call=_new_call(
                        "ask_representative",
                        {
                            "kind": "participation_amount",
                            "target": {"scenario": f"alt:{choices[0]}", "field": "participation"},
                        },
                    )
                )

        # 6. Non-catalogue car mention ("search for my car") - explicit trigger.
        non_catalogue_mention = "לא מהקטלוג" in text or "דגם ישן" in text
        if non_catalogue_mention and "resolve_current_vehicle" not in calls_this_turn:
            reg_year_match = _REG_YEAR_PATTERN.search(text)
            words = [w for w in re.split(r"\s+", text) if w.isascii() and w.isalpha()]
            # The Latin model/trade name (the CSV's `commercial_name` field)
            # is the more useful search key here - the manufacturer name in
            # the CSV is Hebrew, so a Latin word would never match it.
            commercial_name = words[0] if words else None
            return LLMResponse(
                tool_call=_new_call(
                    "resolve_current_vehicle",
                    {
                        "commercialName": commercial_name,
                        "regYear": reg_year_match.group(1) if reg_year_match else None,
                    },
                )
            )

        # 7. Alternative request (another car / electric / family / waiver).
        alt_choice = self._alternative_choice(text)
        if alt_choice and "compare" not in calls_this_turn:
            return LLMResponse(tool_call=_new_call("compare", {"choices": [alt_choice]}))

        # 7b. A kind of car with no model named: find what is missing, then
        #     (once the group is known) list the matching cars and ask.
        pending_kind = self._pending_kind_request(messages)
        if pending_kind is not None:
            if "compare" not in calls_this_turn and "list_catalogue" not in calls_this_turn:
                return LLMResponse(tool_call=_new_call("compare", {"choices": []}))
            probe = _last_tool_result(messages, "compare") or {}
            missing = probe.get("missingFields")
            group_known = not (isinstance(missing, list) and "group" in missing)
            if "list_catalogue" not in calls_this_turn and group_known:
                return LLMResponse(tool_call=_new_call("list_catalogue", pending_kind))

        # 8. After update_profile/set_current_situation with no alternative
        #    mentioned yet, probe missing fields via an empty compare().
        probed_profile_or_car = calls_this_turn & {"update_profile", "set_current_situation"}
        if probed_profile_or_car and "compare" not in calls_this_turn:
            return LLMResponse(tool_call=_new_call("compare", {"choices": []}))

        # 9. Compose the final reply from whatever the last tool told us.
        return LLMResponse(text=self._compose_reply(messages))

    def _today_situation_call(self, text: str) -> ToolCall | None:
        if "היום" not in text and "כרגע" not in text and "נוכחי" not in text:
            return None
        reg_year_match = _REG_YEAR_PATTERN.search(text)
        participation = _extract_decimal(_PARTICIPATION_PATTERN, text)

        if "ויתור" in text or "אחזקה" in text:
            maintenance = _extract_decimal(_MAINTENANCE_PATTERN, text)
            if maintenance is not None:
                return _new_call(
                    "set_current_situation", {"kind": "waiver", "maintenance": float(maintenance)}
                )
            return None

        if "אין לי רכב" in text:
            return _new_call("set_current_situation", {"kind": "no_car"})

        car = _match_catalogue_car(text, self._app_data)
        if car is not None and reg_year_match is not None:
            args: dict[str, object] = {
                "kind": "catalogue_car",
                "carId": car.id,
                "confirmedRegYear": reg_year_match.group(1),
            }
            if participation is not None:
                args["participation"] = float(participation)
            return _new_call("set_current_situation", args)
        return None

    def _alternative_choice(self, text: str) -> str | None:
        triggers = (
            "לעבור ל",
            "מעניין אותי",
            "רוצה לבדוק",
            "רוצה לקחת",
            "אם אקח",
            "אם אחליף",
            "חלופה",
        )
        has_trigger = any(t in text for t in triggers)

        for name, car_id in _FAMILY_CAR_NAMES.items():
            if name in text.upper():
                return car_id

        car = _match_catalogue_car(text, self._app_data)
        if car is not None and (has_trigger or "היום" not in text):
            return car.id

        if "ויתור" in text and "היום" not in text and has_trigger:
            return "waiver"
        if "לוותר על הרכב" in text:
            return "waiver"
        return None

    def _compose_reply(self, messages: list[LLMMessage]) -> str:
        # What this turn just did decides the reply. Falling through to an older
        # compare result would, after an escalation, repeat the alternative's net
        # that is now withheld (BR-11) instead of saying the rep was asked.
        calls_this_turn = _calls_since_last_user(messages)
        latest_call = calls_this_turn[0].name if calls_this_turn else None
        if latest_call == "ask_representative":
            rep_reply = self._rep_reply(messages)
            if rep_reply is not None:
                return rep_reply
        if latest_call == "resolve_current_vehicle":
            resolution_reply = self._resolution_reply(messages)
            if resolution_reply is not None:
                return resolution_reply
        if latest_call == "list_catalogue":
            return self._catalogue_reply(messages)

        compare_result = _last_tool_result(messages, "compare")
        if compare_result:
            missing = compare_result.get("missingFields") or []
            if isinstance(missing, list) and missing:
                field = str(missing[0])
                question = _MISSING_FIELD_QUESTIONS.get(field, f"עוד צריך: {field}")
                return question.replace(
                    "{child_max_age}", str(self._app_data.rules.familyTrack.childMaxAge)
                )

            consistency = compare_result.get("profileConsistency")
            if consistency in ("mismatch", "not_in_table"):
                return (
                    "הקבוצה שהזנת לא תואמת את טבלת העיסוקים עבור העיסוק שלך. "
                    "אפשר לתקן את הקבוצה, או לאשר שהנתון נכון ואני אשלח שאלה לנציג."
                )

            alternatives = compare_result.get("alternatives") or []
            today_net = compare_result.get("todayNetDisplay")
            parts: list[str] = []
            if isinstance(today_net, int):
                parts.append(f"היום: נטו {today_net:,} ₪")
            for alt in alternatives if isinstance(alternatives, list) else []:
                if not isinstance(alt, dict):
                    continue
                label = alt.get("label") or alt.get("choice")
                if alt.get("eligible") is False:
                    parts.append(f"{label}: לא ניתן לבחור - {alt.get('reason')}")
                elif alt.get("status") == "pending_rep":
                    parts.append(f"{label}: ממתין לתשובת הנציג/ה")
                elif isinstance(net := alt.get("netDisplay"), int):
                    diff = alt.get("diffDisplay")
                    explanation = alt.get("explanation") or ""
                    summary = f"{label}: נטו {net:,} ₪ (הפרש {diff:+,d} ₪). {explanation}"
                    parts.append(summary.strip())
            if parts:
                return " · ".join(parts)

        resolution_reply = self._resolution_reply(messages)
        if resolution_reply is not None:
            return resolution_reply

        rep_reply = self._rep_reply(messages)
        if rep_reply is not None:
            return rep_reply

        return "באיזו קבוצת זכאות את/ה (א-ד), ומה שכר הבסיס החודשי שלך?"

    def _pending_kind_request(self, messages: list[LLMMessage]) -> dict[str, object] | None:
        """The latest employee request for a kind of car that named no model,
        until the matching cars have been listed after it."""
        pending: dict[str, object] | None = None
        for message in messages:
            if message.role == "user":
                text = message.content or ""
                if cars_named_in(text, self._app_data.catalogue):
                    pending = None
                    continue
                kind = next((args for word, args in _KIND_REQUESTS if word in text), None)
                if kind is not None:
                    pending = dict(kind)
            elif (
                message.role == "assistant"
                and message.tool_call is not None
                and message.tool_call.name == "list_catalogue"
            ):
                pending = None
        return pending

    def _catalogue_reply(self, messages: list[LLMMessage]) -> str:
        """SPEC script step 3: what is still missing, plus the catalogue for the
        employee's group and lower, and the question which car to check."""
        listing = _last_tool_result(messages, "list_catalogue") or {}
        cars = listing.get("cars")
        lines: list[str] = []
        probe = _last_tool_result(messages, "compare") or {}
        missing = probe.get("missingFields") or []
        if isinstance(missing, list) and missing:
            question = _MISSING_FIELD_QUESTIONS.get(str(missing[0]), "")
            lines.append(
                question.replace(
                    "{child_max_age}", str(self._app_data.rules.familyTrack.childMaxAge)
                )
            )
        if not isinstance(cars, list) or not cars:
            lines.append("לא מצאתי בקטלוג רכבים שמתאימים לבקשה ולקבוצה שלך.")
            return "\n".join(line for line in lines if line)
        listed_call = next(
            (
                m.tool_call
                for m in reversed(messages)
                if m.role == "assistant"
                and m.tool_call is not None
                and m.tool_call.name == "list_catalogue"
            ),
            None,
        )
        family_only = bool(listed_call and listed_call.arguments.get("includeFamily"))
        if family_only:
            lines.append("אלה הרכבים במסלול ברוכת ילדים:")
        else:
            lines.append("אלה הרכבים בקטלוג שמתאימים לבקשה, מהקבוצה שלך ומקבוצות נמוכות ממנה:")
        for car in cars:
            if isinstance(car, dict) and (car.get("isFamilyCar") or not family_only):
                lines.append(
                    f"- {car.get('modelName')} ({car.get('regYear')}), "
                    f"{car.get('manufacturerName')}, קבוצה {car.get('group')}, "
                    f"השתתפות {car.get('employeeParticipationDefault')} ₪"
                )
        lines.append("איזה מהם לבדוק? אפשר לבחור כמה - כתוב/כתבי את שם הדגם.")
        return "\n".join(line for line in lines if line)

    @staticmethod
    def _resolution_reply(messages: list[LLMMessage]) -> str | None:
        resolution = _last_tool_result(messages, "resolve_current_vehicle")
        if not resolution:
            return None
        status = resolution.get("status")
        if status == "ambiguous":
            attr_list = resolution.get("distinguishingAttributes")
            labels = [
                _NARROWING_ATTRIBUTE_LABELS.get(str(a), str(a))
                for a in (attr_list if isinstance(attr_list, list) else [])
            ]
            detail = f" ({', '.join(labels)})" if labels else ""
            return (
                f"יש כמה רכבים תואמים במאגר - אפשר לפרט עוד{detail}? "
                "אם אין לך את הפרטים, אני אשלח שאלה לנציג."
            )
        if status == "not_found":
            return "לא מצאתי רכב תואם במאגר - יש פרטים נוספים, או שאפשר לשלוח שאלה לנציג?"
        return None

    @staticmethod
    def _rep_reply(messages: list[LLMMessage]) -> str | None:
        rep_result = _last_tool_result(messages, "ask_representative")
        if not rep_result:
            return None
        if rep_result.get("error") == "MISSING_REP_CONTACT":
            return (
                "כדי שהנציג יוכל לבדוק, צריך את מספר העובד שלך. "
                "אפשר למלא אותו בשדה שנפתח במסך, ומיד אחרי השמירה אשלח את השאלה לנציג."
            )
        if rep_result.get("error") == "ALREADY_ASKED":
            return "השאלה כבר נשלחה לנציג וממתינה לתשובה. ההשוואה תתעדכן כאן כשתגיע תשובה."
        if rep_result.get("status") == "created":
            if rep_result.get("blocking"):
                return (
                    "חסר לי את הנתון הזה, שאלתי את הנציג. "
                    "בינתיים הנה המצב הנוכחי שלך, והחלופה תתעדכן כשתגיע תשובה."
                )
            return "שלחתי את השאלה לנציג."
        return None
