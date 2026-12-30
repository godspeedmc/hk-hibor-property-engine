# Power BI Star-Schema Import & Modeling Guide

This export pack provides a **Kimball Star Schema** generated directly from the DuckDB pure-SQL warehouse (`sql/01_load_raw.sql` → `sql/03_mart_transmission_and_affordability.sql`) and the 3-module econometrics suite (`src/models/run_models.py`).

## 1. Star-Schema Tables (`exports/powerbi/`)

| Table | Type | Grain | Primary Key / Join Keys | Format |
| :--- | :--- | :--- | :--- | :--- |
| `dim_date` | Dimension | Daily (2010–2026) | `date`, `year_month`, `regime_code` | CSV / Parquet |
| `dim_property_segment` | Dimension | 15 Segments (Class A–E × HKI/KLN/NT) | `segment_id` | CSV / Parquet |
| `dim_policy_regime` | Dimension | 13 HK Macroprudential Regimes | `regime_code` | CSV / Parquet |
| `fact_daily_liquidity_rates` | Fact | Daily Business Day | `date`, `year_month` | CSV / Parquet |
| `fact_monthly_transmission` | Fact | Monthly (2010-01 to 2026-11) | `year_month`, `regime_code` | CSV / Parquet |
| `fact_segment_affordability` | Fact | Monthly × Segment (3,045 rows) | `year_month`, `segment_id`, `regime_code` | CSV / Parquet |
| `fact_regime_spells` | Fact | Spell-level (Cap-Binding & Droughts) | `spell_type`, `spell_id` | CSV / Parquet |
| `fact_var_irf` | Model Fact | Shock × Target × Horizon (0–12M) | `shock_id`, `target_key`, `horizon_month` | CSV / Parquet |
| `fact_segment_elasticity` | Model Fact | Segment-level HAC/Ridge Elasticities | `segment_id` | CSV / Parquet |
| `fact_credit_stress` | Model Fact | Monthly Negative Equity & Delinquency Fit | `year_month` | CSV / Parquet |

## 2. Recommended Relationships in Power BI Model View

1. `dim_date[date]` **1 → \*** `fact_daily_liquidity_rates[date]` (single-direction filter)
2. `dim_policy_regime[regime_code]` **1 → \*** `fact_monthly_transmission[regime_code]`
3. `dim_policy_regime[regime_code]` **1 → \*** `fact_segment_affordability[regime_code]`
4. `dim_property_segment[segment_id]` **1 → \*** `fact_segment_affordability[segment_id]`
5. `dim_property_segment[segment_id]` **1 → 1** `fact_segment_elasticity[segment_id]`

## 3. Importing DAX Measures

Copy the measures from [`measures.dax`](measures.dax) into a dedicated `_Key Measures` table in Power BI Desktop. Recommended 4-page executive report layout:
- **Page 1 — Treasury Liquidity & H-Plan Cap Compression**: Dual-axis HIBOR vs. Aggregate Balance, shaded cap-binding days, rolling 30D/90D HIBOR volatility.
- **Page 2 — Rate Transmission & Lag-Elasticity**: VAR(2) IRF ribbon chart by shock (`+25bps`, `+50bps`, `-HK$50B`), ADL distributed lag bar chart.
- **Page 3 — Regional & Class Affordability Matrix**: 5×3 Class A–E × Region heatmap toggling Constant-Policy vs. Policy-Adjusted PTI, gross yield, and carry spread.
- **Page 4 — Credit Tail Risk & What-If Parameters**: Negative Equity & >3M Delinquency trend lines + Power BI What-If parameter slicers for HIBOR bps shock and LTV cap.
