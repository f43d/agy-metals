# Changelog — `agy-metals`

All notable changes to `f43d/agy-metals` are documented in this file.

## [1.0.0] - 2026-12-29

### Added
- Instantiated from `f43d/antigravity-scaffold` (`v1.0.0`, `python` template) aligned with `f43d/agy-usstock` and `f43d/agy-etf`.
- **Option C Dual-Regime Precious Metals Framework** (`XAU`, `XAG`, `XAU_vs_XAG` + GSR):
  - Pure-stdlib 100-point Macro & Structural Tailwind Engine (`scripts/verify_metals_metrics.py`) integrating WGC GRAM 4 factors, Chinese 3-pillar macro framework, and post-2022 Western financial vs. Sovereign/SGE physical dual-regime detection.
  - Differentiated 5-pillar weighting for Gold (`25/25/20/15/15`) and Silver (`15/30/20/20/15`), automatic COT 3Y/5Y `>=90%` crowding hard warning & Pillar 3 cap `<=35`, strict PIT Tuesday/Friday COT handling with `ΔLong`/`ΔShort` decomposition, strict same-day SGE–COMEX–USD/CNY spread pairing (with China 13% VAT adjustment for Silver), and `null` + `invalid_reason` missing-data enforcement.
- **$0 Free Primary Data Layer**:
  - `scripts/fetch_metals_macro.py` (FRED CSV/API + `yfinance` + `gold-api.com`)
  - `scripts/fetch_metals_cot.py` (keyless CFTC Public Socrata API `72hh-3qpy`, Gold `088691` / Silver `084691`)
  - `scripts/fetch_metals_physical.py` (CME COMEX inventory via `curl_cffi` + workbook reconciliation, SPDR `api.spdrgoldshares.com` GLD tonnage, iShares SLV, AkShare SGE `Au99.99`/`Ag(T+D)`, plus `scripts/structural_cache.json` for WGC central banks, AISC cost curve, and Silver Institute industrial deficit)
- **7 Specialized Subagents & Anti-Bias Audit Stack**:
  - `metals-extractor`, `metals-macro`, `metals-micro`, `metals-bull`, `metals-bear`, `metals-risk-manager`, strictly read-only `metals-auditor`.
  - Chicago Booth blinded pass (`scripts/blind_metals_metrics.py`) and deterministic numeric + anti-target-price gate (`scripts/check_metals_numbers.py`).
- **4-Format Traditional Chinese Reporting & Split Workflow**:
  - Unified builder (`scripts/build_metals_report.py` + `scripts/build_metals_pdf_report.py` + v1.1 `assets/theme.css` + offline `assets/echarts.min.js`) producing A4 PDF, self-contained HTML, Google NotebookLM structured Markdown, and `metals/<ASSET>/stance.md`.
  - Gemini Tasks Stage 1 (`DRAFT_SOP.md`) → Antigravity Stage 2 (`.agents/skills/finalize-report/SKILL.md`).
- Comprehensive offline unit test suite (`tests/test_metals_pipeline.py`) and GitHub Actions CI (`.github/workflows/ci.yml`).
