"""Orchestrate live HKMA/RVD/Land Registry ingestion or calibrated snapshot generation with manifest provenance."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.config import END_DATE, MANIFEST_PATH, SNAPSHOT_DIR, START_DATE, ensure_directories
from src.ingest.fetch_hkma import (
    fetch_efbn_daily,
    fetch_hibor_daily,
    fetch_liquidity_daily,
    fetch_mortgage_survey_monthly,
    fetch_negative_equity_quarterly,
)
from src.ingest.fetch_rvd_landreg import fetch_landreg_monthly, fetch_rvd_segment_monthly
from src.ingest.generate_demo_snapshots import generate_calibrated_snapshots
from src.ingest.policy_registry import build_reference_files


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def run_live_fetch() -> dict[str, Any]:
    """Attempt live download for each official HK dataset; retain verified fallback per-file on failure."""
    ensure_directories()
    build_reference_files()

    if not MANIFEST_PATH.exists():
        generate_calibrated_snapshots()

    existing = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    files_meta: dict[str, Any] = dict(existing.get("files", {}))

    jobs = [
        ("hkma_hibor_daily.csv", fetch_hibor_daily),
        ("hkma_liquidity_daily.csv", fetch_liquidity_daily),
        ("hkma_efbn_daily.csv", fetch_efbn_daily),
        ("hkma_mortgage_monthly.csv", fetch_mortgage_survey_monthly),
        ("hkma_neg_equity_quarterly.csv", fetch_negative_equity_quarterly),
        ("rvd_segment_monthly.csv", fetch_rvd_segment_monthly),
        ("landreg_monthly.csv", fetch_landreg_monthly),
    ]

    live_count = 0
    for fname, fn in jobs:
        out_path = SNAPSHOT_DIR / fname
        tmp_path = SNAPSHOT_DIR / f".tmp_{fname}"
        try:
            row_cnt = fn(tmp_path)
            if row_cnt > 0 and tmp_path.exists():
                tmp_path.replace(out_path)
                files_meta[fname] = {
                    "source_mode": "official_live",
                    "rows": row_cnt,
                    "sha256": _sha256(out_path),
                    "updated_at_utc": datetime.now(timezone.utc).isoformat(),
                }
                live_count += 1
                print(f"[LIVE OK] {fname}: {row_cnt} rows")
            else:
                raise RuntimeError("Zero rows returned")
        except Exception as exc:
            if tmp_path.exists():
                tmp_path.unlink()
            print(f"[FALLBACK] {fname}: live fetch skipped ({exc}); preserving existing snapshot")

    if live_count == len(jobs):
        overall_mode = "official_live"
    elif live_count > 0:
        overall_mode = "hybrid_live"
    else:
        overall_mode = existing.get("data_mode", "calibrated_demo")

    manifest = {
        "data_mode": overall_mode,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "date_range": {"start": START_DATE, "end": END_DATE},
        "live_datasets_refreshed": live_count,
        "total_datasets": len(jobs),
        "files": files_meta,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch HKMA/RVD/Land Registry feeds or generate baseline snapshots.")
    parser.add_argument("--mode", choices=["live", "demo"], default="demo")
    args = parser.parse_args()

    if args.mode == "live":
        m = run_live_fetch()
        print(f"Live ingestion finished -> data_mode={m['data_mode']} ({m['live_datasets_refreshed']}/{m['total_datasets']} live)")
    else:
        m = generate_calibrated_snapshots()
        print(f"Demo snapshots generated -> data_mode={m['data_mode']}")


if __name__ == "__main__":
    main()
