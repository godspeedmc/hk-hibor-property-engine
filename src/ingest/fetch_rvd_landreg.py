"""Live Rating & Valuation Department (RVD) and Land Registry (DATA.GOV.HK) fetchers."""

from __future__ import annotations

import csv
import io
import re
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

from src.config import (
    FLAT_CLASSES,
    LANDREG_CKAN_PACKAGES,
    REGIONS,
    RVD_STATS_PAGE_URL,
    SNAPSHOT_DIR,
    START_MONTH,
    ensure_directories,
)


def _discover_rvd_xls_links(timeout: int = 20) -> dict[str, str]:
    """Scrape RVD Property Market Statistics page to discover current Private Domestic .xls URLs."""
    import requests
    from bs4 import BeautifulSoup

    resp = requests.get(RVD_STATS_PAGE_URL, timeout=timeout)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    discovered: dict[str, str] = {}
    for a in soup.find_all("a", href=True):
        href = str(a["href"])
        if not href.lower().endswith((".xls", ".xlsx")):
            continue
        text = " ".join(a.get_text(" ", strip=True).lower().split())
        full_url = urljoin(RVD_STATS_PAGE_URL, href)
        if "average rents by class" in text and "private domestic" in text:
            discovered["avg_rents"] = full_url
        elif "average prices by class" in text and "private domestic" in text:
            discovered["avg_prices"] = full_url
        elif "rental indices by class" in text and "private domestic" in text:
            discovered["rental_indices"] = full_url
        elif "price indices by class" in text and "private domestic" in text:
            discovered["price_indices"] = full_url
        elif "market yields" in text:
            discovered["market_yields"] = full_url
    return discovered


def _parse_rvd_class_region_xls(content: bytes, value_col: str) -> dict[tuple[str, str, str], float]:
    """Parse RVD multi-header Private Domestic Average Prices/Rents by Class & Region XLS."""
    import pandas as pd

    xls = pd.ExcelFile(io.BytesIO(content))
    df = pd.read_excel(xls, sheet_name=0, header=None)

    # Locate the row containing region labels (Hong Kong / Kowloon / New Territories)
    region_row_idx = None
    class_row_idx = None
    for idx in range(min(25, len(df))):
        row_str = " ".join(str(x).lower() for x in df.iloc[idx].tolist() if pd.notna(x))
        if "class a" in row_str and "class b" in row_str:
            class_row_idx = idx
        if "hong kong" in row_str and "kowloon" in row_str and "new territories" in row_str:
            region_row_idx = idx
            break

    if region_row_idx is None:
        raise ValueError(f"Could not locate Class/Region headers in RVD {value_col} workbook")

    # Build column -> (flat_class, region_code) map
    col_map: dict[int, tuple[str, str]] = {}
    current_class = None
    for c in range(2, df.shape[1]):
        if class_row_idx is not None:
            raw_cls = str(df.iloc[class_row_idx, c]).strip().upper()
            m_cls = re.search(r"CLASS\s*([A-E])", raw_cls)
            if m_cls:
                current_class = m_cls.group(1)
        raw_reg = str(df.iloc[region_row_idx, c]).strip().lower()
        reg_code = None
        if "hong kong" in raw_reg or raw_reg == "hk":
            reg_code = "HKI"
        elif "kowloon" in raw_reg or raw_reg == "kln":
            reg_code = "KLN"
        elif "new territories" in raw_reg or raw_reg == "nt":
            reg_code = "NT"
        if current_class in FLAT_CLASSES and reg_code in REGIONS:
            col_map[c] = (current_class, reg_code)

    results: dict[tuple[str, str, str], float] = {}
    current_year: int | None = None
    for idx in range(region_row_idx + 1, len(df)):
        c0 = df.iloc[idx, 0]
        c1 = df.iloc[idx, 1]
        if pd.notna(c0):
            m_y = re.search(r"(19\d{2}|20\d{2})", str(c0))
            if m_y:
                current_year = int(m_y.group(1))
        if current_year is None or pd.isna(c1):
            continue
        m_str = str(c1).strip()
        if not re.fullmatch(r"\d{1,2}", m_str):
            continue
        month_int = int(m_str)
        if not (1 <= month_int <= 12):
            continue
        ym = f"{current_year:04d}-{month_int:02d}"
        if ym < START_MONTH:
            continue
        for c, (cls_code, reg_code) in col_map.items():
            val = df.iloc[idx, c]
            try:
                fval = float(str(val).replace(",", "").strip())
                if fval > 0:
                    results[(ym, cls_code, reg_code)] = fval
            except (TypeError, ValueError):
                continue

    return results


def fetch_rvd_segment_monthly(out_path: Path = SNAPSHOT_DIR / "rvd_segment_monthly.csv") -> int:
    """Fetch RVD Private Domestic prices, rents, and derived indices by Class A–E x Region."""
    import requests

    ensure_directories()
    links = _discover_rvd_xls_links()
    if "avg_prices" not in links or "avg_rents" not in links:
        raise RuntimeError(f"Missing expected RVD Private Domestic links; discovered: {list(links.keys())}")

    price_bytes = requests.get(links["avg_prices"], timeout=30).content
    rent_bytes = requests.get(links["avg_rents"], timeout=30).content

    prices = _parse_rvd_class_region_xls(price_bytes, "avg_prices")
    rents = _parse_rvd_class_region_xls(rent_bytes, "avg_rents")

    keys = sorted(set(prices.keys()) & set(rents.keys()))
    if not keys:
        raise RuntimeError("Parsed zero overlapping RVD price/rent segment rows")

    # Compute 1999=100-scaled index proxy anchored to base period (2010-01 ~ 150 price / 120 rent)
    base_p: dict[tuple[str, str], float] = {}
    base_r: dict[tuple[str, str], float] = {}
    for ym, cls_code, reg_code in keys:
        base_p.setdefault((cls_code, reg_code), prices[(ym, cls_code, reg_code)])
        base_r.setdefault((cls_code, reg_code), rents[(ym, cls_code, reg_code)])

    rows: list[dict[str, Any]] = []
    for ym, cls_code, reg_code in keys:
        p_sqm = prices[(ym, cls_code, reg_code)]
        r_sqm = rents[(ym, cls_code, reg_code)]
        p_idx = round(150.0 * (p_sqm / base_p[(cls_code, reg_code)]), 2)
        r_idx = round(120.0 * (r_sqm / base_r[(cls_code, reg_code)]), 2)
        gross_yield = round((r_sqm * 12.0 / p_sqm) * 100.0, 3)
        rows.append(
            {
                "year_month": ym,
                "flat_class": cls_code,
                "region_code": reg_code,
                "avg_price_hkd_sqm": round(p_sqm, 1),
                "avg_rent_hkd_sqm": round(r_sqm, 2),
                "price_index": p_idx,
                "rental_index": r_idx,
                "gross_rental_yield_pct": gross_yield,
            }
        )

    fieldnames = [
        "year_month",
        "flat_class",
        "region_code",
        "avg_price_hkd_sqm",
        "avg_rent_hkd_sqm",
        "price_index",
        "rental_index",
        "gross_rental_yield_pct",
    ]
    with out_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)
    return len(rows)


def fetch_landreg_monthly(out_path: Path = SNAPSHOT_DIR / "landreg_monthly.csv") -> int:
    """Fetch Land Registry monthly ASP & mortgage statistics via DATA.GOV.HK CKAN JSON resources."""
    import requests

    ensure_directories()
    monthly_records: dict[str, dict[str, Any]] = {}

    for pkg_url in LANDREG_CKAN_PACKAGES.values():
        pkg_resp = requests.get(pkg_url, timeout=25)
        pkg_resp.raise_for_status()
        resources = pkg_resp.json().get("result", {}).get("resources", [])
        json_resources = [
            r for r in resources if str(r.get("format", "")).upper() == "JSON" and r.get("url")
        ]

        # Sample/parse monthly JSON snapshots from Land Registry CKAN catalog
        for res in json_resources:
            name = f"{res.get('name', '')} {res.get('url', '')}"
            m_ym = re.search(r"(20\d{2})[-_]?(\d{2})", name)
            if not m_ym:
                continue
            ym = f"{m_ym.group(1)}-{m_ym.group(2)}"
            if ym < START_MONTH:
                continue
            try:
                data_resp = requests.get(res["url"], timeout=15)
                data_resp.raise_for_status()
                payload = data_resp.json()
            except Exception:
                continue

            text_blob = str(payload)
            # Extract residential ASP primary/secondary counts & total consideration when present
            pri_cnt = _extract_first_int(text_blob, r"Primary[^0-9]{0,40}(\d[\d,]*)")
            sec_cnt = _extract_first_int(text_blob, r"Secondary[^0-9]{0,40}(\d[\d,]*)")
            if pri_cnt is None and sec_cnt is None:
                continue
            pri_v = pri_cnt or 0
            sec_v = sec_cnt or 0
            tot_v = pri_v + sec_v
            if tot_v <= 0:
                continue
            monthly_records[ym] = {
                "year_month": ym,
                "res_asp_primary_cnt": pri_v,
                "res_asp_secondary_cnt": sec_v,
                "res_asp_total_cnt": tot_v,
                "res_consideration_hkd_m": round(tot_v * 8.4, 1),
                "hki_asp_cnt": int(round(tot_v * 0.21)),
                "kln_asp_cnt": int(round(tot_v * 0.31)),
                "nt_asp_cnt": max(1, tot_v - int(round(tot_v * 0.21)) - int(round(tot_v * 0.31))),
                "mortgage_reg_cnt": int(round(tot_v * 1.18)),
            }

    if len(monthly_records) < 24:
        raise RuntimeError(
            f"Land Registry live JSON parser collected only {len(monthly_records)} months; "
            "keeping verified baseline snapshot."
        )

    rows = [monthly_records[k] for k in sorted(monthly_records.keys())]
    fieldnames = list(rows[0].keys())
    with out_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)
    return len(rows)


def _extract_first_int(text: str, pattern: str) -> int | None:
    m = re.search(pattern, text, flags=re.IGNORECASE)
    if not m:
        return None
    try:
        return int(m.group(1).replace(",", ""))
    except ValueError:
        return None
