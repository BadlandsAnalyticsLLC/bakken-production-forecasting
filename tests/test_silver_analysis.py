from datetime import date

import polars as pl

from bakken_production.silver_analysis import analyse


def test_duckdb_history_gap_and_pool_counts(tmp_path):
    dataset = tmp_path / "silver"
    year_dir = dataset / "year=2025"
    year_dir.mkdir(parents=True)
    pl.DataFrame(
        {
            "source_sheet": ["Oil", "Oil", "SkimmedCrudeRecovery"],
            "source_workbook": ["2025_01.xlsx", "2025_03.xlsx", "2025_01.xlsx"],
            "production_month": [date(2025, 1, 1), date(2025, 3, 1), date(2025, 1, 1)],
            "api_number": ["33001", "33001", "33099"],
            "pool": ["BAKKEN", "BAKKEN", "Skimmed Crude"],
            "oil_bbl": [10, 5, 99],
            "water_bbl": [2, 1, 0],
            "gas_mcf": [3, 4, None],
            "positive_production_zero_days": [False, True, False],
        }
    ).write_parquet(year_dir / "2025_01.parquet")

    result = analyse(dataset, tmp_path / "reports")
    assert result["history"][0] == 1
    assert result["history"][4] == 1
    assert result["annual"][0][4] == 15
    assert result["by_sheet"] == [("Oil", 2, 2), ("SkimmedCrudeRecovery", 1, 1)]
