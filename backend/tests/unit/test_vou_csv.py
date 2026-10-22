"""DATA-01..05: the value-of-use CSV loads correctly from the real data file."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.data.vou_csv import VehicleNotFound, VouCsvIndex, VouCsvLoadError, load_vou_csv


def test_loads_all_rows_and_columns(vou_index: VouCsvIndex) -> None:
    assert len(vou_index) == 77988


def test_codes_stay_zero_padded_strings(vou_index: VouCsvIndex) -> None:
    row = vou_index.get("2026", "2025", "1", "01014", "00003")
    assert row.manufacturer_code == "01014"
    assert row.model_code == "00003"
    assert isinstance(row.manufacturer_code, str)
    assert isinstance(row.model_code, str)


def test_atto3_type1_vs_type2_are_different_vehicles(vou_index: VouCsvIndex) -> None:
    """CLAUDE.md gotcha: 01014/00003 is ATTO 3 with type 1 and TANG with type 2."""
    atto3 = vou_index.get("2026", "2025", "1", "01014", "00003")
    assert atto3.commercial_name == "ATTO 3"
    assert atto3.value_of_use == 3130

    tang = vou_index.get("2026", "2025", "2", "01014", "00003")
    assert tang.commercial_name == "TANG"
    assert tang.value_of_use == 6950


def test_value_of_use_matches_every_catalogue_car(vou_index: VouCsvIndex) -> None:
    """All 20 catalogue cars resolve to one row with vehicle type 1 whose value of
    use equals the catalogue value (PLAN.md S5)."""
    expected = {
        ("00885", "00643", "2025"): 2690,  # CAR-01 PICANTO
        ("00672", "00130", "2025"): 3350,  # CAR-02 YARIS CROSS HSD
        ("01014", "00012", "2025"): 2590,  # CAR-03 BYD DOLPHIN
        ("00778", "00618", "2025"): 3880,  # CAR-04 LEON
        ("00885", "00619", "2025"): 2950,  # CAR-05 NIRO
        ("00443", "00032", "2025"): 2430,  # CAR-06 MG4
        ("00839", "00295", "2026"): 4120,  # CAR-07 COROLLA
        ("00253", "00138", "2026"): 2960,  # CAR-08 KONA EV
        ("00413", "00296", "2025"): 4070,  # CAR-09 COROLLA CROSS
        ("01014", "00003", "2025"): 3130,  # CAR-10 ATTO 3
        ("00885", "00675", "2025"): 2930,  # CAR-11 EV3
        ("00253", "00133", "2025"): 4790,  # CAR-12 TUCSON
        ("00588", "00446", "2025"): 4570,  # CAR-13 MAZDA 3
        ("01327", "00730", "2025"): 4150,  # CAR-14 MODEL 3
        ("00676", "01455", "2025"): 5150,  # CAR-15 OCTAVIA
        ("00416", "00294", "2026"): 4550,  # CAR-16 SPORTAGE HEV
        ("01014", "00014", "2025"): 4970,  # CAR-17 SEAL
        ("00413", "00368", "2025"): 4470,  # CAR-18 RAV4
        ("00885", "00648", "2025"): 8120,  # CAR-19 CARNIVAL
        ("00481", "00533", "2025"): 4700,  # CAR-20 SANTA FE
    }
    for (manufacturer_code, model_code, reg_year), value_of_use in expected.items():
        row = vou_index.get("2026", reg_year, "1", manufacturer_code, model_code)
        assert row.value_of_use == value_of_use


def test_drive_code_mapping(vou_index: VouCsvIndex) -> None:
    """MG4 -> electric (3), SPORTAGE HEV -> plug-in (2), NIRO -> hybrid (1)."""
    mg4 = vou_index.get("2026", "2025", "1", "00443", "00032")
    assert mg4.drive_code == "3"

    sportage_hev = vou_index.get("2026", "2026", "1", "00416", "00294")
    assert sportage_hev.drive_code == "2"

    niro = vou_index.get("2026", "2025", "1", "00885", "00619")
    assert niro.drive_code == "1"


def test_unknown_key_raises_and_never_returns_a_default(vou_index: VouCsvIndex) -> None:
    with pytest.raises(VehicleNotFound):
        vou_index.get("2026", "2099", "1", "99999", "99999")


def test_search_by_commercial_name_and_reg_year(vou_index: VouCsvIndex) -> None:
    results = vou_index.search(commercial_name="MAZDA 3", reg_year="2025")
    assert len(results) == 6
    assert all(r.commercial_name == "MAZDA 3" for r in results)
    assert all(r.model_description == "BP" for r in results)


def test_bad_encoding_fails_fast(tmp_path: Path) -> None:
    path = tmp_path / "vou.csv"
    header_line = (",".join(["col"] * 19) + "\n").encode("cp1255")
    undecodable_line = bytes([0xD9]) + b"\n"  # 0xD9 is unassigned in cp1255
    path.write_bytes(header_line + undecodable_line)
    with pytest.raises(VouCsvLoadError):
        load_vou_csv(path)


def test_wrong_column_count_fails_fast(tmp_path: Path) -> None:
    path = tmp_path / "vou.csv"
    header = ",".join(["col"] * 19)
    bad_row = ",".join(["x"] * 5)  # too few columns
    path.write_text(f"{header}\n{bad_row}\n", encoding="cp1255")
    with pytest.raises(VouCsvLoadError):
        load_vou_csv(path)


def test_missing_file_fails_fast(tmp_path: Path) -> None:
    with pytest.raises(VouCsvLoadError):
        load_vou_csv(tmp_path / "does-not-exist.csv")


def test_search_ignores_case_and_extra_spaces(vou_index: VouCsvIndex) -> None:
    exact = vou_index.search(commercial_name="MAZDA 3", reg_year="2025")
    assert vou_index.search(commercial_name="  mazda   3 ", reg_year="2025") == exact


def test_duplicate_key_fails_fast(tmp_path: Path) -> None:
    path = tmp_path / "vou.csv"
    header = ",".join(["col"] * 19)
    row = ",".join(
        ["2026", "2025", "1", "00588", "x", "00446", "BP", "x", "MAZDA 3", "x", "0"]
        + ["x"] * 5
        + ["179900", "179900", "4570"]
    )
    path.write_text(f"{header}\n{row}\n{row}\n", encoding="cp1255")
    with pytest.raises(VouCsvLoadError, match="Duplicate"):
        load_vou_csv(path)
