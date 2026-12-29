# agy-metals — Gold & Silver Dual-Regime Macro & Physical Structure Analysis Suite (Antigravity Native)

A standalone, zero-hallucination **Gold (XAU) & Silver (XAG)** macro, physical microstructure, and Gold/Silver Ratio (GSR) analysis suite for **Google Antigravity** and **Gemini Tasks**, completely isolated from individual-stock DCF (`f43d/agy-zhangstock`, `f43d/agy-usstock`) and ETF wrapper fitness (`f43d/agy-etf`) repositories.

Built on the **Option C Dual-Regime Precious Metals Framework** and a **$0 free primary-data pipeline**:
- **Macro & Spot (`scripts/fetch_metals_macro.py`)**: FRED (`DFII10` 10Y TIPS real yield, `DGS10`, `T10YIE`, `DTWEXBGS`, `DFF`, `BAMLH0A0HYM2`, `M2SL` via keyless CSV or optional `FRED_API_KEY`) + `yfinance` (`GC=F`, `SI=F`, `DX-Y.NYB`, `^VIX`, `^GSPC`, `HG=F`, `CL=F`, `CNY=X`, `GLD`, `SLV`, `GDX`, `SIL`) + `gold-api.com` spot quotes.
- **Strict PIT CFTC Disaggregated COT (`scripts/fetch_metals_cot.py`)**: Keyless CFTC Public Socrata API (`72hh-3qpy`, Gold `088691` / Silver `084691`), strictly separating Tuesday `report_date` from Friday 15:30 ET `published_at` (US holiday aware) and decomposing Managed Money `ΔNet` into `ΔLong` and `ΔShort`.
- **Physical Microstructure & Structural Cache (`scripts/fetch_metals_physical.py` + `scripts/structural_cache.json`)**: CME COMEX Registered/Eligible inventory via `curl_cffi` (with workbook reconciliation), SPDR Gold Shares (`GLD`) via `api.spdrgoldshares.com`, iShares Silver Trust (`SLV`), Shanghai Gold Exchange (`SGE` `Au99.99` / `Ag(T+D)`) via `akshare`, plus curated low-frequency WGC Central Bank purchases, Gold/Silver AISC cost floors, and Silver Institute industrial deficit JSON.
- **Pure-Stdlib 100-Point Macro & Structural Tailwind Engine (`scripts/verify_metals_metrics.py`)**: Integrates **WGC GRAM 4 factors + Chinese 3-Pillar Macro Framework + Post-2022 Dual-Regime Auto-Detection** (Western financial pricing TIPS/DXY/GLD vs. Sovereign Central Bank / Shanghai SGE physical pricing), differentiated Gold vs. Silver weights across 5 pillars, strict same-day SGE–COMEX–USD/CNY pairing, COT 3Y/5Y ≥90% crowding hard warning & Pillar 3 cap `≤35`, and strict `null` + `invalid_reason` missing-data discipline (never substituting `0`).

## One-Sentence Trigger (3 Modes)

- **Mode 1 — Gold Deep-Dive (All-in-One in Antigravity)**:
  - Say **"分析黃金"** / **"分析 XAU"** / **"Analyze XAU"** (or `/metals-analysis XAU`).
- **Mode 2 — Silver Deep-Dive (All-in-One in Antigravity)**:
  - Say **"分析白銀"** / **"分析 XAG"** / **"Analyze XAG"** (or `/metals-analysis XAG`).
- **Mode 3 — Gold vs. Silver + GSR Linked Comparison**:
  - Say **"對比黃金白銀"** / **"黃金 vs 白銀"** / **"Analyze XAU vs XAG"** (runs deterministic verification for both `XAU` and `XAG` + GSR regime & volatility-adjusted relative tilt under `workspace/XAU_vs_XAG/`).
- **Optional Split Workflow (Quota-Saving, Gemini Tasks + Antigravity)**:
  - Stage 1 (Gemini Tasks / Web): Say **"Draft Metal XAU"** / **"Draft Metal XAG"** / **"Draft Metal XAU_vs_XAG"** → follow `DRAFT_SOP.md` (Phase 0–3 draft only, pushed to `draft/<SLUG>`).
  - Stage 2 (Antigravity): Say **"Finalize Metal XAU"** (or `/finalize-report XAU`) → follow `.agents/skills/finalize-report/SKILL.md` (Phase 4 independent audit + Phase 5 A4 PDF/HTML/NotebookLM & Drive archive).

## Repository Structure

- `.agents/environment.json` — Cloud Linux auto-setup (`scripts/setup_cloud_env.sh`)
- `.agents/rules/metals-iron-rules.md` — Seven non-negotiable zero-hallucination, zero-target-price, and strict PIT rules
- `.agents/skills/metals-analysis/` — Main skill SOP (`SKILL.md`), pure-stdlib & fetcher Python scripts (`scripts/`), Option C Dual-Regime rubric (`references/metals-dual-regime-framework.md`), v1.1 style standard (`references/metals-style-standard.md`), 8-chapter report & NotebookLM blueprint (`references/metals-report-blueprint.md`), and offline `theme.css` + `echarts.min.js` (`assets/`)
- `.agents/skills/finalize-report/` — Stage 2 split workflow SOP (Phase 4–5)
- `.agents/agents/` — 7 specialized metals subagents (`metals-extractor`, `metals-macro`, `metals-micro`, `metals-bull`, `metals-bear`, `metals-risk-manager`, strictly read-only `metals-auditor`) + scaffold agents (`planner`, `executor`, `reviewer`)
- `scripts/` → `.agents/skills/metals-analysis/scripts/` (relative symlink, single source of truth)
- `models.yaml` — Lead analyst & 7-subagent model routing
- `metals/<ASSET>/` — Per-asset `stance.md` regime stance & invalidation tracker (`XAU`, `XAG`, `XAU_vs_XAG`, Git-tracked)
- `workspace/<SLUG>/` — Per-asset isolated plain-text cache (`raw_macro.json`, `raw_cot.json`, `raw_physical.json`, `verified_metrics.json`, `blinded_metrics.json`, `blinded_verdict.md`, `macro_findings.md`, `micro_findings.md`, `bull_case.md`, `bear_case.md`, `risk_verdict.md`, `report_zh_v1.md`, `charts_zh_v1.json`, `number_check.md`, `audit_report.md`)
- `output/` — Local staging for default Traditional Chinese 4-format deliverables (`PDF` & `HTML` gitignored and archived to Google Drive `Metals/<SLUG>/<period>/` when `gdrive` is connected; NotebookLM `.md` kept in both Drive and `output/`):
  1. A4 機構級 PDF 報告 (`output/<SLUG>_<period>_metals_zh_report.pdf` → Drive)
  2. 自包含 HTML 報告（內嵌離線 ECharts SVG）(`output/<SLUG>_<period>_metals_zh_report.html` → Drive)
  3. NotebookLM 專用 Markdown (`output/<SLUG>_<簡稱>_<period>_<rating>_<score>分.md` → Drive + Git)
  4. 原始內容契約與圖表設定 (`workspace/<SLUG>/report_zh_v1.md` ｜ `workspace/<SLUG>/charts_zh_v1.json` → Git)
- `tests/` — Deterministic offline unit tests & fixtures (Gold Dual-Regime, Silver industrial deficit, COT ≥90% crowding cap, strict null handling, same-day SGE FX pairing, numeric gate + forbidden price-target trap, HTML & NotebookLM render)

## Common Commands

```bash
# 1. Run full offline unit test suite (stdlib verifier + blind pass + number gate + HTML/NotebookLM builder)
python3 -m unittest discover -s tests -v

# 2. Check AI rules sync
python3 scripts/check_rules_sync.py

# 3. Smoke test deterministic 100-Point Macro & Structural Tailwind Engine (XAU / XAG / XAU_vs_XAG)
python3 scripts/verify_metals_metrics.py --asset XAU --macro tests/fixtures/sample_macro.json --cot tests/fixtures/sample_cot_xau.json --physical tests/fixtures/sample_physical_xau.json --output /tmp/xau_verified.json
python3 scripts/verify_metals_metrics.py --asset XAG --macro tests/fixtures/sample_macro.json --cot tests/fixtures/sample_cot_xag.json --physical tests/fixtures/sample_physical_xag.json --output /tmp/xag_verified.json

# 4. Fetch live $0 primary data (Macro + CFTC COT + Physical Microstructure)
uv run --python 3.12 --with yfinance --with requests python3 scripts/fetch_metals_macro.py --out workspace/XAU/raw_macro.json
uv run --python 3.12 --with requests python3 scripts/fetch_metals_cot.py --asset XAU --out workspace/XAU/raw_cot.json
uv run --python 3.12 --with curl_cffi --with requests --with akshare --with xlrd --with openpyxl --with yfinance python3 scripts/fetch_metals_physical.py --asset XAU --out workspace/XAU/raw_physical.json

# 5. Chicago Booth blinded numeric pass (before reading narrative)
python3 scripts/blind_metals_metrics.py --asset XAU

# 6. Deterministic number gate & 4-format Traditional Chinese report build
python3 scripts/check_metals_numbers.py --asset XAU
python3 scripts/build_metals_report.py --asset XAU
```

## Guardrails

- **Zero Mental Math**: All Macro & Structural Tailwind Scores, Dual-Regime correlations, COT percentiles/ΔLong/ΔShort, SGE–COMEX same-day spreads, paper-to-physical ratios, GSR stats, and AISC floors MUST come from `scripts/verify_metals_metrics.py`.
- **Strictly Forbidden: Target Price Forecasting**: NEVER predict target gold or silver prices (e.g., "上看 $3,500" / "年底目標價 $45"). Evaluate macro/structural tailwinds, regime pricing, crowding risk, and cost-floor asymmetry only.
- **Strict PIT & Null Discipline**: Always preserve CFTC Tuesday `report_date` vs. Friday `published_at`, same-day SGE + COMEX + USD/CNY pairing, and `null` + `invalid_reason` for missing inputs — NEVER backfill `0` or mix dates.
- **COT Crowding Hard Cap**: When 3Y or 5Y Managed Money net percentile `>= 90%`, automatically trigger the crowding hard warning and cap Pillar 3 (COT Positioning) at `<= 35 / 100`.
- Never commit API keys or tokens; optional `FRED_API_KEY` is passed via environment variable only (FRED CSV works without a key).
- Educational macro research only — not investment advice.

## Scaffold Provenance & Update Check

Instantiated from `f43d/antigravity-scaffold`; pinned in `SCAFFOLD-VERSION`.
Before changing `AGENTS.md`, `.agents/`, or `scripts/` — or whenever the user asks about scaffold updates — run `python3 scripts/sync_scaffold.py --check --root .` if it exists. Shared files are `.agents/agents/{planner,executor,reviewer}.md`, `.agents/skills/{bootstrap,call-it-a-day,new-project,resume,review-change}/`, `scripts/end-of-day.py`, `scripts/check_rules_sync.py`, `scripts/sync_scaffold.py`, and `CLAUDE.md`. Never overwrite `AGENTS.md` prose, `docs/`, `CHANGELOG.md`, `.github/`, or project code without explicit approval.

## Interaction & Check-In Rules

- **Proactive check-in**: Pause and state what you are about to do and why before any non-trivial change.
- **Multiple-choice format**: Always present all options alongside `(Recommended — <brief reason>)` on the recommended option (plus `Type your own answer`).

## Commits & PRs

- Conventional commits: `<type>(<scope>): <summary>`.
- Push to a feature branch and open a PR; run `/call-it-a-day` (`python3 scripts/end-of-day.py --markdown`) to snapshot session/decision/changelog updates before wrapping up.

## When to Stop and Ask

- Changing schema / deps / auth, contradicting a settled decision in `docs/DECISIONS.md`, or the same verification/audit check failing twice.
