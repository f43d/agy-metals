# Architecture — `agy-metals`

`agy-metals` follows the Antigravity four-layer model (**`AGENTS.md` → `.agents/skills/` & `.agents/agents/` → deterministic Python tools → task prompt**) instantiated from `f43d/antigravity-scaffold`.

## Data & Execution Pipeline

```text
User Trigger ("分析黃金" / "分析白銀" / "對比黃金白銀")
  │
  ├─ Phase 0: Mode Detection (XAU / XAG / XAU_vs_XAG), Environment & Structural Cache Check
  ├─ Phase 1: $0 Primary Data Fetchers (metals-extractor)
  │           ├─ fetch_metals_macro.py    (FRED CSV/API + yfinance + gold-api.com)
  │           ├─ fetch_metals_cot.py      (CFTC Public Socrata 72hh-3qpy, 088691/084691, PIT)
  │           └─ fetch_metals_physical.py (COMEX curl_cffi + SPDR GLD + iShares SLV + AkShare SGE + structural_cache.json)
  │           → Pure-Stdlib 100-Point Tailwind Engine (verify_metals_metrics.py)
  ├─ Phase 2A: Chicago Booth Blinded Numeric Pass (blind_metals_metrics.py)
  ├─ Phase 2B: Parallel Dual-Regime Macro (metals-macro) + Physical/COT/AISC Micro (metals-micro)
  ├─ Phase 2.5: 2-Round Bull/Bear Debate + Risk Verdict (metals-risk-manager)
  ├─ Phase 3: Traditional Chinese Contract (report_zh_v1.md) + Offline ECharts JSON (charts_zh_v1.json)
  ├─ Phase 4: Two-Layer Audit Gate (check_metals_numbers.py + strictly read-only metals-auditor)
  │           → Single-Pass 4-Format Build (build_metals_report.py → A4 PDF + HTML + NotebookLM MD)
  └─ Phase 5: Update metals/<ASSET>/stance.md + GitHub text cache + Google Drive archival
```

## Key Design Boundaries

- **Zero Mental Math & Zero Target Price Forecasts**: All regime classifications, correlations, COT percentiles/ΔLong/ΔShort, same-day SGE–COMEX spreads, paper-to-physical coverage, GSR ratios, AISC floors, and 100-point Tailwind Scores live exclusively in `scripts/verify_metals_metrics.py`. Target price forecasting is forbidden and audited by both `check_metals_numbers.py` and `metals-auditor`.
- **Strict PIT & Null Discipline**: CFTC Tuesday `report_date` vs. Friday `published_at` is enforced on every weekly row; SGE–COMEX–USD/CNY spread requires exact same-day pairing; missing data is always emitted as `null` + `invalid_reason`, never backfilled to `0`.
- **Single Source of Truth for Scripts**: `scripts/` is a relative symlink to `.agents/skills/metals-analysis/scripts/` containing both scaffold maintenance scripts (`check_rules_sync.py`, `end-of-day.py`, `sync_scaffold.py`) and metals pipeline scripts.
- **Hybrid Storage**: Git tracks lightweight JSON/Markdown under `workspace/<SLUG>/`, `metals/<ASSET>/stance.md`, and NotebookLM `.md`; heavy `output/*.pdf` and `output/*.html` stay gitignored and archive to Google Drive (`Metals/<SLUG>/<period>/`).
