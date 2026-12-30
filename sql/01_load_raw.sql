-- Step 1: Load raw HKMA, RVD, Land Registry, and HK macroprudential policy CSV snapshots into DuckDB.

CREATE OR REPLACE TABLE raw_hkma_hibor_daily AS
SELECT
    CAST(date AS DATE) AS date,
    CAST(hibor_on AS DOUBLE) AS hibor_on,
    CAST(hibor_1w AS DOUBLE) AS hibor_1w,
    CAST(hibor_1m AS DOUBLE) AS hibor_1m,
    CAST(hibor_3m AS DOUBLE) AS hibor_3m,
    CAST(hibor_6m AS DOUBLE) AS hibor_6m,
    CAST(hibor_12m AS DOUBLE) AS hibor_12m,
    CAST(prime_small_p AS DOUBLE) AS prime_small_p
FROM read_csv_auto('data/snapshots/hkma_hibor_daily.csv', header=true);

CREATE OR REPLACE TABLE raw_hkma_liquidity_daily AS
SELECT
    CAST(date AS DATE) AS date,
    CAST(base_rate AS DOUBLE) AS base_rate,
    CAST(cu_strongside AS DOUBLE) AS cu_strongside,
    CAST(cu_weakside AS DOUBLE) AS cu_weakside,
    CAST(opening_balance_hkd_m AS DOUBLE) AS opening_balance_hkd_m,
    CAST(closing_balance_hkd_m AS DOUBLE) AS closing_balance_hkd_m,
    CAST(market_activities_hkd_m AS DOUBLE) AS market_activities_hkd_m
FROM read_csv_auto('data/snapshots/hkma_liquidity_daily.csv', header=true);

CREATE OR REPLACE TABLE raw_hkma_efbn_daily AS
SELECT
    CAST(date AS DATE) AS date,
    CAST(efb_30d AS DOUBLE) AS efb_30d,
    CAST(efb_91d AS DOUBLE) AS efb_91d,
    CAST(efb_182d AS DOUBLE) AS efb_182d,
    CAST(efb_364d AS DOUBLE) AS efb_364d
FROM read_csv_auto('data/snapshots/hkma_efbn_daily.csv', header=true);

CREATE OR REPLACE TABLE raw_hkma_mortgage_monthly AS
SELECT
    CAST(year_month AS VARCHAR) AS year_month,
    CAST(outstanding_loans_hkd_m AS DOUBLE) AS outstanding_loans_hkd_m,
    CAST(new_apps_received AS INTEGER) AS new_apps_received,
    CAST(new_loans_approved_cnt AS INTEGER) AS new_loans_approved_cnt,
    CAST(new_loans_approved_hkd_m AS DOUBLE) AS new_loans_approved_hkd_m,
    CAST(new_loans_approved_pri_hkd_m AS DOUBLE) AS new_loans_approved_pri_hkd_m,
    CAST(new_loans_approved_sec_hkd_m AS DOUBLE) AS new_loans_approved_sec_hkd_m,
    CAST(new_loans_approved_refin_hkd_m AS DOUBLE) AS new_loans_approved_refin_hkd_m,
    CAST(new_loans_drawn_cnt AS INTEGER) AS new_loans_drawn_cnt,
    CAST(new_loans_drawn_hkd_m AS DOUBLE) AS new_loans_drawn_hkd_m,
    CAST(avg_ltv_ratio_pct AS DOUBLE) AS avg_ltv_ratio_pct,
    CAST(avg_contractual_life_mths AS DOUBLE) AS avg_contractual_life_mths,
    CAST(hibor_plan_share_pct AS DOUBLE) AS hibor_plan_share_pct,
    CAST(prime_plan_share_pct AS DOUBLE) AS prime_plan_share_pct,
    CAST(delinquency_ratio_3m_pct AS DOUBLE) AS delinquency_ratio_3m_pct,
    CAST(rescheduled_loan_ratio_pct AS DOUBLE) AS rescheduled_loan_ratio_pct
FROM read_csv_auto('data/snapshots/hkma_mortgage_monthly.csv', header=true);

CREATE OR REPLACE TABLE raw_hkma_neg_equity_quarterly AS
SELECT
    CAST(year_quarter AS VARCHAR) AS year_quarter,
    CAST(neg_equity_cases AS INTEGER) AS neg_equity_cases,
    CAST(neg_equity_amt_hkd_m AS DOUBLE) AS neg_equity_amt_hkd_m,
    CAST(unsecured_portion_hkd_m AS DOUBLE) AS unsecured_portion_hkd_m,
    CAST(neg_equity_ltv_pct AS DOUBLE) AS neg_equity_ltv_pct
FROM read_csv_auto('data/snapshots/hkma_neg_equity_quarterly.csv', header=true);

CREATE OR REPLACE TABLE raw_rvd_segment_monthly AS
SELECT
    CAST(year_month AS VARCHAR) AS year_month,
    CAST(flat_class AS VARCHAR) AS flat_class,
    CAST(region_code AS VARCHAR) AS region_code,
    CAST(avg_price_hkd_sqm AS DOUBLE) AS avg_price_hkd_sqm,
    CAST(avg_rent_hkd_sqm AS DOUBLE) AS avg_rent_hkd_sqm,
    CAST(price_index AS DOUBLE) AS price_index,
    CAST(rental_index AS DOUBLE) AS rental_index,
    CAST(gross_rental_yield_pct AS DOUBLE) AS gross_rental_yield_pct
FROM read_csv_auto('data/snapshots/rvd_segment_monthly.csv', header=true);

CREATE OR REPLACE TABLE raw_landreg_monthly AS
SELECT
    CAST(year_month AS VARCHAR) AS year_month,
    CAST(res_asp_primary_cnt AS INTEGER) AS res_asp_primary_cnt,
    CAST(res_asp_secondary_cnt AS INTEGER) AS res_asp_secondary_cnt,
    CAST(res_asp_total_cnt AS INTEGER) AS res_asp_total_cnt,
    CAST(res_consideration_hkd_m AS DOUBLE) AS res_consideration_hkd_m,
    CAST(hki_asp_cnt AS INTEGER) AS hki_asp_cnt,
    CAST(kln_asp_cnt AS INTEGER) AS kln_asp_cnt,
    CAST(nt_asp_cnt AS INTEGER) AS nt_asp_cnt,
    CAST(mortgage_reg_cnt AS INTEGER) AS mortgage_reg_cnt
FROM read_csv_auto('data/snapshots/landreg_monthly.csv', header=true);

CREATE OR REPLACE TABLE raw_policy_events AS
SELECT
    CAST(event_date AS DATE) AS event_date,
    CAST(year_month AS VARCHAR) AS year_month,
    CAST(regime_code AS VARCHAR) AS regime_code,
    CAST(event_name_en AS VARCHAR) AS event_name_en,
    CAST(event_name_zh AS VARCHAR) AS event_name_zh,
    CAST(category AS VARCHAR) AS category,
    CAST(stamp_duty_intensity AS INTEGER) AS stamp_duty_intensity,
    CAST(stress_test_bps AS INTEGER) AS stress_test_bps,
    CAST(ltv_cap_mass_pct AS DOUBLE) AS ltv_cap_mass_pct,
    CAST(ltv_cap_mid_pct AS DOUBLE) AS ltv_cap_mid_pct,
    CAST(ltv_cap_luxury_pct AS DOUBLE) AS ltv_cap_luxury_pct,
    CAST(is_che_lat AS INTEGER) AS is_che_lat
FROM read_csv_auto('data/reference/hk_policy_events.csv', header=true);

CREATE OR REPLACE TABLE raw_policy_regime_monthly AS
SELECT
    CAST(year_month AS VARCHAR) AS year_month,
    CAST(year AS INTEGER) AS year,
    CAST(month AS INTEGER) AS month,
    CAST(year_quarter AS VARCHAR) AS year_quarter,
    CAST(regime_code AS VARCHAR) AS regime_code,
    CAST(regime_label_en AS VARCHAR) AS regime_label_en,
    CAST(regime_label_zh AS VARCHAR) AS regime_label_zh,
    CAST(stamp_duty_intensity AS INTEGER) AS stamp_duty_intensity,
    CAST(stress_test_bps AS INTEGER) AS stress_test_bps,
    CAST(ltv_cap_mass_pct AS DOUBLE) AS ltv_cap_mass_pct,
    CAST(ltv_cap_mid_pct AS DOUBLE) AS ltv_cap_mid_pct,
    CAST(ltv_cap_luxury_pct AS DOUBLE) AS ltv_cap_luxury_pct,
    CAST(is_che_lat AS INTEGER) AS is_che_lat,
    CAST(is_uniform_ltv70 AS INTEGER) AS is_uniform_ltv70,
    CAST(is_covid_period AS INTEGER) AS is_covid_period,
    CAST(fed_funds_upper_pct AS DOUBLE) AS fed_funds_upper_pct,
    CAST(hkma_base_rate_pct AS DOUBLE) AS hkma_base_rate_pct,
    CAST(prime_small_p_pct AS DOUBLE) AS prime_small_p_pct,
    CAST(median_private_hh_income_hkd AS DOUBLE) AS median_private_hh_income_hkd
FROM read_csv_auto('data/reference/hk_policy_regime_monthly.csv', header=true);
