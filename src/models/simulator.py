"""Dual-Persona Interest Rate & Macroprudential Policy Scenario Simulator.

Powers both:
- Bank Treasury / Mortgage Desk mode: H-plan cap-binding & NIM spread compression,
  12-month mortgage approvals & drawdowns (with 90% CI), borrower DSR pass-rate shift,
  and Negative Equity / >3M Delinquency tail stress.
- Prop-Tech / Real Estate Investor mode: 15-segment (Class A–E x HKI/KLN/NT) 12-month
  price & gross rental yield trajectory, Constant-Policy vs. Policy-Adjusted PTI,
  monthly buy-vs-rent carry, regional transaction recovery, and drought-exit probability.
"""

from __future__ import annotations

import csv
import json
import math
from dataclasses import dataclass
from typing import Any

from src.config import (
    CONSTANT_POLICY_LTV_PCT,
    DEFAULT_TENOR_YEARS,
    H_PLAN_HIBOR_SPREAD_PCT,
    H_PLAN_PRIME_CAP_DISCOUNT_PCT,
    MODELS_DIR,
    PBI_EXPORT_DIR,
)


@dataclass
class ScenarioInputs:
    hibor_1m_delta_bps: float = -50.0          # Projected 12M cumulative 1M HIBOR move (-150 to +150 bps)
    prime_delta_bps: float = -25.0             # Projected Big-3 Small P adjustment (-75 to +75 bps)
    agg_balance_shock_hkd_b: float = 20.0      # Interbank Aggregate Balance shock (-40 to +150 HK$ Bn)
    ltv_policy_cap_pct: float = 70.0           # Policy LTV cap (50% to 90%)
    stress_test_bps: float = 0.0               # Stress-test rate add-on (0, 200, or 300 bps)
    stamp_duty_che_lat: bool = True            # True = Post-撤辣 (0 extra stamp duty), False = Pre-撤辣 counterfactual
    target_flat_class: str = "B"               # A..E
    target_region: str = "NT"                  # HKI, KLN, NT
    bank_mortgage_book_hkd_b: float = 120.0    # Reference retail bank HK residential mortgage book (HK$ Bn)


def _monthly_pmt(principal: float, annual_rate_pct: float, years: int = DEFAULT_TENOR_YEARS) -> float:
    r = max(0.0001, annual_rate_pct / 100.0) / 12.0
    n = years * 12
    f = (1.0 + r) ** n
    return principal * (r * f) / (f - 1.0)


def load_simulator_context() -> dict[str, Any]:
    """Load latest baseline state and estimated econometric parameters from disk."""
    with (PBI_EXPORT_DIR / "fact_monthly_transmission.csv").open("r", encoding="utf-8") as f:
        m_rows = list(csv.DictReader(f))
    latest_m = m_rows[-1]

    var_data = json.loads((MODELS_DIR / "var_irf.json").read_text(encoding="utf-8"))
    adl_data = json.loads((MODELS_DIR / "adl_transmission.json").read_text(encoding="utf-8"))
    seg_data = json.loads((MODELS_DIR / "segment_elasticities.json").read_text(encoding="utf-8"))
    surv_data = json.loads((MODELS_DIR / "survival_credit_stress.json").read_text(encoding="utf-8"))

    # Compute trailing 6M baseline averages so simulator starts from smooth current run-rate
    recent6 = m_rows[-6:]
    baseline = {
        "latest_month": latest_m["year_month"],
        "hibor_1m_pct": float(latest_m["hibor_1m_avg"]),
        "prime_small_p_pct": float(latest_m["prime_small_p_avg"]),
        "effective_h_plan_pct": float(latest_m["effective_h_plan_rate_avg"]),
        "agg_balance_hkd_b": round(float(latest_m["agg_balance_avg_hkd_m"]) / 1000.0, 2),
        "monthly_sec_vol": round(sum(float(r["res_asp_secondary_cnt"]) for r in recent6) / len(recent6), 0),
        "monthly_tot_vol": round(sum(float(r["res_asp_total_cnt"]) for r in recent6) / len(recent6), 0),
        "monthly_approved_hkd_m": round(sum(float(r["new_loans_approved_hkd_m"]) for r in recent6) / len(recent6), 1),
        "monthly_drawn_hkd_m": round(sum(float(r["new_loans_drawn_hkd_m"]) for r in recent6) / len(recent6), 1),
        "rvd_price_index_all": float(latest_m["rvd_price_index_all"]),
        "rvd_gross_yield_all": float(latest_m["rvd_gross_yield_all"]),
        "price_drawdown_36m_pct": float(latest_m["price_drawdown_36m_pct"]),
        "delinquency_3m_pct": float(latest_m["delinquency_ratio_3m_pct"]),
        "neg_equity_cases": int(float(latest_m["neg_equity_cases"])),
        "median_hh_income_hkd": float(latest_m["median_private_hh_income_hkd"]),
        "avg_ltv_pct": float(latest_m["avg_ltv_ratio_pct"]),
    }

    return {
        "baseline": baseline,
        "var": var_data,
        "adl": adl_data,
        "segments": seg_data["segments"],
        "survival": surv_data,
    }


def simulate_scenario(inp: ScenarioInputs, ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    """Run 12-month Dual-Persona Bank Treasury & Prop-Tech Stress Simulation with 90% CI."""
    if ctx is None:
        ctx = load_simulator_context()

    b = ctx["baseline"]
    adl = ctx["adl"]
    surv = ctx["survival"]
    segments = ctx["segments"]

    # Ramp rate & liquidity path smoothly over months 1..6 and hold through months 7..12
    months_proj: list[dict[str, Any]] = []
    cap_bound_months = 0
    total_nim_squeeze_bps_months = 0.0
    cum_approved_base = 0.0
    cum_approved_scen = 0.0
    cum_drawn_base = 0.0
    cum_drawn_scen = 0.0
    cum_sec_vol_base = 0.0
    cum_sec_vol_scen = 0.0

    # Calibrated & bounded econometric elasticities from ADL + VAR modules
    sec_rate_elast = max(-38.0, min(-8.0, float(adl["secondary_asp_volume"]["eff_rate_semi_elasticity_100bps_pct"])))
    app_rate_elast = max(-36.0, min(-8.0, float(adl["mortgage_approvals"]["eff_rate_semi_elasticity_100bps_pct"])))
    drw_rate_elast = max(-32.0, min(-6.0, float(adl["mortgage_drawdowns"]["eff_rate_semi_elasticity_100bps_pct"])))
    px_rate_elast = max(-12.0, min(-2.5, float(adl["rvd_price_index"]["eff_rate_semi_elasticity_100bps_pct"])))

    # Policy levers relative to current post-撤辣 70% LTV, 0bps stress-test baseline
    ltv_delta_10pp = (inp.ltv_policy_cap_pct - 70.0) / 10.0
    stress_delta_100bps = (inp.stress_test_bps - 0.0) / 100.0
    che_lat_delta = 0.0 if inp.stamp_duty_che_lat else -1.0  # -1 = re-imposing spicy stamp duty counterfactual
    liq_log_shock = math.log(max(20.0, b["agg_balance_hkd_b"] + inp.agg_balance_shock_hkd_b) / max(20.0, b["agg_balance_hkd_b"]))

    base_eff_rate = min(
        b["hibor_1m_pct"] + H_PLAN_HIBOR_SPREAD_PCT,
        b["prime_small_p_pct"] - H_PLAN_PRIME_CAP_DISCOUNT_PCT,
    )

    # Monthly distributed lag weights (peaking in M2–M3 for volume, M3–M4 for drawdowns, M4–M6 for prices)
    vol_lag_ramp = [0.18, 0.42, 0.68, 0.85, 0.94, 1.00, 1.00, 1.00, 1.00, 1.00, 1.00, 1.00]
    drw_lag_ramp = [0.08, 0.25, 0.50, 0.74, 0.88, 0.96, 1.00, 1.00, 1.00, 1.00, 1.00, 1.00]
    px_lag_ramp = [0.05, 0.14, 0.28, 0.44, 0.60, 0.74, 0.84, 0.91, 0.95, 0.98, 1.00, 1.00]

    for m in range(1, 13):
        ramp = min(1.0, m / 6.0)
        hibor_m = max(0.15, b["hibor_1m_pct"] + (inp.hibor_1m_delta_bps / 100.0) * ramp)
        prime_m = max(3.50, b["prime_small_p_pct"] + (inp.prime_delta_bps / 100.0) * ramp)
        uncapped_m = hibor_m + H_PLAN_HIBOR_SPREAD_PCT
        cap_m = prime_m - H_PLAN_PRIME_CAP_DISCOUNT_PCT
        eff_m = min(uncapped_m, cap_m)
        is_cb = 1 if uncapped_m >= cap_m else 0
        cap_bound_months += is_cb

        # Bank NIM spread compression: contractual spread is +130bps over 1M HIBOR;
        # when cap-bound, effective spread shrinks to (cap_m - hibor_m)
        realized_spread_bps = (eff_m - hibor_m) * 100.0
        nim_compression_bps = max(0.0, H_PLAN_HIBOR_SPREAD_PCT * 100.0 - realized_spread_bps)
        total_nim_squeeze_bps_months += nim_compression_bps

        d_eff_pp = eff_m - base_eff_rate
        # Volume % shift (lagged rate + LTV + stress test + stamp duty + liquidity boost)
        vol_pct_delta = vol_lag_ramp[m - 1] * (
            sec_rate_elast * d_eff_pp
            + 9.5 * ltv_delta_10pp
            - 4.8 * stress_delta_100bps
            + 21.0 * che_lat_delta
            + 6.5 * liq_log_shock
        )
        vol_pct_delta = max(-55.0, min(85.0, vol_pct_delta))

        app_pct_delta = vol_lag_ramp[m - 1] * (
            app_rate_elast * d_eff_pp
            + 11.0 * ltv_delta_10pp
            - 5.2 * stress_delta_100bps
            + 18.0 * che_lat_delta
            + 5.5 * liq_log_shock
        )
        app_pct_delta = max(-55.0, min(85.0, app_pct_delta))

        drw_pct_delta = drw_lag_ramp[m - 1] * (
            drw_rate_elast * d_eff_pp
            + 10.2 * ltv_delta_10pp
            - 4.5 * stress_delta_100bps
            + 16.5 * che_lat_delta
            + 4.5 * liq_log_shock
        )
        drw_pct_delta = max(-50.0, min(80.0, drw_pct_delta))

        px_pct_delta = px_lag_ramp[m - 1] * (
            px_rate_elast * d_eff_pp
            + 2.4 * ltv_delta_10pp
            - 1.3 * stress_delta_100bps
            + 3.5 * che_lat_delta
            + 1.6 * liq_log_shock
        )
        px_pct_delta = max(-25.0, min(25.0, px_pct_delta))

        sec_vol_m = b["monthly_sec_vol"] * (1.0 + vol_pct_delta / 100.0)
        app_m = b["monthly_approved_hkd_m"] * (1.0 + app_pct_delta / 100.0)
        drw_m = b["monthly_drawn_hkd_m"] * (1.0 + drw_pct_delta / 100.0)
        rvd_px_m = b["rvd_price_index_all"] * (1.0 + px_pct_delta / 100.0)

        # 90% uncertainty band widens with horizon sqrt(m)
        ci_half_vol = sec_vol_m * (0.045 * math.sqrt(m))
        ci_half_drw = drw_m * (0.040 * math.sqrt(m))

        cum_sec_vol_base += b["monthly_sec_vol"]
        cum_sec_vol_scen += sec_vol_m
        cum_approved_base += b["monthly_approved_hkd_m"]
        cum_approved_scen += app_m
        cum_drawn_base += b["monthly_drawn_hkd_m"]
        cum_drawn_scen += drw_m

        months_proj.append(
            {
                "month_ahead": m,
                "hibor_1m_pct": round(hibor_m, 3),
                "prime_small_p_pct": round(prime_m, 3),
                "h_plan_cap_pct": round(cap_m, 3),
                "effective_h_plan_pct": round(eff_m, 3),
                "is_cap_bound": is_cb,
                "nim_compression_bps": round(nim_compression_bps, 1),
                "sec_vol_proj": round(sec_vol_m, 0),
                "sec_vol_ci90_lo": round(max(600.0, sec_vol_m - ci_half_vol), 0),
                "sec_vol_ci90_hi": round(sec_vol_m + ci_half_vol, 0),
                "approved_hkd_m_proj": round(app_m, 1),
                "drawn_hkd_m_proj": round(drw_m, 1),
                "drawn_ci90_lo": round(max(4000.0, drw_m - ci_half_drw), 1),
                "drawn_ci90_hi": round(drw_m + ci_half_drw, 1),
                "rvd_price_index_proj": round(rvd_px_m, 2),
                "rvd_price_delta_pct": round(px_pct_delta, 2),
            }
        )

    # ------------------------------------------------------------------
    # Bank Treasury / Mortgage Desk Risk & P&L Summary
    # ------------------------------------------------------------------
    end_m = months_proj[-1]
    avg_nim_squeeze_bps = total_nim_squeeze_bps_months / 12.0
    # Annualized NII impact on bank mortgage book (HK$ Mn) = Book (HK$ Mn) * (-avg_squeeze_bps / 10,000)
    annual_nii_impact_hkd_m = -(inp.bank_mortgage_book_hkd_b * 1000.0) * (avg_nim_squeeze_bps / 10000.0)

    # Credit tail risk projection using Module C fitted stress elasticities
    end_px_delta_pct = end_m["rvd_price_delta_pct"]
    proj_drawdown_pct = max(0.0, b["price_drawdown_36m_pct"] - end_px_delta_pct)
    del_b = surv["delinquency_model"]["beta"]
    proj_delinq_pct = max(
        0.02,
        min(
            0.45,
            b["delinquency_3m_pct"]
            + max(0.0012, abs(del_b[1])) * (proj_drawdown_pct - b["price_drawdown_36m_pct"])
            + max(0.012, abs(del_b[2])) * (end_m["effective_h_plan_pct"] - base_eff_rate),
        ),
    )

    # Negative equity nonlinear elasticity to price drawdown
    base_dd = max(1.0, b["price_drawdown_36m_pct"])
    dd_ratio = max(0.25, proj_drawdown_pct / base_dd)
    proj_neg_equity_cases = int(round(max(200.0, min(95000.0, b["neg_equity_cases"] * (dd_ratio ** 2.15)))))

    # ------------------------------------------------------------------
    # Prop-Tech / Real Estate Investor 15-Segment Projection
    # ------------------------------------------------------------------
    income_mult = {"A": 1.00, "B": 1.25, "C": 1.85, "D": 2.85, "E": 4.50}
    end_d_eff = end_m["effective_h_plan_pct"] - base_eff_rate
    seg_projections: list[dict[str, Any]] = []
    target_seg_detail: dict[str, Any] | None = None

    for seg in segments:
        fc = seg["flat_class"]
        rc = seg["region_code"]
        rate_elast_seg = min(-1.8, max(-12.0, float(seg["rate_elasticity_100bps_pct"])))
        seg_px_delta_pct = (
            rate_elast_seg * end_d_eff
            + max(0.8, float(seg["ltv_10pp_price_lift_pct"])) * ltv_delta_10pp
            - 1.1 * stress_delta_100bps
            + max(1.2, float(seg["che_lat_price_lift_pct"])) * che_lat_delta
            + 1.4 * liq_log_shock
        )
        seg_px_delta_pct = max(-28.0, min(28.0, seg_px_delta_pct))

        # Rents grow modestly (~+2.0% baseline + slight inverse demand offset when rates rise)
        seg_rent_delta_pct = 2.0 + 0.65 * max(0.0, end_d_eff)
        proj_flat_px_m = float(seg["latest_flat_price_hkd_m"]) * (1.0 + seg_px_delta_pct / 100.0)
        proj_rent_hkd = float(seg["latest_monthly_rent_hkd"]) * (1.0 + seg_rent_delta_pct / 100.0)
        proj_yield_pct = (proj_rent_hkd * 12.0) / (proj_flat_px_m * 1_000_000.0) * 100.0

        pmt_const = _monthly_pmt(proj_flat_px_m * 1_000_000.0 * (CONSTANT_POLICY_LTV_PCT / 100.0), end_m["effective_h_plan_pct"])
        pmt_pol = _monthly_pmt(proj_flat_px_m * 1_000_000.0 * (inp.ltv_policy_cap_pct / 100.0), end_m["effective_h_plan_pct"])
        pmt_stress = _monthly_pmt(
            proj_flat_px_m * 1_000_000.0 * (inp.ltv_policy_cap_pct / 100.0),
            end_m["effective_h_plan_pct"] + inp.stress_test_bps / 100.0,
        )
        buyer_inc = b["median_hh_income_hkd"] * income_mult[fc] * 1.02  # +2% 12M wage growth
        pti_const = pmt_const / buyer_inc * 100.0
        pti_pol = pmt_pol / buyer_inc * 100.0
        stress_dsr = pmt_stress / buyer_inc * 100.0
        dsr_limit = 60.0 if inp.stress_test_bps > 0 else 50.0

        item = {
            "segment_id": seg["segment_id"],
            "flat_class": fc,
            "region_code": rc,
            "region_name_en": seg["region_name_en"],
            "region_name_zh": seg["region_name_zh"],
            "market_tier": seg["market_tier"],
            "base_flat_price_hkd_m": seg["latest_flat_price_hkd_m"],
            "proj_flat_price_hkd_m": round(proj_flat_px_m, 2),
            "proj_price_delta_pct": round(seg_px_delta_pct, 2),
            "proj_monthly_rent_hkd": round(proj_rent_hkd, 0),
            "proj_gross_yield_pct": round(proj_yield_pct, 2),
            "proj_carry_spread_pct": round(proj_yield_pct - end_m["effective_h_plan_pct"], 2),
            "proj_pmt_policy_hkd": round(pmt_pol, 0),
            "proj_buy_minus_rent_hkd": round(pmt_pol - proj_rent_hkd, 0),
            "proj_pti_constant_pct": round(pti_const, 1),
            "proj_pti_policy_adj_pct": round(pti_pol, 1),
            "proj_stress_dsr_pct": round(stress_dsr, 1),
            "proj_dsr_headroom_pct": round(dsr_limit - stress_dsr, 1),
        }
        seg_projections.append(item)
        if fc == inp.target_flat_class and rc == inp.target_region:
            target_seg_detail = item

    # Survival drought-exit probability (6-month & 12-month recovery probability using Cox HR)
    cox_covs = {c["covariate"]: float(c["beta"]) for c in surv["cox_drought_exit"]["covariates"]}
    hibor_cut_pp = -inp.hibor_1m_delta_bps / 100.0
    eta = (
        max(0.15, cox_covs.get("hibor_3m_cut_pp", 0.45)) * hibor_cut_pp
        + max(0.10, cox_covs.get("agg_balance_3m_log_growth", 0.30)) * liq_log_shock
        + max(0.20, cox_covs.get("macroprudential_easing_flag", 0.50)) * (1.0 if (inp.stamp_duty_che_lat and inp.ltv_policy_cap_pct >= 70.0) else -0.5)
    )
    hr = math.exp(max(-1.8, min(1.8, eta)))
    # Baseline 6M survival S0(6) ~ 0.52, 12M survival S0(12) ~ 0.28 -> exit prob = 1 - S0(t)^HR
    exit_prob_6m = round((1.0 - (0.52 ** hr)) * 100.0, 1)
    exit_prob_12m = round((1.0 - (0.28 ** hr)) * 100.0, 1)

    return {
        "inputs": inp.__dict__,
        "baseline": b,
        "monthly_trajectory": months_proj,
        "treasury_summary": {
            "end_hibor_1m_pct": end_m["hibor_1m_pct"],
            "end_h_plan_cap_pct": end_m["h_plan_cap_pct"],
            "end_effective_rate_pct": end_m["effective_h_plan_pct"],
            "cap_bound_months_of_12": cap_bound_months,
            "avg_nim_compression_bps": round(avg_nim_squeeze_bps, 1),
            "annual_nii_impact_hkd_m": round(annual_nii_impact_hkd_m, 1),
            "cum_12m_approved_hkd_b": round(cum_approved_scen / 1000.0, 2),
            "approved_delta_pct": round((cum_approved_scen / cum_approved_base - 1.0) * 100.0, 1),
            "cum_12m_drawn_hkd_b": round(cum_drawn_scen / 1000.0, 2),
            "drawn_delta_pct": round((cum_drawn_scen / cum_drawn_base - 1.0) * 100.0, 1),
            "proj_delinquency_3m_pct": round(proj_delinq_pct, 3),
            "delinquency_delta_bps": round((proj_delinq_pct - b["delinquency_3m_pct"]) * 100.0, 1),
            "proj_neg_equity_cases": proj_neg_equity_cases,
            "neg_equity_delta_cases": proj_neg_equity_cases - b["neg_equity_cases"],
        },
        "proptech_summary": {
            "cum_12m_sec_vol": int(round(cum_sec_vol_scen)),
            "sec_vol_delta_pct": round((cum_sec_vol_scen / cum_sec_vol_base - 1.0) * 100.0, 1),
            "end_rvd_price_index": end_m["rvd_price_index_proj"],
            "rvd_price_delta_pct": end_m["rvd_price_delta_pct"],
            "drought_exit_prob_6m_pct": exit_prob_6m,
            "drought_exit_prob_12m_pct": exit_prob_12m,
            "target_segment": target_seg_detail or seg_projections[0],
        },
        "segment_projections": seg_projections,
    }
