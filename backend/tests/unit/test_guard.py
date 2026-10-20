"""SEC-07: the output guard rejects ungrounded numbers and verdict phrases,
and accepts text whose numbers all trace back to a grounding source."""

from __future__ import annotations

from decimal import Decimal

from app.agent.guard import check_numeric_grounding, check_output_text, extract_numbers


def test_extract_numbers_normalises_commas_sign_and_duplicates() -> None:
    assert extract_numbers("נטו 11,032 ₪, הפרש +661 ₪, ושוב 661") == {
        Decimal("11032"),
        Decimal("661"),
    }


def test_clean_text_with_fully_grounded_numbers_has_no_violations() -> None:
    grounded = {Decimal("11032"), Decimal("11693"), Decimal("661")}
    text = "היום נטו 11,032 ₪, בחלופה 11,693 ₪, הפרש +661 ₪"
    assert check_output_text(text, grounded) == []


def test_ungrounded_number_is_flagged() -> None:
    violations = check_output_text("ההפרש הוא 999 ₪", grounded_numbers=set())
    assert any("999" in v for v in violations)


def test_fabricated_amount_replacing_a_real_one_is_flagged() -> None:
    # The grounded fact is 11,032 - the text claims a different, invented number.
    violations = check_output_text("היום נטו 11,100 ₪", grounded_numbers={Decimal("11032")})
    assert any("11100" in v for v in violations)


def test_verdict_phrase_is_always_flagged_even_with_grounded_numbers() -> None:
    violations = check_output_text(
        "את/ה זכאי/ת למסלול הזה", grounded_numbers={Decimal("11032")}
    )
    assert any("verdict" in v for v in violations)


def test_relayed_template_reason_text_is_not_a_verdict_phrase() -> None:
    # explain_he's real templates never use the guarded wording.
    violations = check_output_text("הרכב מהקבוצה שלך או נמוכה ממנה", grounded_numbers=set())
    assert violations == []


def test_numeric_grounding_accepts_a_value_literally_in_employee_text() -> None:
    assert check_numeric_grounding(Decimal("18500"), "הבסיס שלי הוא 18,500 בחודש") is True


def test_numeric_grounding_rejects_a_value_the_employee_never_said() -> None:
    assert check_numeric_grounding(Decimal("99999"), "הבסיס שלי הוא 18,500 בחודש") is False
