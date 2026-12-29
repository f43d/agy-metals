# Handoff — `agy-metals`

Current state only — permanent conventions live in `AGENTS.md` and `.agents/rules/metals-iron-rules.md`.

## Current State (2026-12-29)

- **`v1.0.0` initial release** instantiated from `f43d/antigravity-scaffold` (`v1.0.0`, `python` template) and pushed to `f43d/agy-metals` (`main`).
- Full **Option C Dual-Regime Gold & Silver Analysis Suite** is live:
  - 3 trigger modes: Gold (`XAU`), Silver (`XAG`), and Gold vs. Silver + GSR linked comparison (`XAU_vs_XAG`)
  - $0 free primary data layer (`fetch_metals_macro.py`, `fetch_metals_cot.py`, `fetch_metals_physical.py`, `structural_cache.json`)
  - Pure-stdlib 100-point Macro & Structural Tailwind Engine (`verify_metals_metrics.py`) with dual-regime auto-detection, differentiated XAU/XAG weights, strict PIT CFTC COT (`report_date` vs. `published_at`, `ΔLong`/`ΔShort`, ≥90% crowding cap ≤35), strict same-day SGE–COMEX–USD/CNY spread pairing, and `null` + `invalid_reason` handling
  - 7 specialized subagents (`metals-extractor`, `metals-macro`, `metals-micro`, `metals-bull`, `metals-bear`, `metals-risk-manager`, strictly read-only `metals-auditor`) + Chicago Booth blinded pass (`blind_metals_metrics.py`) + deterministic numeric & anti-target-price gate (`check_metals_numbers.py`)
  - 4-format Traditional Chinese renderer (`build_metals_report.py` + `build_metals_pdf_report.py` + v1.1 `theme.css` + offline `echarts.min.js`) and Gemini Tasks split workflow (`DRAFT_SOP.md` → `finalize-report`)
- Full offline unit test suite, `check_rules_sync.py`, `end-of-day.py`, and GitHub Actions CI verified.

## Open Items

1. **Run first live precious-metals reports**: Execute `"分析黃金"`, `"分析白銀"`, and `"對比黃金白銀"` in Antigravity to verify live endpoint responses (CME `curl_cffi`, `api.spdrgoldshares.com`, iShares SLV, AkShare SGE, CFTC Socrata `72hh-3qpy`, FRED CSV, `gold-api.com`) and visually audit A4 PDF pagination and NotebookLM Markdown quality.
2. **Quarterly structural cache refresh**: Refresh `scripts/structural_cache.json` after each quarterly WGC *Gold Demand Trends* release and annual Silver Institute *World Silver Survey*.
