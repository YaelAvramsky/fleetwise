"""DATA-09: the rules config is schema-validated and fails fast when broken."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app.config.loader import RulesConfigError, load_rules_config
from app.config.rules_schema import RulesConfig
from app.settings import settings


def _load_raw_config() -> dict[str, Any]:
    return json.loads(Path(settings.rules_config_path).read_text(encoding="utf-8"))


def test_loads_real_config() -> None:
    config = load_rules_config(settings.rules_config_path)
    assert config.budgets == {"א": 3500, "ב": 3700, "ג": 4500, "ד": 5200}
    assert config.groupOrder == ["א", "ב", "ג", "ד"]
    assert config.chooseFrom == "own_group_or_lower"
    assert config.electric.netBonus == 250
    assert config.electric.eligibleDriveCodes == ["3"]
    assert config.familyTrack.minChildren == 4
    assert config.familyTrack.gapSplitEmployee == 0.5
    assert config.netMethod.creditPointValue == 242
    assert config.netMethod.pensionCredit.incomeCeiling == 9500
    assert config.valueOfUse.taxYear == 2026
    assert config.catalogue.vehicleTypeCode == "1"


def test_alternate_budget_is_accepted(rules_config: RulesConfig, tmp_path: Path) -> None:
    """A pilot swaps the budget amount, not the code (DATA-10)."""
    data = _load_raw_config()
    data["budgets"]["ג"] = 4800
    path = tmp_path / "rules.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    config = load_rules_config(path)

    assert config.budgets["ג"] == 4800
    assert config.budgets["א"] == rules_config.budgets["א"]


def test_missing_budget_fails_fast(tmp_path: Path) -> None:
    data = _load_raw_config()
    del data["budgets"]["ד"]
    path = tmp_path / "rules.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(RulesConfigError, match="ד"):
        load_rules_config(path)


def test_bad_bracket_order_fails_fast(tmp_path: Path) -> None:
    data = _load_raw_config()
    data["netMethod"]["brackets"] = [[10060, 0.14], [7010, 0.1], [None, 0.5]]
    path = tmp_path / "rules.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(RulesConfigError):
        load_rules_config(path)


def test_unknown_electric_drive_code_fails_fast(tmp_path: Path) -> None:
    data = _load_raw_config()
    data["electric"]["eligibleDriveCodes"] = ["9"]
    path = tmp_path / "rules.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(RulesConfigError):
        load_rules_config(path)


def test_missing_file_fails_fast(tmp_path: Path) -> None:
    with pytest.raises(RulesConfigError):
        load_rules_config(tmp_path / "does-not-exist.json")


def test_invalid_json_fails_fast(tmp_path: Path) -> None:
    path = tmp_path / "rules.json"
    path.write_text("{not valid json", encoding="utf-8")

    with pytest.raises(RulesConfigError):
        load_rules_config(path)
