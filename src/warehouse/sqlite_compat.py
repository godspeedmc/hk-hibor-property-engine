"""Zero-dependency SQLite verification runner mirroring the DuckDB pure-SQL marts.

Executes identical H-plan cap math, rolling 30D/90D HIBOR volatility, liquidity shocks,
dual Constant-Policy vs. Policy-Adjusted affordability amortization, and gaps-and-islands
regime-spell detection using Python's built-in `sqlite3` module, and exports Power BI CSVs.
"""

from __future__ import annotations

import csv
import math
import sqlite3
from pathlib import Path
from typing import Any

from src.config import MODELS_DIR, PBI_EXPORT_DIR, REFERENCE_DIR, SNAPSHOT_DIR, SQLITE_PATH, ensure_directories


def _load_csv_into_sqlite(con: sqlite3.Connection, table_name: str, csv_path: Path, numeric_cols: set[str]) -> int:
    with csv_path.open("r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        cols = reader.fieldnames or []
        col_defs = ", ".join(f'"{c}" {"REAL" if c in numeric_cols else "TEXT"}' for c in cols)
        con.execute(f"DROP TABLE IF EXISTS {table_name}")
        con.execute(f"CREATE TABLE {table_name} ({col_defs})")
        placeholders = ", ".join(["?"] * len(cols))
        rows = []
        for r in reader:
            vals = []
            for c in cols:
                v = r[c]
                if c in numeric_cols:
                    vals.append(float(v) if v not in ("", None) else None)
                else:
                    vals.append(v)
            rows.append(tuple(vals))
        con.executemany(f"INSERT INTO {table_name} VALUES ({placeholders})", rows)
    return len(rows)


def _pmt(principal: float, annual_rate_pct: float, months: int = 360) -> float:
    r = (annual_rate_pct / 100.0) / 12.0
    if r <= 1e-9:
        return principal / months
    factor = (1.0 + r) ** months
    return principal * (r * factor) / (factor - 1.0)


def _rolling_stddev(vals: list[float], window: int) -> list[float]:
    out: list[float] = []
    for i in range(len(vals)):
        w = vals[max(0, i - window + 1) : i + 1]
        if len(w) < 2:
            out.append(0.0)
        else:
            mu = sum(w) / len(w)
            var = sum((x - mu) ** 2 for x in w) / (len(w) - 1)
            out.append(math.sqrt(max(0.0, var)))
    return out


def _rolling_mean(vals: list[float], window: int) -> list[float]:
    out: list[float] = []
    s = 0.0
    for i, v in enumerate(vals):
        s += v
        if i >= window:
            s -= vals[i - window]
        out.append(s / min(i + 1, window))
    return out


def _write_table_from_dicts(con: sqlite3.Connection, table_name: str, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    cols = list(rows[0].keys())
    col_defs = []
    for c in cols:
        sample = next((r[c] for r in rows if r[c] is not None), "")
        ctype = "REAL" if isinstance(sample, (int, float)) else "TEXT"
        col_defs.append(f'"{c}" {ctype}')
    con.execute(f"DROP TABLE IF EXISTS {table_name}")
    con.execute(f"CREATE TABLE {table_name} ({', '.join(col_defs)})")
    ph = ", ".join(["?"] * len(cols))
    con.executemany(
        f"INSERT INTO {table_name} VALUES ({ph})",
        [tuple(r[c] for c in cols) for r in rows],
    )


def _export_table_csv(con: sqlite3.Connection, table_name: str, out_path: Path) -> None:
    cur = con.execute(f"SELECT * FROM {table_name}")
    cols = [d[0] for d in cur.description]
    rows = cur.fetchall()
    with out_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cols)
        w.writerows(rows)


def build_sqlite_warehouse(db_path: Path = SQLITE_PATH, export_only: bool = False) -> dict[str, int]:
    """Build mirrored SQLite warehouse, enforce DQ assertions, and export Power BI CSVs."""
    ensure_directories()
    con = sqlite3.connect(str(db_path))
    con.row_factory = sqlite3.Row
    try:
        if not export_only:
            # 1. Load Raw Tables
            _load_csv_into_sqlite(
                con,
                "raw_hkma_hibor_daily",
                SNAPSHOT_DIR / "hkma_hibor_daily.csv",
                {"hibor_on", "hibor_1w", "hibor_1m", "hibor_3m", "hibor_6m", "hibor_12m", "prime_small_p"},
            )
            _load_csv_into_sqlite(
                con,
                "raw_hkma_liquidity_daily",
                SNAPSHOT_DIR / "hkma_liquidity_daily.csv",
                {
                    "base_rate",
                    "cu_strongside",
                    "cu_weakside",
                    "opening_balance_hkd_m",
                    "closing_balance_hkd_m",
                    "market_activities_hkd_m",
                },
            )
            _load_csv_into_sqlite(
                con,
                "raw_hkma_efbn_daily",
                SNAPSHOT_DIR / "hkma_efbn_daily.csv",
                {"efb_30d", "efb_91d", "efb_182d", "efb_364d"},
            )
            _load_csv_into_sqlite(
                con,
                "raw_hkma_mortgage_monthly",
                SNAPSHOT_DIR / "hkma_mortgage_monthly.csv",
                {
                    "outstanding_loans_hkd_m",
                    "new_apps_received",
                    "new_loans_approved_cnt",
                    "new_loans_approved_hkd_m",
                    "new_loans_approved_pri_hkd_m",
                    "new_loans_approved_sec_hkd_m",
                    "new_loans_approved_refin_hkd_m",
                    "new_loans_drawn_cnt",
                    "new_loans_drawn_hkd_m",
                    "avg_ltv_ratio_pct",
                    "avg_contractual_life_mths",
                    "hibor_plan_share_pct",
                    "prime_plan_share_pct",
                    "delinquency_ratio_3m_pct",
                    "rescheduled_loan_ratio_pct",
                },
            )
            _load_csv_into_sqlite(
                con,
                "raw_hkma_neg_equity_quarterly",
                SNAPSHOT_DIR / "hkma_neg_equity_quarterly.csv",
                {"neg_equity_cases", "neg_equity_amt_hkd_m", "unsecured_portion_hkd_m", "neg_equity_ltv_pct"},
            )
            _load_csv_into_sqlite(
                con,
                "raw_rvd_segment_monthly",
                SNAPSHOT_DIR / "rvd_segment_monthly.csv",
                {"avg_price_hkd_sqm", "avg_rent_hkd_sqm", "price_index", "rental_index", "gross_rental_yield_pct"},
            )
            _load_csv_into_sqlite(
                con,
                "raw_landreg_monthly",
                SNAPSHOT_DIR / "landreg_monthly.csv",
                {
                    "res_asp_primary_cnt",
                    "res_asp_secondary_cnt",
                    "res_asp_total_cnt",
                    "res_consideration_hkd_m",
                    "hki_asp_cnt",
                    "kln_asp_cnt",
                    "nt_asp_cnt",
                    "mortgage_reg_cnt",
                },
            )
            _load_csv_into_sqlite(
                con,
                "raw_policy_regime_monthly",
                REFERENCE_DIR / "hk_policy_regime_monthly.csv",
                {
                    "year",
                    "month",
                    "stamp_duty_intensity",
                    "stress_test_bps",
                    "ltv_cap_mass_pct",
                    "ltv_cap_mid_pct",
                    "ltv_cap_luxury_pct",
                    "is_che_lat",
                    "is_uniform_ltv70",
                    "is_covid_period",
                    "fed_funds_upper_pct",
                    "hkma_base_rate_pct",
                    "prime_small_p_pct",
                    "median_private_hh_income_hkd",
                },
            )

            # 2. Build Conformed Dimensions in Pure SQL
            con.executescript(
                """
                DROP TABLE IF EXISTS dim_date;
                CREATE TABLE dim_date AS
                SELECT
                    h.date,
                    CAST(SUBSTR(h.date, 1, 4) AS INTEGER) AS year,
                    CAST(SUBSTR(h.date, 6, 2) AS INTEGER) AS month,
                    SUBSTR(h.date, 1, 7) AS year_month,
                    SUBSTR(h.date, 1, 4) || '-Q' || ((CAST(SUBSTR(h.date, 6, 2) AS INTEGER) - 1) / 3 + 1) AS year_quarter,
                    CASE WHEN CAST(SUBSTR(h.date, 6, 2) AS INTEGER) IN (3, 6, 9, 12) THEN 1 ELSE 0 END AS is_quarter_end_month,
                    p.regime_code,
                    p.is_che_lat,
                    p.stamp_duty_intensity
                FROM raw_hkma_hibor_daily h
                LEFT JOIN raw_policy_regime_monthly p ON SUBSTR(h.date, 1, 7) = p.year_month
                ORDER BY h.date;

                DROP TABLE IF EXISTS dim_property_segment;
                CREATE TABLE dim_property_segment AS
                SELECT DISTINCT
                    flat_class || '_' || region_code AS segment_id,
                    flat_class,
                    region_code,
                    CASE region_code WHEN 'HKI' THEN 'Hong Kong Island' WHEN 'KLN' THEN 'Kowloon' ELSE 'New Territories' END AS region_name_en,
                    CASE region_code WHEN 'HKI' THEN '香港島' WHEN 'KLN' THEN '九龍' ELSE '新界' END AS region_name_zh,
                    CASE flat_class WHEN 'A' THEN 32.0 WHEN 'B' THEN 52.0 WHEN 'C' THEN 82.0 WHEN 'D' THEN 122.0 ELSE 185.0 END AS typical_area_sqm,
                    CASE WHEN flat_class IN ('A', 'B') THEN 'Mass Market' WHEN flat_class = 'C' THEN 'Mid-Tier' WHEN flat_class = 'D' THEN 'Luxury' ELSE 'Ultra-Luxury' END AS market_tier,
                    CASE WHEN flat_class IN ('A', 'B') THEN '中小型住宅/上車盤' WHEN flat_class = 'C' THEN '中型換樓盤' WHEN flat_class = 'D' THEN '大型豪宅' ELSE '超級豪宅' END AS market_tier_zh
                FROM raw_rvd_segment_monthly
                ORDER BY flat_class, region_code;

                DROP TABLE IF EXISTS dim_policy_regime;
                CREATE TABLE dim_policy_regime AS
                SELECT
                    regime_code,
                    MIN(year_month) AS start_month,
                    MAX(year_month) AS end_month,
                    MAX(regime_label_en) AS regime_label_en,
                    MAX(regime_label_zh) AS regime_label_zh,
                    MAX(stamp_duty_intensity) AS stamp_duty_intensity,
                    MAX(stress_test_bps) AS stress_test_bps,
                    MAX(ltv_cap_mass_pct) AS ltv_cap_mass_pct,
                    MAX(ltv_cap_mid_pct) AS ltv_cap_mid_pct,
                    MAX(ltv_cap_luxury_pct) AS ltv_cap_luxury_pct,
                    MAX(is_che_lat) AS is_che_lat
                FROM raw_policy_regime_monthly
                GROUP BY regime_code
                ORDER BY start_month;
                """
            )

            # 3. Build mart_daily_liquidity_rates (exact mirror of DuckDB rolling window calculations)
            daily_q = con.execute(
                """
                SELECT
                    h.date, SUBSTR(h.date, 1, 7) AS year_month,
                    SUBSTR(h.date, 1, 4) || '-Q' || ((CAST(SUBSTR(h.date, 6, 2) AS INTEGER) - 1) / 3 + 1) AS year_quarter,
                    h.hibor_on, h.hibor_1w, h.hibor_1m, h.hibor_3m, h.hibor_6m, h.hibor_12m, h.prime_small_p,
                    l.base_rate, l.closing_balance_hkd_m, e.efb_91d
                FROM raw_hkma_hibor_daily h
                INNER JOIN raw_hkma_liquidity_daily l ON h.date = l.date
                LEFT JOIN raw_hkma_efbn_daily e ON h.date = e.date
                ORDER BY h.date
                """
            ).fetchall()

            h1m_series = [float(r["hibor_1m"]) for r in daily_q]
            h3m_series = [float(r["hibor_3m"]) for r in daily_q]
            bal_series = [float(r["closing_balance_hkd_m"]) for r in daily_q]
            ma30 = _rolling_mean(h1m_series, 30)
            ma90 = _rolling_mean(h1m_series, 90)
            vol30 = _rolling_stddev(h1m_series, 30)
            vol90 = _rolling_stddev(h1m_series, 90)
            vol3m30 = _rolling_stddev(h3m_series, 30)
            bal_ma252 = _rolling_mean(bal_series, 252)
            bal_sd252 = _rolling_stddev(bal_series, 252)

            daily_mart_rows: list[dict[str, Any]] = []
            streak = 0
            for i, r in enumerate(daily_q):
                h1 = float(r["hibor_1m"])
                h3 = float(r["hibor_3m"])
                hon = float(r["hibor_on"])
                p = float(r["prime_small_p"])
                efb91 = float(r["efb_91d"])
                bal = float(r["closing_balance_hkd_m"])

                uncapped = round(h1 + 1.30, 4)
                cap = round(p - 1.75, 4)
                eff = round(min(uncapped, cap), 4)
                cushion = round((cap - uncapped) * 100.0, 2)
                is_cb = 1 if uncapped >= cap else 0
                streak = streak + 1 if is_cb == 1 else 0

                chg30 = round(bal - bal_series[i - 21], 1) if i >= 21 else 0.0
                chg90 = round(bal - bal_series[i - 63], 1) if i >= 63 else 0.0
                z252 = round((bal - bal_ma252[i]) / bal_sd252[i], 3) if bal_sd252[i] > 1.0 else 0.0

                daily_mart_rows.append(
                    {
                        "date": r["date"],
                        "year_month": r["year_month"],
                        "year_quarter": r["year_quarter"],
                        "hibor_on": hon,
                        "hibor_1w": float(r["hibor_1w"]),
                        "hibor_1m": h1,
                        "hibor_3m": h3,
                        "hibor_6m": float(r["hibor_6m"]),
                        "hibor_12m": float(r["hibor_12m"]),
                        "prime_small_p": p,
                        "base_rate": float(r["base_rate"]),
                        "closing_balance_hkd_m": bal,
                        "efb_91d": efb91,
                        "hibor_3m_1m_slope": round(h3 - h1, 4),
                        "hibor_1m_on_spread": round(h1 - hon, 4),
                        "hibor_1m_efbn91d_spread": round(h1 - efb91, 4),
                        "prime_hibor_1m_spread": round(p - h1, 4),
                        "h_plan_uncapped_rate": uncapped,
                        "h_plan_cap_rate": cap,
                        "effective_h_plan_rate": eff,
                        "cap_cushion_bps": cushion,
                        "is_cap_bound": is_cb,
                        "hibor_1m_ma30": round(ma30[i], 4),
                        "hibor_1m_ma90": round(ma90[i], 4),
                        "hibor_1m_vol30": round(vol30[i], 4),
                        "hibor_1m_vol90": round(vol90[i], 4),
                        "hibor_3m_vol30": round(vol3m30[i], 4),
                        "agg_bal_chg_30d_hkd_m": chg30,
                        "agg_bal_chg_90d_hkd_m": chg90,
                        "agg_bal_zscore_252d": z252,
                        "cap_bound_streak_days": streak,
                    }
                )
            _write_table_from_dicts(con, "mart_daily_liquidity_rates", daily_mart_rows)

            # 4. Build mart_monthly_transmission
            by_ym: dict[str, list[dict[str, Any]]] = {}
            for row in daily_mart_rows:
                by_ym.setdefault(row["year_month"], []).append(row)

            monthly_base = con.execute(
                """
                SELECT
                    p.*,
                    m.outstanding_loans_hkd_m, m.new_apps_received, m.new_loans_approved_cnt,
                    m.new_loans_approved_hkd_m, m.new_loans_approved_pri_hkd_m,
                    m.new_loans_approved_sec_hkd_m, m.new_loans_approved_refin_hkd_m,
                    m.new_loans_drawn_cnt, m.new_loans_drawn_hkd_m, m.avg_ltv_ratio_pct,
                    m.avg_contractual_life_mths, m.hibor_plan_share_pct, m.prime_plan_share_pct,
                    m.delinquency_ratio_3m_pct, m.rescheduled_loan_ratio_pct,
                    COALESCE(ne.neg_equity_cases, 0) AS neg_equity_cases,
                    COALESCE(ne.neg_equity_amt_hkd_m, 0.0) AS neg_equity_amt_hkd_m,
                    COALESCE(ne.unsecured_portion_hkd_m, 0.0) AS unsecured_portion_hkd_m,
                    COALESCE(ne.neg_equity_ltv_pct, 0.0) AS neg_equity_ltv_pct,
                    lr.res_asp_primary_cnt, lr.res_asp_secondary_cnt, lr.res_asp_total_cnt,
                    lr.res_consideration_hkd_m, lr.hki_asp_cnt, lr.kln_asp_cnt, lr.nt_asp_cnt, lr.mortgage_reg_cnt,
                    rvd.rvd_price_index_all, rvd.rvd_rental_index_all, rvd.rvd_gross_yield_all,
                    rvd.rvd_price_index_mass, rvd.rvd_price_index_luxury
                FROM raw_policy_regime_monthly p
                INNER JOIN raw_hkma_mortgage_monthly m ON p.year_month = m.year_month
                INNER JOIN raw_landreg_monthly lr ON p.year_month = lr.year_month
                INNER JOIN (
                    SELECT
                        year_month,
                        AVG(price_index) AS rvd_price_index_all,
                        AVG(rental_index) AS rvd_rental_index_all,
                        AVG(gross_rental_yield_pct) AS rvd_gross_yield_all,
                        AVG(CASE WHEN flat_class IN ('A', 'B') THEN price_index END) AS rvd_price_index_mass,
                        AVG(CASE WHEN flat_class IN ('D', 'E') THEN price_index END) AS rvd_price_index_luxury
                    FROM raw_rvd_segment_monthly
                    GROUP BY year_month
                ) rvd ON p.year_month = rvd.year_month
                LEFT JOIN raw_hkma_neg_equity_quarterly ne ON p.year_quarter = ne.year_quarter
                ORDER BY p.year_month
                """
            ).fetchall()

            m_rows: list[dict[str, Any]] = []
            for idx, r in enumerate(monthly_base):
                ym = r["year_month"]
                dlist = by_ym[ym]
                n_d = len(dlist)
                h1_vals = [x["hibor_1m"] for x in dlist]
                h1_avg = sum(h1_vals) / n_d
                h1_var = sum((x - h1_avg) ** 2 for x in h1_vals) / max(1, n_d - 1) if n_d > 1 else 0.0
                eff_avg = sum(x["effective_h_plan_rate"] for x in dlist) / n_d
                cb_share = sum(x["is_cap_bound"] for x in dlist) / n_d
                bal_avg = sum(x["closing_balance_hkd_m"] for x in dlist) / n_d
                p_all = float(r["rvd_price_index_all"])
                sec_cnt = int(r["res_asp_secondary_cnt"])

                m_rows.append(
                    {
                        "year_month": ym,
                        "year": int(r["year"]),
                        "month": int(r["month"]),
                        "year_quarter": r["year_quarter"],
                        "regime_code": r["regime_code"],
                        "regime_label_en": r["regime_label_en"],
                        "regime_label_zh": r["regime_label_zh"],
                        "stamp_duty_intensity": int(r["stamp_duty_intensity"]),
                        "stress_test_bps": int(r["stress_test_bps"]),
                        "ltv_cap_mass_pct": float(r["ltv_cap_mass_pct"]),
                        "ltv_cap_mid_pct": float(r["ltv_cap_mid_pct"]),
                        "ltv_cap_luxury_pct": float(r["ltv_cap_luxury_pct"]),
                        "is_che_lat": int(r["is_che_lat"]),
                        "is_uniform_ltv70": int(r["is_uniform_ltv70"]),
                        "is_covid_period": int(r["is_covid_period"]),
                        "fed_funds_upper_pct": float(r["fed_funds_upper_pct"]),
                        "median_private_hh_income_hkd": float(r["median_private_hh_income_hkd"]),
                        "hibor_on_avg": round(sum(x["hibor_on"] for x in dlist) / n_d, 4),
                        "hibor_1m_avg": round(h1_avg, 4),
                        "hibor_1m_eop": round(dlist[-1]["hibor_1m"], 4),
                        "hibor_1m_intra_vol": round(math.sqrt(max(0.0, h1_var)), 4),
                        "hibor_3m_avg": round(sum(x["hibor_3m"] for x in dlist) / n_d, 4),
                        "hibor_12m_avg": round(sum(x["hibor_12m"] for x in dlist) / n_d, 4),
                        "efb_91d_avg": round(sum(x["efb_91d"] for x in dlist) / n_d, 4),
                        "base_rate_avg": round(sum(x["base_rate"] for x in dlist) / n_d, 4),
                        "prime_small_p_avg": round(sum(x["prime_small_p"] for x in dlist) / n_d, 4),
                        "agg_balance_avg_hkd_m": round(bal_avg, 1),
                        "agg_balance_eop_hkd_m": round(dlist[-1]["closing_balance_hkd_m"], 1),
                        "prime_hibor_1m_spread_avg": round(sum(x["prime_hibor_1m_spread"] for x in dlist) / n_d, 4),
                        "h_plan_uncapped_avg": round(sum(x["h_plan_uncapped_rate"] for x in dlist) / n_d, 4),
                        "h_plan_cap_avg": round(sum(x["h_plan_cap_rate"] for x in dlist) / n_d, 4),
                        "effective_h_plan_rate_avg": round(eff_avg, 4),
                        "cap_cushion_bps_avg": round(sum(x["cap_cushion_bps"] for x in dlist) / n_d, 2),
                        "cap_bound_day_share": round(cb_share, 4),
                        "is_cap_bound_month": 1 if cb_share >= 0.50 else 0,
                        "outstanding_loans_hkd_m": float(r["outstanding_loans_hkd_m"]),
                        "new_apps_received": int(r["new_apps_received"]),
                        "new_loans_approved_cnt": int(r["new_loans_approved_cnt"]),
                        "new_loans_approved_hkd_m": float(r["new_loans_approved_hkd_m"]),
                        "new_loans_approved_pri_hkd_m": float(r["new_loans_approved_pri_hkd_m"]),
                        "new_loans_approved_sec_hkd_m": float(r["new_loans_approved_sec_hkd_m"]),
                        "new_loans_approved_refin_hkd_m": float(r["new_loans_approved_refin_hkd_m"]),
                        "new_loans_drawn_cnt": int(r["new_loans_drawn_cnt"]),
                        "new_loans_drawn_hkd_m": float(r["new_loans_drawn_hkd_m"]),
                        "drawdown_to_approval_ratio": round(
                            float(r["new_loans_drawn_hkd_m"]) / max(1.0, float(r["new_loans_approved_hkd_m"])), 4
                        ),
                        "avg_ltv_ratio_pct": float(r["avg_ltv_ratio_pct"]),
                        "avg_contractual_life_mths": float(r["avg_contractual_life_mths"]),
                        "hibor_plan_share_pct": float(r["hibor_plan_share_pct"]),
                        "prime_plan_share_pct": float(r["prime_plan_share_pct"]),
                        "delinquency_ratio_3m_pct": float(r["delinquency_ratio_3m_pct"]),
                        "rescheduled_loan_ratio_pct": float(r["rescheduled_loan_ratio_pct"]),
                        "neg_equity_cases": int(r["neg_equity_cases"]),
                        "neg_equity_amt_hkd_m": float(r["neg_equity_amt_hkd_m"]),
                        "unsecured_portion_hkd_m": float(r["unsecured_portion_hkd_m"]),
                        "neg_equity_ltv_pct": float(r["neg_equity_ltv_pct"]),
                        "res_asp_primary_cnt": int(r["res_asp_primary_cnt"]),
                        "res_asp_secondary_cnt": sec_cnt,
                        "res_asp_total_cnt": int(r["res_asp_total_cnt"]),
                        "res_consideration_hkd_m": float(r["res_consideration_hkd_m"]),
                        "hki_asp_cnt": int(r["hki_asp_cnt"]),
                        "kln_asp_cnt": int(r["kln_asp_cnt"]),
                        "nt_asp_cnt": int(r["nt_asp_cnt"]),
                        "mortgage_reg_cnt": int(r["mortgage_reg_cnt"]),
                        "rvd_price_index_all": round(p_all, 2),
                        "rvd_rental_index_all": round(float(r["rvd_rental_index_all"]), 2),
                        "rvd_gross_yield_all": round(float(r["rvd_gross_yield_all"]), 3),
                        "rvd_price_index_mass": round(float(r["rvd_price_index_mass"]), 2),
                        "rvd_price_index_luxury": round(float(r["rvd_price_index_luxury"]), 2),
                        "rent_vs_mortgage_carry_all": round(float(r["rvd_gross_yield_all"]) - eff_avg, 3),
                        "log_agg_balance": math.log(bal_avg),
                        "log_sec_vol": math.log(sec_cnt),
                        "log_pri_vol": math.log(max(1, int(r["res_asp_primary_cnt"]))),
                        "log_approved_amt": math.log(max(1.0, float(r["new_loans_approved_hkd_m"]))),
                        "log_drawn_amt": math.log(max(1.0, float(r["new_loans_drawn_hkd_m"]))),
                        "log_rvd_price": math.log(p_all),
                        "log_rvd_rent": math.log(float(r["rvd_rental_index_all"])),
                    }
                )

            # Populate lags, rolling windows, drawdown & drought indicators
            d_h1 = [0.0 if i == 0 else m_rows[i]["hibor_1m_avg"] - m_rows[i - 1]["hibor_1m_avg"] for i in range(len(m_rows))]
            d_ef = [0.0 if i == 0 else m_rows[i]["effective_h_plan_rate_avg"] - m_rows[i - 1]["effective_h_plan_rate_avg"] for i in range(len(m_rows))]
            for i, row in enumerate(m_rows):
                sec_w3 = [m_rows[j]["res_asp_secondary_cnt"] for j in range(max(0, i - 2), i + 1)]
                sec_w36 = [m_rows[j]["res_asp_secondary_cnt"] for j in range(max(0, i - 35), i + 1)]
                ma3 = sum(sec_w3) / len(sec_w3)
                ma36 = sum(sec_w36) / len(sec_w36)
                peak36 = max(m_rows[j]["rvd_price_index_all"] for j in range(max(0, i - 59), i + 1))

                row["sec_vol_exec_aligned"] = m_rows[i + 1]["res_asp_secondary_cnt"] if i + 1 < len(m_rows) else None
                row["price_drawdown_36m_pct"] = round((peak36 - row["rvd_price_index_all"]) / peak36 * 100.0, 2)
                row["sec_vol_yoy_pct"] = (
                    round((row["res_asp_secondary_cnt"] - m_rows[i - 12]["res_asp_secondary_cnt"]) / m_rows[i - 12]["res_asp_secondary_cnt"] * 100.0, 2)
                    if i >= 12
                    else None
                )
                row["rvd_price_yoy_pct"] = (
                    round((row["rvd_price_index_all"] - m_rows[i - 12]["rvd_price_index_all"]) / m_rows[i - 12]["rvd_price_index_all"] * 100.0, 2)
                    if i >= 12
                    else None
                )
                row["sec_vol_ma3"] = round(ma3, 1)
                row["sec_vol_ma36"] = round(ma36, 1)
                row["is_drought_month"] = 1 if ma3 < 0.85 * ma36 else 0
                for lag in range(5):
                    row[f"d_hibor_1m_lag{lag}"] = d_h1[i - lag] if i >= lag else 0.0
                    row[f"d_eff_rate_lag{lag}"] = d_ef[i - lag] if i >= lag else 0.0
                row["d_log_agg_bal"] = row["log_agg_balance"] - m_rows[i - 1]["log_agg_balance"] if i >= 1 else 0.0
                row["d_log_sec_vol"] = row["log_sec_vol"] - m_rows[i - 1]["log_sec_vol"] if i >= 1 else 0.0
                row["d_log_approved_amt"] = row["log_approved_amt"] - m_rows[i - 1]["log_approved_amt"] if i >= 1 else 0.0
                row["d_log_drawn_amt"] = row["log_drawn_amt"] - m_rows[i - 1]["log_drawn_amt"] if i >= 1 else 0.0
                row["d_log_rvd_price"] = row["log_rvd_price"] - m_rows[i - 1]["log_rvd_price"] if i >= 1 else 0.0

            _write_table_from_dicts(con, "mart_monthly_transmission", m_rows)

            # 5. Build mart_segment_affordability (Dual Constant-Policy + Policy-Adjusted)
            m_lookup = {r["year_month"]: r for r in m_rows}
            seg_dims = {
                (r["flat_class"], r["region_code"]): dict(r)
                for r in con.execute("SELECT * FROM dim_property_segment").fetchall()
            }
            rvd_raw = con.execute("SELECT * FROM raw_rvd_segment_monthly ORDER BY year_month, flat_class, region_code").fetchall()

            income_mult = {"A": 1.00, "B": 1.25, "C": 1.85, "D": 2.85, "E": 4.50}
            seg_history_price: dict[tuple[str, str], float] = {}
            seg_rows: list[dict[str, Any]] = []
            for r in rvd_raw:
                ym = r["year_month"]
                fc = r["flat_class"]
                rc = r["region_code"]
                sdim = seg_dims[(fc, rc)]
                tm = m_lookup[ym]
                area = float(sdim["typical_area_sqm"])
                flat_px = float(r["avg_price_hkd_sqm"]) * area
                flat_rent = float(r["avg_rent_hkd_sqm"]) * area
                eff_r = float(tm["effective_h_plan_rate_avg"])
                stress_bps = int(tm["stress_test_bps"])
                pol_ltv = float(
                    tm["ltv_cap_mass_pct"] if fc in ("A", "B") else (tm["ltv_cap_mid_pct"] if fc == "C" else tm["ltv_cap_luxury_pct"])
                )
                pmt_const = _pmt(flat_px * 0.70, eff_r, 360)
                pmt_pol = _pmt(flat_px * (pol_ltv / 100.0), eff_r, 360)
                pmt_stress = _pmt(flat_px * (pol_ltv / 100.0), eff_r + stress_bps / 100.0, 360)
                buyer_inc = float(tm["median_private_hh_income_hkd"]) * income_mult[fc]
                stress_dsr = pmt_stress / buyer_inc * 100.0
                dsr_limit = 60.0 if stress_bps > 0 else 50.0

                y_int, m_int = map(int, ym.split("-"))
                prev_ym = f"{y_int - 1:04d}-{m_int:02d}"
                prev_px = seg_history_price.get((prev_ym, sdim["segment_id"]))
                seg_history_price[(ym, sdim["segment_id"])] = float(r["price_index"])
                yoy = round((float(r["price_index"]) - prev_px) / prev_px * 100.0, 2) if prev_px else None

                seg_rows.append(
                    {
                        "year_month": ym,
                        "segment_id": sdim["segment_id"],
                        "flat_class": fc,
                        "region_code": rc,
                        "region_name_en": sdim["region_name_en"],
                        "region_name_zh": sdim["region_name_zh"],
                        "typical_area_sqm": area,
                        "market_tier": sdim["market_tier"],
                        "regime_code": tm["regime_code"],
                        "avg_price_hkd_sqm": float(r["avg_price_hkd_sqm"]),
                        "avg_rent_hkd_sqm": float(r["avg_rent_hkd_sqm"]),
                        "price_index": float(r["price_index"]),
                        "rental_index": float(r["rental_index"]),
                        "gross_rental_yield_pct": float(r["gross_rental_yield_pct"]),
                        "typical_flat_price_hkd_m": round(flat_px / 1_000_000.0, 3),
                        "typical_monthly_rent_hkd": round(flat_rent, 0),
                        "effective_h_plan_rate_avg": eff_r,
                        "hibor_1m_avg": float(tm["hibor_1m_avg"]),
                        "is_cap_bound_month": int(tm["is_cap_bound_month"]),
                        "policy_ltv_cap_pct": pol_ltv,
                        "stress_test_bps": stress_bps,
                        "stamp_duty_intensity": int(tm["stamp_duty_intensity"]),
                        "is_che_lat": int(tm["is_che_lat"]),
                        "rent_vs_mortgage_carry_pct": round(float(r["gross_rental_yield_pct"]) - eff_r, 3),
                        "pmt_constant_policy_hkd": round(pmt_const, 0),
                        "pmt_policy_adjusted_hkd": round(pmt_pol, 0),
                        "pmt_stress_tested_hkd": round(pmt_stress, 0),
                        "pti_constant_policy_pct": round(pmt_const / buyer_inc * 100.0, 2),
                        "pti_policy_adjusted_pct": round(pmt_pol / buyer_inc * 100.0, 2),
                        "stress_dsr_pct": round(stress_dsr, 2),
                        "dsr_headroom_pct": round(dsr_limit - stress_dsr, 2),
                        "buy_minus_rent_monthly_hkd": round(pmt_pol - flat_rent, 0),
                        "price_yoy_pct": yoy,
                    }
                )
            _write_table_from_dicts(con, "mart_segment_affordability", seg_rows)

            # 6. Build mart_regime_spells (Gaps-and-Islands in SQLite)
            spells: list[dict[str, Any]] = []
            max_ym = m_rows[-1]["year_month"]
            for spell_type, col in (("cap_binding", "is_cap_bound_month"), ("secondary_drought", "is_drought_month")):
                sid = 0
                cur_run: list[dict[str, Any]] = []
                for row in m_rows:
                    if int(row[col]) == 1:
                        cur_run.append(row)
                    elif cur_run:
                        sid += 1
                        spells.append(_summarize_spell(spell_type, sid, cur_run, max_ym))
                        cur_run = []
                if cur_run:
                    sid += 1
                    spells.append(_summarize_spell(spell_type, sid, cur_run, max_ym))
            _write_table_from_dicts(con, "mart_regime_spells", spells)
            con.commit()

        # Run DQ assertions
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
                raise AssertionError(f"SQLite table {tbl} is empty")
            counts[tbl] = n

        cap_viol = int(
            con.execute(
                "SELECT COUNT(*) FROM mart_daily_liquidity_rates WHERE effective_h_plan_rate > h_plan_cap_rate + 1e-6"
            ).fetchone()[0]
        )
        if cap_viol != 0:
            raise AssertionError(f"Cap invariant failed on {cap_viol} rows")

        # Export Power BI CSVs
        PBI_EXPORT_DIR.mkdir(parents=True, exist_ok=True)
        export_map = {
            "dim_date": "dim_date",
            "dim_property_segment": "dim_property_segment",
            "dim_policy_regime": "dim_policy_regime",
            "fact_daily_liquidity_rates": "mart_daily_liquidity_rates",
            "fact_monthly_transmission": "mart_monthly_transmission",
            "fact_segment_affordability": "mart_segment_affordability",
            "fact_regime_spells": "mart_regime_spells",
        }
        for pbi_name, src_tbl in export_map.items():
            _export_table_csv(con, src_tbl, PBI_EXPORT_DIR / f"{pbi_name}.csv")

        # Also copy model CSVs into Power BI folder when present
        for model_csv, pbi_csv in (
            ("var_irf.csv", "fact_var_irf.csv"),
            ("segment_elasticities.csv", "fact_segment_elasticity.csv"),
            ("credit_stress_history.csv", "fact_credit_stress.csv"),
        ):
            src_p = MODELS_DIR / model_csv
            if src_p.exists():
                (PBI_EXPORT_DIR / pbi_csv).write_text(src_p.read_text(encoding="utf-8"), encoding="utf-8")

        return counts
    finally:
        con.close()


def _summarize_spell(spell_type: str, sid: int, run: list[dict[str, Any]], max_ym: str) -> dict[str, Any]:
    return {
        "spell_type": spell_type,
        "spell_id": sid,
        "start_month": run[0]["year_month"],
        "end_month": run[-1]["year_month"],
        "duration_months": len(run),
        "is_resolved": 0 if run[-1]["year_month"] == max_ym else 1,
        "peak_hibor_1m": round(max(float(x["hibor_1m_avg"]) for x in run), 3),
        "min_agg_balance_hkd_m": round(min(float(x["agg_balance_avg_hkd_m"]) for x in run), 1),
        "cum_hibor_change_pct": round(float(run[-1]["hibor_1m_avg"]) - float(run[0]["hibor_1m_avg"]), 3),
        "policy_easing_catalyst": max(int(x["is_che_lat"]) for x in run),
    }


if __name__ == "__main__":
    counts = build_sqlite_warehouse()
    print("SQLite offline warehouse verified:")
    for k, v in counts.items():
        print(f"  - {k}: {v} rows")
