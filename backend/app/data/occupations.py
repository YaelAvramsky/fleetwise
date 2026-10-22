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


def occupation_name_forms(table_name: str) -> set[str]:
    """The table writes both genders in one name ("מנהל/ת מוצר",
    "אנליסט/ית נתונים"). People write one form: the part before the slash
    alone, or with the part after it appended ("מנהל מוצר", "מנהלת מוצר")."""
    forms = {""}
    for word in table_name.split():
        stem, slash, suffix = word.partition("/")
        options = {stem, stem + suffix} if slash else {word}
        forms = {f"{form} {option}".strip() for form in forms for option in options}
    return forms


def match_occupation_name(text: str, occupations: list[Occupation]) -> str | None:
    """The table's own name for ``text`` when ``text`` is that name or one of
    its gender forms (whitespace-insensitive), else None. Exact forms only:
    anything else stays unknown, and the employee is asked (BR-13)."""
    wanted = " ".join(text.split())
    matches = {
        occupation.name
        for occupation in occupations
        if wanted == " ".join(occupation.name.split())
        or wanted in occupation_name_forms(occupation.name)
    }
    return matches.pop() if len(matches) == 1 else None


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
        try:
            maintenance = int(row[4]) if row[4] is not None else 0
        except (TypeError, ValueError) as exc:
            raise OccupationsLoadError(
                f"Row {line_number} has a non-numeric maintenance amount: {row[4]!r}"
            ) from exc
        if waiver_allowed and maintenance <= 0:
            # A waiver with no amount would compute a ₪0 maintenance - a guess.
            raise OccupationsLoadError(
                f"Row {line_number} allows a waiver but has no maintenance amount"
            )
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
