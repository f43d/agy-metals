---
name: metals-analysis
description: Comprehensive, zero-hallucination Gold (XAU) & Silver (XAG) Option C Dual-Regime macro, PIT CFTC COT, and physical microstructure analysis workflow (Phase 0–5). Supports 3 trigger modes — Gold deep-dive ("分析黃金" / "分析 XAU"), Silver deep-dive ("分析白銀" / "分析 XAG"), and Gold vs Silver + GSR linked comparison ("對比黃金白銀" / "黃金 vs 白銀") — producing 4 standardized Traditional Chinese deliverables including A4 institutional PDF, offline ECharts HTML, Google NotebookLM Markdown, and metals/<ASSET>/stance.md.
---

# Gold & Silver Dual-Regime Analysis SOP (`agy-metals`)

> **Core Premise — Regime Tailwind & Risk Asymmetry ≠ Target Price Forecast**: This SOP measures macro opportunity cost, post-2022 dual-regime pricing power, sovereign/industrial physical supply-demand, strict PIT CFTC COT crowding, physical microstructure (COMEX/GLD/SLV/SGE), and AISC cost-floor buffers. Predicting target gold or silver prices is **strictly forbidden**.
> **Strict Compliance**: Read `.agents/rules/metals-iron-rules.md` and `references/metals-dual-regime-framework.md` before executing.

## 3 Trigger Modes

1. **Mode 1 — Gold Deep-Dive**: `"分析黃金"` / `"分析 XAU"` / `"Analyze XAU"` / `"/metals-analysis XAU"` → `SLUG = XAU`
2. **Mode 2 — Silver Deep-Dive**: `"分析白銀"` / `"分析 XAG"` / `"Analyze XAG"` / `"/metals-analysis XAG"` → `SLUG = XAG`
3. **Mode 3 — Gold vs. Silver + GSR Linked Comparison**: `"對比黃金白銀"` / `"黃金 vs 白銀"` / `"Analyze XAU vs XAG"` / `"/metals-analysis XAU_vs_XAG"` → `SLUG = XAU_vs_XAG`

---

## Phase 0: Environment Self-Check, Mode Routing & Cache Check

1. **Workspace & Stance Directories**: Create `workspace/<SLUG>/` and `metals/<SLUG>/`.
2. **Environment Check**: Confirm `python3`, `uv`, Chromium + `Noto Sans CJK TC` (for Phase 4C PDF render). If missing in cloud, run `bash scripts/setup_cloud_env.sh`.
3. **Freshness & Structural Cache Check**: Inspect `scripts/structural_cache.json` vintage dates (`WGC`, `Metals Focus`, `Silver Institute`) and check whether `metals/<SLUG>/stance.md` already has a prior thesis to track deltas against.

---

## Phase 1: $0 Primary Data Extraction & Deterministic Verification (`metals-extractor`)

Dispatch `metals-extractor` (`Model: "flash"`) or execute directly:

1. **Macro, Spot & Cross-Asset ($0 — FRED CSV/API + yfinance + gold-api.com)**:
   ```bash
   uv run --python 3.12 --with yfinance --with requests \
     python3 scripts/fetch_metals_macro.py --out workspace/<SLUG>/raw_macro.json
   ```
2. **Strict PIT CFTC Disaggregated COT ($0 — Keyless Socrata `72hh-3qpy`)**:
   - Single-asset (`XAU` or `XAG`):
     ```bash
     uv run --python 3.12 --with requests \
       python3 scripts/fetch_metals_cot.py --asset <SLUG> --out workspace/<SLUG>/raw_cot.json
     ```
   - Linked comparison (`XAU_vs_XAG`): run for both `XAU` (`raw_cot_xau.json`) and `XAG` (`raw_cot_xag.json`).
3. **Physical Microstructure ($0 — COMEX `curl_cffi` + SPDR GLD + iShares SLV + AkShare SGE + `structural_cache.json`)**:
   - Single-asset (`XAU` or `XAG`):
     ```bash
     uv run --python 3.12 --with curl_cffi --with requests --with akshare --with xlrd --with openpyxl --with yfinance \
       python3 scripts/fetch_metals_physical.py --asset <SLUG> --out workspace/<SLUG>/raw_physical.json
     ```
   - Linked comparison (`XAU_vs_XAG`): run for both `XAU` (`raw_physical_xau.json`) and `XAG` (`raw_physical_xag.json`).
4. **Pure-Stdlib 100-Point Macro & Structural Tailwind Engine (Hard Gate)**:
   - Single-asset:
     ```bash
     python3 scripts/verify_metals_metrics.py \
       --asset <SLUG> \
       --macro workspace/<SLUG>/raw_macro.json \
       --cot workspace/<SLUG>/raw_cot.json \
       --physical workspace/<SLUG>/raw_physical.json \
       --output workspace/<SLUG>/verified_metrics.json
     ```
   - Linked comparison (`XAU_vs_XAG`):
     ```bash
     python3 scripts/verify_metals_metrics.py \
       --asset XAU_vs_XAG \
       --macro workspace/XAU_vs_XAG/raw_macro.json \
       --cot workspace/XAU_vs_XAG/raw_cot_xau.json \
       --cot-silver workspace/XAU_vs_XAG/raw_cot_xag.json \
       --physical workspace/XAU_vs_XAG/raw_physical_xau.json \
       --physical-silver workspace/XAU_vs_XAG/raw_physical_xag.json \
       --output workspace/XAU_vs_XAG/verified_metrics.json
     ```
   - Confirm `verified_metrics.json` succeeded with valid `scorecard`, `dual_regime`, `cot.pit_check`, `physical.sge_spread`, and `hard_warnings_triggered`. Never override or hand-edit deterministic outputs.

---

## Phase 2A: Chicago Booth Blinded Numeric Pass (Mandatory BEFORE Reading Headlines)

```bash
python3 scripts/blind_metals_metrics.py --asset <SLUG>
```
- Read ONLY `workspace/<SLUG>/blinded_metrics.json` (metal identity and regime names stripped).
- Write an unbiased numeric-only preliminary verdict + 3 sharp macro/micro forensic questions to `workspace/<SLUG>/blinded_verdict.md` **before** reading news or institutional commentary.

---

## Phase 2B: Parallel Dual-Regime Macro & Physical Microstructure Deep-Dive

Dispatch in parallel:
- **`metals-macro`** (`Model: "inherit"`): WGC GRAM 4-factor breakdown, Chinese 3-pillar attribution (貨幣/金融/商品屬性), post-2022 Dual-Regime diagnosis (`WESTERN_FINANCIAL_DOMINANT` vs `SOVEREIGN_PHYSICAL_DOMINANT` vs `HYBRID_TRANSITION`), central bank reserve diversification, Fed real-rate/DXY path, and GSR macro regime → `workspace/<SLUG>/macro_findings.md`.
- **`metals-micro`** (`Model: "flash"`): Strict PIT CFTC COT breakdown (Tuesday `report_date` vs Friday `published_at`, `ΔLong` vs `ΔShort` flow quality, 3Y/5Y percentile crowding, 4-quadrant divergence), COMEX Registered/Eligible & paper-to-physical squeeze convexity, GLD/SLV tonnage flows, strict same-day SGE `Au99.99`/`Ag(T+D)` spread (including 13% China VAT impact on Silver), Silver Institute PV/AI industrial deficit, and AISC cost floor (noting ~72% byproduct caveat for Silver) → `workspace/<SLUG>/micro_findings.md`.

---

## Phase 2.5: 2-Round Bull vs. Bear Debate & Risk Verdict

1. Dispatch **`metals-bull`** and **`metals-bear`** (`Model: "flash"`) for Round 1 core thesis/objections and Round 2 factual rebuttals (zero mental math, zero target prices) → `workspace/<SLUG>/bull_case.md` and `workspace/<SLUG>/bear_case.md`.
2. Dispatch **`metals-risk-manager`** (`Model: "flash"`) to reconcile against `blinded_verdict.md`, enforce `COT_CROWDING_GE_90` (`≤35` cap + hard warning) if triggered, confirm final regime stance, and set 3–5 concrete quantitative Thesis Invalidation triggers → `workspace/<SLUG>/risk_verdict.md`.

---

## Phase 3: Traditional Chinese Content Contract & Offline ECharts Config

Strictly following `references/metals-style-standard.md` and `references/metals-report-blueprint.md`:
1. Lead analyst (`pro`) drafts **`workspace/<SLUG>/report_zh_v1.md`** (8 standardized chapters + technical/audit appendix).
2. Concurrently generate **`workspace/<SLUG>/charts_zh_v1.json`** (heights strictly `{200, 240, 300}`, single Y-axis per grid, fixed palette `#1A73E8 → #12B5CB → #FA903E → #1E8E3E → #D93025 → #9AA0A6`).
3. Verify every `[[fig:figN]]` exists in `charts_zh_v1.json` and ZERO target prices appear anywhere. **Do not render the Chromium PDF yet** — pass Phase 4 audit first.

---

## Phase 4: Mandatory Two-Layer Audit Gate → Single-Pass 4-Format Rendering

1. **Phase 4A — Deterministic Number & Anti-Target-Price Gate**:
   ```bash
   python3 scripts/check_metals_numbers.py --asset <SLUG>
   ```
   Writes `workspace/<SLUG>/number_check.md`.
2. **Phase 4B — Strictly Read-Only Independent Audit**:
   - Dispatch `metals-auditor` (`TypeName: "metals-auditor"`, `Model: "flash"`, strictly read-only, fresh isolated context).
   - Save its verbatim report to `workspace/<SLUG>/audit_report.md`.
3. **Revision Loop (max 2 rounds, BEFORE PDF render)**:
   - If `number_check.md` or `metals-auditor` flags any `BLOCKER`, fix `report_zh_v1.md` / `charts_zh_v1.json`, re-run `check_metals_numbers.py`, and re-audit until `AUDIT_VERDICT: PASS`.
4. **Phase 4C — Single-Pass 4-Format Build & Visual Pagination Check**:
   ```bash
   python3 scripts/build_metals_report.py --asset <SLUG>
   ```
   Produces:
   1. **A4 機構級 PDF 報告**: `output/<SLUG>_<period>_metals_zh_report.pdf`
   2. **自包含 HTML 報告（內嵌離線 ECharts SVG）**: `output/<SLUG>_<period>_metals_zh_report.html`
   3. **Google NotebookLM 專用 Markdown**: `output/<SLUG>_<簡稱>_<period>_<rating>_<score>分.md`
   4. **原始內容契約與圖表設定**: `workspace/<SLUG>/report_zh_v1.md` ｜ `workspace/<SLUG>/charts_zh_v1.json`

---

## Phase 5: Delivery & Hybrid Archival

1. Update `metals/<SLUG>/stance.md` with date, spot reference, dual-regime state, 100-point Tailwind Score, COT 3Y/5Y rank & `ΔLong`/`ΔShort`, SGE same-day spread, GSR, AISC floor, hard warnings, and Thesis Invalidation triggers.
2. **Hybrid Storage Archive**:
   - **GitHub**: Commit lightweight plain-text cache (`metals/<SLUG>/stance.md`, `workspace/<SLUG>/*.json`, `workspace/<SLUG>/*.md`, and NotebookLM `.md`). Heavy `output/*.pdf` and `output/*.html` stay gitignored.
   - **Google Drive (when `gdrive` CLI is connected)**: Upload `PDF`, `HTML`, and `NotebookLM MD` to `Metals/<SLUG>/<period>/`. If disconnected, degrade gracefully and keep local `output/`.
3. Present a crisp executive summary to the user with all **4 deliverable paths**, Dual-Regime diagnosis, 5-pillar scorecard, COT crowding status, blinded-vs-final reconciliation, audit verdict, and 3–5 next-review triggers.
