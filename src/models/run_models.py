"""Orchestrate all 3 econometric & survival modules, generate summary KPIs, and sync Power BI model tables."""

from __future__ import annotations

import json
import shutil
from typing import Any

from src.config import MODELS_DIR, PBI_EXPORT_DIR, ensure_directories
from src.models.segment_elasticity import run_segment_elasticity
from src.models.simulator import ScenarioInputs, simulate_scenario
from src.models.survival_and_stress import run_survival_and_stress
from src.models.var_and_adl import run_var_and_adl


def run_all_models() -> dict[str, Any]:
    """Execute VAR/ADL, Segment Elasticity Panel, Survival/Credit Stress, and flagship Scenario benchmarks."""
    ensure_directories()

    var_adl = run_var_and_adl()
    seg = run_segment_elasticity()
    surv = run_survival_and_stress()

    # Sync model CSV outputs to exports/powerbi/
    for src_name, dst_name in (
        ("var_irf.csv", "fact_var_irf.csv"),
        ("segment_elasticities.csv", "fact_segment_elasticity.csv"),
        ("credit_stress_history.csv", "fact_credit_stress.csv"),
    ):
        src_p = MODELS_DIR / src_name
        if src_p.exists():
            shutil.copy2(src_p, PBI_EXPORT_DIR / dst_name)

    # Pre-compute 3 flagship executive stress scenarios for README & instant UI presets
    presets = {
        "rate_cut_recovery": simulate_scenario(
            ScenarioInputs(
                hibor_1m_delta_bps=-75.0,
                prime_delta_bps=-25.0,
                agg_balance_shock_hkd_b=35.0,
                ltv_policy_cap_pct=70.0,
                stress_test_bps=0.0,
                stamp_duty_che_lat=True,
                target_flat_class="B",
                target_region="NT",
            )
        ),
        "fed_re_tightening_squeeze": simulate_scenario(
            ScenarioInputs(
                hibor_1m_delta_bps=100.0,
                prime_delta_bps=25.0,
                agg_balance_shock_hkd_b=-30.0,
                ltv_policy_cap_pct=70.0,
                stress_test_bps=0.0,
                stamp_duty_che_lat=True,
                target_flat_class="B",
                target_region="NT",
            )
        ),
        "pre_che_lat_counterfactual": simulate_scenario(
            ScenarioInputs(
                hibor_1m_delta_bps=0.0,
                prime_delta_bps=0.0,
                agg_balance_shock_hkd_b=0.0,
                ltv_policy_cap_pct=60.0,
                stress_test_bps=200.0,
                stamp_duty_che_lat=False,
                target_flat_class="B",
                target_region="NT",
            )
        ),
    }

    summary = {
        "var_peak_summary": var_adl["var"]["peak_summary"],
        "adl_secondary": {
            "r2": var_adl["adl"]["secondary_asp_volume"]["r2"],
            "peak_lag_months": var_adl["adl"]["secondary_asp_volume"]["peak_transmission_lag_months"],
            "eff_rate_semi_elast_100bps_pct": var_adl["adl"]["secondary_asp_volume"]["eff_rate_semi_elasticity_100bps_pct"],
            "che_lat_long_run_lift_pct": var_adl["adl"]["secondary_asp_volume"]["che_lat_long_run_lift_pct"],
        },
        "tier_summary": seg["tier_summary"],
        "survival_medians": {
            "cap_binding_months": surv["kaplan_meier"]["cap_binding"]["median_duration"],
            "secondary_drought_months": surv["kaplan_meier"]["secondary_drought"]["median_duration"],
        },
        "credit_r2": {
            "delinquency_3m": surv["delinquency_model"]["r2"],
            "neg_equity_log": surv["neg_equity_model"]["r2"],
        },
        "flagship_scenarios": {
            k: {
                "treasury": v["treasury_summary"],
                "proptech": {
                    "sec_vol_delta_pct": v["proptech_summary"]["sec_vol_delta_pct"],
                    "rvd_price_delta_pct": v["proptech_summary"]["rvd_price_delta_pct"],
                    "drought_exit_prob_12m_pct": v["proptech_summary"]["drought_exit_prob_12m_pct"],
                },
            }
            for k, v in presets.items()
        },
    }
    (MODELS_DIR / "summary_kpis.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    s = run_all_models()
    print(json.dumps(s, indent=2))
