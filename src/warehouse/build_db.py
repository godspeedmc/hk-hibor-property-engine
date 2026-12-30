"""Build the DuckDB analytical warehouse from SQL scripts and export Power BI star-schema tables.

Falls back automatically to the synchronized SQLite verification runner (`sqlite_compat.py`)
when `duckdb` is unavailable in zero-dependency offline environments.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from src.config import DUCKDB_PATH, MODELS_DIR, PBI_EXPORT_DIR, ROOT_DIR, SQL_DIR, ensure_directories

SQL_PIPELINE_FILES = (
    "01_load_raw.sql",
    "02_staging_views.sql",
    "03_mart_transmission_and_affordability.sql",
)

PBI_STAR_TABLES: dict[str, str] = {
    "dim_date": "dim_date",
    "dim_property_segment": "dim_property_segment",
    "dim_policy_regime": "dim_policy_regime",
    "fact_daily_liquidity_rates": "mart_daily_liquidity_rates",
    "fact_monthly_transmission": "mart_monthly_transmission",
    "fact_segment_affordability": "mart_segment_affordability",
    "fact_regime_spells": "mart_regime_spells",
}


def run_quality_checks(con) -> dict[str, int]:
    """Run strict SQL data quality assertions against built DuckDB marts."""
    counts: dict[str, int] = {}
    for tbl in (
        "dim_date",
        "dim_property_segment",
        "dim_policy_regime",
        "mart_daily_liquidity_rates",
        "mart_monthly_transmission",
        "mart_segment_affordability",
        "mart_regime_spells",
    ):
        n = int(con.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0])
        if n <= 0:
            raise AssertionError(f"Warehouse table {tbl} is empty!")
        counts[tbl] = n

    # Invariant 1: Effective H-plan rate never exceeds H-plan cap rate
    cap_violations = int(
        con.execute(
            "SELECT COUNT(*) FROM mart_daily_liquidity_rates WHERE effective_h_plan_rate > h_plan_cap_rate + 1e-6"
        ).fetchone()[0]
    )
    if cap_violations != 0:
        raise AssertionError(f"Found {cap_violations} rows violating effective_h_plan_rate <= h_plan_cap_rate")

    # Invariant 2: Non-negative rolling volatility and positive Aggregate Balance
    neg_vol = int(
        con.execute(
            "SELECT COUNT(*) FROM mart_daily_liquidity_rates "
            "WHERE hibor_1m_vol30 < 0 OR hibor_1m_vol90 < 0 OR closing_balance_hkd_m <= 0"
        ).fetchone()[0]
    )
    if neg_vol != 0:
        raise AssertionError(f"Found {neg_vol} invalid volatility or balance rows")

    # Invariant 3: Exact 15 Class A-E x Region segments per month
    seg_cnt = counts["dim_property_segment"]
    if seg_cnt != 15:
        raise AssertionError(f"Expected 15 property segments, found {seg_cnt}")

    bad_months = int(
        con.execute(
            "SELECT COUNT(*) FROM ("
            "  SELECT year_month, COUNT(*) AS c FROM mart_segment_affordability GROUP BY year_month HAVING c != 15"
            ")"
        ).fetchone()[0]
    )
    if bad_months != 0:
        raise AssertionError(f"Found {bad_months} months without exactly 15 segments")

    return counts


def _sync_model_tables_to_duckdb(con) -> None:
    """Load generated econometric model CSVs into DuckDB marts if available."""
    mapping = {
        "mart_var_irf": MODELS_DIR / "var_irf.csv",
        "mart_segment_elasticity": MODELS_DIR / "segment_elasticities.csv",
        "mart_credit_stress": MODELS_DIR / "credit_stress_history.csv",
    }
    for tbl, path in mapping.items():
        if path.exists():
            con.execute(f"CREATE OR REPLACE TABLE {tbl} AS SELECT * FROM read_csv_auto('{path.as_posix()}', header=true)")


def export_powerbi_tables(con, export_dir: Path = PBI_EXPORT_DIR) -> list[Path]:
    """Export star-schema tables as both Parquet (recommended for Power BI) and CSV."""
    export_dir.mkdir(parents=True, exist_ok=True)
    _sync_model_tables_to_duckdb(con)

    available_tables = {
        r[0]
        for r in con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'"
        ).fetchall()
    }

    export_map = dict(PBI_STAR_TABLES)
    if "mart_var_irf" in available_tables:
        export_map["fact_var_irf"] = "mart_var_irf"
    if "mart_segment_elasticity" in available_tables:
        export_map["fact_segment_elasticity"] = "mart_segment_elasticity"
    if "mart_credit_stress" in available_tables:
        export_map["fact_credit_stress"] = "mart_credit_stress"

    written: list[Path] = []
    for pbi_name, src_table in export_map.items():
        if src_table not in available_tables:
            continue
        pq_path = export_dir / f"{pbi_name}.parquet"
        csv_path = export_dir / f"{pbi_name}.csv"
        con.execute(f"COPY {src_table} TO '{pq_path.as_posix()}' (FORMAT PARQUET)")
        con.execute(f"COPY {src_table} TO '{csv_path.as_posix()}' (HEADER, DELIMITER ',')")
        written.extend([pq_path, csv_path])

    return written


def build_warehouse(db_path: Path = DUCKDB_PATH, export_only: bool = False) -> dict[str, int]:
    """Execute SQL pipeline in DuckDB (or SQLite fallback if DuckDB is absent), validate & export."""
    ensure_directories()
    try:
        import duckdb
    except ImportError:
        from src.warehouse.sqlite_compat import build_sqlite_warehouse

        print("DuckDB not installed in current environment; using synchronized SQLite offline warehouse runner.")
        return build_sqlite_warehouse(export_only=export_only)

    prev_cwd = Path.cwd()
    os.chdir(ROOT_DIR)
    try:
        con = duckdb.connect(str(db_path))
        try:
            if not export_only:
                for sql_file in SQL_PIPELINE_FILES:
                    sql_text = (SQL_DIR / sql_file).read_text(encoding="utf-8")
                    con.execute(sql_text)
            counts = run_quality_checks(con)
            exported = export_powerbi_tables(con)
            print(f"DuckDB warehouse ready at {db_path} ({len(exported)} Power BI files exported).")
            return counts
        finally:
            con.close()
    finally:
        os.chdir(prev_cwd)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build HK HIBOR & Property DuckDB warehouse.")
    parser.add_argument("--export-only", action="store_true")
    args = parser.parse_args()
    counts = build_warehouse(export_only=args.export_only)
    for tbl, n in counts.items():
        print(f"  - {tbl}: {n} rows")


if __name__ == "__main__":
    main()
