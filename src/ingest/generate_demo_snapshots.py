"""Generate historically calibrated 2010–2026 HKMA, RVD & Land Registry snapshots for offline reproducibility.

Every macro trajectory is anchored to real Hong Kong monetary & housing milestones:
- 2010–2015: Post-GFC ZIRP, Aggregate Balance HK$150B–390B, SSD/BSD/DSD cooling measures (辣招)
- 2018–2019: Weak-side CU drains to HK$54B, Small P +12.5bps hike, Lam Plan MIP easing
- 2020–2021: Strong-side CU inflows push Aggregate Balance to HK$457B; RVD Price Index peaks at 398.1 (Sep 2021)
- 2022–2023: Rapid Fed/HIBOR surge (1M HIBOR -> 5.4%), Aggregate Balance drained to HK$45B,
             H-plan cap lock-in (Small P - 1.75%), secondary volumes contract sharply
- Feb 28, 2024: Full withdrawal of cooling measures (撤辣) + stress-test suspension -> sharp volume bounce
- Oct 2024–Nov 2026: Uniform 70% LTV + Fed/Prime cuts (Small P 5.875% -> 5.00%), rising rents,
                     negative equity peaks ~40k in 2024 before moderating as prices stabilize
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import random
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from src.config import (
    END_DATE,
    FLAT_CLASSES,
    H_PLAN_HIBOR_SPREAD_PCT,
    H_PLAN_PRIME_CAP_DISCOUNT_PCT,
    MANIFEST_PATH,
    REGIONS,
    SNAPSHOT_DIR,
    START_DATE,
    ensure_directories,
)
from src.ingest.policy_registry import (
    SMALL_P_SCHEDULE,
    build_reference_files,
    iter_months,
    lookup_base_rate,
    lookup_policy_state,
    lookup_step_value,
)


def _iter_business_days(start_iso: str = START_DATE, end_iso: str = END_DATE) -> list[date]:
    d = date.fromisoformat(start_iso)
    end_d = date.fromisoformat(end_iso)
    days: list[date] = []
    while d <= end_d:
        if d.weekday() < 5:  # Mon–Fri business days
            days.append(d)
        d += timedelta(days=1)
    return days


def _interp_knots(x: float, knots: list[tuple[float, float]]) -> float:
    """Piecewise linear interpolation over (year_float, value) anchor knots."""
    if x <= knots[0][0]:
        return knots[0][1]
    if x >= knots[-1][0]:
        return knots[-1][1]
    for i in range(len(knots) - 1):
        x0, y0 = knots[i]
        x1, y1 = knots[i + 1]
        if x0 <= x <= x1:
            t = (x - x0) / max(1e-9, x1 - x0)
            return y0 + t * (y1 - y0)
    return knots[-1][1]


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def generate_calibrated_snapshots(seed: int = 202604) -> dict[str, Any]:
    """Build deterministic, economically calibrated 2010–2026 CSV snapshots + manifest.json."""
    ensure_directories()
    build_reference_files()
    rng = random.Random(seed)

    # ------------------------------------------------------------------
    # 1. Daily HKMA Interbank Liquidity, HIBOR Fixings, and EFBN Yields
    # ------------------------------------------------------------------
    # Aggregate Balance anchor trajectory (HK$ million)
    agg_bal_knots = [
        (2010.00, 264000.0),
        (2011.00, 149000.0),
        (2012.75, 149000.0),
        (2013.20, 255000.0),
        (2014.60, 239000.0),
        (2015.85, 391000.0),
        (2016.50, 260000.0),
        (2017.80, 180000.0),
        (2018.45, 109000.0),
        (2018.75, 76000.0),
        (2019.35, 54300.0),
        (2020.25, 54100.0),
        (2020.85, 457500.0),
        (2021.80, 395000.0),
        (2022.35, 337000.0),
        (2022.70, 125000.0),
        (2023.15, 77000.0),
        (2023.45, 44800.0),
        (2024.95, 44800.0),
        (2025.40, 173500.0),  # Mid-2025 strong-side CU equity inflow burst
        (2025.85, 86000.0),
        (2026.92, 68500.0),
    ]

    bdays = _iter_business_days()
    hibor_rows: list[dict[str, Any]] = []
    liq_rows: list[dict[str, Any]] = []
    efbn_rows: list[dict[str, Any]] = []

    prev_bal = agg_bal_knots[0][1]
    ar_hibor = 0.0
    ar_bal_noise = 0.0

    # Store monthly aggregations to drive coherent downstream property/mortgage dynamics
    monthly_hibor_acc: dict[str, list[float]] = {}
    monthly_eff_rate_acc: dict[str, list[float]] = {}
    monthly_cap_bound_acc: dict[str, list[int]] = {}
    monthly_bal_acc: dict[str, list[float]] = {}
    monthly_prime_acc: dict[str, list[float]] = {}

    for d in bdays:
        iso = d.isoformat()
        ym = iso[:7]
        yfrac = d.year + (d.timetuple().tm_yday - 1) / 365.25

        base_rate = lookup_base_rate(iso)
        prime_p = lookup_step_value(iso, SMALL_P_SCHEDULE)

        # Aggregate balance with smooth mean-reverting perturbations
        target_bal = _interp_knots(yfrac, agg_bal_knots)
        ar_bal_noise = 0.94 * ar_bal_noise + rng.gauss(0.0, target_bal * 0.008)
        closing_bal = max(38000.0, round(target_bal + ar_bal_noise, 1))
        market_act = round(closing_bal - prev_bal, 1)

        # Liquidity-dependent HIBOR discount below Base Rate:
        # High Aggregate Balance (>HK$250B) compresses HIBOR well below US rates;
        # Low Aggregate Balance (<HK$60B) pushes 1M HIBOR close to / near Base Rate.
        liq_ratio = max(0.0, min(1.0, (math.log(closing_bal) - math.log(44000.0)) / (math.log(450000.0) - math.log(440000.0 - 396000.0 + 44000.0))))
        liquidity_discount = 0.35 + 1.25 * liq_ratio
        # Quarter-end / half-year / year-end HKD funding squeeze (Mar/Jun/Sep/Dec)
        q_end_spike = 0.20 if (d.month in (3, 6, 9, 12) and d.day >= 22) else 0.0
        if d.month == 12 and d.day >= 18:
            q_end_spike += 0.14

        target_1m = max(0.08, base_rate - liquidity_discount + q_end_spike)
        # During 2023-H2 to 2024-Q3, thin HK$45B aggregate balance caused tight HIBOR (~4.5–5.4%)
        if "2023-05-01" <= iso <= "2024-08-31":
            target_1m = max(target_1m, base_rate - 0.85 + q_end_spike)
        elif "2025-05-01" <= iso <= "2025-09-30":
            # Mid-2025 HK$173B liquidity flush briefly compressed 1M HIBOR sharply below 2%
            target_1m = max(0.95, target_1m - 1.35)
        elif iso >= "2025-10-01":
            # 2025-Q4 to 2026 easing cycle: 1M HIBOR settles ~2.2–2.6% near H-plan cap kink (3.25% cap vs 1.30% spread -> 1.95% kink)
            target_1m = max(1.85, base_rate - 1.80 + q_end_spike)

        ar_hibor = 0.92 * ar_hibor + rng.gauss(0.0, 0.055)
        hibor_1m = round(max(0.06, min(6.20, target_1m + ar_hibor)), 4)
        hibor_on = round(max(0.03, hibor_1m - 0.28 + rng.gauss(0.0, 0.12) + q_end_spike * 0.8), 4)
        hibor_1w = round(max(0.05, hibor_1m - 0.10 + rng.gauss(0.0, 0.06) + q_end_spike * 0.4), 4)
        hibor_3m = round(max(0.12, hibor_1m + 0.18 + 0.12 * (1.0 - liq_ratio) + rng.gauss(0.0, 0.03)), 4)
        hibor_6m = round(max(0.18, hibor_3m + 0.12 + rng.gauss(0.0, 0.025)), 4)
        hibor_12m = round(max(0.25, hibor_6m + 0.14 + rng.gauss(0.0, 0.025)), 4)

        # EFBN yields track HIBOR with sovereign safety discount (-35 to -60 bps)
        efb_30d = round(max(0.04, hibor_1m - 0.42 + rng.gauss(0.0, 0.02)), 4)
        efb_91d = round(max(0.06, hibor_3m - 0.45 + rng.gauss(0.0, 0.02)), 4)
        efb_182d = round(max(0.08, hibor_6m - 0.42 + rng.gauss(0.0, 0.02)), 4)
        efb_364d = round(max(0.10, hibor_12m - 0.38 + rng.gauss(0.0, 0.02)), 4)

        hibor_rows.append(
            {
                "date": iso,
                "hibor_on": hibor_on,
                "hibor_1w": hibor_1w,
                "hibor_1m": hibor_1m,
                "hibor_3m": hibor_3m,
                "hibor_6m": hibor_6m,
                "hibor_12m": hibor_12m,
                "prime_small_p": prime_p,
            }
        )
        liq_rows.append(
            {
                "date": iso,
                "base_rate": base_rate,
                "cu_strongside": 7.7500,
                "cu_weakside": 7.8500,
                "opening_balance_hkd_m": prev_bal,
                "closing_balance_hkd_m": closing_bal,
                "market_activities_hkd_m": market_act,
            }
        )
        efbn_rows.append(
            {
                "date": iso,
                "efb_30d": efb_30d,
                "efb_91d": efb_91d,
                "efb_182d": efb_182d,
                "efb_364d": efb_364d,
            }
        )

        uncapped = hibor_1m + H_PLAN_HIBOR_SPREAD_PCT
        cap = prime_p - H_PLAN_PRIME_CAP_DISCOUNT_PCT
        eff_rate = min(uncapped, cap)

        monthly_hibor_acc.setdefault(ym, []).append(hibor_1m)
        monthly_eff_rate_acc.setdefault(ym, []).append(eff_rate)
        monthly_cap_bound_acc.setdefault(ym, []).append(1 if uncapped >= cap else 0)
        monthly_bal_acc.setdefault(ym, []).append(closing_bal)
        monthly_prime_acc.setdefault(ym, []).append(prime_p)

        prev_bal = closing_bal

    _write_csv(SNAPSHOT_DIR / "hkma_hibor_daily.csv", hibor_rows)
    _write_csv(SNAPSHOT_DIR / "hkma_liquidity_daily.csv", liq_rows)
    _write_csv(SNAPSHOT_DIR / "hkma_efbn_daily.csv", efbn_rows)

    # ------------------------------------------------------------------
    # 2. Monthly RVD Private Domestic Prices & Rents (15 Segments),
    #    Land Registry ASP Volumes & HKMA Residential Mortgage Survey
    # ------------------------------------------------------------------
    months = iter_months()
    n_m = len(months)

    m_hibor = [sum(monthly_hibor_acc[ym]) / len(monthly_hibor_acc[ym]) for ym in months]
    m_eff = [sum(monthly_eff_rate_acc[ym]) / len(monthly_eff_rate_acc[ym]) for ym in months]
    m_cap_share = [sum(monthly_cap_bound_acc[ym]) / len(monthly_cap_bound_acc[ym]) for ym in months]
    m_bal = [sum(monthly_bal_acc[ym]) / len(monthly_bal_acc[ym]) for ym in months]
    m_prime = [sum(monthly_prime_acc[ym]) / len(monthly_prime_acc[ym]) for ym in months]

    # Territory-wide RVD Private Domestic Price Index (1999=100) macro trend knots
    rvd_price_knots = [
        (2010.00, 141.0),
        (2011.50, 184.0),
        (2012.90, 224.0),
        (2014.00, 245.0),
        (2015.70, 306.0),
        (2016.25, 272.0),
        (2018.60, 394.0),
        (2019.45, 396.0),
        (2020.25, 376.0),
        (2021.70, 398.1),  # Historical peak Sep 2021
        (2022.95, 334.7),
        (2023.40, 353.0),  # Post-border reopening bounce
        (2024.10, 302.5),
        (2024.30, 309.0),  # Brief post-撤辣 stabilization
        (2025.20, 286.5),  # Cycle trough
        (2026.00, 298.0),
        (2026.92, 311.5),  # Gradual rate-cut recovery
    ]

    # Territory-wide RVD Rental Index (1999=100) macro trend knots
    rvd_rent_knots = [
        (2010.00, 113.0),
        (2012.50, 145.0),
        (2015.75, 177.0),
        (2018.70, 198.0),
        (2019.65, 200.1),
        (2020.40, 179.0),
        (2021.80, 183.5),
        (2022.95, 175.5),
        (2023.95, 186.5),
        (2024.95, 193.8),
        (2025.95, 199.5),
        (2026.92, 205.2),
    ]

    # Segment-specific price level (HK$/m² in 2010-01), rent level, rate sensitivity, and policy beta
    # Notice: Mass-market Class A/B in NT & KLN have higher rate & LTV/撤辣 sensitivity than Luxury D/E in HKI
    class_base_price_2010 = {"A": 62000.0, "B": 68500.0, "C": 84000.0, "D": 112000.0, "E": 148000.0}
    class_base_yield_2010 = {"A": 4.20, "B": 3.85, "C": 3.40, "D": 2.95, "E": 2.55}
    region_price_mult = {"HKI": 1.28, "KLN": 1.00, "NT": 0.78}
    region_rent_mult = {"HKI": 1.24, "KLN": 1.01, "NT": 0.80}

    # Rate sensitivity (additional log-price response to lagged effective rate changes)
    class_rate_beta = {"A": -0.028, "B": -0.025, "C": -0.019, "D": -0.013, "E": -0.009}
    region_rate_mult = {"NT": 1.18, "KLN": 1.02, "HKI": 0.82}

    # Policy sensitivity (extra lift from 撤辣 & LTV relaxation)
    class_policy_beta = {"A": 0.024, "B": 0.021, "C": 0.016, "D": 0.012, "E": 0.008}

    rvd_rows: list[dict[str, Any]] = []
    all_class_price_idx: list[float] = []
    all_class_rent_idx: list[float] = []

    # Track segment AR state for realistic persistence
    seg_ar: dict[tuple[str, str], float] = {(c, r): 0.0 for c in FLAT_CLASSES for r in REGIONS}
    seg_rent_ar: dict[tuple[str, str], float] = {(c, r): 0.0 for c in FLAT_CLASSES for r in REGIONS}

    # Precompute lagged rate changes
    d_hibor = [0.0 if i == 0 else m_hibor[i] - m_hibor[i - 1] for i in range(n_m)]
    d_eff = [0.0 if i == 0 else m_eff[i] - m_eff[i - 1] for i in range(n_m)]

    for i, ym in enumerate(months):
        y, m = map(int, ym.split("-"))
        yfrac = y + (m - 0.5) / 12.0
        pol = lookup_policy_state(ym)

        # Lagged rate shock impulse (months 2–5)
        rate_imp_price = (
            0.20 * (d_eff[i - 1] if i >= 1 else 0.0)
            + 0.30 * (d_eff[i - 2] if i >= 2 else 0.0)
            + 0.30 * (d_eff[i - 3] if i >= 3 else 0.0)
            + 0.20 * (d_eff[i - 4] if i >= 4 else 0.0)
        )
        # Cumulative rate deviation from 2.5% neutral H-plan
        rate_level_gap = m_eff[max(0, i - 2)] - 2.50

        base_p_idx = _interp_knots(yfrac, rvd_price_knots)
        base_r_idx = _interp_knots(yfrac, rvd_rent_knots)

        month_p_indices: list[float] = []
        month_r_indices: list[float] = []

        for cls_code in FLAT_CLASSES:
            for reg_code in REGIONS:
                key = (cls_code, reg_code)
                beta_r = class_rate_beta[cls_code] * region_rate_mult[reg_code]
                beta_pol = class_policy_beta[cls_code]

                # Slight structural divergence: mass market outperformed in 2012–2021, corrected sharper in 2022–2024
                mass_cycle_factor = 1.0
                if cls_code in ("A", "B"):
                    mass_cycle_factor += 0.045 * math.sin(max(0.0, (yfrac - 2010.0) / 16.0 * math.pi))
                elif cls_code in ("D", "E"):
                    mass_cycle_factor -= 0.040 * math.sin(max(0.0, (yfrac - 2010.0) / 16.0 * math.pi))

                # Policy lift after Feb 2024 撤辣 & LTV expansion
                che_lat_boost = beta_pol * (1.0 if int(pol["is_che_lat"]) == 1 else 0.0)
                seg_ar[key] = 0.80 * seg_ar[key] + beta_r * rate_imp_price * 2.2 + rng.gauss(0.0, 0.0065)
                seg_rent_ar[key] = 0.82 * seg_rent_ar[key] + rng.gauss(0.0, 0.0045)

                # Rate-level drag slightly stronger for high-leverage mass segments
                rate_level_mult = math.exp(beta_r * 0.65 * rate_level_gap + che_lat_boost + seg_ar[key])
                p_idx = round(base_p_idx * mass_cycle_factor * rate_level_mult, 2)

                # Rents are resilient and rise faster in KLN/NT Class A/B (student & talent inflows 2023–2026)
                talent_rent_lift = 1.035 if (yfrac >= 2023.5 and cls_code in ("A", "B") and reg_code in ("KLN", "NT")) else 1.0
                r_idx = round(base_r_idx * talent_rent_lift * math.exp(seg_rent_ar[key]), 2)

                # Convert index to HK$/m² anchored to 2010-01 base
                p_sqm = round(class_base_price_2010[cls_code] * region_price_mult[reg_code] * (p_idx / 141.0), 1)
                base_r_sqm_2010 = (
                    class_base_price_2010[cls_code]
                    * region_price_mult[reg_code]
                    * (class_base_yield_2010[cls_code] / 100.0)
                    / 12.0
                ) * (region_rent_mult[reg_code] / region_price_mult[reg_code])
                r_sqm = round(base_r_sqm_2010 * (r_idx / 113.0), 2)
                gross_yield = round((r_sqm * 12.0 / p_sqm) * 100.0, 3)

                rvd_rows.append(
                    {
                        "year_month": ym,
                        "flat_class": cls_code,
                        "region_code": reg_code,
                        "avg_price_hkd_sqm": p_sqm,
                        "avg_rent_hkd_sqm": r_sqm,
                        "price_index": p_idx,
                        "rental_index": r_idx,
                        "gross_rental_yield_pct": gross_yield,
                    }
                )
                month_p_indices.append(p_idx)
                month_r_indices.append(r_idx)

        all_class_price_idx.append(sum(month_p_indices) / len(month_p_indices))
        all_class_rent_idx.append(sum(month_r_indices) / len(month_r_indices))

    _write_csv(SNAPSHOT_DIR / "rvd_segment_monthly.csv", rvd_rows)

    # ------------------------------------------------------------------
    # 3. Land Registry Monthly ASP Volumes & HKMA Residential Mortgage Survey
    # ------------------------------------------------------------------
    landreg_rows: list[dict[str, Any]] = []
    mortgage_rows: list[dict[str, Any]] = []

    outstanding_loans_m = 685000.0  # HK$ Mn in early 2010 -> grows toward ~1.88T by 2026
    prev_log_sec = math.log(5800.0)
    prev_log_drawn = math.log(24000.0)
    prev_delinq = 0.03

    # Rolling 24M price peak tracker for negative equity & delinquency dynamics
    neg_eq_by_quarter: dict[str, list[dict[str, float]]] = {}

    for i, ym in enumerate(months):
        y, m = map(int, ym.split("-"))
        q = (m - 1) // 3 + 1
        yq = f"{y:04d}-Q{q}"
        pol = lookup_policy_state(ym)

        # Seasonal transaction pattern (CNY dip in Feb, spring rebound Apr-Jun, autumn bump Oct-Nov)
        seasonality = {
            1: -0.05, 2: -0.22, 3: 0.04, 4: 0.14, 5: 0.12, 6: 0.08,
            7: 0.02, 8: -0.02, 9: -0.01, 10: 0.06, 11: 0.05, 12: -0.06,
        }[m]

        # Structural regime baseline for secondary transactions:
        # Pre-DSD (2010–2012): ~6,500–9,500/mo; Post-DSD (2013–2021): ~3,800–5,200/mo;
        # 2022–2023 high-rate drought: ~2,200–3,200/mo; Post-撤辣 2024–2026: ~3,400–4,800/mo
        stamp_drag = -0.145 * float(pol["stamp_duty_intensity"])
        ltv_boost = 0.012 * (float(pol["ltv_cap_mass_pct"]) - 65.0)
        stress_drag = -0.00055 * float(pol["stress_test_bps"])
        covid_drag = -0.18 if (ym in ("2020-02", "2020-03", "2022-02", "2022-03", "2022-04")) else 0.0

        # Explicit 1–3 month HIBOR & Effective Rate transmission lags (incorporating Land Registry 1-month lag)
        h_lag1 = d_hibor[i - 1] if i >= 1 else 0.0
        h_lag2 = d_hibor[i - 2] if i >= 2 else 0.0
        h_lag3 = d_hibor[i - 3] if i >= 3 else 0.0
        eff_lag1 = d_eff[i - 1] if i >= 1 else 0.0
        eff_lag2 = d_eff[i - 2] if i >= 2 else 0.0

        # Stronger rate impact when H-plan is NOT cap-bound; muted but still present via sentiment/DSR when cap-bound
        cap_dampener = 0.55 if m_cap_share[max(0, i - 1)] >= 0.5 else 1.0
        rate_shock_sec = (
            -0.16 * h_lag1 * cap_dampener
            - 0.28 * h_lag2 * cap_dampener
            - 0.14 * h_lag3 * cap_dampener
            - 0.22 * eff_lag1
            - 0.26 * eff_lag2
        )
        # Level effect of high effective mortgage rate above 2.5%
        rate_level_drag = -0.175 * (m_eff[max(0, i - 1)] - 2.30)

        # Aggregate Balance liquidity shock (log change lagged 1-2 months)
        bal_chg_1 = math.log(m_bal[i - 1] / m_bal[i - 2]) if i >= 2 else 0.0
        liq_boost = 0.095 * bal_chg_1

        # Feb 28, 2024 撤辣 burst (hits Land Registry strongly in Apr–May 2024 due to 3–4 week registration lag!)
        che_lat_burst = 0.0
        if ym == "2024-03":
            che_lat_burst = 0.22
        elif ym == "2024-04":
            che_lat_burst = 0.58
        elif ym == "2024-05":
            che_lat_burst = 0.34
        elif ym >= "2024-06":
            che_lat_burst = 0.16

        target_log_sec = (
            8.78
            + stamp_drag
            + ltv_boost
            + stress_drag
            + covid_drag
            + rate_level_drag
            + rate_shock_sec
            + liq_boost
            + che_lat_burst
            + seasonality
        )
        log_sec = 0.42 * prev_log_sec + 0.58 * target_log_sec + rng.gauss(0.0, 0.095)
        prev_log_sec = log_sec
        sec_cnt = max(1250, int(round(math.exp(log_sec))))

        # Primary sales (developer launches — more lumpy, surged sharply post-撤辣)
        pri_ratio = 0.24 + (0.14 if ym >= "2024-03" else 0.0) + (0.06 if y >= 2016 else 0.0)
        pri_cnt = max(320, int(round(sec_cnt * pri_ratio * math.exp(rng.gauss(0.0, 0.22)))))
        tot_cnt = pri_cnt + sec_cnt

        # Authentic HK residential average ticket: ~HK$4.1M in 2010 -> ~HK$9.4M at 2021 peak -> ~HK$7.8M in 2026
        avg_ticket_hkd_m = 3.6 * (all_class_price_idx[i] / 141.0)
        consideration_m = round(tot_cnt * avg_ticket_hkd_m * rng.uniform(0.95, 1.05), 1)

        # Regional breakdown (HKI ~20%, KLN ~30%, NT ~50%; NT rises during LTV easing / mass-market booms)
        nt_share = min(0.56, max(0.42, 0.47 + 0.003 * (float(pol["ltv_cap_mass_pct"]) - 70.0) + rng.gauss(0.0, 0.012)))
        hki_share = min(0.25, max(0.16, 0.21 - 0.002 * (float(pol["ltv_cap_mass_pct"]) - 70.0) + rng.gauss(0.0, 0.008)))
        kln_share = 1.0 - nt_share - hki_share

        hki_cnt = int(round(tot_cnt * hki_share))
        kln_cnt = int(round(tot_cnt * kln_share))
        nt_cnt = max(1, tot_cnt - hki_cnt - kln_cnt)

        landreg_rows.append(
            {
                "year_month": ym,
                "res_asp_primary_cnt": pri_cnt,
                "res_asp_secondary_cnt": sec_cnt,
                "res_asp_total_cnt": tot_cnt,
                "res_consideration_hkd_m": consideration_m,
                "hki_asp_cnt": hki_cnt,
                "kln_asp_cnt": kln_cnt,
                "nt_asp_cnt": nt_cnt,
                "mortgage_reg_cnt": int(round(tot_cnt * rng.uniform(1.12, 1.32))),
            }
        )

        # --- HKMA Monthly Residential Mortgage Survey ---
        # Approvals track contemporaneous/1-month-prior market activity + refinancing surge when HIBOR falls
        avg_ltv = min(
            68.0,
            max(
                48.0,
                50.5
                + 0.36 * (float(pol["ltv_cap_mass_pct"]) - 60.0)
                + (3.5 if ym >= "2020-01" else 0.0)
                + rng.gauss(0.0, 0.9),
            ),
        )
        # Refinancing is strongly sensitive to falling HIBOR / bank cash rebates
        refin_share = max(0.09, min(0.32, 0.22 - 0.032 * (m_eff[i] - 2.2) + rng.gauss(0.0, 0.02)))
        # ~72% of HK transactions require bank mortgage financing (rest cash/developer-financed)
        bank_financed_ratio = 0.72
        pri_app_m = round(pri_cnt * avg_ticket_hkd_m * (avg_ltv / 100.0) * bank_financed_ratio * 0.85, 1)
        sec_app_m = round(sec_cnt * avg_ticket_hkd_m * (avg_ltv / 100.0) * bank_financed_ratio * 0.92, 1)
        purchase_app_m = pri_app_m + sec_app_m
        refin_app_m = round(purchase_app_m * (refin_share / (1.0 - refin_share)), 1)
        approved_amt_m = round(pri_app_m + sec_app_m + refin_app_m, 1)
        avg_loan_size_m = max(2.2, avg_ticket_hkd_m * (avg_ltv / 100.0))
        approved_cnt = max(1200, int(round(approved_amt_m / avg_loan_size_m)))
        apps_received = int(round(approved_cnt * rng.uniform(1.22, 1.38)))

        # Drawdowns lag approvals by 1–2 months (peak HIBOR transmission lag 2–4 months!)
        lag_app_1 = mortgage_rows[i - 1]["new_loans_approved_hkd_m"] if i >= 1 else approved_amt_m
        lag_app_2 = mortgage_rows[i - 2]["new_loans_approved_hkd_m"] if i >= 2 else approved_amt_m
        target_drawn_m = 0.22 * approved_amt_m + 0.48 * lag_app_1 + 0.24 * lag_app_2
        # Extra slight rate-shock drag on drawdown completion
        log_drawn = 0.25 * prev_log_drawn + 0.75 * math.log(max(5000.0, target_drawn_m)) - 0.06 * eff_lag2 + rng.gauss(0.0, 0.05)
        prev_log_drawn = log_drawn
        drawn_amt_m = round(math.exp(log_drawn), 1)
        drawn_cnt = max(1000, int(round(drawn_amt_m / avg_loan_size_m)))

        # Update outstanding mortgage book stock
        net_growth = max(-0.002, min(0.011, (drawn_amt_m - 17500.0) / max(outstanding_loans_m, 700000.0)))
        outstanding_loans_m = round(outstanding_loans_m * (1.0 + net_growth * 0.42 + 0.0038), 1)

        # H-plan share (~90%+ when HIBOR < Prime cap, dips slightly when cap-bound / P-plan promos appear)
        hibor_plan_share = round(
            max(68.0, min(97.5, 94.5 - 4.5 * m_cap_share[i] - (10.0 if y < 2013 else 0.0) + rng.gauss(0.0, 1.2))),
            1,
        )
        prime_plan_share = round(max(1.0, min(28.0, 98.0 - hibor_plan_share)), 1)

        # Price drawdown from trailing 60M (5-year) peak -> captures 2021-peak 80-90% MIP negative equity cohorts!
        peak_60m = max(all_class_price_idx[max(0, i - 60) : i + 1])
        drawdown_pct = max(0.0, (peak_60m - all_class_price_idx[i]) / peak_60m * 100.0)

        # >3M delinquency ratio: HK historical range 0.02% – 0.14%
        target_delinq = (
            0.024
            + 0.0026 * drawdown_pct
            + 0.0165 * max(0.0, m_eff[max(0, i - 3)] - 2.3)
            + 0.0005 * max(0.0, avg_ltv - 55.0)
        )
        delinq_3m = round(max(0.02, min(0.22, 0.78 * prev_delinq + 0.22 * target_delinq + rng.gauss(0.0, 0.003))), 3)
        prev_delinq = delinq_3m
        resch_ratio = round(max(0.00, delinq_3m * 0.18 + rng.gauss(0.0, 0.002)), 3)

        mortgage_rows.append(
            {
                "year_month": ym,
                "outstanding_loans_hkd_m": outstanding_loans_m,
                "new_apps_received": apps_received,
                "new_loans_approved_cnt": approved_cnt,
                "new_loans_approved_hkd_m": approved_amt_m,
                "new_loans_approved_pri_hkd_m": pri_app_m,
                "new_loans_approved_sec_hkd_m": sec_app_m,
                "new_loans_approved_refin_hkd_m": refin_app_m,
                "new_loans_drawn_cnt": drawn_cnt,
                "new_loans_drawn_hkd_m": drawn_amt_m,
                "avg_ltv_ratio_pct": round(avg_ltv, 2),
                "avg_contractual_life_mths": round(315.0 + 0.9 * (y - 2010) + rng.gauss(0.0, 1.5), 1),
                "hibor_plan_share_pct": hibor_plan_share,
                "prime_plan_share_pct": prime_plan_share,
                "delinquency_ratio_3m_pct": delinq_3m,
                "rescheduled_loan_ratio_pct": resch_ratio,
            }
        )

        # Accumulate quarterly negative equity driver (non-linear surge once 60M drawdown > 8% for 80–90% MIP cohorts!)
        high_ltv_exposure = 1.0 if y >= 2020 else 0.12
        if drawdown_pct > 7.5:
            ne_cases = int(round(high_ltv_exposure * (drawdown_pct - 7.0) ** 2.60 * 7.8))
        else:
            ne_cases = int(round(max(0.0, drawdown_pct * 8.0)))
        ne_cases = min(44000, max(0, ne_cases))
        ne_amt_m = round(ne_cases * 5.15, 1)
        unsec_m = round(ne_amt_m * min(0.14, max(0.02, drawdown_pct / 240.0)), 1)
        ne_ltv = round(100.0 + min(18.0, drawdown_pct * 0.42), 1) if ne_cases > 0 else 0.0
        neg_eq_by_quarter.setdefault(yq, []).append(
            {
                "neg_equity_cases": ne_cases,
                "neg_equity_amt_hkd_m": ne_amt_m,
                "unsecured_portion_hkd_m": unsec_m,
                "neg_equity_ltv_pct": ne_ltv,
            }
        )

    _write_csv(SNAPSHOT_DIR / "landreg_monthly.csv", landreg_rows)
    _write_csv(SNAPSHOT_DIR / "hkma_mortgage_monthly.csv", mortgage_rows)

    neg_eq_rows: list[dict[str, Any]] = []
    for yq in sorted(neg_eq_by_quarter.keys()):
        last_m = neg_eq_by_quarter[yq][-1]  # Quarter-end figure
        neg_eq_rows.append(
            {
                "year_quarter": yq,
                "neg_equity_cases": int(last_m["neg_equity_cases"]),
                "neg_equity_amt_hkd_m": round(last_m["neg_equity_amt_hkd_m"], 1),
                "unsecured_portion_hkd_m": round(last_m["unsecured_portion_hkd_m"], 1),
                "neg_equity_ltv_pct": round(last_m["neg_equity_ltv_pct"], 1),
            }
        )
    _write_csv(SNAPSHOT_DIR / "hkma_neg_equity_quarterly.csv", neg_eq_rows)

    # ------------------------------------------------------------------
    # 4. Write Transparent manifest.json Provenance Record
    # ------------------------------------------------------------------
    snapshot_files = [
        "hkma_hibor_daily.csv",
        "hkma_liquidity_daily.csv",
        "hkma_efbn_daily.csv",
        "hkma_mortgage_monthly.csv",
        "hkma_neg_equity_quarterly.csv",
        "rvd_segment_monthly.csv",
        "landreg_monthly.csv",
    ]
    files_meta: dict[str, Any] = {}
    for fname in snapshot_files:
        p = SNAPSHOT_DIR / fname
        with p.open("r", encoding="utf-8") as f:
            row_cnt = sum(1 for _ in f) - 1
        files_meta[fname] = {
            "source_mode": "calibrated_demo",
            "rows": row_cnt,
            "sha256": _sha256(p),
        }

    manifest = {
        "data_mode": "calibrated_demo",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "date_range": {"start": START_DATE, "end": END_DATE},
        "note": (
            "Historically calibrated 2010–2026 Hong Kong monetary, mortgage & property baseline. "
            "Run `make fetch-live` or trigger the GitHub Actions Live Refresh workflow to replace "
            "with live official HKMA Open API, RVD, and Land Registry (DATA.GOV.HK) feeds."
        ),
        "files": files_meta,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    m = generate_calibrated_snapshots()
    print(f"Generated calibrated snapshots ({m['data_mode']}):")
    for fname, meta in m["files"].items():
        print(f"  - {fname}: {meta['rows']} rows")
