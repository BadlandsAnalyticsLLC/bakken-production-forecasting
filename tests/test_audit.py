from datetime import datetime

from openpyxl import Workbook

from bakken_production.audit import audit_workbooks, missing_kind, numeric_value


def test_missing_codes_are_distinct_from_zero():
    assert missing_kind("NULL") == "NULL"
    assert missing_kind("NR") == "NR"
    assert missing_kind("NA") == "NA"
    assert missing_kind(None) == "blank"
    assert missing_kind(0) is None
    assert numeric_value(0) == 0
    assert numeric_value("NULL") is None


def test_audit_counts_pool_rows_and_missing_values(tmp_path):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Oil"
    sheet.append(
        [
            "ReportDate",
            "API_WELLNO",
            "FileNo",
            "Company",
            "WellName",
            "County",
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
    date = datetime(2025, 1, 1)
    sheet.append(
        [
            date,
            33001000000000,
            123,
            "Operator",
            "WELL TFH",
            "MCK",
            "BAKKEN",
            0,
            0,
            0,
            0,
            0,
            0,
            0,
        ]
    )
    sheet.append(
        [
            date,
            33001000000000,
            123,
            "Operator",
            "WELL TFH",
            "MCK",
            "MADISON",
            5,
            1,
            2,
            0,
            5,
            2,
            0,
        ]
    )
    sheet.append(
        [
            date,
            33001000010000,
            124,
            "Operator",
            "HIDDEN",
            "MCK",
            "CONFIDENTIAL",
            "NULL",
            "NULL",
            "NULL",
            "NULL",
            0,
            0,
            "NULL",
        ]
    )
    workbook.save(tmp_path / "2025_01.xlsx")

    result = audit_workbooks(tmp_path, ("2025_01",))
    audit = result["sheets"][0]
    assert audit["rows"] == 3
    assert audit["duplicate_rows"] == 0
    assert audit["duplicate_apis"] == 1
    assert audit["duplicate_files"] == 1
    assert audit["duplicate_composites"] == 0
    assert audit["pools"]["BAKKEN"] == 1
    assert audit["tfh_in_bakken"] == 1
    assert audit["missing"]["Oil"]["NULL"] == 1
    assert audit["counts"]["Oil"]["zero"] == 1
    assert audit["positive_production_zero_days"] == 1
    assert result["identities"]["Oil"]["files_with_multiple_apis"] == 0
