"""Thousands separators for amounts in advisor chat text, so the chat reads
``11,032 ₪`` like the comparison table instead of ``11032 ₪``.

It runs after the SEC-07 guard has accepted a reply and only regroups digits
of integers already in the text, so no value changes. Only amounts next to a
currency marker are touched: years, vehicle codes and percentages stay as
written.
"""

from __future__ import annotations

import re

_CURRENCY = r'(?:₪|ש"ח|שקלים|שקל)'
# A leading zero marks a code (01014), not an amount, so it is never regrouped.
_AMOUNT_BEFORE_CURRENCY = re.compile(
    rf"(?<![\d.,])([1-9]\d{{3,}})(?![\d.,])(?=\s*{_CURRENCY})"
)
_AMOUNT_AFTER_SHEKEL_SIGN = re.compile(r"(?<=₪)(\s?)([1-9]\d{3,})(?![\d.,])")


def format_shekel_amounts(text: str) -> str:
    text = _AMOUNT_BEFORE_CURRENCY.sub(lambda m: f"{int(m.group(1)):,}", text)
    return _AMOUNT_AFTER_SHEKEL_SIGN.sub(lambda m: f"{m.group(1)}{int(m.group(2)):,}", text)
