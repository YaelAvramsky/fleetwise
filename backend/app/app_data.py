"""The ``AppData`` shape loaded once at startup (Phase 2) and shared,
read-only, by every router. Kept in its own module (not ``app.main``) so
routers can import it without a circular import on ``app.main``.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.config.rules_schema import RulesConfig
from app.data.catalogue import CatalogueCar
from app.data.occupations import Occupation
from app.data.startup_validation import DataWarning
from app.data.vou_csv import VouCsvIndex


@dataclass
class AppData:
    rules: RulesConfig
    vou_index: VouCsvIndex
    catalogue: list[CatalogueCar]
    occupations: list[Occupation]
    warnings: list[DataWarning]
