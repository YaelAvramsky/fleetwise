"""Session-scoped fixtures over the real supplied data files.

Loaded once per test run (not once per test module) because the CSV is
77,988 rows: re-parsing it for every test file would make the suite
noticeably slower without adding coverage.
"""

from __future__ import annotations

import pytest

from app.config.loader import load_rules_config
from app.config.rules_schema import RulesConfig
from app.data.catalogue import CatalogueCar, load_catalogue
from app.data.occupations import Occupation, load_occupations
from app.data.vou_csv import VouCsvIndex, load_vou_csv
from app.settings import settings


@pytest.fixture(scope="session")
def rules_config() -> RulesConfig:
    return load_rules_config(settings.rules_config_path)


@pytest.fixture(scope="session")
def vou_index() -> VouCsvIndex:
    return load_vou_csv(settings.vou_csv_path)


@pytest.fixture(scope="session")
def catalogue() -> list[CatalogueCar]:
    return load_catalogue(settings.challenge_xlsx_path)


@pytest.fixture(scope="session")
def occupations() -> list[Occupation]:
    return load_occupations(settings.challenge_xlsx_path)
