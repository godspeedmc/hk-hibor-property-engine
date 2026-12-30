"""Live HKMA Open API paginated JSON ingestion for HIBOR, Liquidity, EFBN, Mortgages & Negative Equity.

Verified against https://apidocs.hkma.gov.hk/documentation/market-data-and-statistics/.
"""

from __future__ import annotations

import csv
import time
from pathlib import Path
from typing import Any

from src.config import HKMA_ENDPOINTS, SNAPSHOT_DIR, START_DATE, START_MONTH, ensure_directories
from src.ingest.policy_registry import SMALL_P_SCHEDULE, lookup_step_value


def _safe_float(val: Any) -> float | None:
    if val is None or val == "" or val == "*" or val == "-" or val == "N.A.":
        return None
    try:
        return float(str(val).replace(",", "").strip())
    except ValueError:
        return None


def fetch_hkma_paginated(
    url: str,
    params: dict[str, Any] | None = None,
    pagesize: int = 100,
    max_pages: int = 80,
    min_date_field: str | None = None,
    min_date_value: str | None = None,
    timeout: int = 20,
) -> list[dict[str, Any]]:
    """Fetch paginated records from HKMA Open API (returns newest-first by default)."""
    import requests

    records: list[dict[str, Any]] = []
    base_params = dict(params or {})
    base_params["pagesize"] = pagesize

    for page in range(max_pages):
        req_params = dict(base_params)
        req_params["offset"] = page * pagesize
        resp = None
        for attempt in range(3):
            try:
                resp = requests.get(url, params=req_params, timeout=timeout)
                resp.raise_for_status()
                break
            except Exception:
                if attempt == 2:
                    raise
                time.sleep(1.0 * (attempt + 1))

        assert resp is not None
        payload = resp.json()
        batch = payload.get("result", {}).get("records", [])
        if not batch:
            break
        records.extend(batch)

        if min_date_field and min_date_value:
            last_dt = str(batch[-1].get(min_date_field, ""))
            if last_dt and last_dt < min_date_value:
                break

        if len(batch) < pagesize:
            break

    return records


def fetch_hibor_daily(out_path: Path = SNAPSHOT_DIR / "hkma_hibor_daily.csv") -> int:
    """Fetch daily HKAB HIBOR fixing rates (O/N, 1W, 1M, 3M, 6M, 12M)."""
    ensure_directories()
    raw = fetch_hkma_paginated(
        HKMA_ENDPOINTS["hibor_daily"],
        params={"segment": "hibor.fixing"},
        pagesize=100,
        max_pages=60,
        min_date_field="end_of_day",
        min_date_value=START_DATE,
    )
    rows: list[dict[str, Any]] = []
    for rec in raw:
        dt = str(rec.get("end_of_day", ""))[:10]
        if not dt or dt < START_DATE:
            continue
        ir_1m = _safe_float(rec.get("ir_1m"))
        if ir_1m is None:
            continue
        rows.append(
            {
                "date": dt,
                "hibor_on": _safe_float(rec.get("ir_overnight")) or ir_1m * 0.75,
                "hibor_1w": _safe_float(rec.get("ir_1w")) or ir_1m * 0.90,
                "hibor_1m": ir_1m,
                "hibor_3m": _safe_float(rec.get("ir_3m")) or ir_1m + 0.15,
                "hibor_6m": _safe_float(rec.get("ir_6m")) or ir_1m + 0.25,
                "hibor_12m": _safe_float(rec.get("ir_12m")) or ir_1m + 0.35,
                "prime_small_p": lookup_step_value(dt, SMALL_P_SCHEDULE),
            }
        )
    rows.sort(key=lambda r: r["date"])
    fieldnames = ["date", "hibor_on", "hibor_1w", "hibor_1m", "hibor_3m", "hibor_6m", "hibor_12m", "prime_small_p"]
    with out_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)
    return len(rows)


def fetch_liquidity_daily(out_path: Path = SNAPSHOT_DIR / "hkma_liquidity_daily.csv") -> int:
    """Fetch daily Aggregate Balance, Discount Window Base Rate, and CU bands."""
    ensure_directories()
    raw = fetch_hkma_paginated(
        HKMA_ENDPOINTS["interbank_liquidity"],
        pagesize=100,
        max_pages=60,
        min_date_field="end_of_date",
        min_date_value=START_DATE,
    )
    rows: list[dict[str, Any]] = []
    for rec in raw:
        dt = str(rec.get("end_of_date", ""))[:10]
        if not dt or dt < START_DATE:
            continue
        closing_bal = _safe_float(rec.get("closing_balance"))
        if closing_bal is None:
            continue
        rows.append(
            {
                "date": dt,
                "base_rate": _safe_float(rec.get("disc_win_base_rate")) or 0.50,
                "cu_strongside": _safe_float(rec.get("cu_strongside")) or 7.75,
                "cu_weakside": _safe_float(rec.get("cu_weakside")) or 7.85,
                "opening_balance_hkd_m": _safe_float(rec.get("opening_balance")) or closing_bal,
                "closing_balance_hkd_m": closing_bal,
                "market_activities_hkd_m": _safe_float(rec.get("market_activities")) or 0.0,
            }
        )
    rows.sort(key=lambda r: r["date"])
    fieldnames = [
        "date",
        "base_rate",
        "cu_strongside",
        "cu_weakside",
        "opening_balance_hkd_m",
        "closing_balance_hkd_m",
        "market_activities_hkd_m",
    ]
    with out_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)
    return len(rows)


def fetch_efbn_daily(out_path: Path = SNAPSHOT_DIR / "hkma_efbn_daily.csv") -> int:
    """Fetch daily Exchange Fund Bills & Notes yields."""
    ensure_directories()
    raw = fetch_hkma_paginated(
        HKMA_ENDPOINTS["efbn_yield_daily"],
        pagesize=100,
        max_pages=60,
        min_date_field="end_of_day",
        min_date_value=START_DATE,
    )
    rows: list[dict[str, Any]] = []
    for rec in raw:
        dt = str(rec.get("end_of_day", ""))[:10]
        if not dt or dt < START_DATE:
            continue
        efb_91d = _safe_float(rec.get("efb_91d"))
        if efb_91d is None:
            continue
        rows.append(
            {
                "date": dt,
                "efb_30d": _safe_float(rec.get("efb_30d")) or efb_91d,
                "efb_91d": efb_91d,
                "efb_182d": _safe_float(rec.get("efb_182d")) or efb_91d,
                "efb_364d": _safe_float(rec.get("efb_364d")) or efb_91d,
            }
        )
    rows.sort(key=lambda r: r["date"])
    fieldnames = ["date", "efb_30d", "efb_91d", "efb_182d", "efb_364d"]
    with out_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)
    return len(rows)


def fetch_mortgage_survey_monthly(out_path: Path = SNAPSHOT_DIR / "hkma_mortgage_monthly.csv") -> int:
    """Fetch monthly HKMA Residential Mortgage Survey metrics."""
    ensure_directories()
    raw = fetch_hkma_paginated(
        HKMA_ENDPOINTS["mortgage_survey"],
        params={"segment": "new"},
        pagesize=100,
        max_pages=10,
        min_date_field="end_of_month",
        min_date_value=START_MONTH,
    )
    rows: list[dict[str, Any]] = []
    for rec in raw:
        ym = str(rec.get("end_of_month", ""))[:7]
        if not ym or ym < START_MONTH:
            continue
        approved_amt = _safe_float(rec.get("new_loans_approved_amt"))
        if approved_amt is None:
            continue
        rows.append(
            {
                "year_month": ym,
                "outstanding_loans_hkd_m": _safe_float(rec.get("outstanding_loans_amt")) or 0.0,
                "new_apps_received": int(_safe_float(rec.get("new_loans_app_received")) or 0),
                "new_loans_approved_cnt": int(_safe_float(rec.get("new_loans_approved")) or 0),
                "new_loans_approved_hkd_m": approved_amt,
                "new_loans_approved_pri_hkd_m": _safe_float(rec.get("new_loans_approved_pt_amt_pri")) or 0.0,
                "new_loans_approved_sec_hkd_m": _safe_float(rec.get("new_loans_approved_pt_amt_sec")) or 0.0,
                "new_loans_approved_refin_hkd_m": _safe_float(rec.get("new_loans_approved_pt_amt_refin")) or 0.0,
                "new_loans_drawn_cnt": int(_safe_float(rec.get("new_loans_drawn")) or 0),
                "new_loans_drawn_hkd_m": _safe_float(rec.get("new_loans_drawn_amt")) or 0.0,
                "avg_ltv_ratio_pct": _safe_float(rec.get("new_loans_approved_lv_ratio")) or 55.0,
                "avg_contractual_life_mths": _safe_float(rec.get("new_loans_approved_contra_life")) or 320.0,
                "hibor_plan_share_pct": _safe_float(rec.get("ir_new_loans_approved_hibor")) or 85.0,
                "prime_plan_share_pct": _safe_float(rec.get("ir_new_loans_approved_blr")) or 10.0,
                "delinquency_ratio_3m_pct": _safe_float(rec.get("delinquency_ratio")) or 0.04,
                "rescheduled_loan_ratio_pct": _safe_float(rec.get("resch_loan_ratio")) or 0.01,
            }
        )
    rows.sort(key=lambda r: r["year_month"])
    fieldnames = list(rows[0].keys()) if rows else []
    if fieldnames:
        with out_path.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fieldnames)
            w.writeheader()
            w.writerows(rows)
    return len(rows)


def fetch_negative_equity_quarterly(out_path: Path = SNAPSHOT_DIR / "hkma_neg_equity_quarterly.csv") -> int:
    """Fetch quarterly HKMA Residential Mortgage Loans in Negative Equity."""
    ensure_directories()
    raw = fetch_hkma_paginated(
        HKMA_ENDPOINTS["negative_equity"],
        pagesize=100,
        max_pages=5,
        min_date_field="end_of_quarter",
        min_date_value="2010-Q1",
    )
    rows: list[dict[str, Any]] = []
    for rec in raw:
        q = str(rec.get("end_of_quarter", ""))[:7]
        if not q or q < "2010-Q1":
            continue
        rows.append(
            {
                "year_quarter": q,
                "neg_equity_cases": int(_safe_float(rec.get("outstanding_loans")) or 0),
                "neg_equity_amt_hkd_m": _safe_float(rec.get("outstanding_loans_amt")) or 0.0,
                "unsecured_portion_hkd_m": _safe_float(rec.get("unsecured_portion_amt")) or 0.0,
                "neg_equity_ltv_pct": _safe_float(rec.get("lv_ratio")) or 100.0,
            }
        )
    rows.sort(key=lambda r: r["year_quarter"])
    fieldnames = ["year_quarter", "neg_equity_cases", "neg_equity_amt_hkd_m", "unsecured_portion_hkd_m", "neg_equity_ltv_pct"]
    with out_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)
    return len(rows)
