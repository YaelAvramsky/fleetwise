"""SEC-08(2): the redactor removes ID-like numbers, phone numbers and emails,
and never touches salaries, credit-point counts or vehicle codes."""

from __future__ import annotations

from app.agent.redaction import ID_PLACEHOLDER, PHONE_PLACEHOLDER, redact


def test_nine_digit_id_is_redacted() -> None:
    assert redact("תעודת זהות שלי היא 123456789") == f"תעודת זהות שלי היא {ID_PLACEHOLDER}"


def test_hyphenated_phone_number_is_redacted() -> None:
    assert redact("אפשר להתקשר ל-052-1234567") == f"אפשר להתקשר ל-{PHONE_PLACEHOLDER}"


def test_unhyphenated_mobile_number_is_redacted() -> None:
    assert redact("הטלפון שלי 0501234567") == f"הטלפון שלי {PHONE_PLACEHOLDER}"


def test_email_is_redacted() -> None:
    result = redact("אפשר לכתוב לי למייל noa@example.com")
    assert "noa@example.com" not in result
    assert "[אימייל הוסר]" in result


def test_salary_with_thousands_separator_is_untouched() -> None:
    text = "הבסיס שלי הוא 18,500 בחודש"
    assert redact(text) == text


def test_five_digit_vehicle_code_is_untouched() -> None:
    text = "קוד תוצר 01014 קוד דגם 00003"
    assert redact(text) == text


def test_credit_points_and_percentages_are_untouched() -> None:
    text = "פנסיה 6%, קרן השתלמות 2.5%, 2.75 נקודות זיכוי"
    assert redact(text) == text


def test_plain_six_digit_salary_is_untouched() -> None:
    text = "השכר שלי הוא 150000 בשנה"
    assert redact(text) == text
