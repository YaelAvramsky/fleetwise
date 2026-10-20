"""SEC-08(2): one redactor runs on every employee message before it is stored
or sent to the LLM. ID-like 9-digit numbers, phone numbers and emails become a
placeholder; salaries, credit-point counts and vehicle codes are untouched -
they never have the shape this module looks for (an Israeli ID or phone
number is always a contiguous, unpunctuated run of digits; every money amount
in this app's conversations is typed with a thousands separator or is too
short, and every vehicle code is 5 digits, not 9).
"""

from __future__ import annotations

import re

_EMAIL_PATTERN = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
# Israeli local/mobile numbers: a leading 0, 1-2 more digits for the area/
# carrier code, an optional hyphen, then exactly 7 digits (9-10 digits total).
_PHONE_PATTERN = re.compile(r"(?<!\d)0\d{1,2}-?\d{7}(?!\d)")
# A bare 9-digit run with no internal punctuation - the shape of an Israeli
# national ID. Bounded on both sides so it never matches part of a longer run
# (e.g. a 10-digit phone number already caught above).
_ID_PATTERN = re.compile(r"(?<!\d)\d{9}(?!\d)")

EMAIL_PLACEHOLDER = "[אימייל הוסר]"
PHONE_PLACEHOLDER = "[טלפון הוסר]"
ID_PLACEHOLDER = "[מספר מזהה הוסר]"


def redact(text: str) -> str:
    text = _EMAIL_PATTERN.sub(EMAIL_PLACEHOLDER, text)
    text = _PHONE_PATTERN.sub(PHONE_PLACEHOLDER, text)
    text = _ID_PATTERN.sub(ID_PLACEHOLDER, text)
    return text
