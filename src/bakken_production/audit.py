"""Reproduce the January-March 2025 ND DMR workbook audit."""

from __future__ import annotations

import argparse
import calendar
import hashlib
import json
import math
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np
import plotly.graph_objects as go
from openpyxl import load_workbook
from plotly.subplots import make_subplots

MONTHS = ("2025_01", "2025_02", "2025_03")
NUMERIC = ("Oil", "Wtr", "Gas", "Days")
PRODUCTION = ("Oil", "Wtr", "Gas", "Runs", "GasSold", "Flared")
CHECKED_NUMERIC = tuple(dict.fromkeys((*NUMERIC, *PRODUCTION)))
MISSING_CODES = {"", "NULL", "NR", "NA", "N/A"}
UNITS = {
    "Oil": "not specified in workbook (likely barrels; unverified)",
    "Wtr": "not specified in workbook (likely barrels; unverified)",
    "Runs": "not specified in workbook (likely barrels; unverified)",
    "Gas": "not specified in workbook (likely Mcf; unverified)",
    "GasSold": "not specified in workbook (likely Mcf; unverified)",
    "Flared": "not specified in workbook (likely Mcf; unverified)",
    "Days": "days (inferred from field name and monthly values)",
    "Lat, Long": "decimal degrees (inferred from coordinate values)",
}


def missing_kind(value: object) -> str | None:
    if value is None or isinstance(value, str) and not value.strip():
        return "blank"
    if isinstance(value, str) and value.strip().upper() in MISSING_CODES:
        return value.strip().upper()
    return None


def numeric_value(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def identity(value: object) -> str | None:
    if value is None or isinstance(value, str) and not value.strip():
        return None
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _new_sheet(month: str, name: str, headers: tuple[str, ...]) -> dict:
    return {
        "month": month,
        "sheet": name,
        "columns": list(headers),
        "rows": 0,
        "blank_rows": 0,
        "types": {column: Counter() for column in headers},
        "missing": {column: Counter() for column in headers},
        "confidential": Counter(),
        "counts": {column: Counter() for column in CHECKED_NUMERIC},
        "pools": Counter(),
        "operators": set(),
        "counties": set(),
        "apis": set(),
        "files": set(),
        "duplicate_rows": 0,
        "duplicate_apis": 0,
        "duplicate_files": 0,
        "duplicate_composites": 0,
        "repeated_file_pool_examples": [],
        "date_mismatches": 0,
        "positive_production_zero_days": 0,
        "tfh_in_bakken": 0,
        "values": {column: [] for column in NUMERIC},
    }


def audit_workbooks(raw_dir: Path, months: tuple[str, ...] = MONTHS) -> dict:
    """Read rows sequentially; retain only summaries, identifiers and plot values."""
    result: dict = {"sources": [], "sheets": [], "identities": {}}
    id_maps = {
        "Oil": {
            "api_to_file": defaultdict(set),
            "file_to_api": defaultdict(set),
            "api_to_name": defaultdict(set),
            "file_to_name": defaultdict(set),
            "api_months": defaultdict(set),
            "file_months": defaultdict(set),
        },
        "SkimmedCrudeRecovery": {
            "api_to_file": defaultdict(set),
            "file_to_api": defaultdict(set),
            "api_to_name": defaultdict(set),
            "file_to_name": defaultdict(set),
            "api_months": defaultdict(set),
            "file_months": defaultdict(set),
        },
    }
    for month in months:
        path = raw_dir / f"{month}.xlsx"
        if not path.is_file():
            raise FileNotFoundError(path)
        metadata_path = path.with_suffix(".json")
        metadata = (
            json.loads(metadata_path.read_text()) if metadata_path.is_file() else {}
        )
        digest = file_hash(path)
        if metadata.get("sha256") and metadata["sha256"] != digest:
            raise ValueError(f"SHA-256 mismatch: {path}")
        result["sources"].append(
            {
                "file": path.name,
                "sha256": digest,
                "size_bytes": path.stat().st_size,
                "source_url": metadata.get("source_url", "not recorded"),
                "retrieved_at_utc": metadata.get("retrieved_at_utc", "not recorded"),
            }
        )
        workbook = load_workbook(path, read_only=True, data_only=True)
        try:
            for worksheet in workbook:
                iterator = worksheet.iter_rows(values_only=True)
                headers = tuple(next(iterator))
                if len(headers) != len(set(headers)) or any(h is None for h in headers):
                    raise ValueError(
                        f"Invalid headers in {path.name}/{worksheet.title}"
                    )
                sheet = _new_sheet(month, worksheet.title, headers)
                sheet["excel_max_row"] = worksheet.max_row
                seen_rows: set[tuple] = set()
                api_counts: Counter = Counter()
                file_counts: Counter = Counter()
                composite_counts: Counter = Counter()
                file_pools: dict[str, set[str]] = defaultdict(set)
                mapping = id_maps.setdefault(
                    worksheet.title,
                    {
                        key: defaultdict(set)
                        for key in (
                            "api_to_file",
                            "file_to_api",
                            "api_to_name",
                            "file_to_name",
                            "api_months",
                            "file_months",
                        )
                    },
                )
                year, month_number = map(int, month.split("_"))
                days_in_month = calendar.monthrange(year, month_number)[1]
                for values in iterator:
                    if not any(value is not None for value in values):
                        sheet["blank_rows"] += 1
                        continue
                    sheet["rows"] += 1
                    row = dict(zip(headers, values, strict=True))
                    if values in seen_rows:
                        sheet["duplicate_rows"] += 1
                    else:
                        seen_rows.add(values)
                    for column, value in row.items():
                        kind = missing_kind(value)
                        sheet["types"][column][type(value).__name__] += 1
                        if kind:
                            sheet["missing"][column][kind] += 1
                        if (
                            isinstance(value, str)
                            and value.strip().upper() == "CONFIDENTIAL"
                        ):
                            sheet["confidential"][column] += 1
                    for column in ("Company", "County"):
                        if missing_kind(row.get(column)) is None:
                            sheet[
                                "operators" if column == "Company" else "counties"
                            ].add(row[column])
                    pool = row.get("Pool")
                    sheet["pools"][str(pool)] += 1
                    if (
                        pool == "BAKKEN"
                        and "TFH" in str(row.get("WellName", "")).upper()
                    ):
                        sheet["tfh_in_bakken"] += 1
                    report_date = row.get("ReportDate")
                    if not isinstance(report_date, datetime) or (
                        report_date.year,
                        report_date.month,
                    ) != (year, month_number):
                        sheet["date_mismatches"] += 1
                    api, file_no = (
                        identity(row.get("API_WELLNO")),
                        identity(row.get("FileNo")),
                    )
                    name = str(row.get("WellName", "")).strip()
                    if api:
                        sheet["apis"].add(api)
                        api_counts[api] += 1
                        mapping["api_months"][api].add(month)
                        mapping["api_to_name"][api].add(name)
                    if file_no:
                        sheet["files"].add(file_no)
                        file_counts[file_no] += 1
                        file_pools[file_no].add(str(pool))
                        mapping["file_months"][file_no].add(month)
                        mapping["file_to_name"][file_no].add(name)
                    if api and file_no:
                        mapping["api_to_file"][api].add(file_no)
                        mapping["file_to_api"][file_no].add(api)
                        composite_counts[(api, file_no, str(pool))] += 1
                    for column in CHECKED_NUMERIC:
                        if column not in row:
                            continue
                        value = row[column]
                        number = numeric_value(value)
                        counts = sheet["counts"][column]
                        if number is None:
                            if missing_kind(value) is None:
                                counts["other_non_numeric"] += 1
                            else:
                                counts["missing"] += 1
                            continue
                        if column in NUMERIC:
                            sheet["values"][column].append(number)
                        counts["numeric"] += 1
                        if number == 0:
                            counts["zero"] += 1
                        if number < 0:
                            counts["negative"] += 1
                        if column == "Days" and number > days_in_month:
                            counts["above_calendar_days"] += 1
                    days = numeric_value(row.get("Days"))
                    if days == 0 and any(
                        (numeric_value(row.get(column)) or 0) > 0
                        for column in PRODUCTION
                    ):
                        sheet["positive_production_zero_days"] += 1
                sheet["duplicate_apis"] = sum(
                    n - 1 for n in api_counts.values() if n > 1
                )
                sheet["duplicate_files"] = sum(
                    n - 1 for n in file_counts.values() if n > 1
                )
                sheet["duplicate_composites"] = sum(
                    n - 1 for n in composite_counts.values() if n > 1
                )
                sheet["repeated_file_pool_examples"] = [
                    {"file_no": key, "pools": sorted(file_pools[key])}
                    for key, count in file_counts.items()
                    if count > 1
                ][:5]
                result["sheets"].append(sheet)
        finally:
            workbook.close()
    for sheet_name, mapping in id_maps.items():
        result["identities"][sheet_name] = {
            "unique_apis": len(mapping["api_months"]),
            "unique_files": len(mapping["file_months"]),
            "apis_in_multiple_months": sum(
                len(x) > 1 for x in mapping["api_months"].values()
            ),
            "files_in_multiple_months": sum(
                len(x) > 1 for x in mapping["file_months"].values()
            ),
            "apis_with_multiple_files": sum(
                len(x) > 1 for x in mapping["api_to_file"].values()
            ),
            "files_with_multiple_apis": sum(
                len(x) > 1 for x in mapping["file_to_api"].values()
            ),
            "apis_with_multiple_names": sum(
                len(x) > 1 for x in mapping["api_to_name"].values()
            ),
            "files_with_multiple_names": sum(
                len(x) > 1 for x in mapping["file_to_name"].values()
            ),
            "example_repeated_files": [
                {"file_no": key, "apis": sorted(mapping["file_to_api"].get(key, set()))}
                for key, value in mapping["file_to_api"].items()
                if len(value) > 1
            ][:5],
        }
    return result


def table(headers: list[str], rows: list[list[object]]) -> str:
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    lines.extend("| " + " | ".join(str(value) for value in row) + " |" for row in rows)
    return "\n".join(lines)


def distribution_rows(sheets: list[dict]) -> list[list[object]]:
    rows = []
    for sheet in sheets:
        if sheet["sheet"] != "Oil":
            continue
        for column in NUMERIC:
            values = np.asarray(sheet["values"][column], dtype=float)
            counts = sheet["counts"][column]
            rows.append(
                [
                    sheet["month"],
                    column,
                    len(values),
                    counts["zero"],
                    counts["missing"],
                    counts["negative"],
                    round(float(np.min(values)), 2) if len(values) else "—",
                    round(float(np.median(values)), 2) if len(values) else "—",
                    round(float(np.quantile(values, 0.95)), 2) if len(values) else "—",
                    round(float(np.max(values)), 2) if len(values) else "—",
                ]
            )
    return rows


def make_charts(result: dict, figures_dir: Path) -> None:
    figures_dir.mkdir(parents=True, exist_ok=True)
    oil = [sheet for sheet in result["sheets"] if sheet["sheet"] == "Oil"]
    figure = make_subplots(
        rows=2, cols=2, subplot_titles=["Oil", "Gas", "Water", "Producing days"]
    )
    for index, column in enumerate(NUMERIC):
        row, col = divmod(index, 2)
        for sheet in oil:
            values = np.asarray(sheet["values"][column], dtype=float)
            positive = values[values > 0]
            if not len(positive):
                continue
            cap = float(np.quantile(positive, 0.99))
            bins = np.linspace(0, cap, 31)
            hist, edges = np.histogram(
                values[(values >= 0) & (values <= cap)], bins=bins
            )
            figure.add_trace(
                go.Scatter(
                    x=(edges[:-1] + edges[1:]) / 2,
                    y=hist,
                    mode="lines",
                    name=sheet["month"],
                    legendgroup=sheet["month"],
                    showlegend=index == 0,
                ),
                row=row + 1,
                col=col + 1,
            )
    figure.update_layout(
        title=("Oil sheet: distributions up to each month’s 99th positive percentile"),
        height=750,
    )
    figure.write_html(
        figures_dir / "production_distributions.html", include_plotlyjs="directory"
    )

    days_figure = go.Figure()
    for sheet in oil:
        counts = Counter(sheet["values"]["Days"])
        days_figure.add_bar(
            x=list(range(0, 32)),
            y=[counts.get(day, 0) for day in range(0, 32)],
            name=sheet["month"],
        )
    days_figure.update_layout(
        title="Oil sheet: reported producing days",
        xaxis_title="Days",
        yaxis_title="Rows",
        barmode="group",
    )
    days_figure.write_html(
        figures_dir / "producing_days.html", include_plotlyjs="directory"
    )


def render_report(result: dict) -> str:
    sheets = result["sheets"]
    oil = [sheet for sheet in sheets if sheet["sheet"] == "Oil"]
    lines = [
        "# Initial ND DMR production data audit",
        "",
        (
            "Generated by `python -m bakken_production.audit` from the three "
            "local raw workbooks. The source files were read only."
        ),
        "",
        "## Sources and scope",
        "",
        table(
            ["Workbook", "Bytes", "SHA-256", "Source URL"],
            [
                [
                    source["file"],
                    source["size_bytes"],
                    source["sha256"],
                    source["source_url"],
                ]
                for source in result["sources"]
            ],
        ),
        "",
        (
            "Each workbook has `Oil` and `SkimmedCrudeRecovery` sheets. `Oil` "
            "includes all listed oil pools, not only Bakken. The skimmed sheet "
            "describes recovery/disposal facilities and is excluded from "
            "well-production distributions. Counts below exclude entirely blank "
            "rows even if Excel reports a large formatted range."
        ),
        "",
        "## Workbook structure and coverage",
        "",
        table(
            [
                "Month",
                "Sheet",
                "Excel max row",
                "Records",
                "Blank rows",
                "Unique APIs",
                "Unique FileNos",
                "Operators",
                "Counties",
                "Pools",
            ],
            [
                [
                    s["month"],
                    s["sheet"],
                    s["excel_max_row"],
                    s["rows"],
                    s["blank_rows"],
                    len(s["apis"]),
                    len(s["files"]),
                    len(s["operators"]),
                    len(s["counties"]),
                    len(s["pools"]),
                ]
                for s in sheets
            ],
        ),
        "",
        "All sheets have these columns in this order: `"
        + "`, `".join(sheets[0]["columns"])
        + "`. "
        + (
            "Column names and order are identical across all six sheets."
            if all(s["columns"] == sheets[0]["columns"] for s in sheets)
            else "Column names or order vary; inspect the type table below."
        ),
        "",
        "### Observed data types",
        "",
        (
            "Types are Python values returned by openpyxl; `str` in a numeric "
            "field can be a confidentiality marker. Values may differ by sheet "
            "even when the header is the same."
        ),
        "",
    ]
    for sheet_name in ("Oil", "SkimmedCrudeRecovery"):
        group = [s for s in sheets if s["sheet"] == sheet_name]
        lines += [
            f"**{sheet_name}**",
            "",
            table(
                ["Column"] + [s["month"] for s in group],
                [
                    [column] + [", ".join(sorted(s["types"][column])) for s in group]
                    for column in group[0]["columns"]
                ],
            ),
            "",
        ]
    lines += [
        "### Units",
        "",
        (
            "No unit labels or data dictionary occur in these workbooks. The "
            "likely conventional units below must be checked against DMR "
            "documentation before quantitative modeling."
        ),
        "",
        table(["Field", "Unit assessment"], [[k, v] for k, v in UNITS.items()]),
        "",
    ]
    lines += [
        "## Pool classification",
        "",
        (
            "`Pool` is the only explicit pool classification here. `BAKKEN` is "
            "common; `BAKKEN/THREE FORKS` is a combined label. A `TFH` well-name "
            "suffix appears within `BAKKEN`, so the name is a clue rather than a "
            "verified Three Forks label. Confidential rows cannot be assigned to "
            "a producing formation from this workbook alone."
        ),
        "",
        table(
            [
                "Month",
                "BAKKEN",
                "BAKKEN/THREE FORKS",
                "THREE FORKS",
                "CONFIDENTIAL",
                "TFH names in BAKKEN",
            ],
            [
                [
                    s["month"],
                    s["pools"]["BAKKEN"],
                    s["pools"]["BAKKEN/THREE FORKS"],
                    s["pools"]["THREE FORKS"],
                    s["pools"]["CONFIDENTIAL"],
                    s["tfh_in_bakken"],
                ]
                for s in oil
            ],
        ),
        "",
        "All Oil-sheet pool counts:",
        "",
        table(
            ["Pool", "Jan", "Feb", "Mar"],
            [
                [pool] + [s["pools"][pool] for s in oil]
                for pool in sorted(set().union(*(set(s["pools"]) for s in oil)))
            ],
        ),
        "",
    ]
    lines += [
        "## Missing values and reported zeros",
        "",
        (
            "A blank cell and literal `NULL`/`NR`/`NA` are treated as missing or "
            "not reported. `NULL` occurs in production fields on rows whose "
            "`Pool` is `CONFIDENTIAL`; it is withheld, not zero. Numeric 0 is a "
            "reported value. This distinction is visible in the cell values, but "
            "a zero alone does not prove that a well was active or that no "
            "production occurred outside reporting conventions."
        ),
        "",
    ]
    for sheet_name in ("Oil", "SkimmedCrudeRecovery"):
        group = [s for s in sheets if s["sheet"] == sheet_name]
        lines += [
            f"**{sheet_name}: missing and withheld cells across three months**",
            "",
            table(
                ["Column", "Blank", "NULL", "NR", "NA", "Other missing codes"],
                [
                    [
                        column,
                        sum(s["missing"][column]["blank"] for s in group),
                        sum(s["missing"][column]["NULL"] for s in group),
                        sum(s["missing"][column]["NR"] for s in group),
                        sum(s["missing"][column]["NA"] for s in group),
                        sum(s["missing"][column]["N/A"] for s in group),
                    ]
                    for column in group[0]["columns"]
                ],
            ),
            "",
        ]
    lines += [
        "## Duplicates, identifiers and invalid values",
        "",
        table(
            [
                "Month",
                "Sheet",
                "Exact duplicate rows",
                "Repeated API rows",
                "Repeated FileNo rows",
                "Repeated API/FileNo/Pool rows",
                "Date mismatch",
                "Negative numeric cells",
                "Unexpected text in numeric cells",
                "Days above month",
                "Positive production with zero days",
            ],
            [
                [
                    s["month"],
                    s["sheet"],
                    s["duplicate_rows"],
                    s["duplicate_apis"],
                    s["duplicate_files"],
                    s["duplicate_composites"],
                    s["date_mismatches"],
                    sum(s["counts"][c]["negative"] for c in CHECKED_NUMERIC),
                    sum(s["counts"][c]["other_non_numeric"] for c in CHECKED_NUMERIC),
                    s["counts"]["Days"]["above_calendar_days"],
                    s["positive_production_zero_days"],
                ]
                for s in sheets
            ],
        ),
        "",
        (
            "Repeated identifier rows count occurrences beyond the first "
            "within a month; they need not be exact duplicates. Oil-sheet "
            "repeated IDs occur on separate pool rows. Do not sum these "
            "rows as independent well production without checking for "
            "repeated volumes. Negative values and impossible day counts "
            "are flagged, not corrected."
        ),
        "",
    ]
    examples = oil[0]["repeated_file_pool_examples"]
    if examples:
        lines += [
            "Examples of repeated January Oil-sheet FileNos:",
            "",
            table(
                ["FileNo", "Pools"],
                [[item["file_no"], ", ".join(item["pools"])] for item in examples],
            ),
            "",
        ]
    lines += [
        table(
            [
                "Sheet",
                "Unique APIs",
                "Unique FileNos",
                "APIs in ≥2 months",
                "FileNos in ≥2 months",
                "APIs with >1 FileNo",
                "FileNos with >1 API",
                "APIs with >1 well name",
                "FileNos with >1 well name",
            ],
            [
                [
                    name,
                    info["unique_apis"],
                    info["unique_files"],
                    info["apis_in_multiple_months"],
                    info["files_in_multiple_months"],
                    info["apis_with_multiple_files"],
                    info["files_with_multiple_apis"],
                    info["apis_with_multiple_names"],
                    info["files_with_multiple_names"],
                ]
                for name, info in result["identities"].items()
            ],
        ),
        "",
        (
            "Within these three snapshots, API_WELLNO and FileNo map one-to-one "
            "in each sheet and appear stable as well identifiers across months. "
            "Seven Oil-sheet identifiers have more than one well-name string. "
            "Neither identifier is a unique row key because some wells have "
            "multiple pool rows in one month. Use sheet, report month, API, "
            "FileNo and Pool for row-level checks; inspect repeated volumes "
            "before building a well-level panel. Longer-term stability is untested."
        ),
        "",
    ]
    lines += [
        "## Production distributions: Oil sheet",
        "",
        (
            "`Wtr` is water. Values are reported monthly totals, not daily "
            "rates. Quantiles use numeric cells only; zeros are included. The "
            "chart truncates the displayed x-range at each month's 99th "
            "percentile of positive values, while the table retains full maxima."
        ),
        "",
        table(
            [
                "Month",
                "Field",
                "Numeric",
                "Zero",
                "Missing",
                "Negative",
                "Min",
                "Median",
                "P95",
                "Max",
            ],
            distribution_rows(sheets),
        ),
        "",
        (
            "- [Oil, gas, water and days "
            "distributions](figures/production_distributions.html)"
        ),
        "- [Producing days by month](figures/producing_days.html)",
        "",
    ]
    lines += [
        "## Assumptions and limitations",
        "",
        (
            "- `openpyxl` reads cached cell values (`data_only=True`); formulas, "
            "if present, are not evaluated. The script does not alter raw "
            "workbooks."
        ),
        (
            "- Only January–March 2025 are assessed. Presence in one monthly "
            "listing is not evidence of production or absence in other months."
        ),
        (
            "- `NULL` production values on confidential-pool rows are withheld; "
            "`NR` and `NA` are non-reporting codes, not zeros."
        ),
        (
            "- The workbook does not separately label Three Forks wells within "
            "the `BAKKEN` pool. Do not infer formation solely from a well-name "
            "suffix."
        ),
        (
            "- Units are not declared in the workbook. Confirm against official "
            "DMR documentation before interpreting totals or estimating rates."
        ),
        (
            "- County abbreviations and operator names are used as recorded; no "
            "external normalization was applied."
        ),
        "",
    ]
    return "\n".join(lines)


def run_audit(raw_dir: Path, report_path: Path, figures_dir: Path) -> dict:
    result = audit_workbooks(raw_dir)
    make_charts(result, figures_dir)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(render_report(result), encoding="utf-8")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--raw-dir", type=Path, default=Path("data/raw/monthly_production")
    )
    parser.add_argument(
        "--report", type=Path, default=Path("reports/initial_data_audit.md")
    )
    parser.add_argument("--figures-dir", type=Path, default=Path("reports/figures"))
    args = parser.parse_args()
    run_audit(args.raw_dir, args.report, args.figures_dir)
    print(f"Wrote {args.report} and figures in {args.figures_dir}")


if __name__ == "__main__":
    main()
