"""SEC-07: the output guard. No ungrounded amount or eligibility verdict may
reach the employee, and no ungrounded amount may reach the engine.

Three independent checks:
1. ``extract_numbers``/``is_grounded`` - every number in LLM-authored text
   must, after normalising thousands separators, ``₪``, sign and ``%``,
   already appear in the employee's own messages or in a tool/event result
   sent to the LLM in this conversation (never in the LLM's *own* prior text,
   which would let a fabricated number "launder" itself by being repeated).
2. ``VERDICT_PHRASES`` - eligibility-verdict wording is rejected outright in
   free LLM text, because a verdict only ever reaches the employee through
   ``domain.eligibility``/``domain.explain_he`` templates relayed verbatim via
   a tool result (AGENT-04).
3. ``check_numeric_grounding`` - the mirror check for input: a numeric value
   the LLM wants to write with ``update_profile`` must appear in the
   employee's own messages, or the tool rejects it (SEC-07(3)).
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

from app.config.rules_schema import RulesConfig

# Deliberately not grouped by punctuation beyond "," and ".", since every
# amount in this domain is plain decimal (no scientific notation, no spaces
# as thousands separators in Hebrew UI text).
_NUMBER_PATTERN = re.compile(r"[-+]?\d[\d,]*(?:\.\d+)?")
# An ordered-list marker ("1. ", "2) ") at the start of a line numbers the
# model's own list items; it is not a claim about the employee's data. Live
# models format questions this way, and every marker used to be rejected as
# an invented number. Amounts inside the item are still checked.
_LIST_MARKER_PATTERN = re.compile(r"^[ \t]*\d{1,2}[.)](?=[ \t])", re.MULTILINE)

# Hebrew eligibility-verdict phrasings. None of these appear in
# `domain.explain_he`'s own templates, so any occurrence in free LLM text is
# necessarily the model's own (ungrounded) claim, never a relayed template.
VERDICT_PHRASES: tuple[str, ...] = (
    "את/ה זכאי/ת",
    "אתה זכאי",
    "את זכאית",
    "אינך זכאי/ת",
    "אינך זכאי",
    "אינך זכאית",
    "לא זכאי/ת",
    "לא זכאי ל",
    "לא זכאית ל",
    "מותר לך לוותר",
    "אסור לך לוותר",
    "אינך יכול/ה לוותר",
    "אינך יכול לוותר",
    "אינך יכולה לוותר",
    "את/ה זכאי/ת למסלול",
)


def _normalize_token(token: str) -> Decimal | None:
    cleaned = token.lstrip("+-").replace(",", "")
    if not cleaned or cleaned == ".":
        return None
    try:
        return abs(Decimal(cleaned))
    except InvalidOperation:
        return None


def extract_numbers(text: str) -> set[Decimal]:
    """Every bare number in ``text``, normalised (sign stripped, thousands
    separators removed) and compared as an absolute value - SEC-07 explicitly
    normalises sign along with ``₪``/``%``/commas before comparing."""
    numbers: set[Decimal] = set()
    for match in _NUMBER_PATTERN.finditer(text):
        value = _normalize_token(match.group())
        if value is not None:
            numbers.add(value)
    return numbers


def check_output_text(text: str, grounded_numbers: set[Decimal]) -> list[str]:
    """Returns a list of violation descriptions (empty = clean). Never
    raises - the orchestrator decides what to do with a non-empty result."""
    violations: list[str] = []
    for phrase in VERDICT_PHRASES:
        if phrase in text:
            violations.append(f"ungrounded_verdict_phrase:{phrase}")
    for number in extract_numbers(_LIST_MARKER_PATTERN.sub("", text)):
        if number not in grounded_numbers:
            violations.append(f"ungrounded_number:{number}")
    return violations


def rules_grounded_numbers(rules: RulesConfig) -> set[Decimal]:
    """Config values the system prompt tells the model to mention: it asks for
    the children "up to age N", and models repeat the age in that question.
    They come from the rules file, not from the model, so they are grounded
    like a tool result. Kept to this one value on purpose; every other number
    still has to come from the employee or a tool."""
    return {Decimal(rules.familyTrack.childMaxAge)}


# "אין עמלות", "ובלי בונוס", "ללא קרן השתלמות", "אין לי ילדים": a field the
# employee says is zero in words. It grounds exactly that 0 - for the stored
# value and for a reply that repeats it - and nothing else.
_ZERO_FIELD_WORDS: dict[str, str] = {
    "commissions": r"עמלות|עמלה",
    "bonus": r"בונוס",
    "study_fund_rate_percent": r"קרן\s+השתלמות|קה[\"״]ש",
    "pension_rate_percent": r"פנסיה",
    "children_up_to_max_age": r"ילדים",
}
_NONE_PREFIX = r"(?:אין(?:\s+לי)?|בלי|ללא)\s+"


def fields_stated_as_none(text: str) -> set[str]:
    return {
        field
        for field, words in _ZERO_FIELD_WORDS.items()
        if re.search(_NONE_PREFIX + f"(?:{words})", text)
    }


def check_numeric_grounding(value: Decimal, employee_text: str, field: str | None = None) -> bool:
    """SEC-07(3): a numeric value the agent wants to write via
    ``update_profile`` must appear in the employee's own messages - or be 0
    for a field the employee said they do not have."""
    if abs(value) in extract_numbers(employee_text):
        return True
    return value == 0 and field is not None and field in fields_stated_as_none(employee_text)
