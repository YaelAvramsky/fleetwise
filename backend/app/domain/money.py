"""Decimal arithmetic helpers (CALC-10): no rounding during calculation,
round to the shekel only for display.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

WHOLE_SHEKEL = Decimal(1)


def to_display(amount: Decimal) -> int:
    """Rounds to the nearest whole shekel for display only (CALC-10)."""
    return int(amount.quantize(WHOLE_SHEKEL, rounding=ROUND_HALF_UP))


def percent_to_decimal(percent: Decimal) -> Decimal:
    """Converts an employee-stated percentage (for example 6 for 6%) to a
    fraction (0.06)."""
    return percent / Decimal(100)
