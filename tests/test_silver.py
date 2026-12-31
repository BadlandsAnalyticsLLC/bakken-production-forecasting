import hashlib
import json
from datetime import datetime

import polars as pl
import pytest
from openpyxl import Workbook

from bakken_production.silver import HEADERS, process_workbook


def test_silver_preserves_rows_markers_and_flags(tmp_path):
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    path = raw_dir / "2025_01.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Oil"
    sheet.append(HEADERS)
    common = [
        datetime(2025, 1, 1),
        33999000010000,
        999991,
        "Operator",
        "Well A",
        "SWSW",
        11,
        151,
        101,
        "MCK",
        "Field",
        "BAKKEN",
    ]
    sheet.append([*common, 0, 2, 0, 0, 0, 0, 0, 47.1, -103.1])
    sheet.append([*common, 5, "NULL", 0, 0, "NR", 0, 0, 47.1, -103.1])
    sheet.append(
        [
            datetime(2025, 1, 1),
            33999000020000,
            999992,
            "Operator",
            "Well B",
            "SWSW",
            11,
            151,
            101,
            "MCK",
            "Field",
            "MADISON",
            1,
            0,
            1,
            0,
            2,
            0,
            0,
            47.1,
            -103.1,
        ]
    )
    workbook.save(path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    path.with_suffix(".json").write_text(json.dumps({"sha256": digest}))

    output_dir = tmp_path / "processed"
    manifest = process_workbook(path, output_dir, batch_size=2)
    assert manifest["run_status"] == "written"
    assert manifest["duplicate_key_extra_rows"] == 1
    assert manifest["differing_fields"]["Oil"] == 1
    assert manifest["sheets"]["Oil"]["rows"] == 3
    assert manifest["output_sheets"]["Oil"]["oil_bbl"] == 6

    rows = pl.read_parquet(output_dir / "year=2025" / "2025_01.parquet").sort(
        "source_row"
    )
    assert rows.height == 3
    assert rows["api_number"].to_list() == [
        "33999000010000",
        "33999000010000",
        "33999000020000",
    ]
    assert rows["file_no"].to_list() == ["999991", "999991", "999992"]
    assert rows["source_row"].to_list() == [2, 3, 4]
    assert rows["oil_bbl"].to_list() == [0, 5, 1]
    assert rows["water_bbl"].to_list() == [2, None, 0]
    assert rows["gas_mcf"].to_list() == [0, None, 2]
    assert rows["repeated_api_month_pool"].to_list() == [True, True, False]
    assert rows["positive_production_zero_days"].to_list() == [True, True, False]
    assert json.loads(rows["source_missing_codes"][1]) == {
        "gas_mcf": "NR",
        "water_bbl": "NULL",
    }
    assert process_workbook(path, output_dir, batch_size=2)["run_status"] == "skipped"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == digest


def test_silver_rejects_changed_raw(tmp_path):
    path = tmp_path / "2025_01.xlsx"
    path.write_bytes(b"changed")
    path.with_suffix(".json").write_text('{"sha256":"old"}')
    with pytest.raises(ValueError, match="Raw SHA-256 mismatch"):
        process_workbook(path, tmp_path / "output")
