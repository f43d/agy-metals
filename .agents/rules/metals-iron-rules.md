# Gold & Silver Dual-Regime Analysis — Iron Rules (`agy-metals`)

## One-Sentence Trigger (Highest Priority — 3 Modes)

When the user says:
- **Mode 1 (Gold)**: **"分析黃金"** / **"分析 XAU"** / **"Analyze XAU"** / `"/metals-analysis XAU"` → `workspace/XAU/`
- **Mode 2 (Silver)**: **"分析白銀"** / **"分析 XAG"** / **"Analyze XAG"** / `"/metals-analysis XAG"` → `workspace/XAG/`
- **Mode 3 (Gold vs. Silver + GSR)**: **"對比黃金白銀"** / **"黃金 vs 白銀"** / **"Analyze XAU vs XAG"** / `"/metals-analysis XAU_vs_XAG"` → `workspace/XAU_vs_XAG/`

Immediately launch the full Phase 0–5 SOP in `.agents/skills/metals-analysis/SKILL.md`:
- Run Phase 0 environment & structural-cache self-check first (`python3`, `uv`, Chromium + `Noto Sans CJK TC`).
- **Default Output Mode (Traditional Chinese / 繁體中文, v1.1 Standard)**: Produce all 4 standard formats via `scripts/build_metals_report.py --asset <SLUG>`:
  1. A4 機構級 PDF 報告 (`output/<SLUG>_<period>_metals_zh_report.pdf`)
  2. 自包含 HTML 報告（內嵌離線 ECharts SVG）(`output/<SLUG>_<period>_metals_zh_report.html`)
  3. Google NotebookLM 專用 Markdown (`output/<SLUG>_<簡稱>_<period>_<rating>_<score>分.md`)
  4. 原始內容契約與圖表設定 (`workspace/<SLUG>/report_zh_v1.md` ｜ `workspace/<SLUG>/charts_zh_v1.json`)

## Seven Non-Negotiable Iron Rules

1. **Zero Mental Math**: All 100-point Macro & Structural Tailwind Scores, dual-regime correlations (`corr_60d_gold_tips10y`, `corr_60d_gold_dxy`), CFTC COT percentiles & `ΔLong`/`ΔShort` decompositions, same-day SGE–COMEX spreads, COMEX paper-to-physical ratios, GSR statistics, and AISC cost-floor multiples MUST be computed by pure-stdlib `scripts/verify_metals_metrics.py` and written to `workspace/<SLUG>/verified_metrics.json`. Never calculate or estimate in prose.
2. **Strictly Forbidden — Target Price Forecasting**: NEVER predict a target gold or silver price (e.g., `"目標價 $3,500"` / `"上看 $45"` / `"年底將漲至 $3,200"`). Evaluate macro/structural tailwinds, regime pricing, positioning crowding, physical tightness, and AISC downside asymmetry only. Violations are `BLOCKER`s caught by both `check_metals_numbers.py` and `metals-auditor`.
3. **Strict PIT CFTC COT Discipline**: CFTC Disaggregated Futures-Only data (`72hh-3qpy`, Gold `088691` / Silver `084691`) MUST distinguish Tuesday `report_date` from Friday 15:30 ET `published_at` (`published_date > report_date`, US holiday aware), align price trends strictly on or before `published_date`, and always decompose Managed Money weekly `ΔNet` into `ΔLong` and `ΔShort` (never equate short covering with fresh long conviction).
4. **COT ≥90% Crowding Hard Warning & Pillar Cap (≤35)**: Whenever Managed Money trailing 3Y or 5Y net percentile rank is `>= 90%`, `verify_metals_metrics.py` automatically triggers `COT_CROWDING_GE_90` and caps Pillar 3 (COT Positioning) at `<= 35 / 100`. Every report MUST prominently display this crowding hard warning (`[!NEG]` or `[!WARN]`) and never downgrade or omit it.
5. **Strict Same-Day SGE–COMEX–USD/CNY Pairing**: Shanghai Gold Exchange (`Au99.99`, CNY/g, 0% VAT) and Silver (`Ag(T+D)`, CNY/kg, 13% China VAT — reporting both raw and ex-VAT spread) MUST be paired with COMEX close and `CNY=X` close on the **exact same calendar date**. Never pair across dates.
6. **Strict Null & Invalid-Reason Honesty (Never Backfill `0`)**: Missing, blocked, stale, flat-window, or unpaired data MUST remain `null` with an explicit `invalid_reason` in JSON and render as `未核實` in prose. Never backfill missing figures with `0`, and always disclose `structural_cache.json` vintage dates (`WGC`, `Metals Focus`, `Silver Institute`).
7. **Post-2022 Dual-Regime Awareness & Differentiated Weights**: Never analyze post-2022 Gold solely with pre-2022 TIPS regression rules when `SOVEREIGN_PHYSICAL_DOMINANT` is active, and never apply Gold's central-bank weights (`25/25/20/15/15`) to Silver's industrial-deficit structure (`15/30/20/20/15`).

## Independent Audit Gate (Mandatory)

Every report must pass a two-layer audit before Chromium PDF rendering and delivery:
1. **Deterministic Number & Guardrail Gate**: `python3 scripts/check_metals_numbers.py --asset <SLUG>` (0.015 tolerance + forbidden target-price scan + COT ≥90% disclosure check + chart ID check) → `workspace/<SLUG>/number_check.md`.
2. **Read-Only Model Audit**: Dispatch `.agents/agents/metals-auditor.md` (`model: flash`, strictly read-only, fresh isolated context) → `workspace/<SLUG>/audit_report.md`.
3. **Appendix Disclosure**: Explicitly state that the audit uses a deterministic verification script plus a same-family/different-model read-only auditor (`pro` vs. `flash`), not a cross-vendor audit.

## Security & Scope Guardrails

- Never commit or print API keys, tokens, or personal credentials. All data fetchers run $0 keyless by default (optional `FRED_API_KEY` via env var only).
- Educational macro & commodity structure research only — not investment advice.
