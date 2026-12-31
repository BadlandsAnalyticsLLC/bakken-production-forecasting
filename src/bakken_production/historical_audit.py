"""Audit the locally downloaded 2015-2025 ND DMR monthly workbooks."""

from __future__ import annotations

import argparse
import calendar
import json
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from openpyxl import load_workbook

from bakken_production.audit import (
    file_hash,
    identity,
    missing_kind,
    numeric_value,
    table,
)
from bakken_production.download import Month, months_between

EXPECTED_MONTHS = tuple(months_between(Month(2015, 1), Month(2025, 12)))
NUMERIC_FIELDS = ("Oil", "Wtr", "Gas", "Days", "Runs", "GasSold", "Flared")
PRODUCTION_FIELDS = ("Oil", "Wtr", "Gas")


def month_label(month: Month) -> str:
    return f"{month.year:04d}-{month.month:02d}"


def value_type(value: object) -> str:
    return type(value).__name__


def percent(numerator: int, denominator: int) -> str:
    return f"{100 * numerator / max(1, denominator):.2f}%"


def audit_month(path: Path) -> dict:
    """Read one workbook at a time and retain only aggregate counts and keys."""
    label = path.stem.replace("_", "-")
    month = Month.parse(label)
    metadata_path = path.with_suffix(".json")
    metadata = json.loads(metadata_path.read_text()) if metadata_path.exists() else {}
    digest = file_hash(path)
    if not metadata.get("sha256"):
        raise ValueError(f"Missing SHA-256 provenance for {path.name}")
    if metadata["sha256"] != digest:
        raise ValueError(f"SHA-256 mismatch for {path.name}")
    result = {
        "month": label,
        "sha256": digest,
        "source_url": metadata.get("source_url"),
        "sheets": [],
        "duplicate_api_month_pool": 0,
        "missing_api_month_pool": 0,
        "duplicate_key_examples": [],
    }
    seen_keys: set[tuple[str, str, str]] = set()
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        for sheet in workbook:
            iterator = sheet.iter_rows(values_only=True)
            headers = tuple(next(iterator))
            if any(not isinstance(name, str) for name in headers):
                raise ValueError(f"Invalid headers in {path.name}/{sheet.title}")
            fields = set(headers)
            summary = {
                "name": sheet.title,
                "headers": list(headers),
                "types": {name: Counter() for name in headers},
                "rows": 0,
                "unique_wells": set(),
                "pools": Counter(),
                "missing": {name: Counter() for name in headers},
                "numeric": {
                    name: Counter() for name in NUMERIC_FIELDS if name in fields
                },
                "zero_days": Counter(),
                "zero_day_production_pools": Counter(),
                "date_mismatch": 0,
            }
            calendar_days = calendar.monthrange(month.year, month.month)[1]
            for cells in iterator:
                if not any(value is not None for value in cells):
                    continue
                summary["rows"] += 1
                row = dict(zip(headers, cells, strict=True))
                for column, value in row.items():
                    summary["types"][column][value_type(value)] += 1
                    kind = missing_kind(value)
                    if kind:
                        summary["missing"][column][kind] += 1
                api = identity(row.get("API_WELLNO"))
                if api:
                    summary["unique_wells"].add(api)
                pool = (
                    str(row.get("Pool")) if row.get("Pool") is not None else "<blank>"
                )
                summary["pools"][pool] += 1
                report_date = row.get("ReportDate")
                if isinstance(report_date, datetime):
                    date_key = report_date.strftime("%Y-%m")
                else:
                    date_key = identity(report_date)
                if date_key != label:
                    summary["date_mismatch"] += 1
                if not api or not date_key or missing_kind(row.get("Pool")):
                    result["missing_api_month_pool"] += 1
                else:
                    key = (api, date_key, pool)
                    if key in seen_keys:
                        result["duplicate_api_month_pool"] += 1
                        if len(result["duplicate_key_examples"]) < 3:
                            result["duplicate_key_examples"].append(
                                {
                                    "api": api,
                                    "month": date_key,
                                    "pool": pool,
                                    "sheet": sheet.title,
                                }
                            )
                    else:
                        seen_keys.add(key)
                for column, counts in summary["numeric"].items():
                    value = row[column]
                    number = numeric_value(value)
                    if number is None:
                        if missing_kind(value):
                            counts["missing"] += 1
                        else:
                            counts["unexpected_text"] += 1
                    else:
                        if number == 0:
                            counts["zero"] += 1
                        if number < 0:
                            counts["negative"] += 1
                        if column == "Days" and number > calendar_days:
                            counts["above_calendar_days"] += 1
                days = numeric_value(row.get("Days"))
                if days == 0:
                    summary["zero_days"]["rows"] += 1
                    if any(
                        (numeric_value(row.get(name)) or 0) > 0
                        for name in PRODUCTION_FIELDS
                    ):
                        summary["zero_days"]["positive_production"] += 1
                        summary["zero_day_production_pools"][pool] += 1
                    if any(
                        (numeric_value(row.get(name)) or 0) > 0
                        for name in ("Runs", "GasSold", "Flared")
                    ):
                        summary["zero_days"]["positive_other_volumes"] += 1
            result["sheets"].append(summary)
    finally:
        workbook.close()
    return result


def build_history(raw_dir: Path, coverage_path: Path) -> dict:
    coverage = json.loads(coverage_path.read_text())
    attempts = {item["month"]: item for item in coverage["months"]}
    years = {
        year: {
            "coverage": Counter(),
            "sheets": defaultdict(
                lambda: {
                    "rows": 0,
                    "wells": set(),
                    "pools": Counter(),
                    "missing": defaultdict(Counter),
                    "numeric": defaultdict(Counter),
                    "zero_days": Counter(),
                    "zero_day_production_pools": Counter(),
                    "date_mismatch": 0,
                }
            ),
            "duplicate_keys": 0,
            "missing_keys": 0,
        }
        for year in range(2015, 2026)
    }
    schemas: dict[tuple[str, tuple[str, ...]], list[str]] = defaultdict(list)
    types: dict[tuple[str, str], dict[str, set[str]]] = defaultdict(
        lambda: defaultdict(set)
    )
    failures: list[dict] = []
    duplicate_key_examples: list[dict] = []
    for month in EXPECTED_MONTHS:
        label = month_label(month)
        year = years[month.year]
        item = attempts.get(label, {"month": label, "status": "not_attempted"})
        path = raw_dir / month.filename()
        if not path.exists():
            status = item["status"]
            if status in ("existing", "downloaded"):
                status = "missing_after_download"
            year["coverage"][status] += 1
            failures.append({**item, "status": status})
            continue
        try:
            summary = audit_month(path)
        except (OSError, ValueError, KeyError) as exc:
            year["coverage"]["audit_failed"] += 1
            failures.append(
                {"month": label, "status": "audit_failed", "error": str(exc)}
            )
            continue
        year["coverage"][item["status"]] += 1
        year["duplicate_keys"] += summary["duplicate_api_month_pool"]
        year["missing_keys"] += summary["missing_api_month_pool"]
        for example in summary["duplicate_key_examples"]:
            if len(duplicate_key_examples) < 12:
                duplicate_key_examples.append(example)
        for sheet in summary["sheets"]:
            name = sheet["name"]
            yearly_sheet = year["sheets"][name]
            yearly_sheet["rows"] += sheet["rows"]
            yearly_sheet["wells"].update(sheet["unique_wells"])
            yearly_sheet["pools"].update(sheet["pools"])
            yearly_sheet["zero_days"].update(sheet["zero_days"])
            yearly_sheet["zero_day_production_pools"].update(
                sheet["zero_day_production_pools"]
            )
            yearly_sheet["date_mismatch"] += sheet["date_mismatch"]
            for column, counts in sheet["missing"].items():
                yearly_sheet["missing"][column].update(counts)
            for column, counts in sheet["numeric"].items():
                yearly_sheet["numeric"][column].update(counts)
            schemas[(name, tuple(sheet["headers"]))].append(label)
            for column, counts in sheet["types"].items():
                types[(name, column)][label].update(counts)
    return {
        "coverage": coverage,
        "years": years,
        "schemas": schemas,
        "types": types,
        "failures": failures,
        "duplicate_key_examples": duplicate_key_examples,
    }


def render_history(history: dict) -> str:
    years = history["years"]
    lines = [
        "# Historical ND DMR monthly production audit",
        "",
        (
            "Range: January 2015–December 2025, using only the reported "
            "`YYYY_MM.xlsx` URL pattern and locally retained workbooks. Run "
            "`python -m bakken_production.historical_audit` to reproduce. Each "
            "workbook is hash-checked against its provenance JSON and processed "
            "individually in read-only mode."
        ),
        "",
        "## Dataset coverage",
        "",
        (
            "A 404/410 is marked *unavailable under this URL pattern*. Other "
            "request or validation errors are *failed*. A successful workbook "
            "already present before the range run is *existing*. The download "
            "command used a minimum one-second interval and two retries, as "
            "recorded in [the machine-readable coverage "
            "log](historical_download_coverage.json). No alternate source was "
            "substituted."
        ),
        "",
        table(
            [
                "Year",
                "Available",
                "Downloaded",
                "Existing",
                "Unavailable",
                "Failed",
                "Audit failed",
            ],
            [
                [
                    year,
                    data["coverage"]["downloaded"] + data["coverage"]["existing"],
                    data["coverage"]["downloaded"],
                    data["coverage"]["existing"],
                    data["coverage"]["unavailable"],
                    data["coverage"]["failed"],
                    data["coverage"]["audit_failed"],
                ]
                for year, data in years.items()
            ],
        ),
        "",
        "Unavailable, failed, or unauditable months:",
        "",
        table(
            ["Month", "Status", "HTTP", "Detail"],
            [
                [
                    item["month"],
                    item["status"],
                    item.get("http_status", ""),
                    item.get("error", ""),
                ]
                for item in history["failures"]
            ],
        )
        if history["failures"]
        else "None.",
        "",
        "## Records, wells and pools by year",
        "",
        (
            "Well counts are distinct `API_WELLNO` values within the year and "
            "sheet. Row counts remain at pool level. A reported zero stays zero; "
            "no gaps or anomalies are imputed or removed."
        ),
        "",
        table(
            [
                "Year",
                "Sheet",
                "Rows",
                "Unique APIs",
                "BAKKEN",
                "BAKKEN/THREE FORKS",
                "THREE FORKS",
                "CONFIDENTIAL",
                "Other pools",
            ],
            [
                [
                    year,
                    name,
                    s["rows"],
                    len(s["wells"]),
                    s["pools"]["BAKKEN"],
                    s["pools"]["BAKKEN/THREE FORKS"],
                    s["pools"]["THREE FORKS"],
                    s["pools"]["CONFIDENTIAL"],
                    s["rows"]
                    - sum(
                        s["pools"][p]
                        for p in (
                            "BAKKEN",
                            "BAKKEN/THREE FORKS",
                            "THREE FORKS",
                            "CONFIDENTIAL",
                        )
                    ),
                ]
                for year, data in years.items()
                for name, s in sorted(data["sheets"].items())
            ],
        ),
        "",
        (
            "`Pool` identifies Bakken and a combined Bakken/Three Forks "
            "category. `BAKKEN` is not a reliable Three Forks exclusion: well "
            "names may contain `TFH` while `Pool` remains `BAKKEN`. "
            "`SkimmedCrudeRecovery` is a separate facility/recovery sheet and "
            "should not enter a producing-well panel."
        ),
        "",
        "## Historical schema changes",
        "",
        (
            "A schema variant is the ordered set of workbook column headers for "
            "a sheet. Type changes below are observed Python cell types, which "
            "can reflect missing-value text as well as structural changes."
        ),
        "",
        table(
            ["Sheet", "Months", "First", "Last", "Columns"],
            [
                [sheet, len(months), min(months), max(months), ", ".join(headers)]
                for (sheet, headers), months in sorted(history["schemas"].items())
            ],
        ),
        "",
    ]
    type_changes = []
    for (sheet, column), month_types in sorted(history["types"].items()):
        variants = defaultdict(list)
        for month, observed in month_types.items():
            variants[", ".join(sorted(observed))].append(month)
        if len(variants) > 1:
            type_changes.append(
                [
                    sheet,
                    column,
                    "; ".join(
                        f"{kind}: {len(months)} months ({min(months)}–{max(months)})"
                        for kind, months in sorted(variants.items())
                    ),
                ]
            )
    lines += [
        "Observed type-set changes:",
        "",
        table(["Sheet", "Column", "Variants"], type_changes)
        if type_changes
        else "None observed.",
        "",
        (
            "The location-field `int, str` variants in February–March 2020 "
            "contain literal `NULL` values. The skimmed-sheet production type "
            "variants also arise from `NULL` markers. Header layout is "
            "unchanged across the available workbooks."
        ),
        "",
        "## Key uniqueness and zero-day production",
        "",
        (
            "The candidate key is (`API_WELLNO`, `ReportDate` month, `Pool`) "
            "across all sheets of each workbook. Missing key components and "
            "repeated keys are counted separately. The zero-day production flag "
            "means `Days == 0` and at least one positive `Oil`, `Wtr`, or `Gas` "
            "value; positive `Runs`, `GasSold`, or `Flared` are reported "
            "separately because they can reflect movements rather than current "
            "production."
        ),
        "",
        table(
            [
                "Year",
                "Repeated key rows",
                "Missing key rows",
                "Oil rows",
                "Oil zero-day rows",
                "Oil zero-day + production",
                "Share of Oil rows",
                "Oil zero-day + other volume",
            ],
            [
                [
                    year,
                    data["duplicate_keys"],
                    data["missing_keys"],
                    data["sheets"].get("Oil", {}).get("rows", 0),
                    data["sheets"].get("Oil", {}).get("zero_days", Counter())["rows"],
                    data["sheets"]
                    .get("Oil", {})
                    .get("zero_days", Counter())["positive_production"],
                    percent(
                        data["sheets"]
                        .get("Oil", {})
                        .get("zero_days", Counter())["positive_production"],
                        data["sheets"].get("Oil", {}).get("rows", 0),
                    ),
                    data["sheets"]
                    .get("Oil", {})
                    .get("zero_days", Counter())["positive_other_volumes"],
                ]
                for year, data in years.items()
            ],
        ),
        "",
        "Examples of repeated candidate keys:",
        "",
        table(
            ["API", "Month", "Pool", "Sheet"],
            [
                [item["api"], item["month"], item["pool"], item["sheet"]]
                for item in history["duplicate_key_examples"]
            ],
        )
        if history["duplicate_key_examples"]
        else "None observed.",
        "",
        "Leading Oil-sheet pools among zero-day positive-production rows:",
        "",
        table(
            ["Year", "Pool", "Flagged rows"],
            [
                [year, pool, count]
                for year, data in years.items()
                for pool, count in data["sheets"]
                .get("Oil", {})
                .get("zero_day_production_pools", Counter())
                .most_common(3)
            ],
        ),
        "",
        (
            "The flags call for investigation of reporting conventions, timing "
            "and corrections. They are preserved in the raw data and should not "
            "be silently changed to positive producing days or zero production."
        ),
        "",
        "## Missing and invalid values by year",
        "",
        (
            "Counts distinguish blank, `NULL`, `NR`, `NA`, numeric zero, "
            "unexpected text, negatives, and producing days above the calendar "
            "month. Missing-value markers are never converted to zero in this "
            "audit."
        ),
        "",
    ]
    for name in ("Oil", "SkimmedCrudeRecovery"):
        rows = []
        for year, data in years.items():
            sheet = data["sheets"].get(name)
            if not sheet:
                continue
            for column in NUMERIC_FIELDS:
                if column not in sheet["numeric"]:
                    continue
                missing = sheet["missing"][column]
                counts = sheet["numeric"][column]
                rows.append(
                    [
                        year,
                        column,
                        missing["blank"],
                        missing["NULL"],
                        missing["NR"],
                        missing["NA"],
                        counts["zero"],
                        counts["unexpected_text"],
                        counts["negative"],
                        counts["above_calendar_days"] if column == "Days" else "—",
                    ]
                )
        lines += [
            f"### {name}",
            "",
            table(
                [
                    "Year",
                    "Field",
                    "Blank",
                    "NULL",
                    "NR",
                    "NA",
                    "Zero",
                    "Unexpected text",
                    "Negative",
                    "Days > month",
                ],
                rows,
            ),
            "",
        ]
    other_missing = []
    for year, data in years.items():
        for name, sheet in sorted(data["sheets"].items()):
            for column, counts in sorted(sheet["missing"].items()):
                if column not in NUMERIC_FIELDS and sum(counts.values()):
                    other_missing.append(
                        [
                            year,
                            name,
                            column,
                            counts["blank"],
                            counts["NULL"],
                            counts["NR"],
                            counts["NA"],
                        ]
                    )
    lines += [
        "### Other fields with missing markers",
        "",
        table(["Year", "Sheet", "Field", "Blank", "NULL", "NR", "NA"], other_missing)
        if other_missing
        else "None observed.",
        "",
    ]
    lines += [
        "## Measurement units and interpretation",
        "",
        (
            "The workbook headers omit units. Official ND DMR [Form "
            "5](https://www.dmr.nd.gov/oilgas/rules/forms/form5.PDF) labels "
            "clean oil, water, and runs in barrels and producing time in days. "
            "Its instructions define a barrel as 42 gallons. DMR's "
            "[production-history "
            "example](https://www.dmr.nd.gov/oilgas/Subscription_Services.pdf) "
            "labels oil and water `BBLS` and gas produced/sold `MCF`; it "
            "describes vented/flared gas in MCF. These sources support "
            "interpreting `Oil`, `Wtr`, and `Runs` as barrels, `Gas`, `GasSold`, "
            "and `Flared` as MCF, and `Days` as days. The examples are related "
            "DMR reporting materials rather than a field-level dictionary for "
            "these XLSX exports, so confirm any export-specific exceptions "
            "before modeling."
        ),
        "",
        "## Normalization recommendations",
        "",
        (
            "- Preserve each workbook and its provenance sidecar unchanged. Keep "
            "the download coverage JSON as a separate run record; unavailable "
            "months are not zero-production months."
        ),
        (
            "- Normalize column names and types in a separate processed layer. "
            "Store API and FileNo as text identifiers, month as a date, pool as "
            "the original string, and measurement units in metadata."
        ),
        (
            "- Represent blank, `NULL`, `NR`, and `NA` with distinct reason "
            "codes alongside nullable numeric values. Keep reported numeric zero "
            "distinct."
        ),
        (
            "- Keep pool-level rows. Test the candidate key and review any "
            "collisions before defining a row-level primary key or constructing "
            "a well-level series."
        ),
        (
            "- Exclude `SkimmedCrudeRecovery` from an oil-well forecasting "
            "panel. Do not split the `BAKKEN` pool into Bakken versus Three "
            "Forks from well-name suffixes alone."
        ),
        (
            "- Carry zero-day positive-volume and other quality flags into "
            "processed data for sensitivity analysis; do not drop or correct "
            "flagged records automatically."
        ),
        (
            "- Process workbooks one at a time, then write partitioned Parquet "
            "by production year/month for scalable downstream analysis."
        ),
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--raw-dir", type=Path, default=Path("data/raw/monthly_production")
    )
    parser.add_argument(
        "--coverage",
        type=Path,
        default=Path("reports/historical_download_coverage.json"),
    )
    parser.add_argument(
        "--report", type=Path, default=Path("reports/historical_data_audit.md")
    )
    args = parser.parse_args()
    history = build_history(args.raw_dir, args.coverage)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(render_history(history), encoding="utf-8")
    print(f"Wrote {args.report}")


if __name__ == "__main__":
    main()
