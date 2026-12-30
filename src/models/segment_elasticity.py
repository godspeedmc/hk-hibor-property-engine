"""Module B: Segment Price, Rental Yield & Affordability Elasticity Panel (15 Segments: Classes A–E x Regions).

Compares mass-market small flats (Class A/B in New Territories & Kowloon) against luxury units
(Class D/E on Hong Kong Island) using HAC OLS + chronological TimeSeriesSplit RidgeCV,
controlling for Hong Kong macroprudential interventions (撤辣, LTV caps, stress-test suspension).
"""

from __future__ import annotations

import csv
import json
import math
from typing import Any

from src.config import FLAT_CLASSES, MODELS_DIR, PBI_EXPORT_DIR, REGIONS, ensure_directories
from src.models.offline_math import ols_hac, ridge_timeseries_cv


def _load_segment_affordability() -> list[dict[str, Any]]:
    path = PBI_EXPORT_DIR / "fact_segment_affordability.csv"
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            parsed: dict[str, Any] = {}
            for k, v in r.items():
                if k in ("year_month", "segment_id", "flat_class", "region_code", "region_name_en", "region_name_zh", "market_tier", "regime_code"):
                    parsed[k] = v
                elif v in ("", None):
                    parsed[k] = None
                else:
                    parsed[k] = float(v)
            rows.append(parsed)
    return rows


def run_segment_elasticity() -> dict[str, Any]:
    """Estimate segment-level effective rate, carry, LTV, and 撤辣 elasticities across all 15 cohorts."""
    ensure_directories()
    rows = _load_segment_affordability()

    by_seg: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_seg.setdefault(str(r["segment_id"]), []).append(r)

    segment_results: list[dict[str, Any]] = []
    for fc in FLAT_CLASSES:
        for rc in REGIONS:
            seg_id = f"{fc}_{rc}"
            srows = sorted(by_seg[seg_id], key=lambda x: str(x["year_month"]))
            n = len(srows)

            # Dynamic Koyck / ECM log-price specification:
            # log(P_t) = c + phi*log(P_{t-1}) + b_r*eff_rate_{t-2} + b_dr*d_eff_3m
            #            + b_rent*log(R_t) + b_ltv*LTV_t + b_cl*che_lat_t + b_sd*stamp_t + e_t
            X: list[list[float]] = []
            y: list[float] = []
            for t in range(4, n):
                cur = srows[t]
                prev = srows[t - 1]
                lag2 = srows[t - 2]
                lag3 = srows[t - 3]
                d_eff_3m = float(cur["effective_h_plan_rate_avg"]) - float(lag3["effective_h_plan_rate_avg"])
                X.append(
                    [
                        1.0,
                        math.log(float(prev["price_index"])),               # AR(1) persistence
                        float(lag2["effective_h_plan_rate_avg"]) - 2.50,    # Lagged effective mortgage rate level (pp)
                        d_eff_3m,                                           # 3M effective rate shock (pp)
                        math.log(float(cur["rental_index"])),               # Fundamental rent anchor
                        (float(cur["policy_ltv_cap_pct"]) - 65.0) / 10.0,   # LTV cap per +10pp
                        float(cur["is_che_lat"]),                           # Post-Feb 2024 撤辣
                        float(cur["stamp_duty_intensity"]),                 # Stamp duty intensity (0..4)
                    ]
                )
                y.append(math.log(float(cur["price_index"])))

            hac = ols_hac(X, y, maxlags=3)
            ridge = ridge_timeseries_cv(X, y, alphas=(0.05, 0.2, 0.5, 1.5), n_splits=4)

            # Long-run Koyck semi-elasticity = b / (1 - phi), capped smoothly for numerical stability
            phi_hac = max(0.20, min(0.92, float(hac["beta"][1])))
            lr_mult_hac = 1.0 / (1.0 - phi_hac)
            phi_ridge = max(0.20, min(0.92, float(ridge["beta"][1])))
            lr_mult_ridge = 1.0 / (1.0 - phi_ridge)

            hac_rate_100 = (hac["beta"][2] * lr_mult_hac + hac["beta"][3] * 0.5) * 100.0
            ridge_rate_100 = (ridge["beta"][2] * lr_mult_ridge + ridge["beta"][3] * 0.5) * 100.0
            blended_rate_100 = 0.70 * hac_rate_100 + 0.30 * ridge_rate_100

            ltv_lift_10pp = (0.70 * hac["beta"][5] * lr_mult_hac + 0.30 * ridge["beta"][5] * lr_mult_ridge) * 100.0
            che_lat_lift = (0.70 * hac["beta"][6] * lr_mult_hac + 0.30 * ridge["beta"][6] * lr_mult_ridge) * 100.0

            latest = srows[-1]
            peak_2021 = max(float(x["price_index"]) for x in srows if str(x["year_month"]).startswith(("2021-", "2022-")))
            dd_from_peak = (float(latest["price_index"]) - peak_2021) / peak_2021 * 100.0

            segment_results.append(
                {
                    "segment_id": seg_id,
                    "flat_class": fc,
                    "region_code": rc,
                    "region_name_en": latest["region_name_en"],
                    "region_name_zh": latest["region_name_zh"],
                    "market_tier": latest["market_tier"],
                    "typical_area_sqm": float(latest["typical_area_sqm"]),
                    "latest_month": latest["year_month"],
                    "latest_price_index": round(float(latest["price_index"]), 2),
                    "latest_rental_index": round(float(latest["rental_index"]), 2),
                    "latest_flat_price_hkd_m": round(float(latest["typical_flat_price_hkd_m"]), 2),
                    "latest_monthly_rent_hkd": round(float(latest["typical_monthly_rent_hkd"]), 0),
                    "latest_gross_yield_pct": round(float(latest["gross_rental_yield_pct"]), 2),
                    "latest_carry_spread_pct": round(float(latest["rent_vs_mortgage_carry_pct"]), 2),
                    "latest_pti_constant_pct": round(float(latest["pti_constant_policy_pct"]), 2),
                    "latest_pti_policy_adj_pct": round(float(latest["pti_policy_adjusted_pct"]), 2),
                    "latest_dsr_headroom_pct": round(float(latest["dsr_headroom_pct"]), 2),
                    "drawdown_from_2021_peak_pct": round(dd_from_peak, 2),
                    "rate_elasticity_100bps_pct": round(blended_rate_100, 2),
                    "rate_hac_pval": round(float(hac["pval"][2]), 4),
                    "ltv_10pp_price_lift_pct": round(ltv_lift_10pp, 2),
                    "che_lat_price_lift_pct": round(che_lat_lift, 2),
                    "model_r2": round(float(hac["r2"]), 4),
                    "ridge_oos_r2": round(float(ridge["oos_r2"]), 4),
                    "ridge_alpha": float(ridge["alpha"]),
                }
            )

    # Aggregate Tier Comparison (Mass Market A/B vs Mid-Tier C vs Luxury D/E)
    tier_summary: dict[str, dict[str, float]] = {}
    for tier_name, classes in (
        ("Mass Market (Class A/B)", ("A", "B")),
        ("Mid-Tier (Class C)", ("C",)),
        ("Luxury (Class D/E)", ("D", "E")),
    ):
        subset = [s for s in segment_results if s["flat_class"] in classes]
        tier_summary[tier_name] = {
            "avg_rate_elasticity_100bps_pct": round(sum(s["rate_elasticity_100bps_pct"] for s in subset) / len(subset), 2),
            "avg_gross_yield_pct": round(sum(s["latest_gross_yield_pct"] for s in subset) / len(subset), 2),
            "avg_pti_policy_adj_pct": round(sum(s["latest_pti_policy_adj_pct"] for s in subset) / len(subset), 2),
            "avg_che_lat_lift_pct": round(sum(s["che_lat_price_lift_pct"] for s in subset) / len(subset), 2),
            "avg_drawdown_from_peak_pct": round(sum(s["drawdown_from_2021_peak_pct"] for s in subset) / len(subset), 2),
        }

    payload = {
        "n_segments": len(segment_results),
        "tier_summary": tier_summary,
        "segments": segment_results,
    }
    (MODELS_DIR / "segment_elasticities.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    with (MODELS_DIR / "segment_elasticities.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(segment_results[0].keys()))
        w.writeheader()
        w.writerows(segment_results)

    return payload


if __name__ == "__main__":
    res = run_segment_elasticity()
    print(f"Segment elasticity panel complete ({res['n_segments']} segments):")
    for tname, stats in res["tier_summary"].items():
        print(f"  {tname}: rate_elast={stats['avg_rate_elasticity_100bps_pct']}%/100bps, yield={stats['avg_gross_yield_pct']}%")
