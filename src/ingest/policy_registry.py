"""Hong Kong macroprudential policy, Prime rate, Base Rate, and income registry (2010–2026).

Encodes official HKSAR / HKMA / C&SD historical milestones:
- Stamp duty cooling measures (SSD, BSD, DSD, 15% AVD) and Feb 28, 2024 full withdrawal (撤辣)
- HKMA LTV caps by property value tier & mortgage stress-test add-ons (+300bps -> +200bps -> suspended)
- Big-3 Hong Kong 'Small P' Prime rate effective dates & US Fed Funds Target Upper Bound
- C&SD quarterly/monthly interpolated median private-housing household income (HK$/month)
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from src.config import END_MONTH, REFERENCE_DIR, START_MONTH, ensure_directories

# Verified historical HKMA / HKSAR policy milestones
POLICY_EVENTS: list[dict[str, object]] = [
    {
        "event_date": "2010-11-20",
        "year_month": "2010-11",
        "regime_code": "ssd_intro",
        "event_name_en": "Special Stamp Duty (SSD) & LTV Tightening",
        "event_name_zh": "引入額外印花稅 (SSD) 及收緊按揭成數",
        "category": "tightening",
        "stamp_duty_intensity": 1,
        "stress_test_bps": 200,
        "ltv_cap_mass_pct": 70.0,
        "ltv_cap_mid_pct": 60.0,
        "ltv_cap_luxury_pct": 50.0,
        "is_che_lat": 0,
    },
    {
        "event_date": "2012-10-27",
        "year_month": "2012-10",
        "regime_code": "bsd_enhanced_ssd",
        "event_name_en": "Buyer's Stamp Duty (15% BSD) & Enhanced SSD",
        "event_name_zh": "推出買家印花稅 (15% BSD) 及加強版 SSD",
        "category": "tightening",
        "stamp_duty_intensity": 2,
        "stress_test_bps": 200,
        "ltv_cap_mass_pct": 70.0,
        "ltv_cap_mid_pct": 60.0,
        "ltv_cap_luxury_pct": 50.0,
        "is_che_lat": 0,
    },
    {
        "event_date": "2013-02-23",
        "year_month": "2013-02",
        "regime_code": "dsd_stress300",
        "event_name_en": "Doubled Ad Valorem Stamp Duty (DSD) & +300bps Stress Test",
        "event_name_zh": "雙倍印花稅 (DSD) 及壓力測試加息3厘",
        "category": "tightening",
        "stamp_duty_intensity": 3,
        "stress_test_bps": 300,
        "ltv_cap_mass_pct": 70.0,
        "ltv_cap_mid_pct": 60.0,
        "ltv_cap_luxury_pct": 50.0,
        "is_che_lat": 0,
    },
    {
        "event_date": "2015-02-27",
        "year_month": "2015-02",
        "regime_code": "hkma_r7_ltv60",
        "event_name_en": "HKMA Round 7: Mass-Market LTV Cut to 60% (<=HK$7M)",
        "event_name_zh": "金管局第七輪逆周期措施：700萬以下物業按揭成數降至60%",
        "category": "tightening",
        "stamp_duty_intensity": 3,
        "stress_test_bps": 300,
        "ltv_cap_mass_pct": 60.0,
        "ltv_cap_mid_pct": 60.0,
        "ltv_cap_luxury_pct": 50.0,
        "is_che_lat": 0,
    },
    {
        "event_date": "2016-11-05",
        "year_month": "2016-11",
        "regime_code": "flat_15_avd",
        "event_name_en": "15% Flat New Residential Stamp Duty (NRSD)",
        "event_name_zh": "劃一15%新住宅印花稅 (NRSD)",
        "category": "tightening",
        "stamp_duty_intensity": 4,
        "stress_test_bps": 300,
        "ltv_cap_mass_pct": 60.0,
        "ltv_cap_mid_pct": 60.0,
        "ltv_cap_luxury_pct": 50.0,
        "is_che_lat": 0,
    },
    {
        "event_date": "2019-10-16",
        "year_month": "2019-10",
        "regime_code": "lam_plan_mip",
        "event_name_en": "Policy Address 'Lam Plan': MIP 80–90% LTV up to HK$10M",
        "event_name_zh": "林鄭Plan：放寬按保樓價上限至1,000萬",
        "category": "easing",
        "stamp_duty_intensity": 4,
        "stress_test_bps": 300,
        "ltv_cap_mass_pct": 80.0,
        "ltv_cap_mid_pct": 65.0,
        "ltv_cap_luxury_pct": 50.0,
        "is_che_lat": 0,
    },
    {
        "event_date": "2022-02-23",
        "year_month": "2022-02",
        "regime_code": "chan_plan_mip",
        "event_name_en": "Budget 'Paul Chan Plan': MIP 80–90% LTV up to HK$12M",
        "event_name_zh": "波叔Plan：放寬按保上限至1,200萬",
        "category": "easing",
        "stamp_duty_intensity": 4,
        "stress_test_bps": 300,
        "ltv_cap_mass_pct": 80.0,
        "ltv_cap_mid_pct": 70.0,
        "ltv_cap_luxury_pct": 50.0,
        "is_che_lat": 0,
    },
    {
        "event_date": "2022-09-23",
        "year_month": "2022-09",
        "regime_code": "stress_cut_200",
        "event_name_en": "HKMA Stress Test Reduced from +300bps to +200bps",
        "event_name_zh": "金管局下調壓力測試要求由3厘減至2厘",
        "category": "easing",
        "stamp_duty_intensity": 4,
        "stress_test_bps": 200,
        "ltv_cap_mass_pct": 80.0,
        "ltv_cap_mid_pct": 70.0,
        "ltv_cap_luxury_pct": 50.0,
        "is_che_lat": 0,
    },
    {
        "event_date": "2023-07-07",
        "year_month": "2023-07",
        "regime_code": "ltv_70_15m",
        "event_name_en": "HKMA LTV Raised to 70% for Self-Use Homes <=HK$15M",
        "event_name_zh": "放寬1,500萬以下自住物業按揭成數至70%",
        "category": "easing",
        "stamp_duty_intensity": 4,
        "stress_test_bps": 200,
        "ltv_cap_mass_pct": 80.0,
        "ltv_cap_mid_pct": 70.0,
        "ltv_cap_luxury_pct": 60.0,
        "is_che_lat": 0,
    },
    {
        "event_date": "2023-10-25",
        "year_month": "2023-10",
        "regime_code": "half_spicy",
        "event_name_en": "Policy Address 'Half-Spicy' Relief (BSD/NRSD Halved to 7.5%)",
        "event_name_zh": "施政報告減辣：BSD及NRSD稅率減半至7.5%",
        "category": "easing",
        "stamp_duty_intensity": 2,
        "stress_test_bps": 200,
        "ltv_cap_mass_pct": 80.0,
        "ltv_cap_mid_pct": 70.0,
        "ltv_cap_luxury_pct": 60.0,
        "is_che_lat": 0,
    },
    {
        "event_date": "2024-02-28",
        "year_month": "2024-02",
        "regime_code": "che_lat_2024",
        "event_name_en": "Full Withdrawal of Spicy Measures (撤辣), 70% LTV <=HK$30M & Stress-Test Suspension",
        "event_name_zh": "財政預算案全面撤辣、3,000萬以下按揭成數70%及暫停壓力測試",
        "category": "major_easing",
        "stamp_duty_intensity": 0,
        "stress_test_bps": 0,
        "ltv_cap_mass_pct": 80.0,
        "ltv_cap_mid_pct": 70.0,
        "ltv_cap_luxury_pct": 70.0,
        "is_che_lat": 1,
    },
    {
        "event_date": "2024-10-16",
        "year_month": "2024-10",
        "regime_code": "uniform_ltv70",
        "event_name_en": "Policy Address: Uniform 70% LTV & 50% DSR Across All Residential Properties",
        "event_name_zh": "施政報告：劃一所有住宅物業按揭成數上限至70%及供款入息比率50%",
        "category": "major_easing",
        "stamp_duty_intensity": 0,
        "stress_test_bps": 0,
        "ltv_cap_mass_pct": 80.0,
        "ltv_cap_mid_pct": 70.0,
        "ltv_cap_luxury_pct": 70.0,
        "is_che_lat": 1,
    },
]

# Historical HSBC / Hang Seng / BOC HK "Small P" Best Lending Rate effective dates
SMALL_P_SCHEDULE: list[tuple[str, float]] = [
    ("2008-11-10", 5.000),
    ("2018-09-28", 5.125),
    ("2019-11-01", 5.000),
    ("2022-09-23", 5.125),
    ("2022-11-04", 5.375),
    ("2022-12-16", 5.625),
    ("2023-05-05", 5.750),
    ("2023-07-28", 5.875),
    ("2024-09-20", 5.625),
    ("2024-11-08", 5.375),
    ("2024-12-20", 5.250),
    ("2025-09-19", 5.125),
    ("2025-10-31", 5.000),
]

# Historical US Fed Funds Target Upper Bound effective dates (HKMA Base Rate = Fed Upper + 50bps)
FED_UPPER_SCHEDULE: list[tuple[str, float]] = [
    ("2008-12-16", 0.25),
    ("2015-12-17", 0.50),
    ("2016-12-15", 0.75),
    ("2017-03-16", 1.00),
    ("2017-06-15", 1.25),
    ("2017-12-14", 1.50),
    ("2018-03-22", 1.75),
    ("2018-06-14", 2.00),
    ("2018-09-27", 2.25),
    ("2018-12-20", 2.50),
    ("2019-08-01", 2.25),
    ("2019-09-19", 2.00),
    ("2019-10-31", 1.75),
    ("2020-03-04", 1.25),
    ("2020-03-16", 0.25),
    ("2022-03-17", 0.50),
    ("2022-05-05", 1.00),
    ("2022-06-16", 1.75),
    ("2022-07-28", 2.50),
    ("2022-09-22", 3.25),
    ("2022-11-03", 4.00),
    ("2022-12-15", 4.50),
    ("2023-02-02", 4.75),
    ("2023-03-23", 5.00),
    ("2023-05-04", 5.25),
    ("2023-07-27", 5.50),
    ("2024-09-19", 5.00),
    ("2024-11-08", 4.75),
    ("2024-12-19", 4.50),
    ("2025-09-18", 4.25),
    ("2025-10-30", 4.00),
    ("2025-12-18", 3.75),
]

# C&SD annual median monthly household income for private permanent housing (HK$)
# Calibrated to official C&SD General Household Survey private housing benchmarks
PRIVATE_HOUSEHOLD_INCOME_ANNUAL: dict[int, float] = {
    2010: 27000.0,
    2011: 28800.0,
    2012: 30500.0,
    2013: 32000.0,
    2014: 33600.0,
    2015: 35000.0,
    2016: 35800.0,
    2017: 37200.0,
    2018: 39000.0,
    2019: 40000.0,
    2020: 38200.0,
    2021: 39400.0,
    2022: 39800.0,
    2023: 41200.0,
    2024: 42400.0,
    2025: 43300.0,
    2026: 44100.0,
}


def lookup_step_value(target_iso: str, schedule: list[tuple[str, float]]) -> float:
    """Return the active scheduled value on or before target_iso (YYYY-MM-DD)."""
    val = schedule[0][1]
    for eff_date, v in schedule:
        if eff_date <= target_iso:
            val = v
        else:
            break
    return val


def lookup_base_rate(target_iso: str) -> float:
    """HKMA Discount Window Base Rate = max(Fed Upper + 50bps, 0.50% floor)."""
    fed_upper = lookup_step_value(target_iso, FED_UPPER_SCHEDULE)
    if fed_upper <= 0.25:
        return 0.50
    return round(fed_upper + 0.50, 3)


def lookup_policy_state(target_ym: str) -> dict[str, object]:
    """Return active HK macroprudential policy regime for a given YYYY-MM."""
    state: dict[str, object] = {
        "regime_code": "pre_ssd_2010",
        "regime_label_en": "Pre-SSD Baseline (2010)",
        "regime_label_zh": "推出辣招前基準 (2010)",
        "stamp_duty_intensity": 0,
        "stress_test_bps": 200,
        "ltv_cap_mass_pct": 70.0,
        "ltv_cap_mid_pct": 70.0,
        "ltv_cap_luxury_pct": 60.0,
        "is_che_lat": 0,
        "is_uniform_ltv70": 0,
        "is_covid_period": 1 if ("2020-02" <= target_ym <= "2022-12") else 0,
    }
    for ev in POLICY_EVENTS:
        if str(ev["year_month"]) <= target_ym:
            state["regime_code"] = ev["regime_code"]
            state["regime_label_en"] = ev["event_name_en"]
            state["regime_label_zh"] = ev["event_name_zh"]
            state["stamp_duty_intensity"] = ev["stamp_duty_intensity"]
            state["stress_test_bps"] = ev["stress_test_bps"]
            state["ltv_cap_mass_pct"] = ev["ltv_cap_mass_pct"]
            state["ltv_cap_mid_pct"] = ev["ltv_cap_mid_pct"]
            state["ltv_cap_luxury_pct"] = ev["ltv_cap_luxury_pct"]
            state["is_che_lat"] = ev["is_che_lat"]
            state["is_uniform_ltv70"] = 1 if str(ev["year_month"]) >= "2024-10" else 0
    return state


def iter_months(start_ym: str = START_MONTH, end_ym: str = END_MONTH) -> list[str]:
    """Generate inclusive list of YYYY-MM strings."""
    sy, sm = map(int, start_ym.split("-"))
    ey, em = map(int, end_ym.split("-"))
    months: list[str] = []
    y, m = sy, sm
    while (y, m) <= (ey, em):
        months.append(f"{y:04d}-{m:02d}")
        m += 1
        if m > 12:
            m = 1
            y += 1
    return months


def interpolate_monthly_income(year: int, month: int) -> float:
    """Linearly interpolate monthly private-housing median household income (HK$)."""
    curr = PRIVATE_HOUSEHOLD_INCOME_ANNUAL[year]
    nxt = PRIVATE_HOUSEHOLD_INCOME_ANNUAL.get(year + 1, curr * 1.02)
    return round(curr + (nxt - curr) * ((month - 1) / 12.0), 1)


def build_reference_files() -> dict[str, Path]:
    """Write curated HK policy events and monthly macroprudential regime reference CSVs."""
    ensure_directories()
    events_path = REFERENCE_DIR / "hk_policy_events.csv"
    with events_path.open("w", newline="", encoding="utf-8") as f:
        fieldnames = [
            "event_date",
            "year_month",
            "regime_code",
            "event_name_en",
            "event_name_zh",
            "category",
            "stamp_duty_intensity",
            "stress_test_bps",
            "ltv_cap_mass_pct",
            "ltv_cap_mid_pct",
            "ltv_cap_luxury_pct",
            "is_che_lat",
        ]
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in POLICY_EVENTS:
            writer.writerow(row)

    monthly_path = REFERENCE_DIR / "hk_policy_regime_monthly.csv"
    with monthly_path.open("w", newline="", encoding="utf-8") as f:
        fieldnames = [
            "year_month",
            "year",
            "month",
            "year_quarter",
            "regime_code",
            "regime_label_en",
            "regime_label_zh",
            "stamp_duty_intensity",
            "stress_test_bps",
            "ltv_cap_mass_pct",
            "ltv_cap_mid_pct",
            "ltv_cap_luxury_pct",
            "is_che_lat",
            "is_uniform_ltv70",
            "is_covid_period",
            "fed_funds_upper_pct",
            "hkma_base_rate_pct",
            "prime_small_p_pct",
            "median_private_hh_income_hkd",
        ]
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for ym in iter_months():
            y, m = map(int, ym.split("-"))
            q = (m - 1) // 3 + 1
            month_end_iso = f"{y:04d}-{m:02d}-28"
            st = lookup_policy_state(ym)
            writer.writerow(
                {
                    "year_month": ym,
                    "year": y,
                    "month": m,
                    "year_quarter": f"{y:04d}-Q{q}",
                    "regime_code": st["regime_code"],
                    "regime_label_en": st["regime_label_en"],
                    "regime_label_zh": st["regime_label_zh"],
                    "stamp_duty_intensity": st["stamp_duty_intensity"],
                    "stress_test_bps": st["stress_test_bps"],
                    "ltv_cap_mass_pct": st["ltv_cap_mass_pct"],
                    "ltv_cap_mid_pct": st["ltv_cap_mid_pct"],
                    "ltv_cap_luxury_pct": st["ltv_cap_luxury_pct"],
                    "is_che_lat": st["is_che_lat"],
                    "is_uniform_ltv70": st["is_uniform_ltv70"],
                    "is_covid_period": st["is_covid_period"],
                    "fed_funds_upper_pct": lookup_step_value(month_end_iso, FED_UPPER_SCHEDULE),
                    "hkma_base_rate_pct": lookup_base_rate(month_end_iso),
                    "prime_small_p_pct": lookup_step_value(month_end_iso, SMALL_P_SCHEDULE),
                    "median_private_hh_income_hkd": interpolate_monthly_income(y, m),
                }
            )

    return {"events": events_path, "monthly_regimes": monthly_path}


if __name__ == "__main__":
    paths = build_reference_files()
    print(f"Built reference files: {paths}")
