-- Step 2: Conformed Dimensions & Staged Daily/Monthly Financial-Property Alignment Views.

CREATE OR REPLACE TABLE dim_date AS
SELECT
    h.date,
    EXTRACT(YEAR FROM h.date)::INTEGER AS year,
    EXTRACT(MONTH FROM h.date)::INTEGER AS month,
    STRFTIME(h.date, '%Y-%m') AS year_month,
    CONCAT(EXTRACT(YEAR FROM h.date)::INTEGER, '-Q', EXTRACT(QUARTER FROM h.date)::INTEGER) AS year_quarter,
    CASE WHEN EXTRACT(MONTH FROM h.date) IN (3, 6, 9, 12) THEN 1 ELSE 0 END AS is_quarter_end_month,
    p.regime_code,
    p.is_che_lat,
    p.stamp_duty_intensity
FROM raw_hkma_hibor_daily h
LEFT JOIN raw_policy_regime_monthly p
    ON STRFTIME(h.date, '%Y-%m') = p.year_month
ORDER BY h.date;

CREATE OR REPLACE TABLE dim_property_segment AS
SELECT DISTINCT
    CONCAT(flat_class, '_', region_code) AS segment_id,
    flat_class,
    region_code,
    CASE region_code
        WHEN 'HKI' THEN 'Hong Kong Island'
        WHEN 'KLN' THEN 'Kowloon'
        ELSE 'New Territories'
    END AS region_name_en,
    CASE region_code
        WHEN 'HKI' THEN '香港島'
        WHEN 'KLN' THEN '九龍'
        ELSE '新界'
    END AS region_name_zh,
    CASE flat_class
        WHEN 'A' THEN 32.0
        WHEN 'B' THEN 52.0
        WHEN 'C' THEN 82.0
        WHEN 'D' THEN 122.0
        ELSE 185.0
    END AS typical_area_sqm,
    CASE
        WHEN flat_class IN ('A', 'B') THEN 'Mass Market'
        WHEN flat_class = 'C' THEN 'Mid-Tier'
        WHEN flat_class = 'D' THEN 'Luxury'
        ELSE 'Ultra-Luxury'
    END AS market_tier,
    CASE
        WHEN flat_class IN ('A', 'B') THEN '中小型住宅/上車盤'
        WHEN flat_class = 'C' THEN '中型換樓盤'
        WHEN flat_class = 'D' THEN '大型豪宅'
        ELSE '超級豪宅'
    END AS market_tier_zh
FROM raw_rvd_segment_monthly
ORDER BY flat_class, region_code;

CREATE OR REPLACE TABLE dim_policy_regime AS
SELECT
    regime_code,
    MIN(year_month) AS start_month,
    MAX(year_month) AS end_month,
    ANY_VALUE(regime_label_en) AS regime_label_en,
    ANY_VALUE(regime_label_zh) AS regime_label_zh,
    MAX(stamp_duty_intensity) AS stamp_duty_intensity,
    MAX(stress_test_bps) AS stress_test_bps,
    MAX(ltv_cap_mass_pct) AS ltv_cap_mass_pct,
    MAX(ltv_cap_mid_pct) AS ltv_cap_mid_pct,
    MAX(ltv_cap_luxury_pct) AS ltv_cap_luxury_pct,
    MAX(is_che_lat) AS is_che_lat
FROM raw_policy_regime_monthly
GROUP BY regime_code
ORDER BY start_month;

-- Daily financial rates, interbank liquidity, and HK H-Plan mortgage cap math
CREATE OR REPLACE VIEW stg_daily_rates_liquidity AS
SELECT
    h.date,
    STRFTIME(h.date, '%Y-%m') AS year_month,
    CONCAT(EXTRACT(YEAR FROM h.date)::INTEGER, '-Q', EXTRACT(QUARTER FROM h.date)::INTEGER) AS year_quarter,
    h.hibor_on,
    h.hibor_1w,
    h.hibor_1m,
    h.hibor_3m,
    h.hibor_6m,
    h.hibor_12m,
    h.prime_small_p,
    l.base_rate,
    l.cu_strongside,
    l.cu_weakside,
    l.opening_balance_hkd_m,
    l.closing_balance_hkd_m,
    l.market_activities_hkd_m,
    e.efb_30d,
    e.efb_91d,
    e.efb_182d,
    e.efb_364d,
    -- Term-structure & money-market spreads
    ROUND(h.hibor_3m - h.hibor_1m, 4) AS hibor_3m_1m_slope,
    ROUND(h.hibor_1m - h.hibor_on, 4) AS hibor_1m_on_spread,
    ROUND(h.hibor_1m - e.efb_91d, 4) AS hibor_1m_efbn91d_spread,
    ROUND(h.prime_small_p - h.hibor_1m, 4) AS prime_hibor_1m_spread,
    -- HK H-Plan Mortgage Pricing: H + 1.30% capped at Small P - 1.75%
    ROUND(h.hibor_1m + 1.30, 4) AS h_plan_uncapped_rate,
    ROUND(h.prime_small_p - 1.75, 4) AS h_plan_cap_rate,
    ROUND(LEAST(h.hibor_1m + 1.30, h.prime_small_p - 1.75), 4) AS effective_h_plan_rate,
    ROUND(((h.prime_small_p - 1.75) - (h.hibor_1m + 1.30)) * 100.0, 2) AS cap_cushion_bps,
    CASE WHEN (h.hibor_1m + 1.30) >= (h.prime_small_p - 1.75) THEN 1 ELSE 0 END AS is_cap_bound
FROM raw_hkma_hibor_daily h
INNER JOIN raw_hkma_liquidity_daily l ON h.date = l.date
LEFT JOIN raw_hkma_efbn_daily e ON h.date = e.date;

-- Monthly aggregation of daily HKMA financial feeds joined to Mortgage Survey, Negative Equity, RVD & Land Registry
CREATE OR REPLACE VIEW stg_monthly_macro_panel AS
WITH daily_m AS (
    SELECT
        year_month,
        COUNT(*) AS trading_days,
        AVG(hibor_on) AS hibor_on_avg,
        AVG(hibor_1m) AS hibor_1m_avg,
        ARG_MAX(hibor_1m, date) AS hibor_1m_eop,
        COALESCE(STDDEV_SAMP(hibor_1m), 0.0) AS hibor_1m_intra_vol,
        AVG(hibor_3m) AS hibor_3m_avg,
        AVG(hibor_12m) AS hibor_12m_avg,
        AVG(efb_91d) AS efb_91d_avg,
        AVG(base_rate) AS base_rate_avg,
        AVG(prime_small_p) AS prime_small_p_avg,
        AVG(closing_balance_hkd_m) AS agg_balance_avg_hkd_m,
        ARG_MAX(closing_balance_hkd_m, date) AS agg_balance_eop_hkd_m,
        AVG(prime_hibor_1m_spread) AS prime_hibor_1m_spread_avg,
        AVG(h_plan_uncapped_rate) AS h_plan_uncapped_avg,
        AVG(h_plan_cap_rate) AS h_plan_cap_avg,
        AVG(effective_h_plan_rate) AS effective_h_plan_rate_avg,
        AVG(cap_cushion_bps) AS cap_cushion_bps_avg,
        AVG(CAST(is_cap_bound AS DOUBLE)) AS cap_bound_day_share
    FROM stg_daily_rates_liquidity
    GROUP BY year_month
),
rvd_all AS (
    SELECT
        year_month,
        AVG(price_index) AS rvd_price_index_all,
        AVG(rental_index) AS rvd_rental_index_all,
        AVG(gross_rental_yield_pct) AS rvd_gross_yield_all,
        AVG(CASE WHEN flat_class IN ('A', 'B') THEN price_index END) AS rvd_price_index_mass,
        AVG(CASE WHEN flat_class IN ('D', 'E') THEN price_index END) AS rvd_price_index_luxury
    FROM raw_rvd_segment_monthly
    GROUP BY year_month
)
SELECT
    p.year_month,
    p.year,
    p.month,
    p.year_quarter,
    p.regime_code,
    p.regime_label_en,
    p.regime_label_zh,
    p.stamp_duty_intensity,
    p.stress_test_bps,
    p.ltv_cap_mass_pct,
    p.ltv_cap_mid_pct,
    p.ltv_cap_luxury_pct,
    p.is_che_lat,
    p.is_uniform_ltv70,
    p.is_covid_period,
    p.fed_funds_upper_pct,
    p.median_private_hh_income_hkd,
    d.trading_days,
    ROUND(d.hibor_on_avg, 4) AS hibor_on_avg,
    ROUND(d.hibor_1m_avg, 4) AS hibor_1m_avg,
    ROUND(d.hibor_1m_eop, 4) AS hibor_1m_eop,
    ROUND(d.hibor_1m_intra_vol, 4) AS hibor_1m_intra_vol,
    ROUND(d.hibor_3m_avg, 4) AS hibor_3m_avg,
    ROUND(d.hibor_12m_avg, 4) AS hibor_12m_avg,
    ROUND(d.efb_91d_avg, 4) AS efb_91d_avg,
    ROUND(d.base_rate_avg, 4) AS base_rate_avg,
    ROUND(d.prime_small_p_avg, 4) AS prime_small_p_avg,
    ROUND(d.agg_balance_avg_hkd_m, 1) AS agg_balance_avg_hkd_m,
    ROUND(d.agg_balance_eop_hkd_m, 1) AS agg_balance_eop_hkd_m,
    ROUND(d.prime_hibor_1m_spread_avg, 4) AS prime_hibor_1m_spread_avg,
    ROUND(d.h_plan_uncapped_avg, 4) AS h_plan_uncapped_avg,
    ROUND(d.h_plan_cap_avg, 4) AS h_plan_cap_avg,
    ROUND(d.effective_h_plan_rate_avg, 4) AS effective_h_plan_rate_avg,
    ROUND(d.cap_cushion_bps_avg, 2) AS cap_cushion_bps_avg,
    ROUND(d.cap_bound_day_share, 4) AS cap_bound_day_share,
    m.outstanding_loans_hkd_m,
    m.new_apps_received,
    m.new_loans_approved_cnt,
    m.new_loans_approved_hkd_m,
    m.new_loans_approved_pri_hkd_m,
    m.new_loans_approved_sec_hkd_m,
    m.new_loans_approved_refin_hkd_m,
    m.new_loans_drawn_cnt,
    m.new_loans_drawn_hkd_m,
    m.avg_ltv_ratio_pct,
    m.avg_contractual_life_mths,
    m.hibor_plan_share_pct,
    m.prime_plan_share_pct,
    m.delinquency_ratio_3m_pct,
    m.rescheduled_loan_ratio_pct,
    COALESCE(ne.neg_equity_cases, 0) AS neg_equity_cases,
    COALESCE(ne.neg_equity_amt_hkd_m, 0.0) AS neg_equity_amt_hkd_m,
    COALESCE(ne.unsecured_portion_hkd_m, 0.0) AS unsecured_portion_hkd_m,
    COALESCE(ne.neg_equity_ltv_pct, 0.0) AS neg_equity_ltv_pct,
    lr.res_asp_primary_cnt,
    lr.res_asp_secondary_cnt,
    lr.res_asp_total_cnt,
    lr.res_consideration_hkd_m,
    lr.hki_asp_cnt,
    lr.kln_asp_cnt,
    lr.nt_asp_cnt,
    lr.mortgage_reg_cnt,
    ROUND(r.rvd_price_index_all, 2) AS rvd_price_index_all,
    ROUND(r.rvd_rental_index_all, 2) AS rvd_rental_index_all,
    ROUND(r.rvd_gross_yield_all, 3) AS rvd_gross_yield_all,
    ROUND(r.rvd_price_index_mass, 2) AS rvd_price_index_mass,
    ROUND(r.rvd_price_index_luxury, 2) AS rvd_price_index_luxury
FROM raw_policy_regime_monthly p
INNER JOIN daily_m d ON p.year_month = d.year_month
INNER JOIN raw_hkma_mortgage_monthly m ON p.year_month = m.year_month
INNER JOIN raw_landreg_monthly lr ON p.year_month = lr.year_month
INNER JOIN rvd_all r ON p.year_month = r.year_month
LEFT JOIN raw_hkma_neg_equity_quarterly ne ON p.year_quarter = ne.year_quarter
ORDER BY p.year_month;
