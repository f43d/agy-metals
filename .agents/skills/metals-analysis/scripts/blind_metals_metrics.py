#!/usr/bin/env python3
"""
Chicago Booth Blinded Numeric Pass for Precious Metals Analysis (Anti-Narrative-Bias Gate)

Strips asset identity (XAU/XAG/Gold/Silver), regime labels with names, and narrative hints
from verified_metrics.json so the analyst evaluates raw macro, COT, physical, and cost-floor
asymmetry BEFORE reading market headlines or narratives.

Usage:
  python3 scripts/blind_metals_metrics.py --asset XAU
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict


def normalize_slug(asset: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", asset.upper().strip()).strip("_")


def _strip_single(v: Dict[str, Any], label: str) -> Dict[str, Any]:
    phys = v.get("physical") or {}
    comex = phys.get("comex") or {}
    sge_latest = (phys.get("sge_spread") or {}).get("latest") or {}
    cot = v.get("cot") or {}
    sc = v.get("scorecard") or {}
    pillars_clean = {
        k: {
            "base_weight": p.get("base_weight"),
            "effective_weight": p.get("effective_weight"),
            "score": p.get("score"),
            "uncapped_score": p.get("uncapped_score"),
            "capped": p.get("capped"),
            "is_valid": p.get("is_valid"),
        }
        for k, p in (sc.get("pillars") or {}).items()
    }
    return {
        "anonymized_id": label,
        "as_of": v.get("as_of"),
        "macro_snapshot": v.get("macro_snapshot"),
        "regime_signals": (v.get("dual_regime") or {}).get("signals"),
        "cot_anonymized": {
            "is_valid": cot.get("is_valid"),
            "pit_passed": (cot.get("pit_check") or {}).get("passed"),
            "net_oi_pct": (cot.get("latest") or {}).get("net_oi_pct"),
            "d_net": (cot.get("latest") or {}).get("d_net"),
            "d_long": (cot.get("latest") or {}).get("d_long"),
            "d_short": (cot.get("latest") or {}).get("d_short"),
            "net_streak_weeks": (cot.get("latest") or {}).get("net_streak_weeks"),
            "percentiles": cot.get("percentiles"),
            "crowding_hard_warning": cot.get("crowding_hard_warning"),
        },
        "physical_anonymized": {
            "comex_registered_share_pct": comex.get("registered_share_pct"),
            "paper_to_physical_ratio": comex.get("paper_to_physical_ratio"),
            "etf_flow_30d_tonnes": (phys.get("etf_holdings") or {}).get("flow_30d_tonnes"),
            "etf_flow_60d_tonnes": (phys.get("etf_holdings") or {}).get("flow_60d_tonnes"),
            "local_ex_vat_spread_pct": sge_latest.get("spread_pct_ex_vat"),
        },
        "cost_floor_and_ratios": {
            "price_to_aisc_median": ((v.get("cross_asset_and_aisc") or {}).get("aisc") or {}).get("price_to_median"),
            "price_to_aisc_p90": ((v.get("cross_asset_and_aisc") or {}).get("aisc") or {}).get("price_to_p90"),
            "buffer_above_p90_pct": ((v.get("cross_asset_and_aisc") or {}).get("aisc") or {}).get("buffer_above_p90_pct"),
            "cross_ratio_pct_rank_3y": ((v.get("cross_asset_and_aisc") or {}).get("gsr") or {}).get("pct_rank_3y"),
        },
        "scorecard_anonymized": {
            "tailwind_index_100": sc.get("tailwind_index_100"),
            "confidence": sc.get("confidence"),
            "pillars": pillars_clean,
            "hard_warning_codes": [w.get("code") for w in (sc.get("hard_warnings_triggered") or [])],
            "data_warning_count": len(sc.get("data_warnings") or []),
        },
    }


def build_blinded(verified: Dict[str, Any]) -> Dict[str, Any]:
    if verified.get("mode") == "GOLD_VS_SILVER_GSR":
        return {
            "anonymized_id": "METAL_PAIR_A_VS_B",
            "mode": "PAIR_COMPARISON",
            "as_of": verified.get("as_of"),
            "pair_ratio_stats": {
                "pct_rank_3y": ((verified.get("gsr") or {}).get("pct_rank_3y")),
                "z_score_3y": ((verified.get("gsr") or {}).get("z_score_3y")),
                "vol_ratio_b_to_a": ((verified.get("relative_metrics") or {}).get("silver_to_gold_vol_ratio_60d")),
            },
            "candidate_a": _strip_single(verified.get("gold") or {}, "METAL_CANDIDATE_A"),
            "candidate_b": _strip_single(verified.get("silver") or {}, "METAL_CANDIDATE_B"),
        }
    return _strip_single(verified, "METAL_CANDIDATE_X")


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate Chicago Booth blinded numeric pass for Precious Metals")
    parser.add_argument("--asset", required=True, help="Asset slug (XAU, XAG, XAU_vs_XAG)")
    parser.add_argument("--workspace", default=None, help="Explicit workspace directory")
    args = parser.parse_args()

    slug = normalize_slug(args.asset)
    ws = Path(args.workspace) if args.workspace else Path("workspace") / slug
    verified_path = ws / "verified_metrics.json"
    if not verified_path.exists():
        print(f"ERROR: {verified_path} not found", file=sys.stderr)
        return 1

    verified = json.loads(verified_path.read_text(encoding="utf-8"))
    blinded = build_blinded(verified)
    (ws / "blinded_metrics.json").write_text(json.dumps(blinded, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    prompt = (
        "# Phase 2A — 芝加哥學派盲測任務（METAL_CANDIDATE_X）\n\n"
        "請**僅依據 `blinded_metrics.json` 中的純數字**，在閱讀新聞敘事、市場情緒與機構報告前，完成以下輸出並存檔至 `blinded_verdict.md`（嚴禁給出目標價預測）：\n"
        "1. **純數字順風初判**：遮蔽品種名稱後，從實質利率相關性、COT 擁擠分位與 ΔLong/ΔShort 拆解、實物溢價／紙實物倍數與成本底線來看，目前屬於順風、中性還是擁擠逆風？\n"
        "2. **最大結構隱患識別**：純看指標（如 COT ≥90% 硬警告、離 P90 成本過遠、高波動或未配對缺數），最致命的 1–2 個結構風險是什麼？\n"
        "3. **三個必查宏觀／微觀法證問題**：列出進入 Phase 2B 時必須查證的 3 個具體問題（例如：實質利率脫鉤究竟源自央行還是短線動量？實物溢價是否具持續性？）。\n"
    )
    (ws / "blinded_prompt.md").write_text(prompt, encoding="utf-8")
    print(f"[OK] Blinded pass written -> {ws / 'blinded_metrics.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
