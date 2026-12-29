#!/usr/bin/env python3
"""
Deterministic Post-Draft Number & Anti-Target-Price Gate for Precious Metals Reports

Checks workspace/<SLUG>/report_zh_v1.md against verified_metrics.json:
  1. Numeric Verification (0.015 tolerance): extracts %, pp, bps, USD/oz, tonnes,
     Moz, contracts, ratio/倍, 分 and matches against verified_metrics.json.
  2. Forbidden Target-Price Detector (BLOCKER): flags any attempt to forecast a
     target gold/silver price (e.g., "目標價 $3,500", "上看 $45", "target price $3,200").
  3. Chart ID Completeness (BLOCKER): verifies every [[fig:ID]] exists in charts_zh_v1.json.
  4. COT >=90% Crowding Enforcement (BLOCKER): if verified_metrics.json triggered
     COT_CROWDING_GE_90, confirms the draft explicitly discloses the crowding warning.

Usage:
  python3 scripts/check_metals_numbers.py --asset XAU
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, List, Tuple

NUM_PATTERN = re.compile(
    r"(?P<val>-?\d+(?:,\d{3})*(?:\.\d+)?)\s*(?P<unit>%|噸|萬盎司|口|手|倍|分|年|(?:pp|bps|tonnes|Moz)(?![A-Za-z]))"
    r"|(?:US\$|\$)(?P<dollar>-?\d+(?:,\d{3})*(?:\.\d+)?)(?P<dunit>/oz|美元/盎司|B|M)?",
    re.IGNORECASE,
)

# Forbidden price target / crystal-ball forecasting patterns (BLOCKER)
TARGET_PRICE_PATTERNS = [
    re.compile(r"(?:目標價|目標金價|目標銀價|預測金價|預測銀價|看漲至|上看|下看|目標區間)\s*[:：]?\s*(?:US\$|\$|約)?\s*\d", re.IGNORECASE),
    re.compile(r"(?:target\s+(?:gold|silver)?\s*price|price\s+target)\s*[:=]?\s*(?:US\$|\$)?\s*\d", re.IGNORECASE),
    re.compile(r"(?:年底|明年|未來\d+個月)(?:將|料|可望)?(?:突破|漲至|升至|跌至|上看|觸及)\s*(?:US\$|\$)\s*\d", re.IGNORECASE),
]

# Policy / methodology threshold constants referenced in prose
ALLOWED_POLICY_CONSTANTS = {
    0.0, 0.015, 0.13, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.80, 1.0,
    3.0, 4.0, 5.0, 10.0, 13.0, 15.0, 20.0, 25.0, 26.0, 30.0, 35.0,
    48.0, 52.0, 60.0, 62.0, 75.0, 80.0, 85.0, 90.0, 100.0, 120.0,
    156.0, 180.0, 260.0, 500.0, 800.0, 1000.0, 2022.0, 5000.0,
}


def normalize_slug(asset: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", asset.upper().strip()).strip("_")


def flatten_numbers(obj: Any, prefix: str = "") -> List[Tuple[str, float]]:
    items: List[Tuple[str, float]] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{prefix}.{k}" if prefix else str(k)
            items.extend(flatten_numbers(v, p))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            items.extend(flatten_numbers(v, f"{prefix}[{i}]"))
    elif isinstance(obj, (int, float)) and not isinstance(obj, bool):
        fval = float(obj)
        items.append((prefix, fval))
        if prefix.endswith("_pct"):
            items.append((f"{prefix}[bps]", round(fval * 100.0, 1)))
        if prefix.endswith("_oz"):
            items.append((f"{prefix}[Moz]", round(fval / 1_000_000.0, 3)))
            items.append((f"{prefix}[tonnes]", round(fval / 32150.746568628, 2)))
        if "weight" in prefix and 0.0 < abs(fval) <= 1.0:
            items.append((f"{prefix}[pct]", round(fval * 100.0, 2)))
    return items


def match_number(val: float, ref_nums: List[Tuple[str, float]], tol: float = 0.015) -> Tuple[bool, str]:
    for key, rval in ref_nums:
        if abs(val - rval) <= tol or (abs(rval) >= 10 and abs(val - rval) <= max(tol, abs(rval) * 0.002)):
            return True, f"{key} ({rval})"
        if abs(val - round(rval, 1)) <= 0.05 and abs(rval) >= 1.0:
            return True, f"{key} ({rval}, rounded)"
        if abs(val - abs(rval)) <= tol and rval < 0:
            return True, f"{key} (|{rval}|)"
    if val in ALLOWED_POLICY_CONSTANTS:
        return True, "POLICY_THRESHOLD_CONSTANT"
    return False, "UNMATCHED"


def check_report(ws: Path, report_path: Path) -> Tuple[int, str]:
    verified_path = ws / "verified_metrics.json"
    if not report_path.exists():
        raise FileNotFoundError(f"Report draft not found: {report_path}")
    if not verified_path.exists():
        raise FileNotFoundError(f"Verified metrics not found: {verified_path}")

    verified = json.loads(verified_path.read_text(encoding="utf-8"))
    ref_nums = flatten_numbers(verified, "verified")

    full_text = report_path.read_text(encoding="utf-8")
    lines = full_text.splitlines()
    matched_rows: List[str] = []
    unmatched_rows: List[str] = []
    target_price_violations: List[str] = []

    in_frontmatter = False
    for idx, line in enumerate(lines, start=1):
        if idx == 1 and line.strip() == "---":
            in_frontmatter = True
            continue
        if in_frontmatter:
            if line.strip() == "---":
                in_frontmatter = False
            continue

        # Check forbidden target-price forecasting (skip explicit disclaimer lines)
        if not any(tok in line for tok in ("嚴禁", "不預測", "禁止", "非目標價")):
            for pat in TARGET_PRICE_PATTERNS:
                m_tp = pat.search(line)
                if m_tp:
                    snippet = line.strip()[:90].replace("|", "/")
                    target_price_violations.append(f"| L{idx} | `{m_tp.group(0)}` | **FORBIDDEN_TARGET_PRICE** | {snippet} |")

        for m in NUM_PATTERN.finditer(line):
            raw_str = m.group("val") or m.group("dollar")
            unit = m.group("unit") or m.group("dunit") or "$"
            if not raw_str:
                continue
            try:
                val = float(raw_str.replace(",", ""))
            except ValueError:
                continue
            ok, src = match_number(val, ref_nums)
            snippet = line.strip()[:90].replace("|", "/")
            if ok:
                matched_rows.append(f"| L{idx} | `{raw_str}{unit}` | `{src}` | {snippet} |")
            else:
                unmatched_rows.append(f"| L{idx} | `{raw_str}{unit}` | **UNMATCHED** | {snippet} |")

    # Cross-check [[fig:ID]] references against charts_zh_v1.json
    charts_path = ws / "charts_zh_v1.json"
    missing_figs: List[str] = []
    fig_refs = re.findall(r"\[\[fig:([A-Za-z0-9_-]+)\]\]", full_text)
    if fig_refs and charts_path.exists():
        raw_charts = json.loads(charts_path.read_text(encoding="utf-8"))
        if isinstance(raw_charts, dict) and isinstance(raw_charts.get("charts"), list):
            chart_ids = {c.get("id") for c in raw_charts["charts"] if isinstance(c, dict)}
        elif isinstance(raw_charts, dict):
            chart_ids = set(raw_charts.keys())
        else:
            chart_ids = set()
        missing_figs = [fid for fid in fig_refs if fid not in chart_ids]
    elif fig_refs and not charts_path.exists():
        missing_figs = fig_refs

    # Enforce COT >=90% crowding hard warning disclosure
    crowding_violations: List[str] = []
    hard_warnings = (verified.get("scorecard") or {}).get("hard_warnings_triggered") or []
    has_cot_crowding = any(w.get("code") == "COT_CROWDING_GE_90" for w in hard_warnings)
    if has_cot_crowding:
        if not any(kw in full_text for kw in ("擁擠硬警告", "擁擠警告", "極端擁擠", "上限 ≤ 35", "上限 ≤35", "35 分")):
            crowding_violations.append("verified_metrics.json triggered COT_CROWDING_GE_90, but draft omits explicit crowding warning / ≤35 cap disclosure")

    has_blocker = bool(unmatched_rows or target_price_violations or missing_figs or crowding_violations)
    status = "PASS" if not has_blocker else "REVIEW_REQUIRED"

    md = [
        f"# Deterministic Number & Guardrail Gate — `{report_path.name}`",
        "",
        f"- **Gate Status**: `{status}`",
        f"- **Matched Figures**: {len(matched_rows)}",
        f"- **Unmatched Figures**: {len(unmatched_rows)}",
        f"- **Forbidden Target-Price Violations**: {len(target_price_violations)}",
        f"- **COT ≥90% Disclosure Violations**: {len(crowding_violations)}",
        f"- **Missing Chart IDs**: {', '.join(missing_figs) if missing_figs else 'None'}",
        "",
        "## Forbidden Target-Price Checks (BLOCKER)",
        "",
        "| Line | Matched Phrase | Violation | Context |",
        "|---|---|---|---|",
        *(target_price_violations or ["| — | None | PASS | Zero target price forecasts detected |"]),
        "",
        "## COT Crowding Enforcement",
        "",
        *( [f"- **BLOCKER**: {c}" for c in crowding_violations] or ["- PASS"] ),
        "",
        "## Unmatched Figures (Verify or Fix Before Audit)",
        "",
        "| Line | Figure | Match Status | Context |",
        "|---|---|---|---|",
        *(unmatched_rows or ["| — | None | PASS | All extracted numbers traced to verified JSON or policy constants |"]),
        "",
        "## Matched Sample (first 40)",
        "",
        "| Line | Figure | Source Field | Context |",
        "|---|---|---|---|",
        *matched_rows[:40],
        "",
    ]
    report_md = "\n".join(md)
    (ws / "number_check.md").write_text(report_md, encoding="utf-8")
    return (0 if status == "PASS" else 2), report_md


def main() -> int:
    parser = argparse.ArgumentParser(description="Deterministic number & anti-target-price gate for Metals reports")
    parser.add_argument("--asset", required=True, help="Asset slug (XAU, XAG, XAU_vs_XAG)")
    parser.add_argument("--workspace", default=None, help="Explicit workspace path")
    parser.add_argument("--md", default=None, help="Explicit report markdown path")
    args = parser.parse_args()

    slug = normalize_slug(args.asset)
    ws = Path(args.workspace) if args.workspace else Path("workspace") / slug
    report_path = Path(args.md) if args.md else (ws / "report_zh_v1.md")

    try:
        rc, _ = check_report(ws, report_path)
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(f"[{'PASS' if rc == 0 else 'WARN'}] Number gate written -> {ws / 'number_check.md'}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
