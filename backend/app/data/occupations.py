"""Loads the 14-occupation table from the challenge Excel workbook (DATA-08)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import openpyxl

OCCUPATIONS_SHEET_NAME = "עיסוקים"

EXPECTED_HEADER = (
    "עיסוק",
    "קבוצת זכאות",
    "רכב חובה",
    "מותר לוותר",
    "אחזקת רכב בוויתור (₪)",
)


class OccupationsLoadError(Exception):
    """Raised when the occupations sheet is missing, has an unexpected header, or has bad rows."""


@dataclass(frozen=True, slots=True)
class Occupation:
    name: str
    group: str
    car_mandatory: bool
    waiver_allowed: bool
    # None (not ₪0) when waiver_allowed is False: the amount does not apply (DATA-08).
    maintenance_amount: int | None


def _parse_yes_no(value: object, *, line_number: int, column: str) -> bool:
    text = str(value).strip()
    if text == "כן":
        return True
    if text == "לא":
        return False
    raise OccupationsLoadError(f"Row {line_number} column {column!r} is {text!r}, expected כן/לא")


def _header_row(row: tuple[object, ...]) -> tuple[str, ...]:
    return tuple(str(h).strip() if h is not None else "" for h in row)


def load_occupations(path: str | Path) -> list[Occupation]:
    file_path = Path(path)
    try:
        workbook = openpyxl.load_workbook(file_path, data_only=True, read_only=True)
    except OSError as exc:
        raise OccupationsLoadError(f"Cannot open {file_path}: {exc}") from exc

    try:
        sheet = workbook[OCCUPATIONS_SHEET_NAME]
    except KeyError as exc:
        raise OccupationsLoadError(
            f"{file_path} has no sheet named {OCCUPATIONS_SHEET_NAME!r}"
        ) from exc

    rows = list(sheet.iter_rows(values_only=True))
    if not rows:
        raise OccupationsLoadError(f"Sheet {OCCUPATIONS_SHEET_NAME!r} in {file_path} is empty")

    header = _header_row(rows[0])
    if header != EXPECTED_HEADER:
        raise OccupationsLoadError(
            f"Sheet {OCCUPATIONS_SHEET_NAME!r} header changed.\n"
            f"Expected: {EXPECTED_HEADER}\nFound: {header}"
        )

    occupations: list[Occupation] = []
    for line_number, row in enumerate(rows[1:], start=2):
        if row[0] is None:
            continue  # trailing blank row
        waiver_allowed = _parse_yes_no(row[3], line_number=line_number, column="מותר לוותר")
        maintenance = int(row[4]) if row[4] is not None else 0
        occupations.append(
            Occupation(
                name=str(row[0]).strip(),
                group=str(row[1]).strip(),
                car_mandatory=_parse_yes_no(row[2], line_number=line_number, column="רכב חובה"),
                waiver_allowed=waiver_allowed,
                maintenance_amount=maintenance if waiver_allowed else None,
            )
        )

    return occupations
