"""Build traceable, pool-level Parquet from ND DMR monthly workbooks."""

from __future__ import annotations

import argparse
import csv
import json
import os
import tempfile
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path

import polars as pl
import pyarrow.parquet as pq
from openpyxl import load_workbook

from bakken_production.audit import file_hash, missing_kind, table
from bakken_production.download import _write_json_atomic

VERSION = "1"
DEFAULT_RAW = Path("data/raw/monthly_production")
DEFAULT_OUTPUT = Path("data/processed/silver/production")
VOLUMES = ("oil_bbl", "water_bbl", "runs_bbl", "gas_mcf", "gas_sold_mcf", "flared_mcf")
SOURCE_VOLUMES = {
    "Oil": "oil_bbl",
    "Wtr": "water_bbl",
    "Runs": "runs_bbl",
    "Gas": "gas_mcf",
    "GasSold": "gas_sold_mcf",
    "Flared": "flared_mcf",
}
HEADERS = (
    "ReportDate",
    "API_WELLNO",
    "FileNo",
    "Company",
    "WellName",
    "Quarter",
    "Section",
    "Township",
    "Range",
    "County",
    "FieldName",
    "Pool",
    "Oil",
    "Wtr",
    "Days",
    "Runs",
    "Gas",
    "GasSold",
    "Flared",
    "Lat",
    "Long",
)
RENAMES = {
    "ReportDate": "source_report_date",
    "API_WELLNO": "api_number",
    "FileNo": "file_no",
    "Company": "company",
    "WellName": "well_name",
    "Quarter": "quarter",
    "Section": "section",
    "Township": "township",
    "Range": "range",
    "County": "county",
    "FieldName": "field_name",
    "Pool": "pool",
    "Oil": "oil_bbl",
    "Wtr": "water_bbl",
    "Days": "producing_days",
    "Runs": "runs_bbl",
    "Gas": "gas_mcf",
    "GasSold": "gas_sold_mcf",
    "Flared": "flared_mcf",
    "Lat": "latitude",
    "Long": "longitude",
}
SCHEMA = {
    "source_workbook": pl.String,
    "source_sheet": pl.String,
    "source_row": pl.UInt32,
    "source_month": pl.Date,
    "source_report_date": pl.Date,
    "production_month": pl.Date,
    "report_date_mismatch": pl.Boolean,
    "api_number": pl.String,
    "file_no": pl.String,
    "company": pl.String,
    "well_name": pl.String,
    "quarter": pl.String,
    "section": pl.Int32,
    "township": pl.Int32,
    "range": pl.Int32,
    "county": pl.String,
    "field_name": pl.String,
    "pool": pl.String,
    "oil_bbl": pl.Int64,
    "water_bbl": pl.Int64,
    "producing_days": pl.Int32,
    "runs_bbl": pl.Int64,
    "gas_mcf": pl.Int64,
    "gas_sold_mcf": pl.Int64,
    "flared_mcf": pl.Int64,
    "latitude": pl.Float64,
    "longitude": pl.Float64,
    "source_missing_codes": pl.String,
    "repeated_api_month_pool": pl.Boolean,
    "positive_production_zero_days": pl.Boolean,
}


def clean_text(value: object) -> str | None:
    if missing_kind(value):
        return None
    return str(value) if value is not None else None


def identifier(value: object) -> str | None:
    if missing_kind(value):
        return None
    if isinstance(value, bool):
        raise ValueError(f"Boolean identifier: {value!r}")
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not value.is_integer():
            raise ValueError(f"Nonintegral identifier: {value!r}")
        return str(int(value))
    return str(value).strip()


def integer(value: object, field: str) -> int | None:
    if missing_kind(value):
        return None
    if isinstance(value, bool):
        raise ValueError(f"Boolean {field}: {value!r}")
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            pass
    raise ValueError(f"Unexpected {field} value: {value!r}")


def coordinate(value: object, field: str) -> float | None:
    if missing_kind(value):
        return None
    if isinstance(value, bool):
        raise ValueError(f"Boolean {field}: {value!r}")
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Unexpected {field} value: {value!r}") from exc


def source_date(value: object) -> date | None:
    if missing_kind(value):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value.strip())
        except ValueError as exc:
            raise ValueError(f"Unexpected ReportDate: {value!r}") from exc
    raise ValueError(f"Unexpected ReportDate: {value!r}")


def candidate_key(raw: dict[str, object]) -> tuple[str, date, str] | None:
    api = identifier(raw.get("API_WELLNO"))
    report_date = source_date(raw.get("ReportDate"))
    pool = clean_text(raw.get("Pool"))
    if api is None or report_date is None or pool is None:
        return None
    return (api, report_date.replace(day=1), pool)


def row_missing_codes(raw: dict[str, object]) -> str | None:
    codes = {
        RENAMES[name]: kind.upper()
        for name, value in raw.items()
        if (kind := missing_kind(value)) is not None
    }
    return json.dumps(codes, sort_keys=True, separators=(",", ":")) if codes else None


def normalize_row(
    raw: dict[str, object],
    *,
    workbook: str,
    sheet: str,
    row_number: int,
    source_month: date,
    repeated: bool,
) -> dict:
    reported = source_date(raw["ReportDate"])
    month = reported.replace(day=1) if reported else None
    values = {
        "source_workbook": workbook,
        "source_sheet": sheet,
        "source_row": row_number,
        "source_month": source_month,
        "source_report_date": reported,
        "production_month": month,
        "report_date_mismatch": month != source_month,
        "api_number": identifier(raw["API_WELLNO"]),
        "file_no": identifier(raw["FileNo"]),
        "company": clean_text(raw["Company"]),
        "well_name": clean_text(raw["WellName"]),
        "quarter": clean_text(raw["Quarter"]),
        "section": integer(raw["Section"], "Section"),
        "township": integer(raw["Township"], "Township"),
        "range": integer(raw["Range"], "Range"),
        "county": clean_text(raw["County"]),
        "field_name": clean_text(raw["FieldName"]),
        "pool": clean_text(raw["Pool"]),
        "oil_bbl": integer(raw["Oil"], "Oil"),
        "water_bbl": integer(raw["Wtr"], "Wtr"),
        "producing_days": integer(raw["Days"], "Days"),
        "runs_bbl": integer(raw["Runs"], "Runs"),
        "gas_mcf": integer(raw["Gas"], "Gas"),
        "gas_sold_mcf": integer(raw["GasSold"], "GasSold"),
        "flared_mcf": integer(raw["Flared"], "Flared"),
        "latitude": coordinate(raw["Lat"], "Lat"),
        "longitude": coordinate(raw["Long"], "Long"),
        "source_missing_codes": row_missing_codes(raw),
        "repeated_api_month_pool": repeated,
    }
    values["positive_production_zero_days"] = values["producing_days"] == 0 and any(
        (values[name] or 0) > 0 for name in ("oil_bbl", "water_bbl", "gas_mcf")
    )
    return values


def iter_source_rows(path: Path):
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        for sheet in workbook:
            iterator = sheet.iter_rows(values_only=True)
            headers = tuple(next(iterator))
            if headers != HEADERS:
                raise ValueError(
                    f"Unexpected schema in {path.name}/{sheet.title}: {headers}"
                )
            for row_number, values in enumerate(iterator, start=2):
                if not any(value is not None for value in values):
                    continue
                yield sheet.title, row_number, dict(zip(headers, values, strict=True))
    finally:
        workbook.close()


def inspect_keys(path: Path) -> tuple[Counter, Counter, list[dict]]:
    counts: Counter = Counter()
    first: dict[tuple, tuple[str, int, dict]] = {}
    differences: Counter = Counter()
    examples = []
    for sheet, row_number, raw in iter_source_rows(path):
        key = candidate_key(raw)
        if key is None:
            continue
        counts[key] += 1
        if key not in first:
            first[key] = (sheet, row_number, raw)
        else:
            first_sheet, first_row, first_raw = first[key]
            changed = [name for name in HEADERS if first_raw[name] != raw[name]]
            if first_sheet != sheet:
                changed.append("source_sheet")
            differences.update(changed)
            if len(examples) < 5:
                examples.append(
                    {
                        "api_number": key[0],
                        "production_month": key[1].isoformat(),
                        "pool": key[2],
                        "first_sheet": first_sheet,
                        "first_row": first_row,
                        "other_sheet": sheet,
                        "other_row": row_number,
                        "differences": {
                            name: [str(first_raw.get(name)), str(raw.get(name))]
                            for name in changed
                            if name != "source_sheet"
                        },
                    }
                )
    return counts, differences, examples


def output_path_for(path: Path, output_dir: Path) -> Path:
    return output_dir / f"year={path.stem[:4]}" / f"{path.stem}.parquet"


def _read_provenance(path: Path) -> str:
    metadata_path = path.with_suffix(".json")
    if not metadata_path.is_file():
        raise ValueError(f"Missing raw provenance: {metadata_path}")
    recorded = json.loads(metadata_path.read_text())["sha256"]
    actual = file_hash(path)
    if actual != recorded:
        raise ValueError(f"Raw SHA-256 mismatch: {path}")
    return actual


def _output_summary(path: Path) -> dict[str, dict]:
    grouped = (
        pl.scan_parquet(path)
        .group_by("source_sheet")
        .agg(
            pl.len().alias("rows"),
            *[pl.col(name).sum().alias(name) for name in VOLUMES],
            pl.col("repeated_api_month_pool").sum().alias("repeated_rows"),
            pl.col("positive_production_zero_days").sum().alias("zero_day_positive"),
            pl.col("report_date_mismatch").sum().alias("date_mismatch"),
        )
        .collect()
    )
    return {row["source_sheet"]: row for row in grouped.to_dicts()}


def process_workbook(path: Path, output_dir: Path, batch_size: int = 5000) -> dict:
    if batch_size <= 0:
        raise ValueError("batch_size must be positive")
    raw_hash = _read_provenance(path)
    output = output_path_for(path, output_dir)
    manifest_path = output.with_suffix(".json")
    if output.is_file() and manifest_path.is_file():
        previous = json.loads(manifest_path.read_text())
        if (
            previous.get("version") == VERSION
            and previous.get("source_sha256") == raw_hash
            and previous.get("parquet_sha256") == file_hash(output)
        ):
            return {**previous, "run_status": "skipped"}
    output.parent.mkdir(parents=True, exist_ok=True)
    key_counts, differences, examples = inspect_keys(path)
    fd, temporary = tempfile.mkstemp(
        prefix=f".{path.stem}.", suffix=".parquet", dir=output.parent
    )
    os.close(fd)
    writer = None
    source_sheets: dict[str, dict] = defaultdict(
        lambda: {
            "rows": 0,
            "totals": Counter(),
            "repeated_rows": 0,
            "zero_day_positive": 0,
            "date_mismatch": 0,
        }
    )
    month = date(int(path.stem[:4]), int(path.stem[5:7]), 1)
    batch = []
    try:
        for sheet, row_number, raw in iter_source_rows(path):
            key = candidate_key(raw)
            normalized = normalize_row(
                raw,
                workbook=path.name,
                sheet=sheet,
                row_number=row_number,
                source_month=month,
                repeated=key is not None and key_counts[key] > 1,
            )
            batch.append(normalized)
            sheet_stats = source_sheets[sheet]
            sheet_stats["rows"] += 1
            sheet_stats["repeated_rows"] += normalized["repeated_api_month_pool"]
            sheet_stats["zero_day_positive"] += normalized[
                "positive_production_zero_days"
            ]
            sheet_stats["date_mismatch"] += normalized["report_date_mismatch"]
            for name in VOLUMES:
                sheet_stats["totals"][name] += normalized[name] or 0
            if len(batch) >= batch_size:
                writer = _write_batch(writer, temporary, batch)
                batch.clear()
        if batch or writer is None:
            writer = _write_batch(writer, temporary, batch)
        writer.close()
        writer = None
        output_stats = _output_summary(Path(temporary))
        for sheet, source in source_sheets.items():
            target = output_stats.get(sheet)
            if target is None or target["rows"] != source["rows"]:
                raise ValueError(f"Row-count mismatch for {path.name}/{sheet}")
            for name in VOLUMES:
                if target[name] != source["totals"][name]:
                    raise ValueError(f"{name} total mismatch for {path.name}/{sheet}")
            for flag in ("repeated_rows", "zero_day_positive", "date_mismatch"):
                if target[flag] != source[flag]:
                    raise ValueError(f"{flag} count mismatch for {path.name}/{sheet}")
        if set(output_stats) != set(source_sheets):
            raise ValueError(f"Sheet mismatch for {path.name}")
        if file_hash(path) != raw_hash:
            raise ValueError(f"Raw workbook changed during conversion: {path.name}")
        output_hash = file_hash(Path(temporary))
        manifest = {
            "version": VERSION,
            "source_workbook": path.name,
            "source_sha256": raw_hash,
            "parquet_file": str(output),
            "parquet_sha256": output_hash,
            "sheets": {
                sheet: {**stats, "totals": dict(stats["totals"])}
                for sheet, stats in source_sheets.items()
            },
            "output_sheets": output_stats,
            "duplicate_key_groups": sum(n > 1 for n in key_counts.values()),
            "duplicate_key_extra_rows": sum(
                n - 1 for n in key_counts.values() if n > 1
            ),
            "differing_fields": dict(differences),
            "duplicate_key_examples": examples,
            "validated": True,
        }
        os.replace(temporary, output)
        _write_json_atomic(manifest_path, manifest)
        return {**manifest, "run_status": "written"}
    finally:
        if writer is not None:
            writer.close()
        Path(temporary).unlink(missing_ok=True)


def _write_batch(writer, path: str, rows: list[dict]):
    frame = pl.from_dicts(rows, schema=SCHEMA, strict=True)
    arrow = frame.to_arrow()
    if writer is None:
        writer = pq.ParquetWriter(path, arrow.schema, compression="zstd")
    writer.write_table(arrow)
    return writer


def write_reports(
    manifests: list[dict], report_path: Path, dictionary_path: Path
) -> None:
    report_path.parent.mkdir(parents=True, exist_ok=True)
    months = sorted(manifests, key=lambda item: item["source_workbook"])
    all_stats = [
        (item, sheet, stats)
        for item in months
        for sheet, stats in item["sheets"].items()
    ]
    reconciliation = report_path.with_name("silver_monthly_reconciliation.csv")
    with reconciliation.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "month",
                "sheet",
                "source_rows",
                "parquet_rows",
                *(field + "_source" for field in VOLUMES),
                *(field + "_parquet" for field in VOLUMES),
            ]
        )
        for item, sheet, stats in all_stats:
            output_stats = item["output_sheets"][sheet]
            writer.writerow(
                [
                    item["source_workbook"][:7].replace("_", "-"),
                    sheet,
                    stats["rows"],
                    output_stats["rows"],
                    *(stats["totals"].get(field, 0) for field in VOLUMES),
                    *(output_stats.get(field, 0) for field in VOLUMES),
                ]
            )
    by_year = defaultdict(lambda: Counter())
    for item, sheet, stats in all_stats:
        year = item["source_workbook"][:4]
        by_year[(year, sheet)]["rows"] += stats["rows"]
        by_year[(year, sheet)]["zero_day_positive"] += stats["zero_day_positive"]
        by_year[(year, sheet)]["repeated_rows"] += stats["repeated_rows"]
        by_year[(year, sheet)]["oil_bbl"] += stats["totals"].get("oil_bbl", 0)
        by_year[(year, sheet)]["gas_mcf"] += stats["totals"].get("gas_mcf", 0)
    difference_counts = Counter()
    examples = []
    for item in months:
        difference_counts.update(item["differing_fields"])
        for example in item["duplicate_key_examples"]:
            if len(examples) < 12:
                examples.append((item["source_workbook"], example))
    total_rows = sum(stats["rows"] for _, _, stats in all_stats)
    repeated_groups = sum(item["duplicate_key_groups"] for item in months)
    extra_rows = sum(item["duplicate_key_extra_rows"] for item in months)
    zero_day_oil = sum(
        stats["zero_day_positive"] for _, sheet, stats in all_stats if sheet == "Oil"
    )
    compared_pairs = [
        example for item in months for example in item["duplicate_key_examples"]
    ]
    identical_pairs = sum(not pair["differences"] for pair in compared_pairs)
    changed_pairs = len(compared_pairs) - identical_pairs
    lines = [
        "# Silver production normalization audit",
        "",
        (
            "Run `python -m bakken_production.silver` to regenerate the "
            "year-partitioned Parquet dataset from the 128 local workbooks. Each "
            "workbook was hash-checked against its original provenance sidecar "
            "before and after processing. Files were read individually; "
            "conversion used bounded Polars batches and atomic output "
            "replacement."
        ),
        "",
        (
            f"Validated workbooks: **{len(months)}**. Total source and Parquet "
            f"rows: **{total_rows:,}**. Monthly row counts and all six volume "
            "totals reconciled for both sheets; see [the monthly reconciliation "
            "CSV](silver_monthly_reconciliation.csv) and per-workbook manifests."
        ),
        "",
        table(
            [
                "Year",
                "Sheet",
                "Rows",
                "Repeated-key rows",
                "Zero-day positive production",
                "Oil bbl",
                "Gas MCF",
            ],
            [
                [
                    year,
                    sheet,
                    stats["rows"],
                    stats["repeated_rows"],
                    stats["zero_day_positive"],
                    stats["oil_bbl"],
                    stats["gas_mcf"],
                ]
                for (year, sheet), stats in sorted(by_year.items())
            ],
        ),
        "",
        "## Transformations",
        "",
        (
            "- The ordered source columns map to the typed fields in [the data "
            "dictionary](silver_data_dictionary.md). API and FileNo are strings; "
            "month values are first-of-month dates. Source sheet, workbook, "
            "Excel row and source date are retained."
        ),
        (
            "- `NULL`, `NR`, `NA`, `N/A` and blank source cells become null; "
            "`source_missing_codes` records their original markers by field. "
            "Numeric zero remains zero. Unknown numeric text stops processing "
            "rather than being discarded."
        ),
        (
            "- Pool rows are retained individually, including the separate "
            "`SkimmedCrudeRecovery` sheet. No imputation, deduplication or unit "
            "conversion was applied; source volumes were labeled using "
            "DMR-confirmed barrels and MCF."
        ),
        (
            "- `repeated_api_month_pool`, `positive_production_zero_days` and "
            "`report_date_mismatch` are flags only. They do not modify "
            "measurements."
        ),
        "",
        "## Unresolved data quality issues",
        "",
        (
            f"Candidate-key groups with more than one row: **{repeated_groups}**; "
            f"extra rows: **{extra_rows}**. Flags cover every row in each "
            "repeated group."
        ),
        "",
        table(
            ["Field differing within a repeated key", "Extra rows with difference"],
            [[name, count] for name, count in difference_counts.most_common()],
        ),
        "",
        (
            f"Compared source-row pairs captured in manifests: {len(compared_pairs)}; "
            f"identical across source columns: {identical_pairs}; with at "
            f"least one differing source value: {changed_pairs}."
        ),
        "",
        (
            "Examples retain both source row numbers and differing values in the "
            "corresponding monthly manifests:"
        ),
        "",
        table(
            ["Workbook", "API", "Month", "Pool", "Rows", "Different fields"],
            [
                [
                    workbook,
                    example["api_number"],
                    example["production_month"],
                    example["pool"],
                    f"{example['first_row']}, {example['other_row']}",
                    ", ".join(example["differences"]) or "none",
                ]
                for workbook, example in examples
            ],
        ),
        "",
        (
            "Oil-sheet rows with positive oil, water or gas and zero producing "
            f"days: **{zero_day_oil:,}**. These and any negative values remain "
            "unchanged. Review reporting timing, allocation and amendments "
            "before using them as training targets."
        ),
        "",
        (
            "The source coverage log records four unavailable months, "
            "January–April 2015. They are absent from silver; they are not "
            "represented as zero-production months. Pool names, well names and "
            "operator names are retained as reported. Bakken versus Three Forks "
            "cannot be separated reliably from `Pool = BAKKEN` alone."
        ),
        (
            "Zero-day flags on `SkimmedCrudeRecovery` describe recovery "
            "facility rows and should not be interpreted as producing oil-well "
            "anomalies."
        ),
        "",
    ]
    report_path.write_text("\n".join(lines), encoding="utf-8")
    dictionary_path.write_text(render_dictionary(), encoding="utf-8")


def render_dictionary() -> str:
    descriptions = {
        "source_workbook": "Original XLSX filename.",
        "source_sheet": "Original worksheet title; Oil or SkimmedCrudeRecovery.",
        "source_row": "One-based Excel row number, including header row 1.",
        "source_month": "First day of month encoded in source filename.",
        "source_report_date": "Date from ReportDate cell, without time.",
        "production_month": (
            "First day of month from ReportDate cell; nullable if absent."
        ),
        "report_date_mismatch": (
            "True when source report month differs from filename month."
        ),
        "api_number": "API_WELLNO converted to text without numeric rounding.",
        "file_no": "FileNo converted to text.",
        "company": "Company as reported.",
        "well_name": "WellName as reported.",
        "quarter": "Quarter as reported, or null for a source marker.",
        "section": "Section as integer; null for a source marker.",
        "township": "Township as integer; null for a source marker.",
        "range": "Range as integer; null for a source marker.",
        "county": "County code as reported.",
        "field_name": "FieldName as reported.",
        "pool": "Pool as reported. Multiple rows per well/month are retained.",
        "oil_bbl": "Oil monthly volume, barrels.",
        "water_bbl": "Wtr monthly volume, barrels.",
        "producing_days": "Days reported produced, days.",
        "runs_bbl": "Runs monthly oil removed/sold, barrels.",
        "gas_mcf": "Gas monthly production, MCF.",
        "gas_sold_mcf": "GasSold monthly volume, MCF.",
        "flared_mcf": "Flared monthly volume, MCF.",
        "latitude": "Lat in decimal degrees as reported.",
        "longitude": "Long in decimal degrees as reported.",
        "source_missing_codes": (
            "JSON map of normalized field name to original missing marker "
            "(BLANK, NULL, NR, NA, N/A); null if none."
        ),
        "repeated_api_month_pool": (
            "True for every row in a repeated (API, production month, pool) "
            "group within its workbook."
        ),
        "positive_production_zero_days": (
            "True when Days is zero and Oil, Wtr or Gas is positive."
        ),
    }
    lines = [
        "# Silver production data dictionary",
        "",
        (
            "Dataset: "
            "`data/processed/silver/production/year=YYYY/YYYY_MM.parquet`. Each "
            "row is one nonblank source worksheet row. The Parquet `year` "
            "partition is the source workbook year; use `production_month` for "
            "the reported period. The original workbooks and provenance remain "
            "in `data/raw/monthly_production/`."
        ),
        "",
        table(
            ["Column", "Polars type", "Meaning / unit"],
            [[name, str(dtype), descriptions[name]] for name, dtype in SCHEMA.items()],
        ),
        "",
        "## Conversion rules",
        "",
        (
            "- `API_WELLNO` and `FileNo` are exported as strings. Excel already "
            "stored them as numeric cells, so any leading zeros absent from the "
            "workbook cannot be recovered."
        ),
        (
            "- `ReportDate` is retained as `source_report_date` and truncated to "
            "the first day of its month for `production_month`; the filename "
            "month is retained separately. No rows are silently moved between "
            "source-year partitions."
        ),
        (
            "- Source blank, `NULL`, `NR`, `NA` and `N/A` markers become typed nulls "
            "and are recorded in `source_missing_codes`. Numeric zero remains 0. "
            "No missing values are imputed."
        ),
        (
            "- Integer measurement values are retained as integers, including "
            "negatives. Units are labels, not scale conversions. [DMR Form "
            "5](https://www.dmr.nd.gov/oilgas/rules/forms/form5.PDF) identifies "
            "oil, water and runs in barrels; [DMR Form "
            "5B](https://www.dmr.nd.gov/oilgas/rules/forms/form5B.PDF) "
            "identifies gas volumes in MCF. The XLSX headers themselves do not "
            "state units."
        ),
        (
            "- Text such as pool, operator and county is not recoded. The "
            "separate recovery sheet remains identifiable. Repeated keys and "
            "zero-day positive production are flagged, never removed or "
            "corrected."
        ),
        (
            "- Every monthly output has a JSON manifest with source/output "
            "SHA-256, source row counts, reconciled totals, and repeated-key "
            "examples. Existing valid outputs are skipped on rerun."
        ),
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, default=DEFAULT_RAW)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--report", type=Path, default=Path("reports/silver_pipeline_audit.md")
    )
    parser.add_argument(
        "--dictionary", type=Path, default=Path("reports/silver_data_dictionary.md")
    )
    parser.add_argument("--batch-size", type=int, default=5000)
    args = parser.parse_args()
    manifests = []
    for path in sorted(args.raw_dir.glob("????_??.xlsx")):
        manifest = process_workbook(path, args.output_dir, batch_size=args.batch_size)
        manifests.append(manifest)
        print(f"{path.name}: {manifest['run_status']}", flush=True)
    if not manifests:
        parser.error(f"No monthly workbooks found in {args.raw_dir}")
    write_reports(manifests, args.report, args.dictionary)
    print(f"Wrote {args.report} and {args.dictionary}")


if __name__ == "__main__":
    main()
