-- Step 3: Analytical Marts showcasing SQL Window Functions, Dual Affordability Indices & Regime-Spell Detection.

-- 3A. Daily HIBOR Volatility, Spread Compression & Aggregate Balance Liquidity Shocks
CREATE OR REPLACE TABLE mart_daily_liquidity_rates AS
WITH base AS (
    SELECT
        *,
        AVG(hibor_1m) OVER (ORDER BY date ROWS BETWEEN 29 PRECEDING AND CURRENT ROW) AS hibor_1m_ma30,
        AVG(hibor_1m) OVER (ORDER BY date ROWS BETWEEN 89 PRECEDING AND CURRENT ROW) AS hibor_1m_ma90,
        COALESCE(STDDEV_SAMP(hibor_1m) OVER (ORDER BY date ROWS BETWEEN 29 PRECEDING AND CURRENT ROW), 0.0) AS hibor_1m_vol30,
        COALESCE(STDDEV_SAMP(hibor_1m) OVER (ORDER BY date ROWS BETWEEN 89 PRECEDING AND CURRENT ROW), 0.0) AS hibor_1m_vol90,
        COALESCE(STDDEV_SAMP(hibor_3m) OVER (ORDER BY date ROWS BETWEEN 29 PRECEDING AND CURRENT ROW), 0.0) AS hibor_3m_vol30,
        closing_balance_hkd_m - LAG(closing_balance_hkd_m, 21) OVER (ORDER BY date) AS agg_bal_chg_30d_hkd_m,
        closing_balance_hkd_m - LAG(closing_balance_hkd_m, 63) OVER (ORDER BY date) AS agg_bal_chg_90d_hkd_m,
        AVG(closing_balance_hkd_m) OVER (ORDER BY date ROWS BETWEEN 251 PRECEDING AND CURRENT ROW) AS agg_bal_ma252,
        COALESCE(STDDEV_SAMP(closing_balance_hkd_m) OVER (ORDER BY date ROWS BETWEEN 251 PRECEDING AND CURRENT ROW), 1.0) AS agg_bal_sd252,
        -- Gaps-and-islands marker for consecutive H-plan cap-binding days
        SUM(CASE WHEN is_cap_bound = 0 THEN 1 ELSE 0 END) OVER (ORDER BY date ROWS UNBOUNDED PRECEDING) AS cap_reset_grp
    FROM stg_daily_rates_liquidity
)
SELECT
    date,
    year_month,
    year_quarter,
    hibor_on,
    hibor_1w,
    hibor_1m,
    hibor_3m,
    hibor_6m,
    hibor_12m,
    prime_small_p,
    base_rate,
    closing_balance_hkd_m,
    efb_91d,
    hibor_3m_1m_slope,
    hibor_1m_on_spread,
    hibor_1m_efbn91d_spread,
    prime_hibor_1m_spread,
    h_plan_uncapped_rate,
    h_plan_cap_rate,
    effective_h_plan_rate,
    cap_cushion_bps,
    is_cap_bound,
    ROUND(hibor_1m_ma30, 4) AS hibor_1m_ma30,
    ROUND(hibor_1m_ma90, 4) AS hibor_1m_ma90,
    ROUND(hibor_1m_vol30, 4) AS hibor_1m_vol30,
    ROUND(hibor_1m_vol90, 4) AS hibor_1m_vol90,
    ROUND(hibor_3m_vol30, 4) AS hibor_3m_vol30,
    ROUND(COALESCE(agg_bal_chg_30d_hkd_m, 0.0), 1) AS agg_bal_chg_30d_hkd_m,
    ROUND(COALESCE(agg_bal_chg_90d_hkd_m, 0.0), 1) AS agg_bal_chg_90d_hkd_m,
    ROUND(
        CASE WHEN agg_bal_sd252 > 1.0 THEN (closing_balance_hkd_m - agg_bal_ma252) / agg_bal_sd252 ELSE 0.0 END,
        3
    ) AS agg_bal_zscore_252d,
    CASE
        WHEN is_cap_bound = 1 THEN
            SUM(is_cap_bound) OVER (PARTITION BY cap_reset_grp ORDER BY date ROWS UNBOUNDED PRECEDING)
        ELSE 0
    END AS cap_bound_streak_days
FROM base
ORDER BY date;

-- 3B. Monthly Interest-Rate Transmission, Liquidity & Property Credit Master Mart
CREATE OR REPLACE TABLE mart_monthly_transmission AS
WITH lagged AS (
    SELECT
        m.*,
        LN(m.agg_balance_avg_hkd_m) AS log_agg_balance,
        LN(m.res_asp_secondary_cnt) AS log_sec_vol,
        LN(m.res_asp_primary_cnt) AS log_pri_vol,
        LN(m.res_asp_total_cnt) AS log_tot_vol,
        LN(m.new_loans_approved_hkd_m) AS log_approved_amt,
        LN(m.new_loans_drawn_hkd_m) AS log_drawn_amt,
        LN(m.rvd_price_index_all) AS log_rvd_price,
        LN(m.rvd_rental_index_all) AS log_rvd_rent,
        -- Execution-aligned Land Registry volume (accounts for ~3-4 week registration lag)
        LEAD(m.res_asp_secondary_cnt, 1) OVER (ORDER BY m.year_month) AS sec_vol_exec_aligned,
        -- Monthly changes and distributed lags (0 to 4 months)
        m.hibor_1m_avg - LAG(m.hibor_1m_avg, 1) OVER (ORDER BY m.year_month) AS d_hibor_1m,
        m.effective_h_plan_rate_avg - LAG(m.effective_h_plan_rate_avg, 1) OVER (ORDER BY m.year_month) AS d_eff_rate,
        LN(m.agg_balance_avg_hkd_m) - LAG(LN(m.agg_balance_avg_hkd_m), 1) OVER (ORDER BY m.year_month) AS d_log_agg_bal,
        LN(m.res_asp_secondary_cnt) - LAG(LN(m.res_asp_secondary_cnt), 1) OVER (ORDER BY m.year_month) AS d_log_sec_vol,
        LN(m.new_loans_approved_hkd_m) - LAG(LN(m.new_loans_approved_hkd_m), 1) OVER (ORDER BY m.year_month) AS d_log_approved_amt,
        LN(m.new_loans_drawn_hkd_m) - LAG(LN(m.new_loans_drawn_hkd_m), 1) OVER (ORDER BY m.year_month) AS d_log_drawn_amt,
        LN(m.rvd_price_index_all) - LAG(LN(m.rvd_price_index_all), 1) OVER (ORDER BY m.year_month) AS d_log_rvd_price,
        -- Trailing 3M/36M volume benchmarks & 60M (5-year) peak price window for negative equity alignment
        AVG(m.res_asp_secondary_cnt) OVER (ORDER BY m.year_month ROWS BETWEEN 2 PRECEDING AND CURRENT ROW) AS sec_vol_ma3,
        AVG(m.res_asp_secondary_cnt) OVER (ORDER BY m.year_month ROWS BETWEEN 35 PRECEDING AND CURRENT ROW) AS sec_vol_ma36,
        MAX(m.rvd_price_index_all) OVER (ORDER BY m.year_month ROWS BETWEEN 59 PRECEDING AND CURRENT ROW) AS rvd_price_peak_36m,
        LAG(m.res_asp_secondary_cnt, 12) OVER (ORDER BY m.year_month) AS sec_vol_lag12,
        LAG(m.rvd_price_index_all, 12) OVER (ORDER BY m.year_month) AS rvd_price_lag12
    FROM stg_monthly_macro_panel m
)
SELECT
    year_month,
    year,
    month,
    year_quarter,
    regime_code,
    regime_label_en,
    regime_label_zh,
    stamp_duty_intensity,
    stress_test_bps,
    ltv_cap_mass_pct,
    ltv_cap_mid_pct,
    ltv_cap_luxury_pct,
    is_che_lat,
    is_uniform_ltv70,
    is_covid_period,
    fed_funds_upper_pct,
    median_private_hh_income_hkd,
    hibor_on_avg,
    hibor_1m_avg,
    hibor_1m_eop,
    hibor_1m_intra_vol,
    hibor_3m_avg,
    hibor_12m_avg,
    efb_91d_avg,
    base_rate_avg,
    prime_small_p_avg,
    agg_balance_avg_hkd_m,
    agg_balance_eop_hkd_m,
    prime_hibor_1m_spread_avg,
    h_plan_uncapped_avg,
    h_plan_cap_avg,
    effective_h_plan_rate_avg,
    cap_cushion_bps_avg,
    cap_bound_day_share,
    CASE WHEN cap_bound_day_share >= 0.50 THEN 1 ELSE 0 END AS is_cap_bound_month,
    outstanding_loans_hkd_m,
    new_apps_received,
    new_loans_approved_cnt,
    new_loans_approved_hkd_m,
    new_loans_approved_pri_hkd_m,
    new_loans_approved_sec_hkd_m,
    new_loans_approved_refin_hkd_m,
    new_loans_drawn_cnt,
    new_loans_drawn_hkd_m,
    ROUND(new_loans_drawn_hkd_m / NULLIF(new_loans_approved_hkd_m, 0.0), 4) AS drawdown_to_approval_ratio,
    avg_ltv_ratio_pct,
    avg_contractual_life_mths,
    hibor_plan_share_pct,
    prime_plan_share_pct,
    delinquency_ratio_3m_pct,
    rescheduled_loan_ratio_pct,
    neg_equity_cases,
    neg_equity_amt_hkd_m,
    unsecured_portion_hkd_m,
    neg_equity_ltv_pct,
    res_asp_primary_cnt,
    res_asp_secondary_cnt,
    res_asp_total_cnt,
    res_consideration_hkd_m,
    hki_asp_cnt,
    kln_asp_cnt,
    nt_asp_cnt,
    mortgage_reg_cnt,
    sec_vol_exec_aligned,
    rvd_price_index_all,
    rvd_rental_index_all,
    rvd_gross_yield_all,
    rvd_price_index_mass,
    rvd_price_index_luxury,
    ROUND(rvd_gross_yield_all - effective_h_plan_rate_avg, 3) AS rent_vs_mortgage_carry_all,
    ROUND((rvd_price_peak_36m - rvd_price_index_all) / NULLIF(rvd_price_peak_36m, 0.0) * 100.0, 2) AS price_drawdown_36m_pct,
    ROUND((res_asp_secondary_cnt - sec_vol_lag12) / NULLIF(CAST(sec_vol_lag12 AS DOUBLE), 0.0) * 100.0, 2) AS sec_vol_yoy_pct,
    ROUND((rvd_price_index_all - rvd_price_lag12) / NULLIF(rvd_price_lag12, 0.0) * 100.0, 2) AS rvd_price_yoy_pct,
    ROUND(sec_vol_ma3, 1) AS sec_vol_ma3,
    ROUND(sec_vol_ma36, 1) AS sec_vol_ma36,
    CASE WHEN sec_vol_ma3 < 0.85 * sec_vol_ma36 THEN 1 ELSE 0 END AS is_drought_month,
    log_agg_balance,
    log_sec_vol,
    log_pri_vol,
    log_approved_amt,
    log_drawn_amt,
    log_rvd_price,
    log_rvd_rent,
    COALESCE(d_hibor_1m, 0.0) AS d_hibor_1m_lag0,
    COALESCE(LAG(d_hibor_1m, 1) OVER (ORDER BY year_month), 0.0) AS d_hibor_1m_lag1,
    COALESCE(LAG(d_hibor_1m, 2) OVER (ORDER BY year_month), 0.0) AS d_hibor_1m_lag2,
    COALESCE(LAG(d_hibor_1m, 3) OVER (ORDER BY year_month), 0.0) AS d_hibor_1m_lag3,
    COALESCE(LAG(d_hibor_1m, 4) OVER (ORDER BY year_month), 0.0) AS d_hibor_1m_lag4,
    COALESCE(d_eff_rate, 0.0) AS d_eff_rate_lag0,
    COALESCE(LAG(d_eff_rate, 1) OVER (ORDER BY year_month), 0.0) AS d_eff_rate_lag1,
    COALESCE(LAG(d_eff_rate, 2) OVER (ORDER BY year_month), 0.0) AS d_eff_rate_lag2,
    COALESCE(LAG(d_eff_rate, 3) OVER (ORDER BY year_month), 0.0) AS d_eff_rate_lag3,
    COALESCE(LAG(d_eff_rate, 4) OVER (ORDER BY year_month), 0.0) AS d_eff_rate_lag4,
    COALESCE(d_log_agg_bal, 0.0) AS d_log_agg_bal,
    COALESCE(d_log_sec_vol, 0.0) AS d_log_sec_vol,
    COALESCE(d_log_approved_amt, 0.0) AS d_log_approved_amt,
    COALESCE(d_log_drawn_amt, 0.0) AS d_log_drawn_amt,
    COALESCE(d_log_rvd_price, 0.0) AS d_log_rvd_price
FROM lagged
ORDER BY year_month;

-- 3C. Segment Affordability Panel (15 Segments: Classes A-E x HKI/KLN/NT)
-- Computes BOTH Constant-Policy (fixed 70% LTV) and Policy-Adjusted Effective Affordability Indices
CREATE OR REPLACE TABLE mart_segment_affordability AS
WITH seg_base AS (
    SELECT
        r.year_month,
        CONCAT(r.flat_class, '_', r.region_code) AS segment_id,
        r.flat_class,
        r.region_code,
        s.region_name_en,
        s.region_name_zh,
        s.typical_area_sqm,
        s.market_tier,
        r.avg_price_hkd_sqm,
        r.avg_rent_hkd_sqm,
        r.price_index,
        r.rental_index,
        r.gross_rental_yield_pct,
        r.avg_price_hkd_sqm * s.typical_area_sqm AS typical_flat_price_hkd,
        r.avg_rent_hkd_sqm * s.typical_area_sqm AS typical_monthly_rent_hkd,
        t.effective_h_plan_rate_avg,
        t.hibor_1m_avg,
        t.prime_small_p_avg,
        t.is_cap_bound_month,
        t.median_private_hh_income_hkd,
        t.stamp_duty_intensity,
        t.stress_test_bps,
        t.is_che_lat,
        t.regime_code,
        CASE
            WHEN r.flat_class IN ('A', 'B') THEN t.ltv_cap_mass_pct
            WHEN r.flat_class = 'C' THEN t.ltv_cap_mid_pct
            ELSE t.ltv_cap_luxury_pct
        END AS policy_ltv_cap_pct,
        -- Monthly interest rates (decimal) for 360-month amortization
        (t.effective_h_plan_rate_avg / 100.0) / 12.0 AS r_eff_m,
        ((t.effective_h_plan_rate_avg + t.stress_test_bps / 100.0) / 100.0) / 12.0 AS r_stress_m
    FROM raw_rvd_segment_monthly r
    INNER JOIN dim_property_segment s
        ON r.flat_class = s.flat_class AND r.region_code = s.region_code
    INNER JOIN mart_monthly_transmission t
        ON r.year_month = t.year_month
),
amort AS (
    SELECT
        *,
        -- Constant-Policy (fixed 70% LTV, 30Y tenor, prevailing H-plan effective rate)
        (typical_flat_price_hkd * 0.70)
            * (r_eff_m * POWER(1.0 + r_eff_m, 360))
            / NULLIF(POWER(1.0 + r_eff_m, 360) - 1.0, 0.0) AS pmt_constant_policy_hkd,
        -- Policy-Adjusted (historical segment LTV cap, 30Y tenor, prevailing H-plan effective rate)
        (typical_flat_price_hkd * (policy_ltv_cap_pct / 100.0))
            * (r_eff_m * POWER(1.0 + r_eff_m, 360))
            / NULLIF(POWER(1.0 + r_eff_m, 360) - 1.0, 0.0) AS pmt_policy_adjusted_hkd,
        -- Stress-Tested Instalment (historical segment LTV cap + HKMA stress-test add-on bps)
        (typical_flat_price_hkd * (policy_ltv_cap_pct / 100.0))
            * (r_stress_m * POWER(1.0 + r_stress_m, 360))
            / NULLIF(POWER(1.0 + r_stress_m, 360) - 1.0, 0.0) AS pmt_stress_tested_hkd,
        -- Segment income multiplier (larger flats reflect higher-earning buyer deciles; Class A/B = 1.0x median)
        CASE flat_class
            WHEN 'A' THEN 1.00
            WHEN 'B' THEN 1.25
            WHEN 'C' THEN 1.85
            WHEN 'D' THEN 2.85
            ELSE 4.50
        END AS buyer_income_mult
    FROM seg_base
)
SELECT
    year_month,
    segment_id,
    flat_class,
    region_code,
    region_name_en,
    region_name_zh,
    typical_area_sqm,
    market_tier,
    regime_code,
    avg_price_hkd_sqm,
    avg_rent_hkd_sqm,
    price_index,
    rental_index,
    gross_rental_yield_pct,
    ROUND(typical_flat_price_hkd / 1000000.0, 3) AS typical_flat_price_hkd_m,
    ROUND(typical_monthly_rent_hkd, 0) AS typical_monthly_rent_hkd,
    effective_h_plan_rate_avg,
    hibor_1m_avg,
    is_cap_bound_month,
    policy_ltv_cap_pct,
    stress_test_bps,
    stamp_duty_intensity,
    is_che_lat,
    ROUND(gross_rental_yield_pct - effective_h_plan_rate_avg, 3) AS rent_vs_mortgage_carry_pct,
    ROUND(pmt_constant_policy_hkd, 0) AS pmt_constant_policy_hkd,
    ROUND(pmt_policy_adjusted_hkd, 0) AS pmt_policy_adjusted_hkd,
    ROUND(pmt_stress_tested_hkd, 0) AS pmt_stress_tested_hkd,
    -- Constant-Policy Payment-to-Income Ratio (%) vs segment buyer income benchmark
    ROUND(pmt_constant_policy_hkd / (median_private_hh_income_hkd * buyer_income_mult) * 100.0, 2) AS pti_constant_policy_pct,
    -- Policy-Adjusted Effective Payment-to-Income Ratio (%)
    ROUND(pmt_policy_adjusted_hkd / (median_private_hh_income_hkd * buyer_income_mult) * 100.0, 2) AS pti_policy_adjusted_pct,
    -- Stressed DSR (%) under historical HKMA stress-test regime
    ROUND(pmt_stress_tested_hkd / (median_private_hh_income_hkd * buyer_income_mult) * 100.0, 2) AS stress_dsr_pct,
    -- Headroom below regulatory DSR threshold (60% when stress test active, 50% post-Feb 2024 suspension)
    ROUND(
        (CASE WHEN stress_test_bps > 0 THEN 60.0 ELSE 50.0 END)
        - (pmt_stress_tested_hkd / (median_private_hh_income_hkd * buyer_income_mult) * 100.0),
        2
    ) AS dsr_headroom_pct,
    ROUND(
        (pmt_policy_adjusted_hkd - typical_monthly_rent_hkd),
        0
    ) AS buy_minus_rent_monthly_hkd,
    ROUND(
        (price_index - LAG(price_index, 12) OVER (PARTITION BY segment_id ORDER BY year_month))
        / NULLIF(LAG(price_index, 12) OVER (PARTITION BY segment_id ORDER BY year_month), 0.0) * 100.0,
        2
    ) AS price_yoy_pct
FROM amort
ORDER BY year_month, flat_class, region_code;

-- 3D. Regime-Spell Duration Mart (Gaps-and-Islands for Survival Modeling)
CREATE OR REPLACE TABLE mart_regime_spells AS
WITH ordered AS (
    SELECT
        year_month,
        ROW_NUMBER() OVER (ORDER BY year_month) AS rn,
        is_cap_bound_month,
        is_drought_month,
        hibor_1m_avg,
        agg_balance_avg_hkd_m,
        is_che_lat,
        ltv_cap_mass_pct,
        MAX(year_month) OVER () AS max_ym
    FROM mart_monthly_transmission
),
cap_islands AS (
    SELECT
        *,
        rn - ROW_NUMBER() OVER (PARTITION BY is_cap_bound_month ORDER BY rn) AS grp
    FROM ordered
    WHERE is_cap_bound_month = 1
),
cap_spells AS (
    SELECT
        'cap_binding' AS spell_type,
        ROW_NUMBER() OVER (ORDER BY MIN(year_month)) AS spell_id,
        MIN(year_month) AS start_month,
        MAX(year_month) AS end_month,
        COUNT(*)::INTEGER AS duration_months,
        CASE WHEN MAX(year_month) = MAX(max_ym) THEN 0 ELSE 1 END AS is_resolved,
        ROUND(MAX(hibor_1m_avg), 3) AS peak_hibor_1m,
        ROUND(MIN(agg_balance_avg_hkd_m), 1) AS min_agg_balance_hkd_m,
        ROUND(ARG_MAX(hibor_1m_avg, year_month) - ARG_MIN(hibor_1m_avg, year_month), 3) AS cum_hibor_change_pct,
        MAX(is_che_lat) AS policy_easing_catalyst
    FROM cap_islands
    GROUP BY grp
),
drought_islands AS (
    SELECT
        *,
        rn - ROW_NUMBER() OVER (PARTITION BY is_drought_month ORDER BY rn) AS grp
    FROM ordered
    WHERE is_drought_month = 1
),
drought_spells AS (
    SELECT
        'secondary_drought' AS spell_type,
        ROW_NUMBER() OVER (ORDER BY MIN(year_month)) AS spell_id,
        MIN(year_month) AS start_month,
        MAX(year_month) AS end_month,
        COUNT(*)::INTEGER AS duration_months,
        CASE WHEN MAX(year_month) = MAX(max_ym) THEN 0 ELSE 1 END AS is_resolved,
        ROUND(MAX(hibor_1m_avg), 3) AS peak_hibor_1m,
        ROUND(MIN(agg_balance_avg_hkd_m), 1) AS min_agg_balance_hkd_m,
        ROUND(ARG_MAX(hibor_1m_avg, year_month) - ARG_MIN(hibor_1m_avg, year_month), 3) AS cum_hibor_change_pct,
        MAX(is_che_lat) AS policy_easing_catalyst
    FROM drought_islands
    GROUP BY grp
)
SELECT * FROM cap_spells
UNION ALL
SELECT * FROM drought_spells
ORDER BY spell_type, start_month;
