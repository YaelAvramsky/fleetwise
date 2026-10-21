"""Thousands separators in advisor chat amounts (Phase 8 UX finding 2)."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.agent.amount_format import format_shekel_amounts
from app.agent.guard import check_output_text, extract_numbers


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("היום: נטו 11032 ₪", "היום: נטו 11,032 ₪"),
        ("(הפרש +1207 ₪)", "(הפרש +1,207 ₪)"),
        ("הפרש -3522 ₪ בחודש", "הפרש -3,522 ₪ בחודש"),
        ("נטו 11032 ש\"ח", "נטו 11,032 ש\"ח"),
        ("סכום של ₪11032 ו-₪ 5078", "סכום של ₪11,032 ו-₪ 5,078"),
        ("נטו 1234567 ₪", "נטו 1,234,567 ₪"),
    ],
)
def test_amounts_next_to_a_currency_marker_get_thousands_separators(
    text: str, expected: str
) -> None:
    assert format_shekel_amounts(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "נטו 11,032 ₪ (הפרש +661 ₪)",  # already formatted / three digits
        "COROLLA CROSS, שנת 2025, השתתפות 300",  # a year, not next to ₪
        "פנסיה 6%, קרן השתלמות 2.5%",
        "מפתח 01014/00003",  # zero-padded codes
        "נטו 11031.82 ₪",  # a decimal is never regrouped
    ],
)
def test_everything_else_is_left_as_written(text: str) -> None:
    assert format_shekel_amounts(text) == text


def test_the_guard_accepts_a_formatted_reply_grounded_in_raw_tool_numbers() -> None:
    tool_result = (
        '{"todayNetDisplay": 11032, "label": "ATTO 3 (2025)", "netDisplay": 11693, '
        '"diffDisplay": 661}'
    )
    reply = format_shekel_amounts("היום: נטו 11032 ₪ · ATTO 3 (2025): נטו 11693 ₪ (הפרש +661 ₪)")

    assert "11,032 ₪" in reply and "11,693 ₪" in reply and "+661 ₪" in reply
    assert check_output_text(reply, extract_numbers(tool_result)) == []


@given(st.integers(min_value=1000, max_value=10**9), st.sampled_from(["+", "-", ""]))
def test_formatting_never_changes_the_numbers_the_guard_sees(amount: int, sign: str) -> None:
    text = f"הפרש {sign}{amount} ₪"
    assert extract_numbers(format_shekel_amounts(text)) == extract_numbers(text)
