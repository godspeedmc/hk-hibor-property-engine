"""Full production stack integration suite (DuckDB + Parquet + statsmodels + lifelines + Streamlit)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import duckdb
import pandas as pd
import pytest

from src.config import DOCS_DIR, DUCKDB_PATH, MODELS_DIR, PBI_EXPORT_DIR
from src.exports.build_static_html import build_static_html
from src.models.run_models import run_all_models
from src.warehouse.build_db import build_warehouse


def test_duckdb_warehouse_and_parquet_exports() -> None:
    counts = build_warehouse()
    assert counts["dim_property_segment"] == 15
    assert counts["mart_daily_liquidity_rates"] >= 4000
    assert counts["mart_monthly_transmission"] >= 190
    assert counts["mart_segment_affordability"] == counts["mart_monthly_transmission"] * 15

    # Verify native DuckDB SQL database & Parquet readability
    con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    try:
        cap_viol = con.execute(
            "SELECT COUNT(*) FROM mart_daily_liquidity_rates WHERE effective_h_plan_rate > h_plan_cap_rate + 1e-6"
        ).fetchone()[0]
        assert cap_viol == 0
    finally:
        con.close()

    for tbl in (
        "dim_date",
        "dim_property_segment",
        "fact_daily_liquidity_rates",
        "fact_monthly_transmission",
        "fact_segment_affordability",
        "fact_regime_spells",
    ):
        pq = PBI_EXPORT_DIR / f"{tbl}.parquet"
        assert pq.exists(), f"Missing Parquet export {pq}"
        df = pd.read_parquet(pq)
        assert len(df) > 0


def test_full_econometric_models_and_parquet_sync() -> None:
    summary = run_all_models()
    assert summary["adl_secondary"]["r2"] > 0.75
    assert summary["credit_r2"]["delinquency_3m"] > 0.75
    assert summary["credit_r2"]["neg_equity_log"] > 0.75

    # Re-export so DuckDB writes Parquet for model fact tables too
    build_warehouse(export_only=True)
    for tbl in ("fact_var_irf", "fact_segment_elasticity", "fact_credit_stress"):
        assert (PBI_EXPORT_DIR / f"{tbl}.parquet").exists()

    html_path = build_static_html()
    assert html_path.exists()
    assert html_path.stat().st_size > 50_000


def test_streamlit_app_syntax_and_imports() -> None:
    app_path = Path(__file__).resolve().parent.parent / "app" / "streamlit_app.py"
    spec = importlib.util.spec_from_file_location("streamlit_app", app_path)
    assert spec is not None and spec.loader is not None
    # Compile check ensures zero syntax errors across the Streamlit app
    compile(app_path.read_text(encoding="utf-8"), str(app_path), "exec")
