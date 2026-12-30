"""Central configuration, official HK open data endpoints, and HK mortgage market constants."""

from __future__ import annotations

from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
SNAPSHOT_DIR = DATA_DIR / "snapshots"
REFERENCE_DIR = DATA_DIR / "reference"
MODELS_DIR = DATA_DIR / "models"
WAREHOUSE_DIR = DATA_DIR / "warehouse"
SQL_DIR = ROOT_DIR / "sql"
PBI_EXPORT_DIR = ROOT_DIR / "exports" / "powerbi"
DOCS_DIR = ROOT_DIR / "docs"

DUCKDB_PATH = WAREHOUSE_DIR / "hk_hibor_property.duckdb"
SQLITE_PATH = WAREHOUSE_DIR / "hk_hibor_property.sqlite"
MANIFEST_PATH = SNAPSHOT_DIR / "manifest.json"

# Historical analysis horizon (16+ year HK rate & macroprudential cycle)
START_DATE = "2010-01-01"
END_DATE = "2026-11-30"
START_MONTH = "2010-01"
END_MONTH = "2026-11"

# Official HKMA Open API Endpoints (verified against apidocs.hkma.gov.hk)
HKMA_ENDPOINTS = {
    "interbank_liquidity": (
        "https://api.hkma.gov.hk/public/market-data-and-statistics/"
        "daily-monetary-statistics/daily-figures-interbank-liquidity"
    ),
    "hibor_daily": (
        "https://api.hkma.gov.hk/public/market-data-and-statistics/"
        "monthly-statistical-bulletin/er-ir/hk-interbank-ir-daily"
    ),
    "efbn_yield_daily": (
        "https://api.hkma.gov.hk/public/market-data-and-statistics/"
        "monthly-statistical-bulletin/efbn/efbn-yield-daily"
    ),
    "mortgage_survey": (
        "https://api.hkma.gov.hk/public/market-data-and-statistics/"
        "monthly-statistical-bulletin/banking/residential-mortgage-survey"
    ),
    "negative_equity": (
        "https://api.hkma.gov.hk/public/market-data-and-statistics/"
        "monthly-statistical-bulletin/banking/residential-mortgage-loans-neg-equity"
    ),
    "hkd_ir_effdates": (
        "https://api.hkma.gov.hk/public/market-data-and-statistics/"
        "monthly-statistical-bulletin/er-ir/hkd-ir-effdates"
    ),
}

# Official Rating & Valuation Department (RVD) and Land Registry (DATA.GOV.HK) URLs
RVD_STATS_PAGE_URL = "https://www.rvd.gov.hk/en/publications/property_market_statistics.html"
LANDREG_CKAN_PACKAGES = {
    "2011_2020": "https://data.gov.hk/en-data/api/3/action/package_show?id=hk-lr-data3-landreg",
    "2021_2026": "https://data.gov.hk/en-data/api/3/action/package_show?id=hk-lr-data4-landreg",
}

# Hong Kong Mortgage Pricing Defaults (Big-3 "Small P" H-Plan Benchmark)
H_PLAN_HIBOR_SPREAD_PCT = 1.30       # Standard H + 1.30%
H_PLAN_PRIME_CAP_DISCOUNT_PCT = 1.75 # Standard Small P - 1.75% lock-in cap
DEFAULT_TENOR_YEARS = 30
CONSTANT_POLICY_LTV_PCT = 70.0
DEFAULT_DSR_LIMIT_PCT = 50.0
DEFAULT_STRESSED_DSR_LIMIT_PCT = 60.0

# RVD Private Domestic Flat Classes (Saleable Area in m²)
FLAT_CLASSES = {
    "A": {
        "label_en": "Class A (<40 m²)",
        "label_zh": "A類 (<40 平方米)",
        "typical_area_sqm": 32.0,
        "tier": "Mass Market",
        "tier_zh": "上車盤/細價樓",
    },
    "B": {
        "label_en": "Class B (40–69.9 m²)",
        "label_zh": "B類 (40–69.9 平方米)",
        "typical_area_sqm": 52.0,
        "tier": "Mass Market",
        "tier_zh": "中小型住宅",
    },
    "C": {
        "label_en": "Class C (70–99.9 m²)",
        "label_zh": "C類 (70–99.9 平方米)",
        "typical_area_sqm": 82.0,
        "tier": "Mid-Tier",
        "tier_zh": "中型換樓盤",
    },
    "D": {
        "label_en": "Class D (100–159.9 m²)",
        "label_zh": "D類 (100–159.9 平方米)",
        "typical_area_sqm": 122.0,
        "tier": "Luxury",
        "tier_zh": "大型豪宅",
    },
    "E": {
        "label_en": "Class E (>=160 m²)",
        "label_zh": "E類 (>=160 平方米)",
        "typical_area_sqm": 185.0,
        "tier": "Ultra-Luxury",
        "tier_zh": "超級豪宅",
    },
}

REGIONS = {
    "HKI": {"name_en": "Hong Kong Island", "name_zh": "香港島"},
    "KLN": {"name_en": "Kowloon", "name_zh": "九龍"},
    "NT": {"name_en": "New Territories", "name_zh": "新界"},
}


def ensure_directories() -> None:
    """Ensure all data, warehouse, export, and docs directories exist."""
    for d in (SNAPSHOT_DIR, REFERENCE_DIR, MODELS_DIR, WAREHOUSE_DIR, PBI_EXPORT_DIR, DOCS_DIR):
        d.mkdir(parents=True, exist_ok=True)
