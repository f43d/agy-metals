# Optional Split Workflow — Stage 1: Draft Only (for Gemini Tasks / External Runners)

> **Optional Quota-Saving Mode:** For a normal Antigravity session, use the all-in-one triggers (`"分析黃金"`, `"分析白銀"`, `"對比黃金白銀"`) directly in Antigravity.
> Use this file **only** when you want to offload the token-heavy drafting phases (Phase 0–3) to **Gemini Tasks (Web)** or another runner, and then finish Phase 4–5 in Antigravity with **`Finalize Metal <SLUG>`**.

## Trigger (in Gemini Tasks / Web)

> **`Draft Metal XAU`** | **`Draft Metal XAG`** | **`Draft Metal XAU_vs_XAG`**

---

## Mandatory Pre-Read

Before doing any analysis, read these files in full:
1. `AGENTS.md`
2. `.agents/rules/metals-iron-rules.md`
3. `.agents/skills/metals-analysis/SKILL.md`
4. `.agents/skills/metals-analysis/references/metals-dual-regime-framework.md`
5. `.agents/skills/metals-analysis/references/metals-style-standard.md`
6. `.agents/skills/metals-analysis/references/metals-report-blueprint.md`

---

## Step-by-Step Execution (Phase 0 → Phase 3 Draft ONLY)

1. **Create & switch to draft branch:**
   ```bash
   git checkout -b draft/<SLUG>
   ```
   *(Valid slugs: `XAU`, `XAG`, `XAU_vs_XAG`. If `draft/<SLUG>` already exists, check it out and continue incrementally.)*

2. **Phase 0 & Phase 1 — $0 Primary Data Extraction & Pure-Stdlib Verification:**
   - Run `scripts/fetch_metals_macro.py --out workspace/<SLUG>/raw_macro.json`
   - Run `scripts/fetch_metals_cot.py --asset <ASSET> --out workspace/<SLUG>/raw_cot.json` (for `XAU_vs_XAG`, fetch both `raw_cot_xau.json` and `raw_cot_xag.json`)
   - Run `scripts/fetch_metals_physical.py --asset <ASSET> --out workspace/<SLUG>/raw_physical.json` (for `XAU_vs_XAG`, fetch both `raw_physical_xau.json` and `raw_physical_xag.json`)
   - Run `scripts/verify_metals_metrics.py --asset <SLUG> ... --output workspace/<SLUG>/verified_metrics.json`
   - **Hard Gate:** Confirm `verified_metrics.json` computed `scorecard.tailwind_index_100`, `dual_regime`, `cot` (with `pit_check.passed == true` and `ΔLong`/`ΔShort`), `physical.sge_spread`, `cross_asset_and_aisc`, and `hard_warnings_triggered`. Never backfill missing fields with `0` and never compute metrics mentally.

3. **Phase 2A — Chicago Booth Blinded Numeric Pass (Mandatory BEFORE reading headlines):**
   - Run `python3 scripts/blind_metals_metrics.py --asset <SLUG>` → writes `workspace/<SLUG>/blinded_metrics.json` and `workspace/<SLUG>/blinded_prompt.md`.
   - Evaluate the anonymized numbers **before** reading market news or narratives, and save the unbiased verdict + 3 forensic questions to `workspace/<SLUG>/blinded_verdict.md`.

4. **Phase 2B — Macro Dual-Regime & Physical Microstructure Deep-Dive:**
   - Write `workspace/<SLUG>/macro_findings.md` (WGC GRAM 4 factors, Chinese 3-pillar framework, post-2022 Dual-Regime diagnosis, TIPS/DXY correlation, central bank diversification).
   - Write `workspace/<SLUG>/micro_findings.md` (strict PIT COT Tuesday/Friday + `ΔLong`/`ΔShort` + crowding, COMEX Registered/Eligible & paper-to-physical, GLD/SLV tonnage, strict same-day SGE–COMEX spread with 13% VAT on Silver, Silver Institute industrial deficit, AISC floor).

5. **Phase 2.5 — 2-Round Bull vs. Bear Debate & Risk Verdict:**
   - Write `workspace/<SLUG>/bull_case.md` and `workspace/<SLUG>/bear_case.md` (Round 1 core arguments + Round 2 factual rebuttals; **zero target prices, zero mental math**).
   - Reconcile against `blinded_verdict.md` and Iron Rules #1–#7 → `workspace/<SLUG>/risk_verdict.md` (explicitly enforcing COT ≥90% crowding warning & `≤35` Pillar 3 cap if triggered, plus 3–5 quantitative Thesis Invalidation triggers).

6. **Phase 3 — Draft Traditional Chinese Content Contract & Chart Config:**
   - Strictly following `references/metals-style-standard.md` and `references/metals-report-blueprint.md`, write:
     - `workspace/<SLUG>/report_zh_v1.md` (8 standardized chapters + technical/audit appendix; **ZERO target price forecasts**)
     - `workspace/<SLUG>/charts_zh_v1.json` (heights strictly `{200, 240, 300}`, single Y-axis per grid, fixed palette `#1A73E8 → #12B5CB → #FA903E → #1E8E3E → #D93025 → #9AA0A6`).

7. **Pre-Handoff Deterministic Number & Anti-Target-Price Gate:**
   ```bash
   python3 scripts/check_metals_numbers.py --asset <SLUG>
   ```
   - Fix any numeric mismatches, missing chart IDs, COT warning omissions, or forbidden target-price phrases until `check_metals_numbers.py` exits `0` (`PASS`).
   - Commit `workspace/<SLUG>/` to `draft/<SLUG>`, push, and notify the user to run **`Finalize Metal <SLUG>`** in Antigravity.
