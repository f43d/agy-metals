---
name: finalize-report
description: Optional Stage 2 of the split workflow — pulls a draft/<SLUG> branch prepared in Gemini Tasks (or another runner), runs the deterministic number & anti-target-price gate, dispatches the strictly read-only metals-auditor subagent, renders the 4-format Traditional Chinese A4 PDF/HTML/NotebookLM deliverables, checks visual density, updates metals/<SLUG>/stance.md, archives to Google Drive, and opens a PR. Triggered when the user says "Finalize Metal <ASSET>" or "/finalize-report <ASSET>".
---

# Finalize Precious Metals Report (Optional Split Workflow — Stage 2)

> **When to use:** Only when Stage 1 (`DRAFT_SOP.md`) has already pushed `workspace/<SLUG>/` to `draft/<SLUG>` (e.g., from Gemini Tasks). For single-session full runs in Antigravity, use `"分析黃金"`, `"分析白銀"`, or `"對比黃金白銀"` directly.
> **Recommended Antigravity UI model:** `Gemini Helium (Medium)` to minimize quota burn while preserving full audit independence and exact A4 PDF fidelity.

## Trigger

- `"Finalize Metal XAU"` / `"Finalize Metal XAG"` / `"Finalize Metal XAU_vs_XAG"` / `"/finalize-report <SLUG>"` / `"Finalize draft/<SLUG>"`

---

## Execution Steps (Phase 4 & Phase 5 Only)

1. **Fetch & Checkout Draft Branch:**
   ```bash
   git fetch origin
   git checkout draft/<SLUG>
   git pull --ff-only origin draft/<SLUG>
   ```
   Confirm `workspace/<SLUG>/verified_metrics.json`, `workspace/<SLUG>/report_zh_v1.md`, and `workspace/<SLUG>/charts_zh_v1.json` exist. If any required draft artifact is missing, report the exact missing files and stop.

2. **Phase 4A — Deterministic Number & Anti-Target-Price Gate:**
   ```bash
   python3 scripts/check_metals_numbers.py --asset <SLUG>
   ```
   Inspect `workspace/<SLUG>/number_check.md` (verify `0` unmatched numbers, `0` forbidden target-price phrases, `0` missing chart IDs, and COT ≥90% crowding disclosure if triggered).

3. **Phase 4B — Strictly Read-Only Independent Audit (`metals-auditor`):**
   - Dispatch `metals-auditor` (`TypeName: "metals-auditor"`, `Model: "flash"`, strictly read-only, fresh isolated context).
   - Save its verbatim audit output to `workspace/<SLUG>/audit_report.md`.

4. **Revision Loop (max 2 rounds, BEFORE Chromium PDF render):**
   - If `number_check.md` or `metals-auditor` flags any `BLOCKER`, fix `workspace/<SLUG>/report_zh_v1.md` or `workspace/<SLUG>/charts_zh_v1.json`, re-run `check_metals_numbers.py`, and re-dispatch `metals-auditor` until `AUDIT_VERDICT: PASS`.

5. **Phase 4C — Single-Pass 4-Format Deliverables & Visual Density Check:**
   ```bash
   python3 scripts/build_metals_report.py --asset <SLUG>
   ```
   Verify:
   - `output/<SLUG>_<period>_metals_zh_report.pdf` (A4 institutional PDF)
   - `output/<SLUG>_<period>_metals_zh_report.html` (self-contained HTML with offline ECharts SVG)
   - `output/<SLUG>_<簡稱>_<period>_<rating>_<score>分.md` (Google NotebookLM Markdown)
   - Zero tofu/missing CJK glyphs, crisp SVG charts, average bottom blank `≤ 18%`, max single-page blank `≤ 35%`.

6. **Phase 5 — Stance Update, Hybrid Archival & PR:**
   - Update `metals/<SLUG>/stance.md` with date, spot reference, dual-regime state, 100-point Tailwind Score, COT 3Y/5Y rank, SGE same-day spread, AISC floor, hard warnings, and Thesis Invalidation triggers from `risk_verdict.md`.
   - If `gdrive` CLI is connected, upload `PDF`, `HTML`, and `NotebookLM MD` to Google Drive `Metals/<SLUG>/<period>/`. If disconnected, degrade gracefully and keep local `output/`.
   - Commit updated `workspace/<SLUG>/`, `metals/<SLUG>/stance.md`, and NotebookLM `.md` (`output/*.pdf` and `output/*.html` stay gitignored), push `draft/<SLUG>`, and open a PR into `main`.
   - Present a concise executive summary with all 4 deliverable paths, Google Drive link (if uploaded), audit verdict, and 3–5 next-review triggers.
