"""Loads the Tax Authority value-of-use CSV into an in-memory index (DATA-01..05).

The file is windows-1255 (cp1255) encoded, fields are space-padded, and codes
(manufacturer, model, vehicle type) are zero-padded strings that must never be
converted to int. The lookup key is the 5-tuple (tax year, registration year,
vehicle type code, manufacturer code, model code); a commercial name alone is
never enough (CLAUDE.md "CSV gotchas").
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

EXPECTED_COLUMN_COUNT = 19

VouKey = tuple[str, str, str, str, str]


class VouCsvLoadError(Exception):
    """Raised when the value-of-use CSV cannot be parsed into the expected shape."""


class VehicleNotFound(Exception):
    """Raised by VouCsvIndex.get() for an unknown key. Never returns a default (DATA-03)."""

    def __init__(self, key: VouKey) -> None:
        self.key = key
        super().__init__(f"No value-of-use row for key {key!r}")


@dataclass(frozen=True, slots=True)
class VouRow:
    tax_year: str
    reg_year: str
    vehicle_type_code: str
    manufacturer_code: str
    manufacturer_name: str
    model_code: str
    model_description: str
    fuel_type: str
    commercial_name: str
    automatic: str
    drive_code: str
    green_score: str
    pollution_grade: str
    engine_volume: str
    weight: str
    effective_date: str
    list_price: int
    adjusted_price: int
    value_of_use: int

    @property
    def key(self) -> VouKey:
        return (
            self.tax_year,
            self.reg_year,
            self.vehicle_type_code,
            self.manufacturer_code,
            self.model_code,
        )


def _parse_row(fields: list[str], line_number: int) -> VouRow:
    if len(fields) != EXPECTED_COLUMN_COUNT:
        raise VouCsvLoadError(
            f"Row {line_number} has {len(fields)} columns, expected {EXPECTED_COLUMN_COUNT}"
        )
    stripped = [f.strip() for f in fields]
    try:
        list_price = int(stripped[16])
        adjusted_price = int(stripped[17])
        value_of_use = int(stripped[18])
    except ValueError as exc:
        raise VouCsvLoadError(
            f"Row {line_number} has a non-numeric price/VoU field: {exc}"
        ) from exc

    return VouRow(
        tax_year=stripped[0],
        reg_year=stripped[1],
        vehicle_type_code=stripped[2],
        manufacturer_code=stripped[3],
        manufacturer_name=stripped[4],
        model_code=stripped[5],
        model_description=stripped[6],
        fuel_type=stripped[7],
        commercial_name=stripped[8],
        automatic=stripped[9],
        drive_code=stripped[10],
        green_score=stripped[11],
        pollution_grade=stripped[12],
        engine_volume=stripped[13],
        weight=stripped[14],
        effective_date=stripped[15],
        list_price=list_price,
        adjusted_price=adjusted_price,
        value_of_use=value_of_use,
    )


def _normalize_text(text: str) -> str:
    return " ".join(text.split()).casefold()


class VouCsvIndex:
    """In-memory index over the value-of-use CSV: exact lookup plus text/year search."""

    def __init__(self, rows: list[VouRow]) -> None:
        self._rows = rows
        self._by_key: dict[VouKey, VouRow] = {}
        for row in rows:
            # Verified unique across the real 77,988-row CSV (PLAN.md S5); a
            # duplicate here would silently shadow a row, so it is refused.
            if row.key in self._by_key:
                raise VouCsvLoadError(f"Duplicate value-of-use key {row.key!r}")
            self._by_key[row.key] = row

    def __len__(self) -> int:
        return len(self._rows)

    def get(
        self,
        tax_year: str,
        reg_year: str,
        vehicle_type_code: str,
        manufacturer_code: str,
        model_code: str,
    ) -> VouRow:
        key: VouKey = (tax_year, reg_year, vehicle_type_code, manufacturer_code, model_code)
        row = self._by_key.get(key)
        if row is None:
            raise VehicleNotFound(key)
        return row

    def search(
        self,
        *,
        manufacturer_text: str | None = None,
        commercial_name: str | None = None,
        reg_year: str | None = None,
        type_code: str | None = None,
    ) -> list[VouRow]:
        """§4.1 step 2: candidates by text and registration year. A name alone
        never selects a car - narrowing (step 3) and resolution (step 4) decide that.
        Text matching ignores case and repeated spaces ("corolla  cross" finds
        "COROLLA CROSS"); it only widens the candidate list, never picks a row."""
        results = self._rows
        if reg_year is not None:
            results = [r for r in results if r.reg_year == reg_year]
        if type_code is not None:
            results = [r for r in results if r.vehicle_type_code == type_code]
        if manufacturer_text is not None:
            wanted = _normalize_text(manufacturer_text)
            results = [r for r in results if wanted in _normalize_text(r.manufacturer_name)]
        if commercial_name is not None:
            wanted = _normalize_text(commercial_name)
            results = [r for r in results if wanted in _normalize_text(r.commercial_name)]
        return results


def load_vou_csv(path: str | Path) -> VouCsvIndex:
    file_path = Path(path)
    rows: list[VouRow] = []

    try:
        with file_path.open(encoding="cp1255", newline="") as f:
            reader = csv.reader(f)
            try:
                header = next(reader)
            except StopIteration as exc:
                raise VouCsvLoadError(f"{file_path} is empty") from exc
            if len(header) != EXPECTED_COLUMN_COUNT:
                raise VouCsvLoadError(
                    f"{file_path} header has {len(header)} columns, "
                    f"expected {EXPECTED_COLUMN_COUNT}"
                )
            for line_number, fields in enumerate(reader, start=2):
                rows.append(_parse_row(fields, line_number))
    except UnicodeDecodeError as exc:
        raise VouCsvLoadError(f"{file_path} is not cp1255-encoded: {exc}") from exc
    except OSError as exc:
        raise VouCsvLoadError(f"Cannot read {file_path}: {exc}") from exc

    if not rows:
        raise VouCsvLoadError(f"{file_path} has a header but no data rows")

    return VouCsvIndex(rows)
