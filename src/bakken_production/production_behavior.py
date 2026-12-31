"""Exploratory Bakken production behavior from the immutable silver layer."""

from __future__ import annotations

import argparse
import csv
from collections import Counter, defaultdict
from pathlib import Path

import duckdb
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from bakken_production.audit import table

DEFAULT_DATASET = Path("data/processed/silver/production")
DEFAULT_REPORT = Path("reports/production_behavior_analysis.md")
DEFAULT_FIGURES = Path("reports/figures/behavior")
BUSINESS_FIELDS = (
    "source_sheet",
    "source_month",
    "source_report_date",
    "production_month",
    "report_date_mismatch",
    "api_number",
    "file_no",
    "company",
    "well_name",
    "quarter",
    "section",
    "township",
    "range",
    "county",
    "field_name",
    "pool",
    "oil_bbl",
    "water_bbl",
    "producing_days",
    "runs_bbl",
    "gas_mcf",
    "gas_sold_mcf",
    "flared_mcf",
    "latitude",
    "longitude",
    "source_missing_codes",
    "positive_production_zero_days",
)


def sql_rows(connection: duckdb.DuckDBPyConnection, query: str) -> list[dict]:
    cursor = connection.execute(query)
    names = [item[0] for item in cursor.description]
    return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]


def count_stage(connection: duckdb.DuckDBPyConnection, source: str) -> tuple[int, int]:
    row = connection.execute(
        f"SELECT count(*), count(DISTINCT api_number) FROM {source}"
    ).fetchone()
    return int(row[0]), int(row[1])


def repeated_key_review(connection: duckdb.DuckDBPyConnection) -> dict:
    rows = sql_rows(
        connection,
        """
        SELECT * FROM silver WHERE repeated_api_month_pool
        ORDER BY api_number, production_month, pool, source_workbook, source_row
    """,
    )
    groups = defaultdict(list)
    for row in rows:
        key = (row["api_number"], row["production_month"], row["pool"])
        groups[key].append(row)
    exact = []
    conflicts = []
    for key, members in groups.items():
        if len(members) < 2:
            raise ValueError(f"Repeated-key flag lacks a second row: {key}")
        first = members[0]
        changed = sorted(
            {
                name
                for member in members[1:]
                for name in BUSINESS_FIELDS
                if first[name] != member[name]
            }
        )
        record = {
            "api_number": key[0],
            "production_month": key[1],
            "pool": key[2],
            "source_rows": [
                f"{member['source_workbook']}:{member['source_sheet']}:{member['source_row']}"
                for member in members
            ],
            "different_fields": changed,
            "different_values": {
                name: [member[name] for member in members] for name in changed
            },
        }
        (conflicts if changed else exact).append(record)
    return {"exact": exact, "conflicts": conflicts}


def build_population(connection: duckdb.DuckDBPyConnection) -> dict:
    """Create analysis-only views; do not update Parquet or deduplicate silver."""
    duplicate_review = repeated_key_review(connection)
    connection.execute("""
        CREATE TEMP TABLE conflict_keys (
            api_number VARCHAR, production_month DATE, pool VARCHAR
        )
    """)
    if duplicate_review["conflicts"]:
        connection.executemany(
            "INSERT INTO conflict_keys VALUES (?, ?, ?)",
            [
                (item["api_number"], item["production_month"], item["pool"])
                for item in duplicate_review["conflicts"]
            ],
        )
    connection.execute("""
        CREATE TEMP VIEW oil_sheet AS
        SELECT * FROM silver WHERE source_sheet = 'Oil'
    """)
    connection.execute("""
        CREATE TEMP VIEW bakken_rows AS
        SELECT * FROM oil_sheet WHERE pool = 'BAKKEN'
    """)
    connection.execute("""
        CREATE TEMP VIEW valid_keys AS
        SELECT * FROM bakken_rows
        WHERE api_number IS NOT NULL AND production_month IS NOT NULL
          AND production_month = source_month
          AND NOT report_date_mismatch
    """)
    connection.execute("""
        CREATE TEMP TABLE ranked AS
        SELECT api_number, file_no, production_month, source_month,
               source_workbook, source_sheet, source_row, company, pool,
               field_name, county, latitude, longitude,
               section, township, range,
               oil_bbl, water_bbl, gas_mcf, producing_days,
               runs_bbl, gas_sold_mcf, flared_mcf,
               positive_production_zero_days, repeated_api_month_pool,
               row_number() OVER (
                   PARTITION BY api_number, production_month, pool
                   ORDER BY source_workbook, source_sheet, source_row
               ) AS duplicate_rank
        FROM valid_keys
    """)
    connection.execute("""
        CREATE TEMP VIEW exact_dedup AS
        SELECT r.* FROM ranked r
        WHERE r.duplicate_rank = 1 OR EXISTS (
            SELECT 1 FROM conflict_keys c
            WHERE c.api_number = r.api_number
              AND c.production_month = r.production_month
              AND c.pool = r.pool
        )
    """)
    connection.execute("""
        CREATE TEMP VIEW no_conflicts AS
        SELECT r.* FROM exact_dedup r
        WHERE NOT EXISTS (
            SELECT 1 FROM conflict_keys c
            WHERE c.api_number = r.api_number
              AND c.production_month = r.production_month
              AND c.pool = r.pool
        )
    """)
    connection.execute("""
        CREATE TEMP VIEW valid_oil_days AS
        SELECT * FROM no_conflicts
        WHERE oil_bbl IS NOT NULL AND oil_bbl >= 0
          AND producing_days IS NOT NULL AND producing_days >= 0
          AND producing_days <= day(last_day(production_month))
    """)
    connection.execute("""
        CREATE TEMP VIEW metric_rows AS
        SELECT * FROM valid_oil_days
        WHERE NOT positive_production_zero_days
    """)
    connection.execute("""
        CREATE TEMP TABLE firsts AS
        SELECT api_number,
               min(production_month) AS first_bakken_month,
               min(production_month) FILTER (
                   WHERE oil_bbl > 0 AND producing_days > 0
                     AND producing_days <= day(last_day(production_month))
               ) AS first_positive_month,
               first(company ORDER BY production_month, source_row)
                   AS first_operator
        FROM no_conflicts GROUP BY api_number
    """)
    connection.execute("""
        CREATE TEMP VIEW first_any_oil AS
        SELECT api_number, min(production_month) AS first_any_oil_month
        FROM oil_sheet WHERE api_number IS NOT NULL
        GROUP BY api_number
    """)
    connection.execute("""
        CREATE TEMP VIEW post_start_rows AS
        SELECT m.* FROM metric_rows m JOIN firsts f USING (api_number)
        WHERE f.first_bakken_month >= DATE '2016-01-01'
    """)
    connection.execute("""
        CREATE TEMP VIEW first_positive_rows AS
        SELECT m.* FROM post_start_rows m JOIN firsts f USING (api_number)
        WHERE f.first_bakken_month = f.first_positive_month
    """)
    connection.execute("""
        CREATE TEMP VIEW cohort_rows AS
        SELECT m.* FROM first_positive_rows m
        JOIN firsts f USING (api_number)
        JOIN first_any_oil a USING (api_number)
        WHERE f.first_bakken_month = a.first_any_oil_month
    """)
    connection.execute("""
        CREATE TEMP TABLE cohort_wells AS
        SELECT DISTINCT f.api_number, f.first_bakken_month AS first_month,
               year(f.first_bakken_month) AS first_year,
               f.first_operator
        FROM firsts f JOIN first_any_oil a USING (api_number)
        WHERE f.first_bakken_month >= DATE '2016-01-01'
          AND f.first_bakken_month = f.first_positive_month
          AND f.first_bakken_month = a.first_any_oil_month
    """)
    connection.execute("""
        CREATE TEMP VIEW eligible AS
        SELECT m.*, w.first_month, w.first_year, w.first_operator,
               date_diff('month', w.first_month, m.production_month) AS age_months,
               m.oil_bbl::DOUBLE / day(last_day(m.production_month))
                   AS oil_calendar_bbl_per_day
        FROM cohort_rows m JOIN cohort_wells w USING (api_number)
    """)
    stages = [
        ("All silver sheets", "silver"),
        ("Oil sheet only", "oil_sheet"),
        ("Pool exactly BAKKEN", "bakken_rows"),
        ("API and matching production month", "valid_keys"),
        ("Exact repeated keys collapsed for analysis", "exact_dedup"),
        ("Conflicting repeated keys quarantined", "no_conflicts"),
        ("Valid nonnegative oil and producing days", "valid_oil_days"),
        ("Zero-day positive-volume rows set aside", "metric_rows"),
        ("First Bakken observation in 2016 or later", "post_start_rows"),
        ("First Bakken row has positive oil and days", "first_positive_rows"),
        ("No earlier Oil-sheet pool row", "cohort_rows"),
    ]
    counts = []
    previous = None
    for label, view in stages:
        rows, wells = count_stage(connection, view)
        counts.append(
            {
                "criterion": label,
                "rows": rows,
                "wells": wells,
                "rows_removed": previous[0] - rows if previous else 0,
                "wells_removed": previous[1] - wells if previous else 0,
            }
        )
        previous = (rows, wells)
    early = connection.execute("""
        SELECT count(*) FILTER (
                   WHERE first_bakken_month = DATE '2015-05-01'
               ) AS present_at_start,
               count(*) FILTER (
                   WHERE first_bakken_month < DATE '2016-01-01'
               ) AS first_seen_in_2015
        FROM firsts
    """).fetchone()
    return {
        "filters": counts,
        "duplicates": duplicate_review,
        "present_at_start": early[0],
        "first_seen_in_2015": early[1],
    }


def calculate_behavior(connection: duckdb.DuckDBPyConnection) -> dict:
    """Aggregate in DuckDB; return only figure and report sized result sets."""
    cohort_population = sql_rows(
        connection,
        """
        SELECT first_year, count(DISTINCT api_number) AS wells,
               count(*) AS observed_pool_months
        FROM eligible GROUP BY first_year ORDER BY first_year
    """,
    )
    age_curve = sql_rows(
        connection,
        """
        SELECT age_months AS age, count(DISTINCT api_number) AS n,
               quantile_cont(oil_calendar_bbl_per_day, 0.10) AS p10,
               quantile_cont(oil_calendar_bbl_per_day, 0.50) AS median,
               quantile_cont(oil_calendar_bbl_per_day, 0.90) AS p90
        FROM eligible WHERE age_months BETWEEN 0 AND 60
        GROUP BY age_months ORDER BY age_months
    """,
    )
    connection.execute("""
        CREATE TEMP VIEW decline_pairs AS
        WITH baseline AS (
            SELECT api_number, avg(oil_calendar_bbl_per_day) AS baseline_rate
            FROM eligible WHERE age_months BETWEEN 1 AND 3
            GROUP BY api_number
            HAVING count(DISTINCT age_months) = 3
               AND avg(oil_calendar_bbl_per_day) > 0
        )
        SELECT target.api_number, target.first_year, target.age_months AS age,
               100 * (1 - target.oil_calendar_bbl_per_day /
                   baseline.baseline_rate) AS decline_pct
        FROM eligible target JOIN baseline USING (api_number)
        WHERE target.age_months IN (6, 12, 24, 36)
    """)
    decline = sql_rows(
        connection,
        """
        SELECT age, count(*) AS n,
               quantile_cont(decline_pct, 0.10) AS p10,
               quantile_cont(decline_pct, 0.50) AS median,
               quantile_cont(decline_pct, 0.90) AS p90
        FROM decline_pairs GROUP BY age ORDER BY age
    """,
    )
    decline_cohort = sql_rows(
        connection,
        """
        SELECT first_year, age, count(*) AS n,
               quantile_cont(decline_pct, 0.10) AS p10,
               quantile_cont(decline_pct, 0.50) AS median,
               quantile_cont(decline_pct, 0.90) AS p90
        FROM decline_pairs GROUP BY first_year, age
        ORDER BY first_year, age
    """,
    )
    connection.execute("""
        CREATE TEMP TABLE first12 AS
        SELECT api_number, first_year, first_operator,
               count(DISTINCT age_months) AS observed_months,
               sum(oil_bbl) AS oil_first12_bbl
        FROM eligible WHERE age_months BETWEEN 0 AND 11
        GROUP BY api_number, first_year, first_operator
        HAVING count(DISTINCT age_months) = 12
    """)
    cohort12 = sql_rows(
        connection,
        """
        SELECT first_year, count(*) AS n,
               quantile_cont(oil_first12_bbl, 0.10) AS p10,
               quantile_cont(oil_first12_bbl, 0.50) AS median,
               quantile_cont(oil_first12_bbl, 0.90) AS p90
        FROM first12 GROUP BY first_year ORDER BY first_year
    """,
    )
    cumulative = sql_rows(
        connection,
        """
        SELECT api_number, first_year, count(DISTINCT production_month)
                   AS observed_months,
               sum(oil_bbl) AS cumulative_oil_bbl
        FROM eligible GROUP BY api_number, first_year
    """,
    )
    cumulative_summary = sql_rows(
        connection,
        """
        WITH totals AS (
            SELECT api_number, count(DISTINCT production_month) AS months,
                   sum(oil_bbl) AS oil_bbl
            FROM eligible GROUP BY api_number
        )
        SELECT count(*) AS n, quantile_cont(oil_bbl, 0.10) AS p10,
               quantile_cont(oil_bbl, 0.50) AS median,
               quantile_cont(oil_bbl, 0.90) AS p90,
               quantile_cont(months, 0.50) AS median_observed_months
        FROM totals
    """,
    )[0]
    connection.execute("""
        CREATE TEMP TABLE status_calendar AS
        SELECT w.api_number, a.age,
               (w.first_month + a.age * INTERVAL '1 month')::DATE AS month,
               CASE
                   WHEN b.api_number IS NULL THEN 'absent'
                   WHEN b.oil_bbl IS NULL OR b.oil_bbl < 0
                       THEN 'reported_unknown'
                   WHEN b.oil_bbl = 0 THEN 'reported_zero'
                   ELSE 'reported_positive'
               END AS status
        FROM cohort_wells w CROSS JOIN range(0, 61) a(age)
        LEFT JOIN no_conflicts b
          ON b.api_number = w.api_number
         AND b.production_month =
             (w.first_month + a.age * INTERVAL '1 month')::DATE
        WHERE (w.first_month + a.age * INTERVAL '1 month')::DATE
              <= DATE '2025-12-01'
    """)
    status_by_age = sql_rows(
        connection,
        """
        SELECT age, status, count(*) AS n
        FROM status_calendar GROUP BY age, status ORDER BY age, status
    """,
    )
    episodes = sql_rows(
        connection,
        """
        WITH changes AS (
            SELECT *, CASE WHEN lag(status) OVER (
                PARTITION BY api_number ORDER BY age
            ) IS DISTINCT FROM status THEN 1 ELSE 0 END AS changed
            FROM status_calendar
        ), numbered AS (
            SELECT *, sum(changed) OVER (
                PARTITION BY api_number ORDER BY age
            ) AS episode_id FROM changes
        ), runs AS (
            SELECT api_number, episode_id, min(age) AS start_age,
                   count(*) AS length_months, min(status) AS status
            FROM numbered GROUP BY api_number, episode_id
        ), followed AS (
            SELECT *, lead(status) OVER (
                PARTITION BY api_number ORDER BY start_age
            ) AS next_status FROM runs
        )
        SELECT status, count(*) AS episodes, count(DISTINCT api_number) AS wells,
               median(length_months) AS median_length_months,
               sum(CASE WHEN next_status = 'reported_positive'
                        THEN 1 ELSE 0 END) AS followed_by_positive
        FROM followed GROUP BY status ORDER BY status
    """,
    )
    gor = sql_rows(
        connection,
        """
        SELECT age_months AS age, count(*) AS n,
               quantile_cont(1000.0 * gas_mcf / oil_bbl, 0.10) AS p10,
               quantile_cont(1000.0 * gas_mcf / oil_bbl, 0.50) AS median,
               quantile_cont(1000.0 * gas_mcf / oil_bbl, 0.90) AS p90
        FROM eligible
        WHERE age_months BETWEEN 0 AND 60
          AND oil_bbl > 0 AND gas_mcf IS NOT NULL AND gas_mcf >= 0
        GROUP BY age_months ORDER BY age_months
    """,
    )
    water_cut = sql_rows(
        connection,
        """
        SELECT age_months AS age, count(*) AS n,
               quantile_cont(100.0 * water_bbl /
                   (oil_bbl + water_bbl), 0.10) AS p10,
               quantile_cont(100.0 * water_bbl /
                   (oil_bbl + water_bbl), 0.50) AS median,
               quantile_cont(100.0 * water_bbl /
                   (oil_bbl + water_bbl), 0.90) AS p90
        FROM eligible
        WHERE age_months BETWEEN 0 AND 60
          AND oil_bbl >= 0 AND water_bbl IS NOT NULL AND water_bbl >= 0
          AND oil_bbl + water_bbl > 0
        GROUP BY age_months ORDER BY age_months
    """,
    )
    major_operators = sql_rows(
        connection,
        """
        SELECT first_operator AS operator, count(*) AS wells
        FROM first12 WHERE first_operator IS NOT NULL
        GROUP BY first_operator HAVING count(*) >= 100
        ORDER BY wells DESC, operator LIMIT 10
    """,
    )
    if major_operators:
        operator_names = [item["operator"] for item in major_operators]
        connection.execute("CREATE TEMP TABLE major_operators (operator VARCHAR)")
        connection.executemany(
            "INSERT INTO major_operators VALUES (?)",
            [(name,) for name in operator_names],
        )
        operator_cells = sql_rows(
            connection,
            """
            SELECT f.first_operator AS operator, f.first_year, count(*) AS n,
                   quantile_cont(f.oil_first12_bbl, 0.10) AS p10,
                   quantile_cont(f.oil_first12_bbl, 0.50) AS median,
                   quantile_cont(f.oil_first12_bbl, 0.90) AS p90
            FROM first12 f JOIN major_operators m
              ON f.first_operator = m.operator
            GROUP BY f.first_operator, f.first_year
            HAVING count(*) >= 10
            ORDER BY f.first_operator, f.first_year
        """,
        )
    else:
        operator_cells = []
    return {
        "cohort_population": cohort_population,
        "age_curve": age_curve,
        "decline": decline,
        "decline_cohort": decline_cohort,
        "cohort12": cohort12,
        "cumulative": cumulative,
        "cumulative_summary": cumulative_summary,
        "status_by_age": status_by_age,
        "episodes": episodes,
        "gor": gor,
        "water_cut": water_cut,
        "major_operators": major_operators,
        "operator_cells": operator_cells,
    }


def add_note(figure: go.Figure, note: str, height: int = 590) -> None:
    figure.update_layout(
        height=height,
        margin=dict(l=65, r=35, t=85, b=130),
        template="plotly_white",
    )
    figure.add_annotation(
        text=note,
        x=0,
        y=-0.22,
        xref="paper",
        yref="paper",
        xanchor="left",
        align="left",
        showarrow=False,
        font=dict(size=12, color="#555"),
    )


def add_percentile_band(
    figure: go.Figure,
    rows: list[dict],
    x_field: str,
    *,
    color: str = "#1f77b4",
    fill_color: str = "rgba(31,119,180,0.18)",
    prefix: str = "",
    row: int | None = None,
    col: int | None = None,
) -> None:
    if not rows:
        return
    x = [item[x_field] for item in rows]
    kwargs = {"row": row, "col": col} if row is not None else {}
    figure.add_trace(
        go.Scatter(
            x=x,
            y=[item["p90"] for item in rows],
            mode="lines",
            line=dict(width=0, color=color),
            name=f"{prefix}P10–P90",
            showlegend=row is None or row == 1,
            hoverinfo="skip",
        ),
        **kwargs,
    )
    figure.add_trace(
        go.Scatter(
            x=x,
            y=[item["p10"] for item in rows],
            mode="lines",
            fill="tonexty",
            fillcolor=fill_color,
            line=dict(width=0, color=color),
            name=f"{prefix}P10–P90",
            showlegend=False,
            hoverinfo="skip",
        ),
        **kwargs,
    )
    figure.add_trace(
        go.Scatter(
            x=x,
            y=[item["median"] for item in rows],
            mode="lines+markers",
            line=dict(width=3, color=color),
            marker=dict(size=5),
            name=f"{prefix}Median",
            customdata=[item["n"] for item in rows],
            hovertemplate=(
                "%{x}<br>Median: %{y:,.1f}<br>n: %{customdata}<extra></extra>"
            ),
        ),
        **kwargs,
    )


def save_figures(data: dict, figures_dir: Path) -> dict[str, Path]:
    figures_dir.mkdir(parents=True, exist_ok=True)
    paths = {}

    age = go.Figure()
    add_percentile_band(age, data["age_curve"], "age")
    age.update_layout(
        title="Bakken oil calendar-day rate by observed well age",
        xaxis_title="Months since first observed positive oil",
        yaxis_title="Oil (bbl/calendar day)",
    )
    add_note(
        age,
        (
            "P10–P90 among observed eligible well-months; hover for n. "
            "Missing months excluded. First observed positive oil is not "
            "verified first-ever production."
        ),
    )
    paths["age_curve"] = figures_dir / "oil_age_curve.html"
    age.write_html(paths["age_curve"], include_plotlyjs="directory")

    decline = go.Figure()
    add_percentile_band(
        decline,
        data["decline"],
        "age",
        color="#b44d33",
        fill_color="rgba(180,77,51,0.18)",
    )
    decline.update_layout(
        title="Oil rate change from the mean of observed ages 1–3",
        xaxis_title="Target observed age (months)",
        yaxis_title="Decline (%)",
    )
    add_note(
        decline,
        "P10–P90 per-well decline; hover for n. Requires all ages 1–3 "
        "and the exact target month. Negative decline means higher target rate.",
    )
    paths["decline"] = figures_dir / "decline_milestones.html"
    decline.write_html(paths["decline"], include_plotlyjs="directory")

    cohort_decline = go.Figure()
    cohort_years = sorted({item["first_year"] for item in data["decline_cohort"]})
    milestones = [6, 12, 24, 36]
    decline_cells = {
        (item["first_year"], item["age"]): item for item in data["decline_cohort"]
    }
    if cohort_years:
        cohort_decline.add_trace(
            go.Heatmap(
                x=milestones,
                y=cohort_years,
                z=[
                    [
                        decline_cells.get((year, age), {}).get("median")
                        for age in milestones
                    ]
                    for year in cohort_years
                ],
                text=[
                    [
                        (
                            f"{year}, age {age}<br>n={cell['n']}<br>Median "
                            f"{cell['median']:.1f}%<br>P10–P90 "
                            f"{cell['p10']:.1f}%–{cell['p90']:.1f}%"
                        )
                        if (cell := decline_cells.get((year, age)))
                        else "No eligible follow-up"
                        for age in milestones
                    ]
                    for year in cohort_years
                ],
                hovertemplate="%{text}<extra></extra>",
                colorscale="Viridis",
                colorbar=dict(title="Median decline %"),
            )
        )
    cohort_decline.update_layout(
        title="Median oil decline by first-positive cohort and target age",
        xaxis_title="Target observed age (months)",
        yaxis_title="First observed positive-oil year",
    )
    add_note(
        cohort_decline,
        "Hover for n and P10–P90. Baseline requires observed ages 1–3; "
        "target month must be present. Later cohorts lack longer follow-up.",
    )
    paths["decline_cohort"] = figures_dir / "decline_by_cohort.html"
    cohort_decline.write_html(paths["decline_cohort"], include_plotlyjs="directory")

    cohort = go.Figure()
    add_percentile_band(
        cohort,
        data["cohort12"],
        "first_year",
        color="#39805a",
        fill_color="rgba(57,128,90,0.18)",
    )
    cohort.update_layout(
        title="First 12 observed-month oil by first-positive year",
        xaxis_title="First observed positive-oil year",
        yaxis_title="First 12 months oil (bbl)",
    )
    add_note(
        cohort,
        "P10–P90 among wells with all ages 0–11 observed and valid; hover for n. "
        "Cohorts are first observed, not verified first-ever completions.",
    )
    paths["cohort12"] = figures_dir / "cohort_first12.html"
    cohort.write_html(paths["cohort12"], include_plotlyjs="directory")

    totals = sorted(item["cumulative_oil_bbl"] for item in data["cumulative"])
    cumulative = go.Figure()
    if totals:
        cumulative.add_trace(
            go.Scatter(
                x=totals,
                y=[100 * (i + 1) / len(totals) for i in range(len(totals))],
                mode="lines",
                name=f"Wells (n={len(totals):,})",
                hovertemplate=(
                    "Cumulative oil: %{x:,.0f} bbl<br>"
                    "Percentile: %{y:.1f}%<extra></extra>"
                ),
            )
        )
        for label, value in (
            ("P10", data["cumulative_summary"]["p10"]),
            ("Median", data["cumulative_summary"]["median"]),
            ("P90", data["cumulative_summary"]["p90"]),
        ):
            cumulative.add_vline(
                x=value, line_dash="dash", annotation_text=f"{label}: {value:,.0f}"
            )
    cumulative.update_layout(
        title="Observed cumulative oil per eligible Bakken well",
        xaxis_title="Observed cumulative oil (bbl, log scale)",
        xaxis_type="log",
        yaxis_title="Empirical percentile (%)",
    )
    add_note(
        cumulative,
        "Observed months only; follow-up length differs by well and cohort. "
        "Missing months are not imputed, so this is not lifetime EUR.",
    )
    paths["cumulative"] = figures_dir / "cumulative_oil.html"
    cumulative.write_html(paths["cumulative"], include_plotlyjs="directory")

    by_age = defaultdict(Counter)
    for item in data["status_by_age"]:
        by_age[item["age"]][item["status"]] = item["n"]
    interruption = go.Figure()
    statuses = (
        ("reported_positive", "Reported positive", "#2b8cbe"),
        ("reported_zero", "Reported zero", "#f0ad4e"),
        ("reported_unknown", "Reported null/invalid", "#ad7fa8"),
        ("absent", "Absent row", "#999999"),
    )
    ages = sorted(by_age)
    for code, label, color in statuses:
        interruption.add_bar(
            x=ages,
            y=[100 * by_age[age][code] / sum(by_age[age].values()) for age in ages],
            name=label,
            marker_color=color,
            customdata=[[by_age[age][code], sum(by_age[age].values())] for age in ages],
            hovertemplate=(
                "Age %{x}<br>Share %{y:.1f}%<br>Rows %{customdata[0]}"
                " / potential wells %{customdata[1]}<extra></extra>"
            ),
        )
    interruption.update_layout(
        title="Reported production and absent months by observed age",
        barmode="stack",
        xaxis_title="Months since first observed positive oil",
        yaxis_title="Share of wells with potential follow-up (%)",
    )
    add_note(
        interruption,
        "An absent row is not reported zero production. Denominator includes "
        "eligible wells with calendar follow-up through Dec 2025; ages 0–60 shown.",
    )
    paths["interruptions"] = figures_dir / "interruption_status.html"
    interruption.write_html(paths["interruptions"], include_plotlyjs="directory")

    ratios = make_subplots(
        rows=1, cols=2, subplot_titles=("Gas-to-oil ratio", "Water cut")
    )
    add_percentile_band(ratios, data["gor"], "age", row=1, col=1, prefix="GOR ")
    add_percentile_band(
        ratios,
        data["water_cut"],
        "age",
        row=1,
        col=2,
        color="#c17b37",
        fill_color="rgba(193,123,55,0.18)",
        prefix="Water cut ",
    )
    ratios.update_layout(title="Gas-to-oil ratio and water cut by observed age")
    ratios.update_xaxes(title_text="Observed age (months)", row=1, col=1)
    ratios.update_xaxes(title_text="Observed age (months)", row=1, col=2)
    ratios.update_yaxes(title_text="GOR (scf/bbl)", row=1, col=1)
    ratios.update_yaxes(title_text="Water cut (%)", row=1, col=2)
    add_note(
        ratios,
        "P10–P90; hover for valid ratio n. GOR needs oil>0 and gas>=0; "
        "water cut needs oil+water>0 and both nonnegative. Nulls excluded.",
        height=620,
    )
    paths["ratios"] = figures_dir / "gor_water_cut.html"
    ratios.write_html(paths["ratios"], include_plotlyjs="directory")

    operators = [item["operator"] for item in data["major_operators"]]
    years = sorted({item["first_year"] for item in data["operator_cells"]})
    cells = {
        (item["operator"], item["first_year"]): item for item in data["operator_cells"]
    }
    operator_figure = go.Figure()
    if operators and years:
        values = [
            [cells.get((operator, year), {}).get("median") for year in years]
            for operator in operators
        ]
        hover = [
            [
                (
                    f"{operator}<br>{year}<br>n={cell['n']}<br>Median="
                    f"{cell['median']:,.0f} bbl<br>P10–P90="
                    f"{cell['p10']:,.0f}–{cell['p90']:,.0f} bbl"
                )
                if (cell := cells.get((operator, year)))
                else "Insufficient wells"
                for year in years
            ]
            for operator in operators
        ]
        operator_figure.add_trace(
            go.Heatmap(
                x=years,
                y=operators,
                z=values,
                text=hover,
                hovertemplate="%{text}<extra></extra>",
                colorbar=dict(title="Median bbl"),
                colorscale="Viridis",
            )
        )
    operator_figure.update_layout(
        title="First 12 months oil by first operator and first-positive year",
        xaxis_title="First observed positive-oil year",
        yaxis_title="First recorded operator",
    )
    add_note(
        operator_figure,
        (
            "Fixed 12-month horizon and year strata; hover for n and P10–P90. "
            "Top operators need ≥100 complete wells; cells need ≥10. "
            "Descriptive, not causal."
        ),
        height=700,
    )
    paths["operators"] = figures_dir / "operator_cohort_first12.html"
    operator_figure.write_html(paths["operators"], include_plotlyjs="directory")
    return paths


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def display_number(value: object, digits: int = 1) -> str:
    if value is None:
        return "—"
    return f"{float(value):,.{digits}f}"


def render_report(population: dict, data: dict, paths: dict[str, Path]) -> str:
    filters = population["filters"]
    exact = population["duplicates"]["exact"]
    conflicts = population["duplicates"]["conflicts"]
    by_pool = Counter(item["pool"] for item in exact)
    conflict_pools = Counter(item["pool"] for item in conflicts)
    cohort_complete = {item["first_year"]: item["n"] for item in data["cohort12"]}
    decline_cohort = {
        (item["first_year"], item["age"]): item for item in data["decline_cohort"]
    }
    operator_cells = Counter(item["operator"] for item in data["operator_cells"])
    selected_ages = (0, 6, 12, 24, 36, 60)
    age_lookup = {item["age"]: item for item in data["age_curve"]}
    gor_lookup = {item["age"]: item for item in data["gor"]}
    water_lookup = {item["age"]: item for item in data["water_cut"]}
    status_lookup = defaultdict(Counter)
    for item in data["status_by_age"]:
        status_lookup[item["age"]][item["status"]] = item["n"]
    bakken_repeated_apis = len(
        {item["api_number"] for item in exact if item["pool"] == "BAKKEN"}
    )
    lines = [
        "# Bakken production behavior: exploratory analysis",
        "",
        (
            "Run `python -m bakken_production.production_behavior` from the "
            "project root to reproduce this report and its interactive figures. "
            "This analysis reads the silver Parquet files and writes only under "
            "`reports/`. It does not train models or change the silver layer."
        ),
        "",
        "## Analytical population and eligibility",
        "",
        (
            "The silver dataset contains `Oil` and `SkimmedCrudeRecovery` "
            "sheets. There is no separate Gas sheet in these 128 workbooks: gas "
            "is a measurement on the Oil rows. The recovery sheet is excluded to "
            "avoid double counting. The primary Bakken definition is the exact "
            "Oil-sheet `Pool = BAKKEN` label; combined `BAKKEN/THREE FORKS` and "
            "other pools remain outside this population. This does not perfectly "
            "distinguish Bakken from Three Forks completions."
        ),
        "",
        table(
            [
                "Sequential criterion",
                "Remaining rows",
                "Remaining APIs",
                "Rows removed",
                "APIs removed",
            ],
            [
                [
                    item["criterion"],
                    item["rows"],
                    item["wells"],
                    item["rows_removed"],
                    item["wells_removed"],
                ]
                for item in filters
            ],
        ),
        "",
        (
            f"At the first available month, May 2015, "
            f"**{population['present_at_start']:,}** Bakken APIs were already "
            f"listed; **{population['first_seen_in_2015']:,}** were first "
            "observed during May–December 2015. They are excluded from the "
            "inception-like cohort because earlier production may be outside "
            "the dataset. A later first observation is still not proof of "
            "first-ever production."
        ),
        "",
        (
            "The final population requires a positive Oil value and positive "
            "producing days in its first Bakken row, no earlier Oil-sheet row "
            "under another pool, first Bakken observation from January 2016 "
            "onward, nonnegative Oil and valid producing days. Positive "
            "production with zero producing days is set aside for primary rate "
            "and decline metrics, but remains in silver and in the "
            "interruption-status review. Wells are retained if other months "
            "qualify."
        ),
        "",
        "Eligible first-observed cohorts:",
        "",
        table(
            [
                "First-positive year",
                "Eligible APIs",
                "Valid observed pool-months",
                "APIs with complete ages 0–11",
            ],
            [
                [
                    item["first_year"],
                    item["wells"],
                    item["observed_pool_months"],
                    cohort_complete.get(item["first_year"], 0),
                ]
                for item in data["cohort_population"]
            ],
        ),
        "",
        "## Repeated API–month–pool records",
        "",
        (
            f"Across all silver pools, **{len(exact)}** repeated key groups "
            f"have identical business values and **{len(conflicts)}** have "
            f"differences. The primary BAKKEN pool has **{by_pool['BAKKEN']}** "
            f"identical groups and **{conflict_pools['BAKKEN']}** conflicting "
            f"groups. Its repeated rows involve **{bakken_repeated_apis}** APIs."
        ),
        "",
        (
            "Resolution policy for this analysis: retain the lowest source-row "
            "number from an exact repeated key; quarantine every row of a "
            "conflicting group until the source report is reviewed. Never sum "
            "repeated rows, and never alter the silver records. Source workbooks "
            "and Excel row numbers remain available for every case."
        ),
        "",
        table(
            ["Pool", "API", "Month", "Different values", "Source rows"],
            [
                [
                    item["pool"],
                    item["api_number"],
                    item["production_month"],
                    "; ".join(
                        f"{name}: {', '.join(map(str, values))}"
                        for name, values in item["different_values"].items()
                    )
                    or "none",
                    ", ".join(item["source_rows"]),
                ]
                for item in conflicts[:10]
            ],
        )
        if conflicts
        else "No conflicting groups.",
        "",
        "## Oil production by months since first observed positive oil",
        "",
        (
            "Oil is divided by calendar days in each report month to compare "
            "months of different length; it is not a producing-day rate. Missing "
            "months are absent from percentile calculations, while reported zero "
            "oil remains zero. Age zero may be a partial start month."
        ),
        "",
        table(
            ["Age month", "Observed APIs", "P10 bbl/d", "Median bbl/d", "P90 bbl/d"],
            [
                [
                    age,
                    age_lookup[age]["n"],
                    display_number(age_lookup[age]["p10"]),
                    display_number(age_lookup[age]["median"]),
                    display_number(age_lookup[age]["p90"]),
                ]
                for age in selected_ages
                if age in age_lookup
            ],
        ),
        "",
        f"[Interactive median and P10–P90 age curve]({paths['age_curve'].as_posix()})",
        "",
        "## Decline at 6, 12, 24 and 36 months",
        "",
        (
            "Per-well decline is `100 × (1 − target calendar-day oil rate / "
            "baseline rate)`. Baseline is the mean rate at observed ages 1, 2 "
            "and 3; all three are required to reduce partial-month bias at age "
            "zero. The target month must also be observed. Negative values mean "
            "the target rate exceeds baseline. Different milestones have "
            "different available well sets."
        ),
        "",
        table(
            [
                "Target age",
                "Wells",
                "P10 decline %",
                "Median decline %",
                "P90 decline %",
            ],
            [
                [
                    item["age"],
                    item["n"],
                    display_number(item["p10"]),
                    display_number(item["median"]),
                    display_number(item["p90"]),
                ]
                for item in data["decline"]
            ],
        ),
        "",
        (
            "Median decline by first-positive cohort (cell shows median % and "
            "sample size):"
        ),
        "",
        table(
            ["Cohort"] + [f"Age {age}" for age in (6, 12, 24, 36)],
            [
                [cohort]
                + [
                    f"{display_number(decline_cohort[(cohort, age)]['median'])}% "
                    f"(n={decline_cohort[(cohort, age)]['n']})"
                    if (cohort, age) in decline_cohort
                    else "—"
                    for age in (6, 12, 24, 36)
                ]
                for cohort in sorted(
                    {item["first_year"] for item in data["decline_cohort"]}
                )
            ],
        ),
        "",
        (
            f"[Interactive decline percentile bands]({paths['decline']}); "
            f"[cohort × age heatmap]({paths['decline_cohort']}); detailed "
            "cohort percentiles and counts: "
            "[CSV](production_behavior_decline_cohorts.csv)."
        ),
        "",
        "## First-production-year differences",
        "",
        (
            "For a common follow-up horizon, the table uses cumulative Oil "
            "across all 12 observed, valid ages 0–11. This complete-case "
            "comparison can favor wells with uninterrupted reporting."
        ),
        "",
        table(
            ["First-positive year", "Wells", "P10 bbl", "Median bbl", "P90 bbl"],
            [
                [
                    item["first_year"],
                    item["n"],
                    display_number(item["p10"], 0),
                    display_number(item["median"], 0),
                    display_number(item["p90"], 0),
                ]
                for item in data["cohort12"]
            ],
        ),
        "",
        f"[Interactive cohort percentile bands]({paths['cohort12'].as_posix()})",
        "",
        "## Observed cumulative production",
        "",
        (
            "Cumulative Oil is summed per eligible API across its valid observed "
            "Bakken months. Follow-up varies by well, so this is not a lifetime "
            "recovery estimate and should not be compared across cohorts without "
            "a fixed horizon."
        ),
        "",
        table(
            ["Wells", "P10 bbl", "Median bbl", "P90 bbl", "Median observed months"],
            [
                [
                    data["cumulative_summary"]["n"],
                    display_number(data["cumulative_summary"]["p10"], 0),
                    display_number(data["cumulative_summary"]["median"], 0),
                    display_number(data["cumulative_summary"]["p90"], 0),
                    display_number(
                        data["cumulative_summary"]["median_observed_months"], 0
                    ),
                ]
            ],
        ),
        "",
        f"[Interactive cumulative distribution]({paths['cumulative'].as_posix()})",
        "",
        "## Interruptions, absences and recovery",
        "",
        (
            "A calendar-month grid is built for eligible wells from their first "
            "positive Bakken month through the earlier of age 60 and "
            "December 2025. "
            "`Reported zero` means an Oil/BAKKEN row with Oil = 0; `absent` "
            "means no such source row. Null or negative Oil is `reported "
            "unknown`. This status view retains quality-flagged source rows, so "
            "it differs from the primary rate panel."
        ),
        "",
        table(
            [
                "Age",
                "Potential wells",
                "Positive",
                "Reported zero",
                "Absent",
                "Unknown",
            ],
            [
                [
                    age,
                    sum(status_lookup[age].values()),
                    status_lookup[age]["reported_positive"],
                    status_lookup[age]["reported_zero"],
                    status_lookup[age]["absent"],
                    status_lookup[age]["reported_unknown"],
                ]
                for age in selected_ages
                if age in status_lookup
            ],
        ),
        "",
        "Consecutive-month episodes and the next observed status:",
        "",
        table(
            [
                "Status",
                "Episodes",
                "Wells",
                "Median length (months)",
                "Immediately followed by positive",
            ],
            [
                [
                    item["status"],
                    item["episodes"],
                    item["wells"],
                    display_number(item["median_length_months"]),
                    item["followed_by_positive"],
                ]
                for item in data["episodes"]
            ],
        ),
        "",
        f"[Interactive status chart]({paths['interruptions']})",
        "",
        "## Gas-to-oil ratio and water cut",
        "",
        (
            "GOR is `1,000 × Gas MCF / Oil bbl` in scf/bbl when Oil > 0 and Gas "
            "≥ 0. Water cut is `100 × Wtr / (Oil + Wtr)` when Oil and Wtr are "
            "nonnegative and the denominator is positive. Null or invalid "
            "operands are excluded per ratio; no winsorization is applied."
        ),
        "",
        table(
            [
                "Age",
                "GOR n",
                "GOR P10",
                "GOR median",
                "GOR P90",
                "Water-cut n",
                "Water P10 %",
                "Water median %",
                "Water P90 %",
            ],
            [
                [
                    age,
                    gor_lookup[age]["n"] if age in gor_lookup else 0,
                    display_number(gor_lookup[age]["p10"])
                    if age in gor_lookup
                    else "—",
                    display_number(gor_lookup[age]["median"])
                    if age in gor_lookup
                    else "—",
                    display_number(gor_lookup[age]["p90"])
                    if age in gor_lookup
                    else "—",
                    water_lookup[age]["n"] if age in water_lookup else 0,
                    display_number(water_lookup[age]["p10"])
                    if age in water_lookup
                    else "—",
                    display_number(water_lookup[age]["median"])
                    if age in water_lookup
                    else "—",
                    display_number(water_lookup[age]["p90"])
                    if age in water_lookup
                    else "—",
                ]
                for age in selected_ages
            ],
        ),
        "",
        f"[Interactive ratio percentile bands]({paths['ratios'].as_posix()})",
        "",
        "## Major operator variability",
        "",
        (
            "Operator is the name on the first observed Bakken row, not a stable "
            "ownership history. The comparison fixes age to cumulative months "
            "0–11 and separates first-positive years. Major operators have at "
            "least 100 wells with complete first-year data; plotted cells "
            "require at least 10 wells. This adjusts the displayed comparison "
            "for well age and cohort composition by stratification, but does not "
            "identify an operator effect or establish causality."
        ),
        "",
        table(
            [
                "First recorded operator",
                "Complete first-year wells",
                "Cohort cells plotted",
            ],
            [
                [item["operator"], item["wells"], operator_cells[item["operator"]]]
                for item in data["major_operators"]
            ],
        ),
        "",
        (
            f"[Interactive operator × cohort heatmap]({paths['operators']}); "
            "cell percentiles and counts: "
            "[CSV](production_behavior_operator_cohorts.csv)."
        ),
        "",
        "## Unresolved issues and interpretation limits",
        "",
        (
            "- First observed positive oil is an age proxy. The available data "
            "begin in May 2015 and do not verify any well's first-ever "
            "production or completion date."
        ),
        (
            "- The exact `BAKKEN` pool may contain wells completed in Three "
            "Forks; combined Bakken/Three Forks rows are excluded from this "
            "primary population."
        ),
        (
            "- Missing source rows and reported zeros have different meanings. A "
            "missing row can reflect listing changes, reporting gaps, pool "
            "changes or cessation; it is never imputed as zero here."
        ),
        (
            "- Decline calculations require observed baseline and target months. "
            "Well survivorship, amended volumes, negative values and zero-day "
            "positive volumes can affect cohort comparisons."
        ),
        (
            "- Monthly oil is a reported volume, not a reservoir-normalized "
            "rate. Calendar-day normalization does not remove downtime, "
            "first-month partial production or allocation effects."
        ),
        (
            "- Operator names are not normalized for corporate changes. Geology, "
            "completion design, geography, vintage, selection and reporting "
            "differences are uncontrolled. Operator comparisons are descriptive, "
            "not causal."
        ),
        (
            "- All findings use pool-level silver records unchanged; no "
            "forecasting features or models were created."
        ),
        "",
    ]
    return "\n".join(lines)


def run_analysis(
    dataset_dir: Path = DEFAULT_DATASET,
    report_path: Path = DEFAULT_REPORT,
    figures_dir: Path = DEFAULT_FIGURES,
) -> dict:
    paths = sorted(dataset_dir.glob("year=*/*.parquet"))
    if not paths:
        raise FileNotFoundError(f"No silver Parquet files in {dataset_dir}")
    connection = duckdb.connect()
    try:
        connection.from_parquet(
            str(dataset_dir / "year=*" / "*.parquet"),
            hive_partitioning=True,
        ).create_view("silver", replace=True)
        population = build_population(connection)
        data = calculate_behavior(connection)
    finally:
        connection.close()
    figure_paths = save_figures(data, figures_dir)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    write_csv(
        report_path.with_name("production_behavior_age_curve.csv"), data["age_curve"]
    )
    write_csv(
        report_path.with_name("production_behavior_decline_cohorts.csv"),
        data["decline_cohort"],
    )
    write_csv(
        report_path.with_name("production_behavior_operator_cohorts.csv"),
        data["operator_cells"],
    )
    report_path.write_text(
        render_report(
            population,
            data,
            {
                name: Path("figures/behavior") / path.name
                for name, path in figure_paths.items()
            },
        ),
        encoding="utf-8",
    )
    return {"population": population, "data": data, "figures": figure_paths}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-dir", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--figures-dir", type=Path, default=DEFAULT_FIGURES)
    args = parser.parse_args()
    result = run_analysis(args.dataset_dir, args.report, args.figures_dir)
    print(f"Wrote {args.report}, {len(result['figures'])} figures")


if __name__ == "__main__":
    main()
