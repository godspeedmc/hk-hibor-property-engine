"""4-Tab Bilingual (EN / 繁體中文) Streamlit Executive BI & Dual-Persona Stress Simulator."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

from src.config import FLAT_CLASSES, MANIFEST_PATH, MODELS_DIR, PBI_EXPORT_DIR, REGIONS
from src.i18n import t
from src.models.simulator import ScenarioInputs, load_simulator_context, simulate_scenario

st.set_page_config(
    page_title="HK HIBOR, Liquidity & Property Sensitivity Engine",
    page_icon="🏦",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    .stApp { background-color: #0b1120; color: #e2e8f0; }
    [data-testid="stMetric"] {
        background: linear-gradient(145deg, #111c33, #0f172a);
        border: 1px solid #1e293b;
        border-radius: 10px;
        padding: 12px 16px;
    }
    .provenance-badge {
        display: inline-block;
        padding: 4px 12px;
        border-radius: 999px;
        font-size: 0.78rem;
        font-weight: 600;
        letter-spacing: 0.02em;
        margin-bottom: 10px;
    }
    .badge-demo { background: rgba(245, 158, 11, 0.16); color: #fbbf24; border: 1px solid rgba(245, 158, 11, 0.35); }
    .badge-live { background: rgba(16, 185, 129, 0.16); color: #34d399; border: 1px solid rgba(16, 185, 129, 0.35); }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_data
def load_all_data() -> dict:
    daily = pd.read_csv(PBI_EXPORT_DIR / "fact_daily_liquidity_rates.csv")
    monthly = pd.read_csv(PBI_EXPORT_DIR / "fact_monthly_transmission.csv")
    seg_aff = pd.read_csv(PBI_EXPORT_DIR / "fact_segment_affordability.csv")
    spells = pd.read_csv(PBI_EXPORT_DIR / "fact_regime_spells.csv")
    var_irf = json.loads((MODELS_DIR / "var_irf.json").read_text(encoding="utf-8"))
    adl = json.loads((MODELS_DIR / "adl_transmission.json").read_text(encoding="utf-8"))
    seg_el = json.loads((MODELS_DIR / "segment_elasticities.json").read_text(encoding="utf-8"))
    surv = json.loads((MODELS_DIR / "survival_credit_stress.json").read_text(encoding="utf-8"))
    credit_hist = pd.read_csv(MODELS_DIR / "credit_stress_history.csv")
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8")) if MANIFEST_PATH.exists() else {"data_mode": "calibrated_demo"}
    sim_ctx = load_simulator_context()
    return {
        "daily": daily,
        "monthly": monthly,
        "seg_aff": seg_aff,
        "spells": spells,
        "var_irf": var_irf,
        "adl": adl,
        "seg_el": seg_el,
        "surv": surv,
        "credit_hist": credit_hist,
        "manifest": manifest,
        "sim_ctx": sim_ctx,
    }


def main() -> None:
    data = load_all_data()
    daily: pd.DataFrame = data["daily"]
    monthly: pd.DataFrame = data["monthly"]
    seg_aff: pd.DataFrame = data["seg_aff"]
    var_irf: dict = data["var_irf"]
    adl: dict = data["adl"]
    seg_el: dict = data["seg_el"]
    surv: dict = data["surv"]
    credit_hist: pd.DataFrame = data["credit_hist"]
    manifest: dict = data["manifest"]

    with st.sidebar:
        lang_choice = st.radio("Language / 語言", ["English", "繁體中文"], horizontal=True)
        lang = "zh" if lang_choice == "繁體中文" else "en"
        st.divider()
        year_range = st.slider(
            "Historical Window / 歷史年份",
            int(monthly["year"].min()),
            int(monthly["year"].max()),
            (2014, int(monthly["year"].max())),
        )
        st.caption(f"Data Mode: `{manifest.get('data_mode', 'calibrated_demo')}`")
        st.caption(f"Coverage: `{monthly['year_month'].iloc[0]}` → `{monthly['year_month'].iloc[-1]}`")

    st.title(f"🏦 {t('app_title', lang)}")
    st.caption(t("app_subtitle", lang))

    mode = manifest.get("data_mode", "calibrated_demo")
    badge_cls = "badge-live" if mode == "official_live" else "badge-demo"
    badge_txt = t("badge_live" if mode == "official_live" else ("badge_hybrid" if mode == "hybrid_live" else "badge_demo"), lang)
    st.markdown(f'<div class="provenance-badge {badge_cls}">● {badge_txt}</div>', unsafe_allow_html=True)

    # Top-level KPI strip
    latest_m = monthly.iloc[-1]
    prev_m = monthly.iloc[-2]
    k1, k2, k3, k4, k5, k6 = st.columns(6)
    k1.metric(t("kpi_hibor_1m", lang), f"{latest_m['hibor_1m_avg']:.2f}%", f"{(latest_m['hibor_1m_avg'] - prev_m['hibor_1m_avg'])*100:+.0f} bps")
    k2.metric(t("kpi_eff_hplan", lang), f"{latest_m['effective_h_plan_rate_avg']:.2f}%", f"Cap {latest_m['h_plan_cap_avg']:.2f}%")
    k3.metric(t("kpi_agg_bal", lang), f"HK${latest_m['agg_balance_avg_hkd_m']/1000:.1f}B", f"{(latest_m['agg_balance_avg_hkd_m'] - prev_m['agg_balance_avg_hkd_m'])/1000:+.1f}B")
    k4.metric(t("kpi_rvd_price", lang), f"{latest_m['rvd_price_index_all']:.1f}", f"{latest_m['rvd_price_yoy_pct']:+.1f}% YoY")
    k5.metric(t("kpi_sec_vol", lang), f"{int(latest_m['res_asp_secondary_cnt']):,}", f"{latest_m['sec_vol_yoy_pct']:+.1f}% YoY")
    k6.metric(t("kpi_neg_eq", lang), f"{int(latest_m['neg_equity_cases']):,}", f"Delinq {latest_m['delinquency_ratio_3m_pct']:.3f}%")

    tab1, tab2, tab3, tab4 = st.tabs(
        [
            t("tab_liquidity", lang),
            t("tab_transmission", lang),
            t("tab_segments", lang),
            t("tab_simulator", lang),
        ]
    )

    m_filt = monthly[(monthly["year"] >= year_range[0]) & (monthly["year"] <= year_range[1])]
    d_filt = daily[(daily["date"] >= f"{year_range[0]}-01-01") & (daily["date"] <= f"{year_range[1]}-12-31")]

    # ------------------------------------------------------------------
    # TAB 1: Liquidity & H-Plan Cap Monitor
    # ------------------------------------------------------------------
    with tab1:
        st.subheader(t("sec_term_structure", lang))
        fig1 = make_subplots(specs=[[{"secondary_y": True}]])
        fig1.add_trace(
            go.Bar(
                x=m_filt["year_month"],
                y=m_filt["agg_balance_avg_hkd_m"] / 1000.0,
                name="Aggregate Balance (HK$ Bn)",
                marker_color="rgba(56, 189, 248, 0.25)",
            ),
            secondary_y=True,
        )
        fig1.add_trace(
            go.Scatter(x=m_filt["year_month"], y=m_filt["hibor_1m_avg"], name="1M HIBOR (%)", line=dict(color="#38bdf8", width=2.4)),
            secondary_y=False,
        )
        fig1.add_trace(
            go.Scatter(x=m_filt["year_month"], y=m_filt["hibor_3m_avg"], name="3M HIBOR (%)", line=dict(color="#818cf8", width=1.6, dash="dot")),
            secondary_y=False,
        )
        fig1.add_trace(
            go.Scatter(x=m_filt["year_month"], y=m_filt["h_plan_cap_avg"], name="H-Plan Cap (Small P - 1.75%)", line=dict(color="#f59e0b", width=2.0, dash="dash")),
            secondary_y=False,
        )
        fig1.add_trace(
            go.Scatter(x=m_filt["year_month"], y=m_filt["effective_h_plan_rate_avg"], name="Effective H-Plan Rate (%)", line=dict(color="#10b981", width=2.6)),
            secondary_y=False,
        )
        fig1.update_layout(template="plotly_dark", height=430, margin=dict(l=20, r=20, t=30, b=20), legend=dict(orientation="h", y=1.12))
        fig1.update_yaxes(title_text="Interest Rate (%)", secondary_y=False)
        fig1.update_yaxes(title_text="Aggregate Balance (HK$ Bn)", secondary_y=True)
        st.plotly_chart(fig1, use_container_width=True)

        c1, c2 = st.columns(2)
        with c1:
            st.subheader(t("sec_hplan_math", lang))
            fig_cap = go.Figure()
            fig_cap.add_trace(
                go.Scatter(
                    x=m_filt["year_month"],
                    y=m_filt["cap_cushion_bps_avg"],
                    fill="tozeroy",
                    name="Cap Cushion (bps; <0 = Cap-Bound NIM Squeeze)",
                    line=dict(color="#f97316", width=2),
                )
            )
            fig_cap.add_hline(y=0, line_color="#ef4444", line_dash="dash")
            fig_cap.update_layout(template="plotly_dark", height=320, yaxis_title="bps", margin=dict(l=20, r=20, t=20, b=20))
            st.plotly_chart(fig_cap, use_container_width=True)

        with c2:
            st.subheader(t("sec_vol_shock", lang))
            d_sample = d_filt.iloc[::5]  # Weekly thinned for crisp visual rendering
            fig_vol = go.Figure()
            fig_vol.add_trace(go.Scatter(x=d_sample["date"], y=d_sample["hibor_1m_vol30"], name="30D Rolling HIBOR Vol", line=dict(color="#38bdf8", width=1.8)))
            fig_vol.add_trace(go.Scatter(x=d_sample["date"], y=d_sample["hibor_1m_vol90"], name="90D Rolling HIBOR Vol", line=dict(color="#a78bfa", width=2.2)))
            fig_vol.update_layout(template="plotly_dark", height=320, yaxis_title="Std Dev (pp)", margin=dict(l=20, r=20, t=20, b=20))
            st.plotly_chart(fig_vol, use_container_width=True)

    # ------------------------------------------------------------------
    # TAB 2: Rate Transmission & VAR / ADL
    # ------------------------------------------------------------------
    with tab2:
        st.subheader(t("sec_var_irf", lang))
        shock_sel = st.selectbox(
            "Select VAR Shock Impulse",
            ["hibor_plus_50bps", "hibor_plus_25bps", "agg_bal_minus_50b"],
            format_func=lambda s: {
                "hibor_plus_50bps": "+50bps 1M HIBOR Shock",
                "hibor_plus_25bps": "+25bps 1M HIBOR Shock",
                "agg_bal_minus_50b": "-HK$50B Aggregate Balance Drain",
            }[s],
        )
        irf_df = pd.DataFrame(var_irf["irf_records"])
        irf_sub = irf_df[irf_df["shock_id"] == shock_sel]

        cols_irf = st.columns(3)
        for idx, (t_key, title) in enumerate(
            [
                ("secondary_asp_volume", "Secondary ASP Volume (%)"),
                ("mortgage_drawdowns", "New Mortgage Drawdowns (%)"),
                ("rvd_price_index", "RVD Price Index (%)"),
            ]
        ):
            sub = irf_sub[irf_sub["target_key"] == t_key]
            fig_i = go.Figure()
            fig_i.add_trace(go.Scatter(x=sub["horizon_month"], y=sub["ci90_high_pct"], line=dict(width=0), showlegend=False))
            fig_i.add_trace(
                go.Scatter(
                    x=sub["horizon_month"],
                    y=sub["ci90_low_pct"],
                    fill="tonexty",
                    fillcolor="rgba(56, 189, 248, 0.18)",
                    line=dict(width=0),
                    name="90% CI",
                )
            )
            fig_i.add_trace(
                go.Scatter(
                    x=sub["horizon_month"],
                    y=sub["cum_response_pct"],
                    mode="lines+markers",
                    name="Cumulative IRF (%)",
                    line=dict(color="#38bdf8", width=2.5),
                )
            )
            fig_i.add_hline(y=0, line_color="#64748b", line_dash="dot")
            fig_i.update_layout(
                template="plotly_dark",
                title=title,
                height=310,
                xaxis_title="Months After Shock",
                yaxis_title="Cumulative %",
                margin=dict(l=10, r=10, t=40, b=20),
                showlegend=False,
            )
            cols_irf[idx].plotly_chart(fig_i, use_container_width=True)

        st.subheader(t("sec_adl_profile", lang))
        c_adl1, c_adl2 = st.columns([3, 2])
        with c_adl1:
            adl_rows = []
            for k, v in adl.items():
                adl_rows.append(
                    {
                        "Target Series": v["label"],
                        "Model R²": v["r2"],
                        "Peak Lag (Mo)": v["peak_transmission_lag_months"],
                        "Eff. Rate Semi-Elast (/+100bps)": f"{v['eff_rate_semi_elasticity_100bps_pct']:+.2f}%",
                        "撤辣 Long-Run Lift": f"{v['che_lat_long_run_lift_pct']:+.1f}%",
                        "+10pp LTV Lift": f"{v['ltv_10pp_long_run_lift_pct']:+.1f}%",
                    }
                )
            st.dataframe(pd.DataFrame(adl_rows), use_container_width=True, hide_index=True)
        with c_adl2:
            st.markdown("**Granger Causality Wald F-Tests**")
            st.dataframe(pd.DataFrame(var_irf["granger_causality"]), use_container_width=True, hide_index=True)

    # ------------------------------------------------------------------
    # TAB 3: Segment Affordability, Policy Shocks & Survival
    # ------------------------------------------------------------------
    with tab3:
        st.subheader(t("sec_seg_heatmap", lang))
        seg_df = pd.DataFrame(seg_el["segments"])
        heat_metric = st.selectbox(
            "Heatmap Metric",
            [
                ("rate_elasticity_100bps_pct", "Rate Sensitivity (% Price per +100bps)"),
                ("latest_gross_yield_pct", "Latest Gross Rental Yield (%)"),
                ("latest_carry_spread_pct", "Rent minus H-Plan Mortgage Carry (%)"),
                ("latest_pti_policy_adj_pct", "Policy-Adjusted Payment-to-Income (%)"),
                ("drawdown_from_2021_peak_pct", "Drawdown from 2021 Peak (%)"),
            ],
            format_func=lambda x: x[1],
        )
        piv = seg_df.pivot(index="flat_class", columns="region_code", values=heat_metric[0])[["HKI", "KLN", "NT"]]
        fig_hm = px.imshow(
            piv,
            text_auto=".2f",
            aspect="auto",
            color_continuous_scale="RdYlGn" if "yield" in heat_metric[0] or "carry" in heat_metric[0] else "RdBu",
            labels=dict(x="Region", y="RVD Flat Class", color=heat_metric[1]),
        )
        fig_hm.update_layout(template="plotly_dark", height=320, margin=dict(l=20, r=20, t=30, b=20))
        st.plotly_chart(fig_hm, use_container_width=True)

        c_seg1, c_seg2 = st.columns(2)
        with c_seg1:
            st.subheader(t("sec_dual_pti", lang))
            chosen_seg = st.selectbox("Inspect Segment Cohort", sorted(seg_df["segment_id"].tolist()), index=5)
            sa_sub = seg_aff[(seg_aff["segment_id"] == chosen_seg) & (seg_aff["year_month"] >= f"{year_range[0]}-01")]
            fig_pti = go.Figure()
            fig_pti.add_trace(go.Scatter(x=sa_sub["year_month"], y=sa_sub["pti_constant_policy_pct"], name="Constant-Policy PTI (Fixed 70% LTV)", line=dict(color="#38bdf8", width=2.2)))
            fig_pti.add_trace(go.Scatter(x=sa_sub["year_month"], y=sa_sub["pti_policy_adjusted_pct"], name="Policy-Adjusted PTI (Actual LTV Cap)", line=dict(color="#10b981", width=2.2)))
            fig_pti.add_trace(go.Scatter(x=sa_sub["year_month"], y=sa_sub["stress_dsr_pct"], name="Stressed DSR (w/ HKMA Stress Test)", line=dict(color="#f43f5e", width=1.8, dash="dot")))
            fig_pti.add_hline(y=50.0, line_color="#fbbf24", line_dash="dash", annotation_text="50% DSR")
            fig_pti.update_layout(template="plotly_dark", height=340, yaxis_title="% of Buyer Income", margin=dict(l=15, r=15, t=20, b=20), legend=dict(orientation="h", y=1.15))
            st.plotly_chart(fig_pti, use_container_width=True)

        with c_seg2:
            st.subheader(t("sec_survival", lang))
            km_cap = pd.DataFrame(surv["kaplan_meier"]["cap_binding"]["curve"])
            km_dr = pd.DataFrame(surv["kaplan_meier"]["secondary_drought"]["curve"])
            fig_km = go.Figure()
            fig_km.add_trace(go.Scatter(x=km_cap["time"], y=km_cap["survival"] * 100, mode="lines+markers", line_shape="hv", name="H-Plan Cap-Binding Spell", line=dict(color="#f59e0b", width=2.4)))
            fig_km.add_trace(go.Scatter(x=km_dr["time"], y=km_dr["survival"] * 100, mode="lines+markers", line_shape="hv", name="Secondary Volume Drought Spell", line=dict(color="#38bdf8", width=2.4)))
            fig_km.update_layout(template="plotly_dark", height=340, xaxis_title="Spell Duration (Months)", yaxis_title="Persistence Probability (%)", margin=dict(l=15, r=15, t=20, b=20), legend=dict(orientation="h", y=1.15))
            st.plotly_chart(fig_km, use_container_width=True)

        # Credit Stress fit chart
        fig_cr = make_subplots(specs=[[{"secondary_y": True}]])
        fig_cr.add_trace(go.Scatter(x=credit_hist["year_month"], y=credit_hist["actual_neg_equity_cases"], name="Actual Negative Equity Cases", line=dict(color="#f43f5e", width=2.2)), secondary_y=False)
        fig_cr.add_trace(go.Scatter(x=credit_hist["year_month"], y=credit_hist["fitted_neg_equity_cases"], name="Model Fitted Negative Equity", line=dict(color="#fb923c", width=1.6, dash="dot")), secondary_y=False)
        fig_cr.add_trace(go.Scatter(x=credit_hist["year_month"], y=credit_hist["actual_delinquency_3m_pct"], name=">3M Delinquency Ratio (%)", line=dict(color="#38bdf8", width=2.0)), secondary_y=True)
        fig_cr.update_layout(template="plotly_dark", height=300, title="Mortgage Tail Risk: Negative Equity & >3M Delinquency Fit", margin=dict(l=15, r=15, t=40, b=20), legend=dict(orientation="h", y=1.15))
        st.plotly_chart(fig_cr, use_container_width=True)

    # ------------------------------------------------------------------
    # TAB 4: Dual-Persona Rate & Policy Scenario Simulator
    # ------------------------------------------------------------------
    with tab4:
        col_ctrl, col_out = st.columns([1.05, 2.2])
        with col_ctrl:
            persona = st.radio(
                t("sim_persona_label", lang),
                ["treasury", "proptech"],
                format_func=lambda p: t("sim_persona_treasury" if p == "treasury" else "sim_persona_proptech", lang),
            )
            preset = st.selectbox(
                t("sim_preset_label", lang),
                ["cut", "hike", "chelat", "custom"],
                format_func=lambda p: t(f"sim_preset_{p}", lang),
            )
            defaults = {
                "cut": (-75, -25, 35, 70, 0, True),
                "hike": (100, 25, -30, 70, 0, True),
                "chelat": (0, 0, 0, 60, 200, False),
                "custom": (-50, -25, 20, 70, 0, True),
            }[preset]

            hibor_d = st.slider(t("sim_hibor_delta", lang), -150, 150, defaults[0], step=5)
            prime_d = st.slider(t("sim_prime_delta", lang), -75, 75, defaults[1], step=12)
            bal_d = st.slider(t("sim_bal_shock", lang), -40, 150, defaults[2], step=5)
            ltv_cap = st.slider(t("sim_ltv_cap", lang), 50, 90, defaults[3], step=5)
            stress_bps = st.select_slider(t("sim_stress_bps", lang), options=[0, 100, 200, 300], value=defaults[4])
            che_lat = st.checkbox(t("sim_che_lat", lang), value=defaults[5])
            book_b = st.slider(t("sim_book_size", lang), 20, 400, 120, step=10)
            target_cls = st.selectbox(t("sim_target_class", lang), list(FLAT_CLASSES.keys()), index=1)
            target_reg = st.selectbox(t("sim_target_region", lang), list(REGIONS.keys()), index=2)

        sim_res = simulate_scenario(
            ScenarioInputs(
                hibor_1m_delta_bps=float(hibor_d),
                prime_delta_bps=float(prime_d),
                agg_balance_shock_hkd_b=float(bal_d),
                ltv_policy_cap_pct=float(ltv_cap),
                stress_test_bps=float(stress_bps),
                stamp_duty_che_lat=bool(che_lat),
                target_flat_class=target_cls,
                target_region=target_reg,
                bank_mortgage_book_hkd_b=float(book_b),
            ),
            ctx=data["sim_ctx"],
        )

        traj = pd.DataFrame(sim_res["monthly_trajectory"])
        ts = sim_res["treasury_summary"]
        ps = sim_res["proptech_summary"]
        tseg = ps["target_segment"]

        with col_out:
            if persona == "treasury":
                m1, m2, m3 = st.columns(3)
                m1.metric(t("metric_nim_squeeze", lang), f"{ts['avg_nim_compression_bps']:.1f} bps", f"{ts['cap_bound_months_of_12']}/12 mo cap-bound")
                m2.metric(t("metric_nii_impact", lang), f"HK${ts['annual_nii_impact_hkd_m']:+.1f}M", f"Book HK${book_b}B")
                m3.metric(t("metric_cum_approved", lang), f"HK${ts['cum_12m_approved_hkd_b']:.1f}B", f"{ts['approved_delta_pct']:+.1f}% vs base")
                m4, m5, m6 = st.columns(3)
                m4.metric(t("metric_cum_drawn", lang), f"HK${ts['cum_12m_drawn_hkd_b']:.1f}B", f"{ts['drawn_delta_pct']:+.1f}% vs base")
                m5.metric(t("metric_proj_delinq", lang), f"{ts['proj_delinquency_3m_pct']:.3f}%", f"{ts['delinquency_delta_bps']:+.1f} bps")
                m6.metric(t("metric_proj_ne", lang), f"{ts['proj_neg_equity_cases']:,}", f"{ts['neg_equity_delta_cases']:+,} cases")

                fig_tr = make_subplots(specs=[[{"secondary_y": True}]])
                fig_tr.add_trace(go.Scatter(x=traj["month_ahead"], y=traj["drawn_ci90_hi"], line=dict(width=0), showlegend=False), secondary_y=False)
                fig_tr.add_trace(go.Scatter(x=traj["month_ahead"], y=traj["drawn_ci90_lo"], fill="tonexty", fillcolor="rgba(16, 185, 129, 0.16)", line=dict(width=0), name="90% CI"), secondary_y=False)
                fig_tr.add_trace(go.Scatter(x=traj["month_ahead"], y=traj["drawn_hkd_m_proj"], name="Projected Drawdowns (HK$M)", line=dict(color="#10b981", width=2.6)), secondary_y=False)
                fig_tr.add_trace(go.Scatter(x=traj["month_ahead"], y=traj["effective_h_plan_pct"], name="Effective H-Plan (%)", line=dict(color="#38bdf8", width=2.2)), secondary_y=True)
                fig_tr.add_trace(go.Scatter(x=traj["month_ahead"], y=traj["h_plan_cap_pct"], name="H-Plan Cap (%)", line=dict(color="#f59e0b", width=1.8, dash="dash")), secondary_y=True)
                fig_tr.update_layout(template="plotly_dark", height=360, xaxis_title="Months Ahead", margin=dict(l=15, r=15, t=25, b=20), legend=dict(orientation="h", y=1.14))
                st.plotly_chart(fig_tr, use_container_width=True)
            else:
                m1, m2, m3 = st.columns(3)
                m1.metric(t("metric_sec_vol_12m", lang), f"{ps['cum_12m_sec_vol']:,}", f"{ps['sec_vol_delta_pct']:+.1f}% vs base")
                m2.metric(t("metric_rvd_12m", lang), f"{ps['end_rvd_price_index']:.1f}", f"{ps['rvd_price_delta_pct']:+.2f}%")
                m3.metric(t("metric_drought_exit", lang), f"{ps['drought_exit_prob_12m_pct']:.1f}%", f"6M: {ps['drought_exit_prob_6m_pct']:.1f}%")
                m4, m5, m6 = st.columns(3)
                m4.metric(t("metric_target_pti", lang), f"{tseg['proj_pti_policy_adj_pct']:.1f}%", f"Const-70% LTV: {tseg['proj_pti_constant_pct']:.1f}%")
                m5.metric(t("metric_buy_vs_rent", lang), f"HK${tseg['proj_buy_minus_rent_hkd']:+,.0f}/mo", f"Carry {tseg['proj_carry_spread_pct']:+.2f}%")
                m6.metric(t("metric_gross_yield", lang), f"{tseg['proj_gross_yield_pct']:.2f}%", f"Price HK${tseg['proj_flat_price_hkd_m']:.2f}M")

                fig_pr = make_subplots(specs=[[{"secondary_y": True}]])
                fig_pr.add_trace(go.Scatter(x=traj["month_ahead"], y=traj["sec_vol_ci90_hi"], line=dict(width=0), showlegend=False), secondary_y=False)
                fig_pr.add_trace(go.Scatter(x=traj["month_ahead"], y=traj["sec_vol_ci90_lo"], fill="tonexty", fillcolor="rgba(56, 189, 248, 0.16)", line=dict(width=0), name="90% CI"), secondary_y=False)
                fig_pr.add_trace(go.Scatter(x=traj["month_ahead"], y=traj["sec_vol_proj"], name="Secondary ASP Volume", line=dict(color="#38bdf8", width=2.6)), secondary_y=False)
                fig_pr.add_trace(go.Scatter(x=traj["month_ahead"], y=traj["rvd_price_index_proj"], name="RVD Price Index", line=dict(color="#f59e0b", width=2.2)), secondary_y=True)
                fig_pr.update_layout(template="plotly_dark", height=320, xaxis_title="Months Ahead", margin=dict(l=15, r=15, t=25, b=20), legend=dict(orientation="h", y=1.14))
                st.plotly_chart(fig_pr, use_container_width=True)

                st.dataframe(
                    pd.DataFrame(sim_res["segment_projections"])[
                        ["segment_id", "market_tier", "proj_flat_price_hkd_m", "proj_price_delta_pct", "proj_gross_yield_pct", "proj_carry_spread_pct", "proj_pti_policy_adj_pct", "proj_dsr_headroom_pct"]
                    ],
                    use_container_width=True,
                    hide_index=True,
                )

            st.download_button(
                t("sim_download_csv", lang),
                data=traj.to_csv(index=False).encode("utf-8"),
                file_name=f"hk_hibor_scenario_{persona}.csv",
                mime="text/csv",
            )


if __name__ == "__main__":
    main()
