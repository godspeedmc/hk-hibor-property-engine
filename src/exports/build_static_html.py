"""Generate self-contained, zero-CDN bilingual (EN / 繁體中文) GitHub Pages dashboard (`docs/index.html`).

Embeds live computed warehouse & econometric model JSONs, responsive SVG charts with hover tooltips,
and an exact client-side JavaScript mirror of the Dual-Persona Bank Treasury & Prop-Tech Simulator.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from src.config import DOCS_DIR, MANIFEST_PATH, MODELS_DIR, PBI_EXPORT_DIR, ensure_directories
from src.i18n import TRANSLATIONS
from src.models.simulator import load_simulator_context


def _load_bundle() -> dict[str, Any]:
    with (PBI_EXPORT_DIR / "fact_monthly_transmission.csv").open("r", encoding="utf-8") as f:
        m_rows = list(csv.DictReader(f))

    monthly_compact = [
        {
            "ym": r["year_month"],
            "h1m": round(float(r["hibor_1m_avg"]), 3),
            "h3m": round(float(r["hibor_3m_avg"]), 3),
            "cap": round(float(r["h_plan_cap_avg"]), 3),
            "eff": round(float(r["effective_h_plan_rate_avg"]), 3),
            "cush": round(float(r["cap_cushion_bps_avg"]), 1),
            "bal": round(float(r["agg_balance_avg_hkd_m"]) / 1000.0, 1),
            "vol": round(float(r["hibor_1m_intra_vol"]), 3),
            "px": round(float(r["rvd_price_index_all"]), 1),
            "rent": round(float(r["rvd_rental_index_all"]), 1),
            "yld": round(float(r["rvd_gross_yield_all"]), 2),
            "sec": int(float(r["res_asp_secondary_cnt"])),
            "app": round(float(r["new_loans_approved_hkd_m"]) / 1000.0, 2),
            "drw": round(float(r["new_loans_drawn_hkd_m"]) / 1000.0, 2),
            "ne": int(float(r["neg_equity_cases"])),
            "del": round(float(r["delinquency_ratio_3m_pct"]), 3),
            "cl": int(float(r["is_che_lat"])),
            "yoy_px": round(float(r["rvd_price_yoy_pct"]), 1) if r["rvd_price_yoy_pct"] not in ("", None) else 0.0,
            "yoy_sec": round(float(r["sec_vol_yoy_pct"]), 1) if r["sec_vol_yoy_pct"] not in ("", None) else 0.0,
        }
        for r in m_rows
    ]

    # Segment historical PTI series (quarterly sampled for compact file size while retaining full 2010–2026 fidelity)
    seg_pti: dict[str, list[dict[str, Any]]] = {}
    with (PBI_EXPORT_DIR / "fact_segment_affordability.csv").open("r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            ym = r["year_month"]
            if ym.endswith(("-03", "-06", "-09", "-12")) or ym == m_rows[-1]["year_month"]:
                sid = r["segment_id"]
                seg_pti.setdefault(sid, []).append(
                    {
                        "ym": ym,
                        "pc": round(float(r["pti_constant_policy_pct"]), 1),
                        "pp": round(float(r["pti_policy_adjusted_pct"]), 1),
                        "sd": round(float(r["stress_dsr_pct"]), 1),
                    }
                )

    var_data = json.loads((MODELS_DIR / "var_irf.json").read_text(encoding="utf-8"))
    adl_data = json.loads((MODELS_DIR / "adl_transmission.json").read_text(encoding="utf-8"))
    seg_data = json.loads((MODELS_DIR / "segment_elasticities.json").read_text(encoding="utf-8"))
    surv_data = json.loads((MODELS_DIR / "survival_credit_stress.json").read_text(encoding="utf-8"))
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8")) if MANIFEST_PATH.exists() else {"data_mode": "calibrated_demo"}
    sim_ctx = load_simulator_context()

    return {
        "manifest": {
            "data_mode": manifest.get("data_mode", "calibrated_demo"),
            "date_range": manifest.get("date_range", {}),
        },
        "i18n": TRANSLATIONS,
        "monthly": monthly_compact,
        "seg_pti": seg_pti,
        "var": var_data,
        "adl": adl_data,
        "segments": seg_data["segments"],
        "tier_summary": seg_data["tier_summary"],
        "survival": surv_data,
        "baseline": sim_ctx["baseline"],
    }


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Hong Kong HIBOR, Liquidity &amp; Property Transaction Sensitivity Engine</title>
<style>
  :root {
    --bg: #080e1c;
    --panel: #0f172a;
    --panel2: #142038;
    --border: #1e2d4a;
    --text: #e2e8f0;
    --muted: #94a3b8;
    --cyan: #38bdf8;
    --emerald: #10b981;
    --amber: #f59e0b;
    --rose: #f43f5e;
    --indigo: #818cf8;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', 'PingFang HK', 'Microsoft JhengHei', sans-serif;
    background: radial-gradient(circle at top right, #112240 0%, var(--bg) 52%);
    color: var(--text);
    line-height: 1.5;
  }
  .wrap { max-width: 1380px; margin: 0 auto; padding: 20px 24px 48px; }
  header {
    display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start;
    gap: 16px; border-bottom: 1px solid var(--border); padding-bottom: 16px; margin-bottom: 18px;
  }
  h1 { margin: 0; font-size: 1.55rem; font-weight: 700; letter-spacing: -0.02em; color: #f8fafc; }
  .subtitle { color: var(--muted); font-size: 0.86rem; margin-top: 4px; }
  .top-controls { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .badge {
    display: inline-flex; align-items: center; gap: 6px; padding: 5px 12px; border-radius: 999px;
    font-size: 0.76rem; font-weight: 600; background: rgba(245,158,11,0.14);
    color: #fbbf24; border: 1px solid rgba(245,158,11,0.35);
  }
  .badge.live { background: rgba(16,185,129,0.14); color: #34d399; border-color: rgba(16,185,129,0.35); }
  .lang-btn {
    background: var(--panel2); color: var(--text); border: 1px solid var(--border);
    padding: 6px 14px; border-radius: 8px; cursor: pointer; font-weight: 600; font-size: 0.82rem;
  }
  .lang-btn:hover { border-color: var(--cyan); color: var(--cyan); }
  .kpi-grid { display: grid; grid-template-columns: repeat(6, 1fr); gap: 12px; margin-bottom: 18px; }
  @media (max-width: 1100px) { .kpi-grid { grid-template-columns: repeat(3, 1fr); } }
  @media (max-width: 640px) { .kpi-grid { grid-template-columns: repeat(2, 1fr); } }
  .kpi {
    background: linear-gradient(160deg, var(--panel2), var(--panel));
    border: 1px solid var(--border); border-radius: 11px; padding: 12px 14px;
  }
  .kpi-label { font-size: 0.74rem; color: var(--muted); text-transform: uppercase; letter-spacing: 0.04em; }
  .kpi-val { font-size: 1.38rem; font-weight: 700; margin-top: 4px; color: #f8fafc; font-variant-numeric: tabular-nums; }
  .kpi-sub { font-size: 0.76rem; color: var(--cyan); margin-top: 2px; font-variant-numeric: tabular-nums; }
  .kpi-sub.pos { color: var(--emerald); }
  .kpi-sub.neg { color: var(--rose); }
  .tabs { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 18px; border-bottom: 1px solid var(--border); padding-bottom: 10px; }
  .tab-btn {
    background: transparent; color: var(--muted); border: 1px solid transparent;
    padding: 9px 16px; border-radius: 9px; cursor: pointer; font-weight: 600; font-size: 0.88rem;
  }
  .tab-btn.active { background: rgba(56,189,248,0.14); color: var(--cyan); border-color: rgba(56,189,248,0.38); }
  .tab-pane { display: none; }
  .tab-pane.active { display: block; }
  .card {
    background: var(--panel); border: 1px solid var(--border); border-radius: 12px;
    padding: 16px 18px; margin-bottom: 16px;
  }
  .card h2 { margin: 0 0 10px; font-size: 1.02rem; font-weight: 600; color: #f1f5f9; }
  .grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
  .grid-3 { display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; }
  .sim-layout { display: grid; grid-template-columns: 355px 1fr; gap: 18px; }
  @media (max-width: 980px) { .grid-2, .grid-3, .sim-layout { grid-template-columns: 1fr; } }
  .svg-box { width: 100%; overflow: hidden; }
  .legend { display: flex; gap: 14px; flex-wrap: wrap; font-size: 0.78rem; color: var(--muted); margin-bottom: 8px; }
  .leg-dot { display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 5px; vertical-align: middle; }
  table { width: 100%; border-collapse: collapse; font-size: 0.82rem; font-variant-numeric: tabular-nums; }
  th, td { padding: 8px 10px; text-align: left; border-bottom: 1px solid var(--border); }
  th { color: var(--muted); font-weight: 600; font-size: 0.75rem; text-transform: uppercase; letter-spacing: 0.03em; }
  td.num, th.num { text-align: right; }
  select, input[type="range"] { width: 100%; }
  select {
    background: var(--panel2); color: var(--text); border: 1px solid var(--border);
    padding: 8px 10px; border-radius: 8px; font-size: 0.84rem; margin-bottom: 10px;
  }
  .ctrl-group { margin-bottom: 12px; }
  .ctrl-label { display: flex; justify-content: space-between; font-size: 0.8rem; color: var(--muted); margin-bottom: 3px; }
  .ctrl-label strong { color: var(--cyan); font-variant-numeric: tabular-nums; }
  .persona-switch { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-bottom: 12px; }
  .persona-btn {
    padding: 8px 10px; border-radius: 8px; border: 1px solid var(--border); background: var(--panel2);
    color: var(--muted); cursor: pointer; font-weight: 600; font-size: 0.79rem; text-align: center;
  }
  .persona-btn.active { background: rgba(16,185,129,0.16); color: var(--emerald); border-color: rgba(16,185,129,0.45); }
  .btn-dl {
    background: linear-gradient(135deg, #0284c7, #2563eb); color: #fff; border: none;
    padding: 9px 14px; border-radius: 8px; cursor: pointer; font-weight: 600; font-size: 0.82rem; width: 100%; margin-top: 8px;
  }
  .hm-grid { display: grid; grid-template-columns: 110px repeat(3, 1fr); gap: 6px; margin-top: 10px; }
  .hm-cell {
    padding: 12px 10px; border-radius: 8px; text-align: center; font-weight: 700;
    font-size: 0.92rem; font-variant-numeric: tabular-nums; border: 1px solid rgba(255,255,255,0.06);
  }
  .hm-hdr { font-size: 0.76rem; color: var(--muted); text-align: center; font-weight: 600; padding: 6px; }
  .hm-rowlbl { font-size: 0.8rem; color: var(--text); font-weight: 600; display: flex; align-items: center; }
  .check-row { display: flex; align-items: center; gap: 8px; font-size: 0.82rem; margin: 10px 0; cursor: pointer; }
  footer { margin-top: 28px; padding-top: 14px; border-top: 1px solid var(--border); color: var(--muted); font-size: 0.78rem; display: flex; justify-content: space-between; flex-wrap: wrap; gap: 8px; }
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div>
      <h1 id="t-app-title"></h1>
      <div class="subtitle" id="t-app-subtitle"></div>
    </div>
    <div class="top-controls">
      <span id="provenance-badge" class="badge"></span>
      <button id="lang-toggle" class="lang-btn">繁體中文</button>
    </div>
  </header>

  <section class="kpi-grid" id="top-kpis"></section>

  <nav class="tabs">
    <button class="tab-btn active" data-tab="tab1" id="t-tab-1"></button>
    <button class="tab-btn" data-tab="tab2" id="t-tab-2"></button>
    <button class="tab-btn" data-tab="tab3" id="t-tab-3"></button>
    <button class="tab-btn" data-tab="tab4" id="t-tab-4"></button>
  </nav>

  <!-- TAB 1 -->
  <div id="tab1" class="tab-pane active">
    <div class="card">
      <h2 id="t-sec-term"></h2>
      <div class="legend">
        <span><span class="leg-dot" style="background:#38bdf8"></span>1M HIBOR (%)</span>
        <span><span class="leg-dot" style="background:#f59e0b"></span>H-Plan Cap (Small P - 1.75%)</span>
        <span><span class="leg-dot" style="background:#10b981"></span>Effective H-Plan Rate (%)</span>
        <span><span class="leg-dot" style="background:rgba(56,189,248,0.32)"></span>Aggregate Balance (HK$ Bn)</span>
      </div>
      <div id="chart-rates-bal" class="svg-box"></div>
    </div>
    <div class="grid-2">
      <div class="card">
        <h2 id="t-sec-cap"></h2>
        <div id="chart-cap-cushion" class="svg-box"></div>
      </div>
      <div class="card">
        <h2 id="t-sec-vol"></h2>
        <div id="chart-vol" class="svg-box"></div>
      </div>
    </div>
  </div>

  <!-- TAB 2 -->
  <div id="tab2" class="tab-pane">
    <div class="card">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;">
        <h2 id="t-sec-var" style="margin:0;"></h2>
        <div style="min-width:260px;">
          <select id="irf-shock-select">
            <option value="hibor_plus_50bps">+50bps 1M HIBOR Shock</option>
            <option value="hibor_plus_25bps">+25bps 1M HIBOR Shock</option>
            <option value="agg_bal_minus_50b">-HK$50B Aggregate Balance Drain</option>
          </select>
        </div>
      </div>
      <div class="grid-3" style="margin-top:10px;">
        <div><div style="font-size:0.82rem;color:#94a3b8;margin-bottom:4px;">Secondary ASP Volume (Cum %)</div><div id="chart-irf-sec"></div></div>
        <div><div style="font-size:0.82rem;color:#94a3b8;margin-bottom:4px;">New Mortgage Drawdowns (Cum %)</div><div id="chart-irf-drw"></div></div>
        <div><div style="font-size:0.82rem;color:#94a3b8;margin-bottom:4px;">RVD Price Index (Cum %)</div><div id="chart-irf-px"></div></div>
      </div>
    </div>
    <div class="grid-2">
      <div class="card">
        <h2 id="t-sec-adl"></h2>
        <table id="tbl-adl"></table>
      </div>
      <div class="card">
        <h2>Granger Causality Wald F-Tests</h2>
        <table id="tbl-granger"></table>
      </div>
    </div>
  </div>

  <!-- TAB 3 -->
  <div id="tab3" class="tab-pane">
    <div class="card">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;">
        <h2 id="t-sec-hm" style="margin:0;"></h2>
        <div style="min-width:280px;">
          <select id="hm-metric-select">
            <option value="rate_elasticity_100bps_pct">Rate Sensitivity (% Price per +100bps)</option>
            <option value="latest_gross_yield_pct">Latest Gross Rental Yield (%)</option>
            <option value="latest_carry_spread_pct">Rent minus H-Plan Mortgage Carry (%)</option>
            <option value="latest_pti_policy_adj_pct">Policy-Adjusted Payment-to-Income (%)</option>
            <option value="drawdown_from_2021_peak_pct">Drawdown from 2021 Peak (%)</option>
          </select>
        </div>
      </div>
      <div id="heatmap-box"></div>
    </div>
    <div class="grid-2">
      <div class="card">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
          <h2 id="t-sec-pti" style="margin:0;"></h2>
          <select id="pti-seg-select" style="width:140px;margin:0;"></select>
        </div>
        <div class="legend" style="margin-top:8px;">
          <span><span class="leg-dot" style="background:#38bdf8"></span>Constant-Policy PTI (70% LTV)</span>
          <span><span class="leg-dot" style="background:#10b981"></span>Policy-Adjusted PTI</span>
          <span><span class="leg-dot" style="background:#f43f5e"></span>Stressed DSR</span>
        </div>
        <div id="chart-pti"></div>
      </div>
      <div class="card">
        <h2 id="t-sec-surv"></h2>
        <div class="legend">
          <span><span class="leg-dot" style="background:#f59e0b"></span>H-Plan Cap-Binding Spell</span>
          <span><span class="leg-dot" style="background:#38bdf8"></span>Secondary Drought Spell</span>
        </div>
        <div id="chart-km"></div>
      </div>
    </div>
  </div>

  <!-- TAB 4 -->
  <div id="tab4" class="tab-pane">
    <div class="sim-layout">
      <div class="card">
        <h2 id="t-sim-persona"></h2>
        <div class="persona-switch">
          <button class="persona-btn active" data-persona="treasury" id="btn-p-treasury"></button>
          <button class="persona-btn" data-persona="proptech" id="btn-p-proptech"></button>
        </div>
        <label class="ctrl-label" id="t-sim-preset"></label>
        <select id="sim-preset">
          <option value="cut" id="opt-cut"></option>
          <option value="hike" id="opt-hike"></option>
          <option value="chelat" id="opt-chelat"></option>
          <option value="custom" id="opt-custom"></option>
        </select>

        <div class="ctrl-group">
          <div class="ctrl-label"><span id="lbl-hibor"></span><strong id="val-hibor">-75 bps</strong></div>
          <input type="range" id="in-hibor" min="-150" max="150" step="5" value="-75" />
        </div>
        <div class="ctrl-group">
          <div class="ctrl-label"><span id="lbl-prime"></span><strong id="val-prime">-25 bps</strong></div>
          <input type="range" id="in-prime" min="-75" max="75" step="12.5" value="-25" />
        </div>
        <div class="ctrl-group">
          <div class="ctrl-label"><span id="lbl-bal"></span><strong id="val-bal">+35B</strong></div>
          <input type="range" id="in-bal" min="-40" max="150" step="5" value="35" />
        </div>
        <div class="ctrl-group">
          <div class="ctrl-label"><span id="lbl-ltv"></span><strong id="val-ltv">70%</strong></div>
          <input type="range" id="in-ltv" min="50" max="90" step="5" value="70" />
        </div>
        <div class="ctrl-group">
          <div class="ctrl-label"><span id="lbl-stress"></span><strong id="val-stress">0 bps</strong></div>
          <input type="range" id="in-stress" min="0" max="300" step="100" value="0" />
        </div>
        <label class="check-row"><input type="checkbox" id="in-chelat" checked /> <span id="lbl-chelat"></span></label>
        <div class="ctrl-group">
          <div class="ctrl-label"><span id="lbl-book"></span><strong id="val-book">HK$120B</strong></div>
          <input type="range" id="in-book" min="20" max="400" step="10" value="120" />
        </div>
        <div class="grid-2" style="gap:8px;">
          <div>
            <label class="ctrl-label" id="lbl-cls"></label>
            <select id="in-cls"><option>A</option><option selected>B</option><option>C</option><option>D</option><option>E</option></select>
          </div>
          <div>
            <label class="ctrl-label" id="lbl-reg"></label>
            <select id="in-reg"><option value="HKI">HKI</option><option value="KLN">KLN</option><option value="NT" selected>NT</option></select>
          </div>
        </div>
        <button class="btn-dl" id="btn-dl-csv"></button>
      </div>

      <div>
        <div class="grid-3" id="sim-kpis" style="margin-bottom:14px;"></div>
        <div class="card">
          <h2 id="sim-chart-title">12-Month Stress Trajectory (with 90% CI)</h2>
          <div id="chart-sim-traj"></div>
        </div>
        <div class="card">
          <h2>15-Segment Stress Matrix (Class A–E × HKI / KLN / NT)</h2>
          <div style="overflow-x:auto;"><table id="tbl-sim-segs"></table></div>
        </div>
      </div>
    </div>
  </div>

  <footer>
    <span>Hong Kong HIBOR, Liquidity &amp; Property Transaction Sensitivity Engine · Sources: HKMA Open API, RVD, Land Registry (DATA.GOV.HK)</span>
    <span>DuckDB Pure-SQL · VAR(2)/ADL · Kaplan-Meier/Cox PH · Dual-Persona Simulator</span>
  </footer>
</div>

<script>
const DATA = __DATA_JSON__;
let lang = "en";
let persona = "treasury";
let lastSimTraj = [];

const tr = (k) => (DATA.i18n[lang] && DATA.i18n[lang][k]) || DATA.i18n.en[k] || k;

function svgLineChart(containerId, seriesList, xLabels, opts = {}) {
  const el = document.getElementById(containerId);
  const W = opts.w || 640, H = opts.h || 250;
  const pad = { l: 48, r: opts.bars ? 46 : 18, t: 16, b: 28 };
  const pw = W - pad.l - pad.r, ph = H - pad.t - pad.b;

  const allY = [];
  seriesList.forEach(s => s.data.forEach(v => { if (v !== null && !Number.isNaN(v)) allY.push(v); }));
  if (opts.band) {
    opts.band.lo.forEach(v => { if (v !== null && !Number.isNaN(v)) allY.push(v); });
    opts.band.hi.forEach(v => { if (v !== null && !Number.isNaN(v)) allY.push(v); });
  }
  if (opts.zeroLine) allY.push(0);
  if (opts.refLine !== undefined) allY.push(opts.refLine);
  let yMin = Math.min(...allY), yMax = Math.max(...allY);
  if (yMax - yMin < 1e-6) { yMin -= 1; yMax += 1; }
  const margin = (yMax - yMin) * 0.08;
  yMin -= margin; yMax += margin;

  const n = xLabels.length;
  const xPos = (i) => pad.l + (n <= 1 ? 0 : (i / (n - 1)) * pw);
  const yPos = (v) => pad.t + ph - ((v - yMin) / (yMax - yMin)) * ph;

  let svg = `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;display:block;">`;
  // Horizontal grid
  for (let g = 0; g <= 4; g++) {
    const val = yMin + (g / 4) * (yMax - yMin);
    const y = yPos(val);
    svg += `<line x1="${pad.l}" y1="${y}" x2="${W - pad.r}" y2="${y}" stroke="#1e2d4a" stroke-dasharray="3 3" />`;
    svg += `<text x="${pad.l - 6}" y="${y + 3}" text-anchor="end" fill="#94a3b8" font-size="10">${val.toFixed(opts.dec ?? 1)}</text>`;
  }

  // Optional background bar series (secondary axis)
  if (opts.bars) {
    const bMax = Math.max(...opts.bars.data, 1) * 1.15;
    const bw = Math.max(1.5, pw / n - 0.6);
    opts.bars.data.forEach((v, i) => {
      const bh = (v / bMax) * ph;
      svg += `<rect x="${xPos(i) - bw/2}" y="${pad.t + ph - bh}" width="${bw}" height="${bh}" fill="${opts.bars.color || 'rgba(56,189,248,0.22)'}" />`;
    });
    for (let g = 0; g <= 2; g++) {
      const bv = (g / 2) * bMax;
      const y = pad.t + ph - (bv / bMax) * ph;
      svg += `<text x="${W - pad.r + 5}" y="${y + 3}" text-anchor="start" fill="#64748b" font-size="10">${bv.toFixed(0)}B</text>`;
    }
  }

  // Optional CI band
  if (opts.band) {
    const hiPts = opts.band.hi.map((v, i) => `${xPos(i).toFixed(1)},${yPos(v).toFixed(1)}`).join(" ");
    const loPts = opts.band.lo.map((v, i) => `${xPos(i).toFixed(1)},${yPos(v).toFixed(1)}`).reverse().join(" ");
    svg += `<polygon points="${hiPts} ${loPts}" fill="${opts.band.color || 'rgba(56,189,248,0.16)'}" />`;
  }

  if (opts.zeroLine) {
    const zy = yPos(0);
    svg += `<line x1="${pad.l}" y1="${zy}" x2="${W - pad.r}" y2="${zy}" stroke="#ef4444" stroke-dasharray="4 3" stroke-width="1.2" />`;
  }
  if (opts.refLine !== undefined) {
    const ry = yPos(opts.refLine);
    svg += `<line x1="${pad.l}" y1="${ry}" x2="${W - pad.r}" y2="${ry}" stroke="#fbbf24" stroke-dasharray="4 3" stroke-width="1.2" />`;
  }

  // Line series
  seriesList.forEach(s => {
    let d = "";
    s.data.forEach((v, i) => {
      const x = xPos(i).toFixed(1), y = yPos(v).toFixed(1);
      if (i === 0) d += `M ${x} ${y}`;
      else if (s.step) d += ` H ${x} V ${y}`;
      else d += ` L ${x} ${y}`;
    });
    if (s.area) {
      const baseY = yPos(0);
      svg += `<path d="${d} L ${xPos(n-1).toFixed(1)} ${baseY} L ${xPos(0).toFixed(1)} ${baseY} Z" fill="${s.area}" />`;
    }
    svg += `<path d="${d}" fill="none" stroke="${s.color}" stroke-width="${s.width || 2.1}" ${s.dash ? `stroke-dasharray="${s.dash}"` : ""} />`;
    if (s.dots) {
      s.data.forEach((v, i) => {
        svg += `<circle cx="${xPos(i).toFixed(1)}" cy="${yPos(v).toFixed(1)}" r="2.8" fill="${s.color}"><title>${xLabels[i]}: ${v}</title></circle>`;
      });
    }
  });

  // X ticks
  const step = Math.max(1, Math.floor(n / 6));
  for (let i = 0; i < n; i += step) {
    svg += `<text x="${xPos(i)}" y="${H - 6}" text-anchor="middle" fill="#94a3b8" font-size="10">${xLabels[i]}</text>`;
  }
  svg += `</svg>`;
  el.innerHTML = svg;
}

function renderStaticTabs() {
  const m = DATA.monthly;
  const xYm = m.map(r => r.ym);
  svgLineChart("chart-rates-bal", [
    { data: m.map(r => r.h1m), color: "#38bdf8", width: 2.0 },
    { data: m.map(r => r.cap), color: "#f59e0b", width: 1.8, dash: "5 3" },
    { data: m.map(r => r.eff), color: "#10b981", width: 2.4 },
  ], xYm, { w: 1220, h: 310, bars: { data: m.map(r => r.bal), color: "rgba(56,189,248,0.20)" }, dec: 1 });

  svgLineChart("chart-cap-cushion", [
    { data: m.map(r => r.cush), color: "#f97316", width: 2.0, area: "rgba(249,115,22,0.16)" }
  ], xYm, { w: 590, h: 225, zeroLine: true, dec: 0 });

  svgLineChart("chart-vol", [
    { data: m.map(r => r.vol), color: "#a78bfa", width: 2.0, area: "rgba(167,139,250,0.16)" }
  ], xYm, { w: 590, h: 225, dec: 2 });

  renderIrf();
  renderAdlGranger();
  renderHeatmap();
  renderPti();
  renderSurvival();
}

function renderIrf() {
  const shock = document.getElementById("irf-shock-select").value;
  const recs = DATA.var.irf_records.filter(r => r.shock_id === shock);
  [
    ["secondary_asp_volume", "chart-irf-sec", "#38bdf8"],
    ["mortgage_drawdowns", "chart-irf-drw", "#10b981"],
    ["rvd_price_index", "chart-irf-px", "#f59e0b"],
  ].forEach(([tk, cid, col]) => {
    const sub = recs.filter(r => r.target_key === tk);
    svgLineChart(cid, [
      { data: sub.map(r => r.cum_response_pct), color: col, width: 2.4, dots: true }
    ], sub.map(r => "M" + r.horizon_month), {
      w: 390, h: 220, zeroLine: true, dec: 1,
      band: { lo: sub.map(r => r.ci90_low_pct), hi: sub.map(r => r.ci90_high_pct), color: "rgba(56,189,248,0.15)" }
    });
  });
}

function renderAdlGranger() {
  let adlHtml = `<tr><th>Target</th><th class="num">R²</th><th class="num">Peak Lag</th><th class="num">Rate /+100bps</th><th class="num">撤辣 Lift</th></tr>`;
  Object.values(DATA.adl).forEach(v => {
    adlHtml += `<tr><td>${v.label}</td><td class="num">${v.r2.toFixed(3)}</td><td class="num">M${v.peak_transmission_lag_months}</td><td class="num" style="color:#f43f5e">${v.eff_rate_semi_elasticity_100bps_pct.toFixed(2)}%</td><td class="num" style="color:#10b981">+${v.che_lat_long_run_lift_pct.toFixed(1)}%</td></tr>`;
  });
  document.getElementById("tbl-adl").innerHTML = adlHtml;

  let grHtml = `<tr><th>Cause</th><th>Effect</th><th class="num">F-Stat</th><th class="num">p-value</th></tr>`;
  DATA.var.granger_causality.forEach(g => {
    const sig = g.p_value < 0.05 ? "#10b981" : "#94a3b8";
    grHtml += `<tr><td>${g.cause}</td><td>${g.effect}</td><td class="num">${g.f_stat.toFixed(2)}</td><td class="num" style="color:${sig}">${g.p_value.toFixed(4)}</td></tr>`;
  });
  document.getElementById("tbl-granger").innerHTML = grHtml;
}

function renderHeatmap() {
  const metric = document.getElementById("hm-metric-select").value;
  const classes = ["A", "B", "C", "D", "E"];
  const regs = ["HKI", "KLN", "NT"];
  const regNames = { HKI: lang === "zh" ? "香港島" : "HK Island", KLN: lang === "zh" ? "九龍" : "Kowloon", NT: lang === "zh" ? "新界" : "New Territories" };
  const vals = DATA.segments.map(s => s[metric]);
  const mn = Math.min(...vals), mx = Math.max(...vals);

  let html = `<div class="hm-grid"><div></div>${regs.map(r => `<div class="hm-hdr">${regNames[r]}</div>`).join("")}`;
  classes.forEach(fc => {
    html += `<div class="hm-rowlbl">Class ${fc}</div>`;
    regs.forEach(rc => {
      const seg = DATA.segments.find(s => s.flat_class === fc && s.region_code === rc);
      const v = seg[metric];
      const norm = (v - mn) / Math.max(1e-6, mx - mn);
      const isGoodHigh = metric.includes("yield") || metric.includes("carry");
      const hue = isGoodHigh ? Math.round(norm * 135) : Math.round((1 - norm) * 185);
      const bg = `hsla(${hue}, 65%, 34%, 0.42)`;
      html += `<div class="hm-cell" style="background:${bg}">${v > 0 && metric.includes("carry") ? "+" : ""}${v.toFixed(2)}%</div>`;
    });
  });
  html += `</div>`;
  document.getElementById("heatmap-box").innerHTML = html;
}

function renderPti() {
  const seg = document.getElementById("pti-seg-select").value;
  const rows = DATA.seg_pti[seg] || [];
  svgLineChart("chart-pti", [
    { data: rows.map(r => r.pc), color: "#38bdf8", width: 2.1 },
    { data: rows.map(r => r.pp), color: "#10b981", width: 2.3 },
    { data: rows.map(r => r.sd), color: "#f43f5e", width: 1.7, dash: "4 3" },
  ], rows.map(r => r.ym), { w: 590, h: 245, refLine: 50, dec: 0 });
}

function renderSurvival() {
  const c1 = DATA.survival.kaplan_meier.cap_binding.curve;
  const c2 = DATA.survival.kaplan_meier.secondary_drought.curve;
  const maxT = Math.max(...c1.map(r => r.time), ...c2.map(r => r.time), 12);
  const gridT = [];
  for (let t = 0; t <= maxT; t++) gridT.push(t);
  const evalCurve = (curve, t) => {
    let val = 100;
    for (const pt of curve) { if (pt.time <= t) val = pt.survival * 100; }
    return val;
  };
  svgLineChart("chart-km", [
    { data: gridT.map(t => evalCurve(c1, t)), color: "#f59e0b", width: 2.4, step: true },
    { data: gridT.map(t => evalCurve(c2, t)), color: "#38bdf8", width: 2.4, step: true },
  ], gridT.map(t => t + "m"), { w: 590, h: 245, dec: 0 });
}

function monthlyPmt(principal, annualRatePct, years = 30) {
  const r = Math.max(0.0001, annualRatePct / 100.0) / 12.0;
  const n = years * 12;
  const f = Math.pow(1 + r, n);
  return principal * (r * f) / (f - 1);
}

function runSimulator() {
  const hiborDelta = parseFloat(document.getElementById("in-hibor").value);
  const primeDelta = parseFloat(document.getElementById("in-prime").value);
  const balShock = parseFloat(document.getElementById("in-bal").value);
  const ltvCap = parseFloat(document.getElementById("in-ltv").value);
  const stressBps = parseFloat(document.getElementById("in-stress").value);
  const cheLat = document.getElementById("in-chelat").checked;
  const bookB = parseFloat(document.getElementById("in-book").value);
  const tCls = document.getElementById("in-cls").value;
  const tReg = document.getElementById("in-reg").value;

  document.getElementById("val-hibor").textContent = `${hiborDelta >= 0 ? "+" : ""}${hiborDelta} bps`;
  document.getElementById("val-prime").textContent = `${primeDelta >= 0 ? "+" : ""}${primeDelta} bps`;
  document.getElementById("val-bal").textContent = `${balShock >= 0 ? "+" : ""}${balShock}B`;
  document.getElementById("val-ltv").textContent = `${ltvCap}%`;
  document.getElementById("val-stress").textContent = `${stressBps} bps`;
  document.getElementById("val-book").textContent = `HK$${bookB}B`;

  const b = DATA.baseline;
  const adl = DATA.adl;
  const secElast = Math.max(-38, Math.min(-8, adl.secondary_asp_volume.eff_rate_semi_elasticity_100bps_pct));
  const appElast = Math.max(-36, Math.min(-8, adl.mortgage_approvals.eff_rate_semi_elasticity_100bps_pct));
  const drwElast = Math.max(-32, Math.min(-6, adl.mortgage_drawdowns.eff_rate_semi_elasticity_100bps_pct));
  const pxElast = Math.max(-12, Math.min(-2.5, adl.rvd_price_index.eff_rate_semi_elasticity_100bps_pct));

  const ltvD10 = (ltvCap - 70) / 10.0;
  const strD100 = stressBps / 100.0;
  const clD = cheLat ? 0.0 : -1.0;
  const liqShock = Math.log(Math.max(20, b.agg_balance_hkd_b + balShock) / Math.max(20, b.agg_balance_hkd_b));
  const baseEff = Math.min(b.hibor_1m_pct + 1.30, b.prime_small_p_pct - 1.75);

  const volRamp = [0.18,0.42,0.68,0.85,0.94,1,1,1,1,1,1,1];
  const drwRamp = [0.08,0.25,0.50,0.74,0.88,0.96,1,1,1,1,1,1];
  const pxRamp  = [0.05,0.14,0.28,0.44,0.60,0.74,0.84,0.91,0.95,0.98,1,1];

  let capMonths = 0, squeezeSum = 0, cumAppBase = 0, cumApp = 0, cumDrwBase = 0, cumDrw = 0, cumSecBase = 0, cumSec = 0;
  const traj = [];
  for (let m = 1; m <= 12; m++) {
    const r = Math.min(1, m / 6.0);
    const hM = Math.max(0.15, b.hibor_1m_pct + (hiborDelta / 100) * r);
    const pM = Math.max(3.50, b.prime_small_p_pct + (primeDelta / 100) * r);
    const capM = pM - 1.75;
    const effM = Math.min(hM + 1.30, capM);
    if (hM + 1.30 >= capM) capMonths++;
    const sqBps = Math.max(0, 130 - (effM - hM) * 100);
    squeezeSum += sqBps;
    const dEff = effM - baseEff;

    const vPct = Math.max(-55, Math.min(85, volRamp[m-1] * (secElast * dEff + 9.5 * ltvD10 - 4.8 * strD100 + 21 * clD + 6.5 * liqShock)));
    const aPct = Math.max(-55, Math.min(85, volRamp[m-1] * (appElast * dEff + 11.0 * ltvD10 - 5.2 * strD100 + 18 * clD + 5.5 * liqShock)));
    const dPct = Math.max(-50, Math.min(80, drwRamp[m-1] * (drwElast * dEff + 10.2 * ltvD10 - 4.5 * strD100 + 16.5 * clD + 4.5 * liqShock)));
    const pPct = Math.max(-25, Math.min(25, pxRamp[m-1] * (pxElast * dEff + 2.4 * ltvD10 - 1.3 * strD100 + 3.5 * clD + 1.6 * liqShock)));

    const secM = b.monthly_sec_vol * (1 + vPct / 100);
    const appM = b.monthly_approved_hkd_m * (1 + aPct / 100);
    const drwM = b.monthly_drawn_hkd_m * (1 + dPct / 100);
    const pxM = b.rvd_price_index_all * (1 + pPct / 100);

    cumSecBase += b.monthly_sec_vol; cumSec += secM;
    cumAppBase += b.monthly_approved_hkd_m; cumApp += appM;
    cumDrwBase += b.monthly_drawn_hkd_m; cumDrw += drwM;
    traj.push({
      m, hM, capM, effM, sqBps, secM, appM, drwM, pxM, pPct,
      secLo: Math.max(600, secM * (1 - 0.045 * Math.sqrt(m))),
      secHi: secM * (1 + 0.045 * Math.sqrt(m)),
      drwLo: Math.max(4000, drwM * (1 - 0.040 * Math.sqrt(m))),
      drwHi: drwM * (1 + 0.040 * Math.sqrt(m)),
    });
  }
  lastSimTraj = traj;

  const endM = traj[11];
  const avgSq = squeezeSum / 12.0;
  const niiImpact = -(bookB * 1000) * (avgSq / 10000);
  const projDd = Math.max(0, b.price_drawdown_36m_pct - endM.pPct);
  const delB = DATA.survival.delinquency_model.beta;
  const projDel = Math.max(0.02, Math.min(0.45, b.delinquency_3m_pct + Math.max(0.0012, Math.abs(delB[1])) * (projDd - b.price_drawdown_36m_pct) + Math.max(0.012, Math.abs(delB[2])) * (endM.effM - baseEff)));
  const projNe = Math.round(Math.max(200, Math.min(95000, b.neg_equity_cases * Math.pow(Math.max(0.25, projDd / Math.max(1, b.price_drawdown_36m_pct)), 2.15))));

  // Survival drought recovery
  const coxMap = {};
  DATA.survival.cox_drought_exit.covariates.forEach(c => coxMap[c.covariate] = c.beta);
  const eta = Math.max(0.15, coxMap.hibor_3m_cut_pp || 0.45) * (-hiborDelta / 100) + Math.max(0.10, coxMap.agg_balance_3m_log_growth || 0.30) * liqShock + Math.max(0.20, coxMap.macroprudential_easing_flag || 0.50) * (cheLat && ltvCap >= 70 ? 1 : -0.5);
  const hr = Math.exp(Math.max(-1.8, Math.min(1.8, eta)));
  const exit12m = (1 - Math.pow(0.28, hr)) * 100;

  // Segment projections
  const incMult = { A: 1.0, B: 1.25, C: 1.85, D: 2.85, E: 4.5 };
  const endDEff = endM.effM - baseEff;
  let targetSeg = null;
  let segRowsHtml = `<tr><th>Segment</th><th>Tier</th><th class="num">Price (HK$M)</th><th class="num">12M Δ%</th><th class="num">Yield %</th><th class="num">Carry %</th><th class="num">Policy PTI</th><th class="num">DSR Headroom</th></tr>`;
  DATA.segments.forEach(seg => {
    const rEl = Math.min(-1.8, Math.max(-12, seg.rate_elasticity_100bps_pct));
    const pxD = Math.max(-28, Math.min(28, rEl * endDEff + Math.max(0.8, seg.ltv_10pp_price_lift_pct) * ltvD10 - 1.1 * strD100 + Math.max(1.2, seg.che_lat_price_lift_pct) * clD + 1.4 * liqShock));
    const pPx = seg.latest_flat_price_hkd_m * (1 + pxD / 100);
    const pRent = seg.latest_monthly_rent_hkd * (1 + (2.0 + 0.65 * Math.max(0, endDEff)) / 100);
    const pYld = (pRent * 12) / (pPx * 1e6) * 100;
    const pmtPol = monthlyPmt(pPx * 1e6 * (ltvCap / 100), endM.effM);
    const pmtStr = monthlyPmt(pPx * 1e6 * (ltvCap / 100), endM.effM + stressBps / 100);
    const bInc = b.median_hh_income_hkd * incMult[seg.flat_class] * 1.02;
    const ptiPol = pmtPol / bInc * 100;
    const headroom = (stressBps > 0 ? 60 : 50) - (pmtStr / bInc * 100);
    const carry = pYld - endM.effM;
    const hl = (seg.flat_class === tCls && seg.region_code === tReg);
    if (hl) targetSeg = { pPx, pxD, pYld, ptiPol, buyMinusRent: pmtPol - pRent, carry };
    segRowsHtml += `<tr style="${hl ? 'background:rgba(56,189,248,0.14);font-weight:700;' : ''}"><td>${seg.segment_id}</td><td>${seg.market_tier}</td><td class="num">${pPx.toFixed(2)}</td><td class="num" style="color:${pxD>=0?'#10b981':'#f43f5e'}">${pxD>=0?'+':''}${pxD.toFixed(1)}%</td><td class="num">${pYld.toFixed(2)}%</td><td class="num">${carry>=0?'+':''}${carry.toFixed(2)}%</td><td class="num">${ptiPol.toFixed(1)}%</td><td class="num" style="color:${headroom>=0?'#10b981':'#f43f5e'}">${headroom>=0?'+':''}${headroom.toFixed(1)}pp</td></tr>`;
  });
  document.getElementById("tbl-sim-segs").innerHTML = segRowsHtml;

  const kpiCards = persona === "treasury" ? [
    [tr("metric_nim_squeeze"), `${avgSq.toFixed(1)} bps`, `${capMonths}/12 mo cap-bound`, avgSq > 60 ? "neg" : "pos"],
    [tr("metric_nii_impact"), `HK$${niiImpact >= 0 ? "+" : ""}${niiImpact.toFixed(0)}M`, `Book HK$${bookB}B`, niiImpact < -500 ? "neg" : ""],
    [tr("metric_cum_approved"), `HK$${(cumApp/1000).toFixed(1)}B`, `${((cumApp/cumAppBase-1)*100)>=0?"+":""}${((cumApp/cumAppBase-1)*100).toFixed(1)}% vs base`, cumApp >= cumAppBase ? "pos" : "neg"],
    [tr("metric_cum_drawn"), `HK$${(cumDrw/1000).toFixed(1)}B`, `${((cumDrw/cumDrwBase-1)*100)>=0?"+":""}${((cumDrw/cumDrwBase-1)*100).toFixed(1)}% vs base`, cumDrw >= cumDrwBase ? "pos" : "neg"],
    [tr("metric_proj_delinq"), `${projDel.toFixed(3)}%`, `${((projDel-b.delinquency_3m_pct)*100)>=0?"+":""}${((projDel-b.delinquency_3m_pct)*100).toFixed(1)} bps`, projDel <= b.delinquency_3m_pct ? "pos" : "neg"],
    [tr("metric_proj_ne"), projNe.toLocaleString(), `${(projNe-b.neg_equity_cases)>=0?"+":""}${(projNe-b.neg_equity_cases).toLocaleString()} cases`, projNe <= b.neg_equity_cases ? "pos" : "neg"],
  ] : [
    [tr("metric_sec_vol_12m"), Math.round(cumSec).toLocaleString(), `${((cumSec/cumSecBase-1)*100)>=0?"+":""}${((cumSec/cumSecBase-1)*100).toFixed(1)}% vs base`, cumSec >= cumSecBase ? "pos" : "neg"],
    [tr("metric_rvd_12m"), endM.pxM.toFixed(1), `${endM.pPct>=0?"+":""}${endM.pPct.toFixed(2)}%`, endM.pPct >= 0 ? "pos" : "neg"],
    [tr("metric_drought_exit"), `${exit12m.toFixed(1)}%`, "Cox PH Hazard Model", exit12m >= 75 ? "pos" : ""],
    [tr("metric_target_pti"), `${targetSeg.ptiPol.toFixed(1)}%`, `${tCls}_${tReg} @ ${ltvCap}% LTV`, targetSeg.ptiPol <= 50 ? "pos" : "neg"],
    [tr("metric_buy_vs_rent"), `HK$${targetSeg.buyMinusRent>=0?"+":""}${Math.round(targetSeg.buyMinusRent).toLocaleString()}`, `Carry ${targetSeg.carry>=0?"+":""}${targetSeg.carry.toFixed(2)}%`, targetSeg.carry >= 0 ? "pos" : ""],
    [tr("metric_gross_yield"), `${targetSeg.pYld.toFixed(2)}%`, `Price HK$${targetSeg.pPx.toFixed(2)}M`, "pos"],
  ];

  document.getElementById("sim-kpis").innerHTML = kpiCards.map(([l, v, s, cls]) =>
    `<div class="kpi"><div class="kpi-label">${l}</div><div class="kpi-val">${v}</div><div class="kpi-sub ${cls}">${s}</div></div>`
  ).join("");

  const xM = traj.map(r => "M+" + r.m);
  if (persona === "treasury") {
    document.getElementById("sim-chart-title").textContent = lang === "zh" ? "12 個月新取用按揭預測 (百萬港元，90% 置信區間)" : "12-Month Projected Mortgage Drawdowns (HK$ Mn, 90% CI)";
    svgLineChart("chart-sim-traj", [
      { data: traj.map(r => r.drwM), color: "#10b981", width: 2.6, dots: true }
    ], xM, { w: 780, h: 245, dec: 0, band: { lo: traj.map(r => r.drwLo), hi: traj.map(r => r.drwHi), color: "rgba(16,185,129,0.16)" } });
  } else {
    document.getElementById("sim-chart-title").textContent = lang === "zh" ? "12 個月二手住宅成交預測 (宗數，90% 置信區間)" : "12-Month Projected Secondary ASP Volume (Units, 90% CI)";
    svgLineChart("chart-sim-traj", [
      { data: traj.map(r => r.secM), color: "#38bdf8", width: 2.6, dots: true }
    ], xM, { w: 780, h: 245, dec: 0, band: { lo: traj.map(r => r.secLo), hi: traj.map(r => r.secHi), color: "rgba(56,189,248,0.16)" } });
  }
}

function applyLanguage() {
  document.getElementById("t-app-title").textContent = "🏦 " + tr("app_title");
  document.getElementById("t-app-subtitle").textContent = tr("app_subtitle");
  document.getElementById("lang-toggle").textContent = lang === "en" ? "繁體中文" : "English";

  const mode = DATA.manifest.data_mode;
  const badge = document.getElementById("provenance-badge");
  badge.className = "badge" + (mode === "official_live" ? " live" : "");
  badge.textContent = "● " + tr(mode === "official_live" ? "badge_live" : (mode === "hybrid_live" ? "badge_hybrid" : "badge_demo"));

  document.getElementById("t-tab-1").textContent = tr("tab_liquidity");
  document.getElementById("t-tab-2").textContent = tr("tab_transmission");
  document.getElementById("t-tab-3").textContent = tr("tab_segments");
  document.getElementById("t-tab-4").textContent = tr("tab_simulator");
  document.getElementById("t-sec-term").textContent = tr("sec_term_structure");
  document.getElementById("t-sec-cap").textContent = tr("sec_hplan_math");
  document.getElementById("t-sec-vol").textContent = tr("sec_vol_shock");
  document.getElementById("t-sec-var").textContent = tr("sec_var_irf");
  document.getElementById("t-sec-adl").textContent = tr("sec_adl_profile");
  document.getElementById("t-sec-hm").textContent = tr("sec_seg_heatmap");
  document.getElementById("t-sec-pti").textContent = tr("sec_dual_pti");
  document.getElementById("t-sec-surv").textContent = tr("sec_survival");

  document.getElementById("t-sim-persona").textContent = tr("sim_persona_label");
  document.getElementById("btn-p-treasury").textContent = tr("sim_persona_treasury");
  document.getElementById("btn-p-proptech").textContent = tr("sim_persona_proptech");
  document.getElementById("t-sim-preset").textContent = tr("sim_preset_label");
  document.getElementById("opt-cut").textContent = tr("sim_preset_cut");
  document.getElementById("opt-hike").textContent = tr("sim_preset_hike");
  document.getElementById("opt-chelat").textContent = tr("sim_preset_chelat");
  document.getElementById("opt-custom").textContent = tr("sim_preset_custom");
  document.getElementById("lbl-hibor").textContent = tr("sim_hibor_delta");
  document.getElementById("lbl-prime").textContent = tr("sim_prime_delta");
  document.getElementById("lbl-bal").textContent = tr("sim_bal_shock");
  document.getElementById("lbl-ltv").textContent = tr("sim_ltv_cap");
  document.getElementById("lbl-stress").textContent = tr("sim_stress_bps");
  document.getElementById("lbl-chelat").textContent = tr("sim_che_lat");
  document.getElementById("lbl-book").textContent = tr("sim_book_size");
  document.getElementById("lbl-cls").textContent = tr("sim_target_class");
  document.getElementById("lbl-reg").textContent = tr("sim_target_region");
  document.getElementById("btn-dl-csv").textContent = tr("sim_download_csv");

  const latest = DATA.monthly[DATA.monthly.length - 1];
  const prev = DATA.monthly[DATA.monthly.length - 2];
  const topKpis = [
    [tr("kpi_hibor_1m"), `${latest.h1m.toFixed(2)}%`, `${((latest.h1m - prev.h1m)*100)>=0?"+":""}${((latest.h1m - prev.h1m)*100).toFixed(0)} bps MoM`],
    [tr("kpi_eff_hplan"), `${latest.eff.toFixed(2)}%`, `Cap ${latest.cap.toFixed(2)}%`],
    [tr("kpi_agg_bal"), `HK$${latest.bal.toFixed(1)}B`, `Cushion ${latest.cush.toFixed(0)} bps`],
    [tr("kpi_rvd_price"), latest.px.toFixed(1), `${latest.yoy_px>=0?"+":""}${latest.yoy_px.toFixed(1)}% YoY`],
    [tr("kpi_sec_vol"), latest.sec.toLocaleString(), `${latest.yoy_sec>=0?"+":""}${latest.yoy_sec.toFixed(1)}% YoY`],
    [tr("kpi_neg_eq"), latest.ne.toLocaleString(), `>3M Delinq ${latest.del.toFixed(3)}%`],
  ];
  document.getElementById("top-kpis").innerHTML = topKpis.map(([l, v, s]) =>
    `<div class="kpi"><div class="kpi-label">${l}</div><div class="kpi-val">${v}</div><div class="kpi-sub">${s}</div></div>`
  ).join("");

  renderHeatmap();
  runSimulator();
}

// Init controls & event listeners
(function init() {
  const segSel = document.getElementById("pti-seg-select");
  Object.keys(DATA.seg_pti).sort().forEach(sid => {
    const o = document.createElement("option");
    o.value = sid; o.textContent = sid;
    if (sid === "B_NT") o.selected = true;
    segSel.appendChild(o);
  });

  document.querySelectorAll(".tab-btn").forEach(btn => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab-btn, .tab-pane").forEach(x => x.classList.remove("active"));
      btn.classList.add("active");
      document.getElementById(btn.dataset.tab).classList.add("active");
    });
  });

  document.querySelectorAll(".persona-btn").forEach(btn => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".persona-btn").forEach(x => x.classList.remove("active"));
      btn.classList.add("active");
      persona = btn.dataset.persona;
      runSimulator();
    });
  });

  document.getElementById("lang-toggle").addEventListener("click", () => {
    lang = lang === "en" ? "zh" : "en";
    applyLanguage();
  });

  document.getElementById("irf-shock-select").addEventListener("change", renderIrf);
  document.getElementById("hm-metric-select").addEventListener("change", renderHeatmap);
  document.getElementById("pti-seg-select").addEventListener("change", renderPti);

  const presets = {
    cut: [-75, -25, 35, 70, 0, true],
    hike: [100, 25, -30, 70, 0, true],
    chelat: [0, 0, 0, 60, 200, false],
  };
  document.getElementById("sim-preset").addEventListener("change", (e) => {
    const p = presets[e.target.value];
    if (!p) return;
    document.getElementById("in-hibor").value = p[0];
    document.getElementById("in-prime").value = p[1];
    document.getElementById("in-bal").value = p[2];
    document.getElementById("in-ltv").value = p[3];
    document.getElementById("in-stress").value = p[4];
    document.getElementById("in-chelat").checked = p[5];
    runSimulator();
  });

  ["in-hibor","in-prime","in-bal","in-ltv","in-stress","in-chelat","in-book","in-cls","in-reg"].forEach(id => {
    document.getElementById(id).addEventListener("input", runSimulator);
    document.getElementById(id).addEventListener("change", runSimulator);
  });

  document.getElementById("btn-dl-csv").addEventListener("click", () => {
    const header = "month_ahead,hibor_1m_pct,h_plan_cap_pct,effective_h_plan_pct,nim_compression_bps,sec_vol_proj,approved_hkd_m,drawn_hkd_m,rvd_price_index\n";
    const body = lastSimTraj.map(r => `${r.m},${r.hM.toFixed(3)},${r.capM.toFixed(3)},${r.effM.toFixed(3)},${r.sqBps.toFixed(1)},${Math.round(r.secM)},${r.appM.toFixed(1)},${r.drwM.toFixed(1)},${r.pxM.toFixed(2)}`).join("\n");
    const blob = new Blob([header + body], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url; a.download = `hk_hibor_scenario_${persona}.csv`; a.click();
    URL.revokeObjectURL(url);
  });

  applyLanguage();
  renderStaticTabs();
})();
</script>
</body>
</html>
"""


def build_static_html(out_path: Path = DOCS_DIR / "index.html") -> Path:
    """Render self-contained interactive bilingual HTML showcase to `docs/index.html`."""
    ensure_directories()
    bundle = _load_bundle()
    data_json = json.dumps(bundle, ensure_ascii=False, separators=(",", ":"))
    html = HTML_TEMPLATE.replace("__DATA_JSON__", data_json)
    out_path.write_text(html, encoding="utf-8")
    return out_path


if __name__ == "__main__":
    p = build_static_html()
    print(f"Built self-contained bilingual GitHub Pages showcase: {p} ({p.stat().st_size / 1024:.1f} KB)")
