#!/usr/bin/env python3
"""
Unified 4-Format Traditional Chinese Precious Metals Report Builder (agy-metals)

Produces from workspace/<SLUG>/report_zh_v1.md + charts_zh_v1.json + verified_metrics.json:
  1. A4 機構級 PDF 報告:          output/<SLUG>_<period>_metals_zh_report.pdf
  2. 自包含 HTML 報告 (ECharts):   output/<SLUG>_<period>_metals_zh_report.html
  3. Google NotebookLM 專用 MD:   output/<SLUG>_<簡稱>_<period>_<rating>_<score>分.md
  4. 原始內容契約與圖表設定:        workspace/<SLUG>/report_zh_v1.md | charts_zh_v1.json

Usage:
  python3 scripts/build_metals_report.py --asset XAU
  python3 scripts/build_metals_report.py --asset XAG --no-pdf
  python3 scripts/build_metals_report.py --asset XAU_vs_XAG --no-pdf
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict

SCRIPT_DIR = Path(__file__).resolve().parent
PDF_BUILDER = SCRIPT_DIR / "build_metals_pdf_report.py"


def normalize_slug(asset: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", asset.upper().strip()).strip("_")


def safe_filename_part(text: str, max_len: int = 24) -> str:
    cleaned = re.sub(r"[\\/:*?\"<>|\s（）()]+", "", text or "").strip()
    return (cleaned or "METAL")[:max_len]


def _fmt(val: Any, suffix: str = "") -> str:
    if val is None:
        return "未核實（null）"
    return f"{val}{suffix}"


def _build_index_card(verified: Dict[str, Any]) -> list[str]:
    sc = verified.get("scorecard") or {}
    caps = sc.get("hard_warnings_triggered") or []
    cap_text = "；".join(w.get("reason_zh") or w.get("code", "") for w in caps) if caps else "無"

    if verified.get("mode") == "GOLD_VS_SILVER_GSR":
        rel = verified.get("relative_metrics") or {}
        gsr = verified.get("gsr") or {}
        g_reg = ((verified.get("gold") or {}).get("dual_regime") or {}).get("regime_zh")
        return [
            f"# {verified.get('asset')}（{verified.get('name_zh')}）— 雙機制宏觀與實物結構研究（NotebookLM 專用版）",
            "",
            "## 結構化索引卡（供 NotebookLM 跨期／跨品種對比）",
            "",
            "| 欄位 | 核實數值 |",
            "|---|---|",
            f"| 分析模式 / 截止日 | `{verified.get('mode')}` / {verified.get('as_of')} |",
            f"| 綜合傾向與評分 | **{sc.get('tailwind_index_100')} / 100（{sc.get('rating_zh')}）**（信心：{sc.get('confidence')}） |",
            f"| 黃金 vs 白銀順風分差 | 黃金 {_fmt(rel.get('xau_tailwind_100'), ' 分')} vs 白銀 {_fmt(rel.get('xag_tailwind_100'), ' 分')}（差值 {_fmt(rel.get('xau_minus_xag_points'), ' 分')}） |",
            f"| 金銀比（GSR）與 3Y 分位 | {_fmt((gsr.get('current') or {}).get('value'))}（3Y 分位：{_fmt((gsr.get('pct_rank_3y') or {}).get('value'), '%')}｜{gsr.get('regime_zh')}） |",
            f"| 白銀／黃金 60D 波動倍數 | {_fmt((rel.get('silver_to_gold_vol_ratio_60d') or {}).get('value'), 'x')} |",
            f"| 黃金雙機制判定 | {g_reg or '未核實'} |",
            f"| 觸發硬警告（COT ≥90% 等） | {cap_text} |",
            "| 價格預測政策 | 嚴禁預測目標金價／銀價（僅評估宏觀與結構順風、擁擠度與成本底線） |",
            "",
            "---",
            "",
        ]

    spot = verified.get("spot") or {}
    macro = verified.get("macro_snapshot") or {}
    regime = verified.get("dual_regime") or {}
    cot = verified.get("cot") or {}
    cot_lat = cot.get("latest") or {}
    cot_pct = cot.get("percentiles") or {}
    phys = verified.get("physical") or {}
    sge_lat = (phys.get("sge_spread") or {}).get("latest") or {}
    comex = phys.get("comex") or {}
    aisc = (verified.get("cross_asset_and_aisc") or {}).get("aisc") or {}
    gsr = (verified.get("cross_asset_and_aisc") or {}).get("gsr") or {}

    return [
        f"# {verified.get('asset')}（{verified.get('name_zh')}）— 雙機制宏觀與實物結構研究（NotebookLM 專用版）",
        "",
        "## 結構化索引卡（供 NotebookLM 跨期／跨品種對比）",
        "",
        "| 欄位 | 核實數值 |",
        "|---|---|",
        f"| 標的代碼 / 數據截止日 | `{verified.get('asset')}` / {verified.get('as_of')} |",
        f"| 宏觀與結構順風指數 | **{sc.get('tailwind_index_100')} / 100（{sc.get('rating_zh')}）**（信心：{sc.get('confidence')}） |",
        f"| 後 2022 雙機制判定 | `{regime.get('regime_code')}` — {regime.get('regime_zh')} |",
        f"| 現貨／近月參考價 | US\\${_fmt(spot.get('value'), '/oz')}（來源：`{spot.get('source')}`） |",
        f"| 10Y TIPS 實質利率 & 60D 相關性 | {_fmt((macro.get('tips_10y_pct') or {}).get('value'), '%')}｜r(60D)={_fmt(((regime.get('signals') or {}).get('corr_60d_gold_tips10y') or {}).get('value'))} |",
        f"| CFTC COT（PIT 週二→週五） | 統計日 {cot.get('report_date_tuesday')} → 發布日 {cot.get('published_date')}｜3Y 分位 {_fmt((cot_pct.get('pct_rank_3y') or {}).get('value'), '%')}｜5Y 分位 {_fmt((cot_pct.get('pct_rank_5y') or {}).get('value'), '%')} |",
        f"| COT 週變動拆解（ΔLong / ΔShort） | ΔNet={_fmt((cot_lat.get('d_net') or {}).get('value'))}（ΔLong={_fmt((cot_lat.get('d_long') or {}).get('value'))}，ΔShort={_fmt((cot_lat.get('d_short') or {}).get('value'))}｜{cot_lat.get('weekly_driver_zh')}） |",
        f"| 上海 SGE 同日稅後價差 | {_fmt((sge_lat.get('spread_usd_ex_vat') or {}).get('value'), ' USD/oz')}（{_fmt((sge_lat.get('spread_pct_ex_vat') or {}).get('value'), '%')}，配對日 {sge_lat.get('date') or '未核實'}） |",
        f"| COMEX 紙實物倍數 / 金銀比 | {_fmt((comex.get('paper_to_physical_ratio') or {}).get('value'), 'x')} / GSR {_fmt((gsr.get('current') or {}).get('value'))} |",
        f"| AISC 成本底線（中位 / P90） | US\\${_fmt((aisc.get('median_usd_oz') or {}).get('value'))} / US\\${_fmt((aisc.get('p90_usd_oz') or {}).get('value'))}（現價/P90={_fmt((aisc.get('price_to_p90') or {}).get('value'), 'x')}） |",
        f"| 觸發硬警告（COT ≥90% 等） | {cap_text} |",
        "| 價格預測政策 | 嚴禁預測目標金價／銀價（僅評估宏觀與結構順風、擁擠度與成本底線） |",
        "",
        "---",
        "",
    ]


def render_notebooklm_markdown(
    report_md: str,
    charts_data: Dict[str, Any],
    verified: Dict[str, Any],
) -> str:
    """Convert report_zh_v1.md + charts_zh_v1.json into a clean Google NotebookLM-optimized Markdown."""
    body = report_md
    if body.lstrip().startswith("---"):
        parts = body.split("\n---", 1)
        body = parts[1].lstrip("-").strip() if len(parts) > 1 else body

    # Strip layout directives and convert callouts for clean NotebookLM narration
    body = re.sub(r"^\[\[(?:kpi|cards)\]\]\s*$", "", body, flags=re.MULTILINE)
    body = re.sub(r"^>\s*\[!TLDR\]\s*", "**【本章重點】** ", body, flags=re.MULTILINE)
    body = re.sub(r"^>\s*\[!VERDICT\]\s*", "**【核心順風與機制結論】** ", body, flags=re.MULTILINE)
    body = re.sub(r"^>\s*\[!WARN\]\s*", "**【風險警示】** ", body, flags=re.MULTILINE)
    body = re.sub(r"^>\s*\[!NEG\]\s*", "**【結構與擁擠紅燈警告】** ", body, flags=re.MULTILINE)
    body = re.sub(r"^>\s*\[!NOTE\]\s*", "**【補充說明】** ", body, flags=re.MULTILINE)

    if isinstance(charts_data, dict) and isinstance(charts_data.get("charts"), list):
        charts_by_id = {c.get("id"): c for c in charts_data["charts"] if isinstance(c, dict)}
    elif isinstance(charts_data, dict):
        charts_by_id = {k: v for k, v in charts_data.items() if isinstance(v, dict)}
    else:
        charts_by_id = {}

    def _expand_fig(m: re.Match[str]) -> str:
        fid = m.group(1)
        ch = charts_by_id.get(fid)
        if not ch:
            return f"*(圖表 {fid})*"
        title = ch.get("title") or fid
        note = ch.get("note") or ch.get("caption") or ""
        source = ch.get("source") or ""
        lines = [f"\n#### 圖表數據摘要：{title}"]
        if note:
            lines.append(f"- 解讀：{note}")
        if source:
            lines.append(f"- 來源：{source}")
        opt = ch.get("option") or {}
        cats = []
        for axis_key in ("xAxis", "yAxis"):
            ax = opt.get(axis_key)
            if isinstance(ax, dict) and isinstance(ax.get("data"), list):
                cats = [str(x) for x in ax["data"]]
                break
        series = opt.get("series") or []
        if isinstance(series, list) and series:
            for s in series:
                sname = s.get("name") or "數值"
                sdata = s.get("data") or []
                if cats and len(cats) == len(sdata):
                    pairs = ", ".join(f"{c}: {v}" for c, v in zip(cats, sdata))
                    lines.append(f"- {sname}：{pairs}")
                elif isinstance(sdata, list) and sdata:
                    preview = ", ".join(
                        f"{item.get('name')}: {item.get('value')}" if isinstance(item, dict) else str(item)
                        for item in sdata[:12]
                    )
                    lines.append(f"- {sname}：{preview}")
        return "\n".join(lines) + "\n"

    body = re.sub(r"\[\[fig:([A-Za-z0-9_-]+)\]\]", _expand_fig, body)
    header = _build_index_card(verified)
    return "\n".join(header) + body.strip() + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Build 4-format Traditional Chinese Precious Metals report deliverables")
    parser.add_argument("--asset", required=True, help="Asset slug (XAU, XAG, XAU_vs_XAG)")
    parser.add_argument("--workspace", default=None, help="Workspace directory (default: workspace/<SLUG>)")
    parser.add_argument("--out-dir", default="output", help="Output directory (default: output)")
    parser.add_argument("--no-pdf", action="store_true", help="Skip Chromium PDF generation (render HTML + NotebookLM MD only)")
    args = parser.parse_args()

    slug = normalize_slug(args.asset)
    ws = Path(args.workspace) if args.workspace else Path("workspace") / slug
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    md_path = ws / "report_zh_v1.md"
    charts_path = ws / "charts_zh_v1.json"
    verified_path = ws / "verified_metrics.json"

    for p in (md_path, verified_path):
        if not p.exists():
            print(f"ERROR: Required file missing: {p}", file=sys.stderr)
            return 1

    verified = json.loads(verified_path.read_text(encoding="utf-8"))
    charts_data = json.loads(charts_path.read_text(encoding="utf-8")) if charts_path.exists() else {"charts": []}
    report_md = md_path.read_text(encoding="utf-8")

    as_of = str(verified.get("as_of") or dt.date.today().isoformat())
    period = as_of[:7]  # YYYY-MM
    base_out = out_dir / f"{slug}_{period}_metals_zh_report"

    # 1 & 2. Render offline ECharts HTML (+ A4 PDF unless --no-pdf)
    cmd = [sys.executable, str(PDF_BUILDER), "--md", str(md_path), "--out", str(base_out), "--no-notebook"]
    if charts_path.exists():
        cmd.extend(["--charts", str(charts_path)])
    if args.no_pdf:
        cmd.append("--no-pdf")

    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        if not args.no_pdf and ("Chromium" in res.stderr or "chrome" in res.stderr.lower() or "playwright" in res.stderr.lower()):
            print(f"[WARN] Chromium unavailable; retrying HTML-only render: {res.stderr.strip()}", file=sys.stderr)
            res2 = subprocess.run([*cmd, "--no-pdf"], capture_output=True, text=True)
            if res2.returncode != 0:
                print(res2.stderr, file=sys.stderr)
                return res2.returncode
        else:
            print(res.stdout)
            print(res.stderr, file=sys.stderr)
            return res.returncode

    # 3. Render Google NotebookLM-optimized Markdown
    sc = verified.get("scorecard") or {}
    short_name = safe_filename_part(str(verified.get("name_zh") or slug))
    rating_zh = safe_filename_part(str(sc.get("rating_zh") or "評級"))
    score_val = sc.get("tailwind_index_100")
    score_str = f"{score_val:.1f}".rstrip("0").rstrip(".") if isinstance(score_val, (int, float)) else "NA"
    nb_path = out_dir / f"{slug}_{short_name}_{period}_{rating_zh}_{score_str}分.md"
    nb_md = render_notebooklm_markdown(report_md, charts_data, verified)
    nb_path.write_text(nb_md, encoding="utf-8")

    print(f"[OK] HTML:        {base_out}.html")
    if Path(f"{base_out}.pdf").exists():
        print(f"[OK] A4 PDF:      {base_out}.pdf")
    print(f"[OK] NotebookLM:  {nb_path}")
    print(f"[OK] Contract:    {md_path} | {charts_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
