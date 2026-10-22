"""Loads the 20-car catalogue from the challenge Excel workbook (DATA-06)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import openpyxl

CATALOGUE_SHEET_NAME = "קטלוג רכבים"
FAMILY_GROUP = "משפחתי"

EXPECTED_HEADER = (
    "מזהה",
    "קבוצה",
    "תוצר",
    "קוד תוצר",
    "דגם (כינוי מסחרי)",
    "קוד דגם",
    "תאור דגם",
    "שנת רישום",
    "הנעה",
    "מחיר מחירון",
    "שווי שימוש חודשי",
    "עלות חודשית לחברה (דמה)",
    "השתתפות עובד ברירת מחדל (דמה)",
)


class CatalogueLoadError(Exception):
    """Raised when the catalogue sheet is missing, has an unexpected header, or has bad rows."""


@dataclass(frozen=True, slots=True)
class CatalogueCar:
    id: str
    group: str
    manufacturer_name: str
    manufacturer_code: str
    model_name: str
    model_code: str
    model_description: str
    reg_year: str
    drive: str
    list_price: int
    value_of_use: int
    company_cost: int
    employee_participation_default: int

    @property
    def is_family_car(self) -> bool:
        return self.group == FAMILY_GROUP


def _header_row(row: tuple[object, ...]) -> tuple[str, ...]:
    return tuple(str(h).strip() if h is not None else "" for h in row)


def load_catalogue(path: str | Path) -> list[CatalogueCar]:
    file_path = Path(path)
    try:
        workbook = openpyxl.load_workbook(file_path, data_only=True, read_only=True)
    except OSError as exc:
        raise CatalogueLoadError(f"Cannot open {file_path}: {exc}") from exc

    try:
        sheet = workbook[CATALOGUE_SHEET_NAME]
    except KeyError as exc:
        raise CatalogueLoadError(
            f"{file_path} has no sheet named {CATALOGUE_SHEET_NAME!r}"
        ) from exc

    rows = list(sheet.iter_rows(values_only=True))
    if not rows:
        raise CatalogueLoadError(f"Sheet {CATALOGUE_SHEET_NAME!r} in {file_path} is empty")

    header = _header_row(rows[0])
    if header != EXPECTED_HEADER:
        raise CatalogueLoadError(
            f"Sheet {CATALOGUE_SHEET_NAME!r} header changed.\n"
            f"Expected: {EXPECTED_HEADER}\nFound: {header}"
        )

    cars: list[CatalogueCar] = []
    for line_number, row in enumerate(rows[1:], start=2):
        if row[0] is None:
            continue  # trailing blank row
        try:
            cars.append(
                CatalogueCar(
                    id=str(row[0]).strip(),
                    group=str(row[1]).strip(),
                    manufacturer_name=str(row[2]).strip(),
                    manufacturer_code=str(row[3]).strip(),
                    model_name=str(row[4]).strip(),
                    model_code=str(row[5]).strip(),
                    model_description=str(row[6]).strip(),
                    reg_year=str(row[7]).strip(),
                    drive=str(row[8]).strip(),
                    list_price=int(row[9]),
                    value_of_use=int(row[10]),
                    company_cost=int(row[11]),
                    employee_participation_default=int(row[12]),
                )
            )
        except (TypeError, ValueError) as exc:
            raise CatalogueLoadError(
                f"Row {line_number} in {CATALOGUE_SHEET_NAME!r} is malformed: {exc}"
            ) from exc

    return cars


def _name_pattern(model_name: str) -> re.Pattern[str]:
    # "ATTO 3" also matches "atto3" / "Atto-3"; never inside a longer Latin
    # word or number ("EV3" is not in "KONA EV 3x").
    parts = [re.escape(part) for part in model_name.casefold().split()]
    return re.compile(r"(?<![a-z0-9])" + r"[\s-]*".join(parts) + r"(?![a-z0-9])")


def cars_named_in(text: str, catalogue: list[CatalogueCar]) -> list[CatalogueCar]:
    """The catalogue cars ``text`` names by model name, longest name first so
    "COROLLA CROSS" is not also read as "COROLLA". A name is the only way a
    person names a car here; a description ("the electric one") names none."""
    remaining = text.casefold()
    named: list[CatalogueCar] = []
    for car in sorted(catalogue, key=lambda c: -len(c.model_name)):
        pattern = _name_pattern(car.model_name)
        if pattern.search(remaining):
            named.append(car)
            remaining = pattern.sub(" ", remaining)
    return named


def filter_catalogue_by_group(
    catalogue: list[CatalogueCar],
    group_order: list[str],
    *,
    max_group: str | None,
    include_family: bool,
    budgets: dict[str, int],
) -> list[CatalogueCar]:
    """BR-02/04: only ``max_group`` or lower, plus the family-track cars when
    the caller is in scope for them; A14: never a regular car above its own
    group's budget. Shared by the catalogue router and the agent's
    ``list_catalogue`` tool, so the eligibility-adjacent filter rule lives in
    exactly one place. With no ``max_group`` (picking today's car) every car
    is listed - today's car is whatever the employee has."""
    if max_group is None:
        return list(catalogue)
    allowed_index = group_order.index(max_group) if max_group in group_order else -1

    def _allowed(car: CatalogueCar) -> bool:
        if car.is_family_car:
            return include_family
        return (
            car.group in group_order
            and group_order.index(car.group) <= allowed_index
            and car.company_cost <= budgets.get(car.group, 0)
        )

    return [c for c in catalogue if _allowed(c)]
