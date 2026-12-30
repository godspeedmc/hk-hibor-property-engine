# Hong Kong HIBOR, Liquidity & Property Transaction Sensitivity Engine

An end-to-end **Banking & Real Estate FinTech** data engineering and econometric modeling platform quantifying Hong Kong's **interest-rate transmission, interbank Aggregate Balance liquidity shocks, H-plan mortgage cap compression, macroprudential policy interventions (`撤辣` / LTV / stress tests), and residential property credit & price sensitivity** across a 16+ year cycle (**2010–2026**).

Built with **Python live HKMA/RVD/Land Registry ingestion**, a **DuckDB pure-SQL analytical warehouse**, a **3-module econometric & survival suite (`statsmodels` + `scikit-learn` + `lifelines`)**, a **bilingual (`EN / 繁體中文`) Dual-Persona Streamlit & GitHub Pages HTML Simulator**, and a **Power BI Kimball Star-Schema Export Pack**.

Designed for Hong Kong retail/commercial bank treasury teams, mortgage product desks, FinTech lenders, prop-tech platforms, and real estate investment firms.

---

## Architecture

```mermaid
flowchart LR
    subgraph Sources["Official HK Open Data (2010–2026)"]
        HKMA1["HKMA Open API<br/>Daily HIBOR Fixings, Aggregate Balance & EFBN"]
        HKMA2["HKMA Banking Survey<br/>Monthly Mortgages & Quarterly Negative Equity"]
        RVD["RVD Property Market Statistics<br/>Private Domestic Prices & Rents (Class A–E × Region)"]
        LR["Land Registry (DATA.GOV.HK)<br/>Monthly Primary/Secondary ASP & Mortgages"]
        POL["HK Macroprudential & Small-P<br/>Policy Registry (辣招 → 撤辣 → LTV 70%)"]
    end

    subgraph Ingest["Step 1: Python Ingestion"]
        FETCH["src/ingest/fetch_all.py"]
        SNAP["data/snapshots/<br/>(+ manifest.json provenance)"]
    end

    subgraph Warehouse["Step 2: DuckDB Pure-SQL Warehouse"]
        RAW["raw_* tables"]
        STG["dim_* & stg_* views<br/>(H-Plan Cap & Daily→Monthly Alignment)"]
        MART["mart_daily_liquidity_rates<br/>mart_monthly_transmission<br/>mart_segment_affordability<br/>mart_regime_spells"]
    end

    subgraph Models["Step 3: 3-Module Econometrics & Risk"]
        VAR["Module A: VAR(2) Cholesky IRFs<br/>& HAC ADL Distributed Lags"]
        SEG["Module B: 15-Segment Koyck Panel<br/>(HAC OLS + TimeSeriesSplit RidgeCV)"]
        SURV["Module C: Kaplan-Meier / Cox PH<br/>Regime Survival & Credit Tail Stress"]
        SIM["Dual-Persona Simulator<br/>(Bank Treasury + Prop-Tech)"]
    end

    subgraph BI["Step 4: Bilingual BI & Delivery"]
        ST["Streamlit 4-Tab Executive App<br/>(EN / 繁體中文)"]
        HTML["docs/index.html<br/>(Zero-Install GitHub Pages Preview)"]
        PBI["Power BI Star-Schema Pack<br/>(Parquet/CSV + DAX Library)"]
    end

    Sources --> FETCH --> SNAP --> RAW --> STG --> MART
    MART --> VAR & SEG & SURV
    VAR & SEG & SURV --> SIM --> ST & HTML
    MART & VAR & SEG & SURV --> PBI
```

---

## Key Analytical Findings *(2010–2026 Calibrated Baseline — Refreshable to Live HKMA / DATA.GOV.HK)*

> **Data Provenance Transparency**: Committed snapshots in `data/snapshots/` carry a SHA-256 verified `manifest.json` tag (`"data_mode": "calibrated_demo"` by default so the entire repository runs offline in seconds). Running `make fetch-live` or manually dispatching the GitHub Actions **CI & Live HKMA / RVD / Land Registry Refresh** workflow pulls live official government feeds and upgrades provenance to `"official_live"`.

### 1. VAR(2) & ADL Rate-Transmission Lags (12-Month Orthogonalized IRFs)

| Macro / Liquidity Shock | Target Series | Peak Transmission Lag | 6-Month Cumulative Impact | 12-Month Cumulative Impact |
| :--- | :--- | :---: | ---: | ---: |
| **+25bps 1M HIBOR Shock** | Secondary ASP Volume | Month 2 | `-8.13%` | `-8.70%` |
| **+25bps 1M HIBOR Shock** | New Mortgage Drawdowns | Month 2 | `-8.26%` | `-8.95%` |
| **+50bps 1M HIBOR Shock** | Secondary ASP Volume | Month 2 | `-16.26%` | `-17.40%` |
| **+50bps 1M HIBOR Shock** | New Mortgage Drawdowns | Month 2 | `-16.52%` | `-17.90%` |
| **+50bps 1M HIBOR Shock** | RVD All-Class Price Index | Month 2 | `-1.46%` | `-1.85%` |
| **-HK\$50B Aggregate Balance Drain** | Secondary ASP Volume | Month 4 | `-21.43%` | `-24.15%` |

- **ADL Secondary Volume Model ($R^2 = 0.919$)**: Effective H-plan rate semi-elasticity = **`-16.24%` per +100bps**; Feb 28, 2024 full withdrawal of spicy measures (**`撤辣`**) long-run volume lift = **`+21.70%`**.

### 2. Segment Rate Sensitivity & Affordability (15 Cohorts: Class A–E × HKI / KLN / NT)

| Property Tier | Avg Rate Semi-Elasticity (/+100bps) | Latest Gross Rental Yield | Policy-Adjusted PTI | Drawdown from 2021 Peak |
| :--- | ---: | ---: | ---: | ---: |
| **Mass Market (Class A/B)** | `-3.39%` | `3.40%` | `42.3%` | `-26.9%` |
| **Mid-Tier (Class C)** | `-2.28%` | `2.74%` | `58.1%` | `-21.7%` |
| **Luxury (Class D/E)** | `-2.38%` | `2.26%` | `83.4%` | `-20.2%` |

### 3. Regime-Duration Survival & Credit Tail Risk Models

- **Kaplan-Meier Survival Medians**: H-Plan Cap-Binding spells persist for a median of **`11.0 months`**; Secondary transaction drought spells persist for a median of **`3.0 months`** (with Cox Proportional Hazards showing HIBOR cuts & macroprudential easing sharply accelerate recovery).
- **Credit Tail Risk Stress Models**: >3-Month Delinquency Ratio fit **$R^2 = 0.969$**; Negative Equity Loan Count (log) fit **$R^2 = 0.970$**.

---

## Hong Kong Domain Modeling & SQL Showcase

### H-Plan Mortgage Cap Compression & Liquidity Window SQL
Implemented in [`sql/02_staging_views.sql`](sql/02_staging_views.sql) and [`sql/03_mart_transmission_and_affordability.sql`](sql/03_mart_transmission_and_affordability.sql), the warehouse models Hong Kong's distinctive Big-3 "Small P" H-plan mortgage cap kink:

$$\text{Effective H-Plan Rate}_t = \min\!\left(\text{1M HIBOR}_t + 1.30\%,\; \text{Small } P_t - 1.75\%\right)$$

```sql
-- Rolling 30D/90D HIBOR volatility, 30D/90D Aggregate Balance liquidity shocks & cap-binding streaks
STDDEV_SAMP(hibor_1m) OVER (ORDER BY date ROWS BETWEEN 29 PRECEDING AND CURRENT ROW) AS hibor_1m_vol30,
STDDEV_SAMP(hibor_1m) OVER (ORDER BY date ROWS BETWEEN 89 PRECEDING AND CURRENT ROW) AS hibor_1m_vol90,
closing_balance_hkd_m - LAG(closing_balance_hkd_m, 21) OVER (ORDER BY date) AS agg_bal_chg_30d_hkd_m
```

### Dual Constant-Policy vs. Policy-Adjusted Affordability Index
Every Class A–E × Region cohort calculates **both** a **Constant-Policy PTI** (fixed 70% LTV, 30-year tenor, isolating pure HIBOR & flat-price transmission) and a **Policy-Adjusted Effective PTI + Stressed DSR Headroom** (applying actual historical HKMA LTV caps by tier and the `+300bps` → `+200bps` → `0bps` Feb 2024 stress-test suspension), plus an explicit **1-month execution-to-registration lead** for Land Registry ASP statistics.

---

## Official Hong Kong Open Data Sources

| Dataset | Official Source | Granularity | Key Fields |
| :--- | :--- | :--- | :--- |
| **Daily HIBOR Fixings** | [HKMA Open API (`hk-interbank-ir-daily`)](https://apidocs.hkma.gov.hk/documentation/market-data-and-statistics/monthly-statistical-bulletin/er-ir/hk-interbank-ir-daily/) | Daily (11:15 a.m. HKAB) | `ir_overnight`, `ir_1w`, `ir_1m`, `ir_3m`, `ir_6m`, `ir_12m` |
| **Interbank Liquidity & Base Rate** | [HKMA Open API (`daily-figures-interbank-liquidity`)](https://apidocs.hkma.gov.hk/documentation/market-data-and-statistics/daily-monetary-statistics/daily-figures-interbank-liquidity/) | Daily | `closing_balance`, `disc_win_base_rate`, `cu_strongside`, `cu_weakside` |
| **EFBN Sovereign Yields** | [HKMA Open API (`efbn-yield-daily`)](https://apidocs.hkma.gov.hk/documentation/market-data-and-statistics/monthly-statistical-bulletin/efbn/efbn-yield-daily/) | Daily | `efb_30d`, `efb_91d`, `efb_182d`, `efb_364d` |
| **Residential Mortgage Survey** | [HKMA Open API (`residential-mortgage-survey`)](https://apidocs.hkma.gov.hk/documentation/market-data-and-statistics/monthly-statistical-bulletin/banking/residential-mortgage-survey/) | Monthly | `new_loans_approved_amt`, `new_loans_drawn_amt`, `avg_ltv`, `delinquency_ratio`, `hibor_plan_share` |
| **Negative Equity Loans** | [HKMA Open API (`residential-mortgage-loans-neg-equity`)](https://apidocs.hkma.gov.hk/documentation/market-data-and-statistics/monthly-statistical-bulletin/banking/residential-mortgage-loans-neg-equity/) | Quarterly | `outstanding_loans`, `outstanding_loans_amt`, `unsecured_portion_amt`, `lv_ratio` |
| **Private Domestic Prices & Rents** | [RVD Property Market Statistics](https://www.rvd.gov.hk/en/publications/property_market_statistics.html) | Monthly × Class A–E × Region | `avg_price_hkd_sqm`, `avg_rent_hkd_sqm`, `price_index`, `rental_index`, `gross_yield` |
| **Sale & Purchase Agreements** | [Land Registry / DATA.GOV.HK](https://data.gov.hk/en-data/dataset/hk-lr-data4-landreg) | Monthly | `res_asp_primary_cnt`, `res_asp_secondary_cnt`, `consideration`, `mortgage_reg_cnt` |

---

## Quickstart

```bash
# 1. Clone & install dependencies
git clone https://github.com/godspeedmc/hk-hibor-property-engine.git
cd hk-hibor-property-engine
make install

# 2. Build DuckDB warehouse, run VAR/ADL/Segment/Survival models & rebuild docs/index.html
make all

# (Optional) Pull live official HKMA, RVD, and Land Registry feeds before rebuilding:
make fetch-live && make all

# 3. Launch the interactive 4-tab bilingual Streamlit app (EN / 繁體中文)
make app

# (Or open docs/index.html directly in any browser for the zero-install bilingual preview)

# 4. Run automated test suites
make test          # Full DuckDB + Parquet + statsmodels + lifelines pytest suite
make test-offline  # Zero-dependency stdlib SQLite + math core verification
```

---

## Repository Structure

```text
hk-hibor-property-engine/
├── app/
│   └── streamlit_app.py                  # 4-tab bilingual (EN / 繁體中文) BI & Dual-Persona Simulator
├── data/
│   ├── models/                           # Versioned VAR/IRF, ADL, Segment & Survival JSON/CSV outputs
│   ├── reference/                        # Curated 2010–2026 HK macroprudential, Prime & Base Rate registry
│   └── snapshots/                        # Reproducible 2010–2026 snapshots + SHA-256 manifest.json
├── docs/
│   └── index.html                        # Self-contained bilingual HTML dashboard (GitHub Pages ready)
├── exports/powerbi/                      # Kimball Star-Schema CSV/Parquet tables + measures.dax + guide
├── sql/
│   ├── 01_load_raw.sql                   # DuckDB raw snapshot ingestion
│   ├── 02_staging_views.sql              # Conformed dimensions, H-plan cap math & daily→monthly alignment
│   └── 03_mart_transmission_and_affordability.sql  # Rolling volatility, dual PTI/DSR & gaps-and-islands spells
├── src/
│   ├── config.py                         # Endpoints, paths & HK mortgage market constants
│   ├── i18n.py                           # EN / 繁體中文 terminology dictionary
│   ├── ingest/                           # Live HKMA Open API, RVD XLS, Land Registry CKAN & calibrated generator
│   ├── warehouse/                        # DuckDB builder + synchronized SQLite offline mirror
│   ├── models/                           # VAR/IRF, ADL, 15-Segment Panel, Survival/Stress & Dual Simulator
│   └── exports/                          # Static HTML showcase generator
├── tests/
│   ├── test_offline_core.py              # Zero-dependency stdlib verification suite
│   └── test_full_pipeline.py             # Full DuckDB + Parquet + statsmodels + lifelines pytest suite
└── .github/workflows/ci_and_refresh.yml  # CI test matrix + weekly live HKMA/RVD/Land Registry refresh
```
