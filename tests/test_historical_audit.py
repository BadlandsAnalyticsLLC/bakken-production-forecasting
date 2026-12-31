import hashlib
import json
from datetime import datetime

from openpyxl import Workbook

from bakken_production.historical_audit import audit_month


def test_candidate_key_and_zero_day_counts(tmp_path):
    path = tmp_path / "2020_02.xlsx"
    workbook = Workbook()
    oil = workbook.active
    oil.title = "Oil"
    oil.append(
        [
            "ReportDate",
            "API_WELLNO",
            "Pool",
            "Oil",
            "Wtr",
            "Gas",
            "Days",
            "Runs",
            "GasSold",
            "Flared",
        ]
    )
    date = datetime(2020, 2, 1)
    oil.append([date, 33001000100000, "BAKKEN", 5, 0, 0, 0, 0, 0, 0])
    oil.append([date, 33001000100000, "BAKKEN", 0, 0, 0, 0, 0, 0, 0])
    oil.append([date, 33001000100000, "MADISON", "NULL", 0, 0, 0, 2, 0, 0])
    oil.append([date, 33001000200000, "BAKKEN", 0, 0, 0, 30, 0, 0, 0])
    workbook.save(path)
    path.with_suffix(".json").write_text(
        json.dumps(
            {
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "source_url": "https://www.dmr.nd.gov/oilgas/mpr/2020_02.xlsx",
            }
        )
    )

    result = audit_month(path)
    sheet = result["sheets"][0]
    assert result["duplicate_api_month_pool"] == 1
    assert result["duplicate_key_examples"][0]["pool"] == "BAKKEN"
    assert result["missing_api_month_pool"] == 0
    assert sheet["rows"] == 4
    assert len(sheet["unique_wells"]) == 2
    assert sheet["zero_days"]["positive_production"] == 1
    assert sheet["zero_day_production_pools"]["BAKKEN"] == 1
    assert sheet["zero_days"]["positive_other_volumes"] == 1
    assert sheet["numeric"]["Oil"]["missing"] == 1
    assert sheet["numeric"]["Days"]["above_calendar_days"] == 1


def test_provenance_mismatch_is_rejected(tmp_path):
    import pytest

    path = tmp_path / "2020_02.xlsx"
    workbook = Workbook()
    workbook.save(path)
    path.with_suffix(".json").write_text('{"sha256":"wrong"}')
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        audit_month(path)
