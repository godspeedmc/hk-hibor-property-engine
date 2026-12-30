"""Zero-dependency stdlib unit & integration test suite verifying the full offline pipeline."""

from __future__ import annotations

import csv
import hashlib
import json
import sqlite3
import unittest
from pathlib import Path

from src.config import DOCS_DIR, MANIFEST_PATH, MODELS_DIR, PBI_EXPORT_DIR, SNAPSHOT_DIR, SQLITE_PATH
from src.exports.build_static_html import build_static_html
from src.i18n import TRANSLATIONS
from src.ingest.generate_demo_snapshots import generate_calibrated_snapshots
from src.models.run_models import run_all_models
from src.models.simulator import ScenarioInputs, load_simulator_context, simulate_scenario
from src.warehouse.sqlite_compat import build_sqlite_warehouse


class TestOfflineCorePipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not MANIFEST_PATH.exists():
            generate_calibrated_snapshots()
        cls.counts = build_sqlite_warehouse()
        cls.summary = run_all_models()
        cls.html_path = build_static_html()
        cls.sim_ctx = load_simulator_context()

    def test_manifest_and_checksums(self) -> None:
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        self.assertIn(manifest["data_mode"], ("calibrated_demo", "official_live", "hybrid_live"))
        self.assertGreaterEqual(len(manifest["files"]), 7)
        for fname, meta in manifest["files"].items():
            p = SNAPSHOT_DIR / fname
            self.assertTrue(p.exists(), f"Missing snapshot {fname}")
            h = hashlib.sha256(p.read_bytes()).hexdigest()
            self.assertEqual(h, meta["sha256"], f"Checksum mismatch on {fname}")

    def test_sql_warehouse_invariants(self) -> None:
        self.assertEqual(self.counts["dim_property_segment"], 15)
        self.assertGreaterEqual(self.counts["mart_monthly_transmission"], 190)
        self.assertEqual(
            self.counts["mart_segment_affordability"],
            self.counts["mart_monthly_transmission"] * 15,
        )

        con = sqlite3.connect(str(SQLITE_PATH))
        try:
            # 1. H-plan effective rate never exceeds H-plan cap
            viol = con.execute(
                "SELECT COUNT(*) FROM mart_daily_liquidity_rates WHERE effective_h_plan_rate > h_plan_cap_rate + 1e-6"
            ).fetchone()[0]
            self.assertEqual(viol, 0)

            # 2. Both cap-bound and cap-unbound days exist across 2010–2026
            cb_days = con.execute("SELECT SUM(is_cap_bound) FROM mart_daily_liquidity_rates").fetchone()[0]
            total_days = con.execute("SELECT COUNT(*) FROM mart_daily_liquidity_rates").fetchone()[0]
            self.assertGreater(cb_days, 200)
            self.assertLess(cb_days, total_days - 200)

            # 3. Dual affordability diverges when historical LTV != 70% (e.g. 2016 Class A 60% LTV vs 2021 80% MIP)
            diff_cnt = con.execute(
                "SELECT COUNT(*) FROM mart_segment_affordability "
                "WHERE ABS(pti_policy_adjusted_pct - pti_constant_policy_pct) > 1.0"
            ).fetchone()[0]
            self.assertGreater(diff_cnt, 500)
        finally:
            con.close()

    def test_var_and_adl_transmission_signs(self) -> None:
        var_data = json.loads((MODELS_DIR / "var_irf.json").read_text(encoding="utf-8"))
        adl_data = json.loads((MODELS_DIR / "adl_transmission.json").read_text(encoding="utf-8"))

        # +50bps HIBOR shock must reduce secondary volume and mortgage drawdowns over 6M
        sec_50 = var_data["peak_summary"]["hibor_plus_50bps__secondary_asp_volume"]
        drw_50 = var_data["peak_summary"]["hibor_plus_50bps__mortgage_drawdowns"]
        self.assertLess(sec_50["cum_6m_pct"], -3.0)
        self.assertLess(drw_50["cum_6m_pct"], -3.0)
        self.assertIn(sec_50["peak_lag_month"], (1, 2, 3, 4))

        # ADL secondary model fit and positive 撤辣 lift
        self.assertGreater(adl_data["secondary_asp_volume"]["r2"], 0.75)
        self.assertLess(adl_data["secondary_asp_volume"]["eff_rate_semi_elasticity_100bps_pct"], -5.0)
        self.assertGreater(adl_data["secondary_asp_volume"]["che_lat_long_run_lift_pct"], 5.0)

    def test_segment_elasticity_and_survival_properties(self) -> None:
        seg_data = json.loads((MODELS_DIR / "segment_elasticities.json").read_text(encoding="utf-8"))
        self.assertEqual(seg_data["n_segments"], 15)
        mass_el = seg_data["tier_summary"]["Mass Market (Class A/B)"]["avg_rate_elasticity_100bps_pct"]
        lux_el = seg_data["tier_summary"]["Luxury (Class D/E)"]["avg_rate_elasticity_100bps_pct"]
        # Mass market must be negatively rate-sensitive and more sensitive than luxury
        self.assertLess(mass_el, -1.5)
        self.assertLess(mass_el, lux_el)

        surv_data = json.loads((MODELS_DIR / "survival_credit_stress.json").read_text(encoding="utf-8"))
        for stype in ("cap_binding", "secondary_drought"):
            curve = surv_data["kaplan_meier"][stype]["curve"]
            self.assertEqual(curve[0]["survival"], 1.0)
            for i in range(1, len(curve)):
                self.assertLessEqual(curve[i]["survival"], curve[i - 1]["survival"] + 1e-9)
                self.assertGreaterEqual(curve[i]["survival"], 0.0)

        self.assertGreater(surv_data["delinquency_model"]["r2"], 0.75)
        self.assertGreater(surv_data["neg_equity_model"]["r2"], 0.75)

    def test_dual_persona_simulator_monotonicity(self) -> None:
        cut = simulate_scenario(
            ScenarioInputs(hibor_1m_delta_bps=-100.0, prime_delta_bps=-50.0, agg_balance_shock_hkd_b=40.0),
            ctx=self.sim_ctx,
        )
        hike = simulate_scenario(
            ScenarioInputs(hibor_1m_delta_bps=100.0, prime_delta_bps=50.0, agg_balance_shock_hkd_b=-30.0),
            ctx=self.sim_ctx,
        )
        # Rate cut vs hike monotonicity across both personas
        self.assertLess(cut["treasury_summary"]["end_effective_rate_pct"], hike["treasury_summary"]["end_effective_rate_pct"])
        self.assertGreater(cut["treasury_summary"]["cum_12m_approved_hkd_b"], hike["treasury_summary"]["cum_12m_approved_hkd_b"])
        self.assertLess(cut["treasury_summary"]["proj_delinquency_3m_pct"], hike["treasury_summary"]["proj_delinquency_3m_pct"])
        self.assertLess(cut["treasury_summary"]["proj_neg_equity_cases"], hike["treasury_summary"]["proj_neg_equity_cases"])
        self.assertGreater(cut["proptech_summary"]["cum_12m_sec_vol"], hike["proptech_summary"]["cum_12m_sec_vol"])
        self.assertGreater(cut["proptech_summary"]["end_rvd_price_index"], hike["proptech_summary"]["end_rvd_price_index"])

        # Policy lever monotonicity: 撤辣 active vs pre-撤辣 counterfactual
        che_lat_on = simulate_scenario(ScenarioInputs(hibor_1m_delta_bps=0.0, prime_delta_bps=0.0, stamp_duty_che_lat=True), ctx=self.sim_ctx)
        che_lat_off = simulate_scenario(ScenarioInputs(hibor_1m_delta_bps=0.0, prime_delta_bps=0.0, stamp_duty_che_lat=False), ctx=self.sim_ctx)
        self.assertGreater(che_lat_on["proptech_summary"]["cum_12m_sec_vol"], che_lat_off["proptech_summary"]["cum_12m_sec_vol"])

    def test_i18n_parity_powerbi_and_static_html(self) -> None:
        self.assertEqual(set(TRANSLATIONS["en"].keys()), set(TRANSLATIONS["zh"].keys()))
        for req_csv in (
            "dim_date.csv",
            "dim_property_segment.csv",
            "dim_policy_regime.csv",
            "fact_daily_liquidity_rates.csv",
            "fact_monthly_transmission.csv",
            "fact_segment_affordability.csv",
            "fact_regime_spells.csv",
            "fact_var_irf.csv",
            "fact_segment_elasticity.csv",
            "fact_credit_stress.csv",
        ):
            self.assertTrue((PBI_EXPORT_DIR / req_csv).exists(), f"Missing Power BI CSV: {req_csv}")

        html_text = self.html_path.read_text(encoding="utf-8")
        self.assertGreater(len(html_text), 50_000)
        self.assertNotIn("__DATA_JSON__", html_text)
        self.assertIn("繁體中文", html_text)
        self.assertIn("runSimulator", html_text)


if __name__ == "__main__":
    unittest.main()
