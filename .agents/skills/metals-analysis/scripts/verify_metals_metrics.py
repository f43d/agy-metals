#!/usr/bin/env python3
"""
Pure-Stdlib 100-Point Macro & Structural Tailwind Engine for Gold (XAU) & Silver (XAG)
Option C Dual-Regime Precious Metals Framework (Zero Third-Party Dependencies)

Core Guarantees:
  1. 100% Python stdlib — zero mental math, fully offline & CI-reproducible.
  2. Strict Null Discipline — missing or invalid inputs ALWAYS emit
     {"value": None, "is_valid": False, "invalid_reason": "..."} and NEVER substitute 0.
  3. Zero Target Price Forecasting — evaluates macro/structural tailwinds, regime pricing,
     crowding risk, and cost-floor asymmetry only.
  4. Post-2022 Dual-Regime Auto-Detection (Western Financial TIPS/DXY/GLD vs.
     Sovereign Central Bank / Shanghai SGE Physical Pricing) + WGC GRAM 4-factor &
     Chinese 3-pillar attribution.
  5. Strict PIT CFTC Disaggregated COT (Tuesday report_date < Friday published_at,
     ΔLong / ΔShort decomposition, trailing 3Y/5Y percentile ranks, COT ≥90% automatic
     hard warning & Pillar 3 score cap <= 35.0).
  6. Strict Same-Day SGE–COMEX–USD/CNY Spread Pairing (0% VAT Gold Au99.99;
     13% China VAT raw & ex-VAT Silver Ag(T+D)).

Usage:
  python3 scripts/verify_metals_metrics.py --asset XAU \
    --macro workspace/XAU/raw_macro.json \
    --cot workspace/XAU/raw_cot.json \
    --physical workspace/XAU/raw_physical.json \
    --output workspace/XAU/verified_metrics.json
"""

from __future__ import annotations

import argparse
import bisect
import datetime as dt
import json
import math
import statistics
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import data_guard  # noqa: E402

SCHEMA_CONTRACT_PATH = SCRIPT_DIR / "schema_contract.json"
CALCULATION_VERSION = "1.0.0"
TROY_OZ_PER_KG = 32.150746568628
GRAMS_PER_TROY_OZ = 31.1034768
REPORTS_PER_YEAR = 52
COT_MIN_COVERAGE = 0.80
COT_CROWDING_THRESHOLD_PCT = 90.0
COT_CROWDING_SCORE_CAP = 35.0

PILLAR_WEIGHTS = {
    "XAU": {
        "macro_opportunity_cost": 0.25,
        "sovereign_industrial_sd": 0.25,
        "cot_positioning": 0.20,
        "physical_microstructure": 0.15,
        "cross_asset_aisc": 0.15,
    },
    "XAG": {
        "macro_opportunity_cost": 0.15,
        "sovereign_industrial_sd": 0.30,
        "cot_positioning": 0.20,
        "physical_microstructure": 0.20,
        "cross_asset_aisc": 0.15,
    },
}

PILLAR_LABELS_ZH = {
    "macro_opportunity_cost": "宏觀機會成本與利率美元",
    "sovereign_industrial_sd": "主權央行／工業結構供需",
    "cot_positioning": "COT 倉位擁擠度與資金驅動",
    "physical_microstructure": "實物微觀結構與溢價庫存",
    "cross_asset_aisc": "跨資產比值與 AISC 成本底線",
}


# ---------------------------------------------------------------------------
# Strict Null & Math Helpers
# ---------------------------------------------------------------------------

def metric_obj(
    value: Optional[float],
    invalid_reason: Optional[str] = None,
    unit: Optional[str] = None,
    **extra: Any,
) -> Dict[str, Any]:
    is_valid = value is not None and not (isinstance(value, float) and (math.isnan(value) or math.isinf(value)))
    out: Dict[str, Any] = {
        "value": round(float(value), 4) if is_valid else None,
        "is_valid": is_valid,
        "invalid_reason": None if is_valid else (invalid_reason or "missing_input"),
    }
    if unit is not None:
        out["unit"] = unit
    out.update(extra)
    return out


def clamp(v: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, v))


def linear_score(v: float, x_lo: float, x_hi: float, s_lo: float = 0.0, s_hi: float = 100.0) -> float:
    """Linearly map v from [x_lo, x_hi] to [s_lo, s_hi], clamped."""
    if x_hi == x_lo:
        return (s_lo + s_hi) / 2.0
    t = (v - x_lo) / (x_hi - x_lo)
    t = max(0.0, min(1.0, t))
    return s_lo + t * (s_hi - s_lo)


def pearson_corr(xs: List[float], ys: List[float]) -> Tuple[Optional[float], Optional[str]]:
    n = len(xs)
    if n < 20 or n != len(ys):
        return None, "insufficient_sample"
    mx = sum(xs) / n
    my = sum(ys) / n
    vx = sum((x - mx) ** 2 for x in xs)
    vy = sum((y - my) ** 2 for y in ys)
    if vx <= 1e-12 or vy <= 1e-12:
        return None, "flat_window"
    cov = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    return cov / math.sqrt(vx * vy), None


def series_to_map(series: List[Dict[str, Any]], val_key: str) -> Dict[str, float]:
    out: Dict[str, float] = {}
    for row in series or []:
        d = row.get("date")
        v = row.get(val_key)
        if d and isinstance(v, (int, float)) and not isinstance(v, bool) and not math.isnan(float(v)):
            out[str(d)[:10]] = float(v)
    return out


def realized_annual_vol_pct(series: List[Dict[str, Any]], val_key: str = "close", window: int = 60) -> Dict[str, Any]:
    vals = [float(r[val_key]) for r in (series or []) if isinstance(r.get(val_key), (int, float)) and float(r[val_key]) > 0]
    if len(vals) < max(21, window // 2):
        return metric_obj(None, "insufficient_sample", unit="%")
    sub = vals[-(window + 1):]
    rets = [math.log(sub[i] / sub[i - 1]) for i in range(1, len(sub))]
    if len(rets) < 15:
        return metric_obj(None, "insufficient_sample", unit="%")
    vol = statistics.stdev(rets) * math.sqrt(252.0) * 100.0
    return metric_obj(vol, unit="%", sample_size=len(rets))


def trailing_change(series: List[Dict[str, Any]], val_key: str, lookback_obs: int) -> Dict[str, Any]:
    vals = [float(r[val_key]) for r in (series or []) if isinstance(r.get(val_key), (int, float))]
    if len(vals) <= lookback_obs:
        return metric_obj(None, "insufficient_sample")
    return metric_obj(vals[-1] - vals[-1 - lookback_obs])


def trailing_return_pct(series: List[Dict[str, Any]], val_key: str, lookback_obs: int) -> Dict[str, Any]:
    vals = [float(r[val_key]) for r in (series or []) if isinstance(r.get(val_key), (int, float)) and float(r[val_key]) > 0]
    if len(vals) <= lookback_obs:
        return metric_obj(None, "insufficient_sample", unit="%")
    prev = vals[-1 - lookback_obs]
    if prev <= 0:
        return metric_obj(None, "zero_base", unit="%")
    return metric_obj((vals[-1] / prev - 1.0) * 100.0, unit="%")


def extract_spot(asset: str, macro: Dict[str, Any]) -> Dict[str, Any]:
    spot_block = (macro.get("spot") or {}).get(asset) or {}
    if spot_block.get("is_valid") and isinstance(spot_block.get("price_usd_oz"), (int, float)) and spot_block["price_usd_oz"] > 0:
        return metric_obj(
            float(spot_block["price_usd_oz"]),
            unit="USD/oz",
            source=spot_block.get("source", "gold-api.com"),
            as_of=spot_block.get("updated_at") or macro.get("as_of"),
        )
    mkt_key = "gold_futures" if asset == "XAU" else "silver_futures"
    mkt_block = (macro.get("market") or {}).get(mkt_key) or {}
    latest = mkt_block.get("latest") or {}
    close = latest.get("close")
    if isinstance(close, (int, float)) and close > 0:
        return metric_obj(
            float(close),
            unit="USD/oz",
            source=f"yfinance:{mkt_block.get('ticker', mkt_key)}",
            as_of=latest.get("date"),
        )
    return metric_obj(None, "missing_spot_and_futures", unit="USD/oz")


# ---------------------------------------------------------------------------
# 1. Strict PIT CFTC Disaggregated COT Engine (inspired by gold-cot-lab)
# ---------------------------------------------------------------------------

def _align_price_pit(price_series: List[Dict[str, Any]], published_dates: List[str]) -> List[Optional[float]]:
    """Align last close available ON OR BEFORE published_date (strict PIT; never report_date)."""
    pairs = sorted(
        (str(r["date"])[:10], float(r["close"]))
        for r in (price_series or [])
        if r.get("date") and isinstance(r.get("close"), (int, float)) and float(r["close"]) > 0
    )
    if not pairs:
        return [None] * len(published_dates)
    dates = [p[0] for p in pairs]
    closes = [p[1] for p in pairs]
    out: List[Optional[float]] = []
    for pub in published_dates:
        idx = bisect.bisect_right(dates, pub) - 1
        out.append(closes[idx] if idx >= 0 else None)
    return out


def compute_cot_metrics(cot_raw: Dict[str, Any], price_series: List[Dict[str, Any]]) -> Dict[str, Any]:
    rows = cot_raw.get("rows") or []
    if not rows:
        return {
            "is_valid": False,
            "invalid_reason": cot_raw.get("invalid_reason") or "empty_cot_rows",
            "market_code": cot_raw.get("market_code"),
            "pit_check": {"passed": False, "violations": 0, "reason": "empty_cot_rows"},
            "latest": {},
            "crowding_hard_warning": False,
        }

    ordered = sorted(rows, key=lambda r: str(r.get("report_date") or ""))
    pit_violations: List[str] = []
    nets: List[Optional[float]] = []
    mm_longs: List[Optional[float]] = []
    mm_shorts: List[Optional[float]] = []
    ois: List[Optional[float]] = []
    pub_dates: List[str] = []

    for r in ordered:
        rdate = str(r.get("report_date") or "")[:10]
        pdate = str(r.get("published_date") or (r.get("published_at") or "")[:10])[:10]
        if not rdate or not pdate or pdate <= rdate:
            pit_violations.append(f"report={rdate} published={pdate}")
        pub_dates.append(pdate)
        ml = r.get("mm_long")
        ms = r.get("mm_short")
        oi = r.get("open_interest")
        ml_v = float(ml) if isinstance(ml, (int, float)) and not isinstance(ml, bool) else None
        ms_v = float(ms) if isinstance(ms, (int, float)) and not isinstance(ms, bool) else None
        oi_v = float(oi) if isinstance(oi, (int, float)) and not isinstance(oi, bool) else None
        mm_longs.append(ml_v)
        mm_shorts.append(ms_v)
        ois.append(oi_v)
        nets.append((ml_v - ms_v) if (ml_v is not None and ms_v is not None) else None)

    last = ordered[-1]
    cur_net = nets[-1]
    cur_long = mm_longs[-1]
    cur_short = mm_shorts[-1]
    cur_oi = ois[-1]

    # Weekly delta decomposition: ΔNet = ΔLong - ΔShort
    if len(ordered) >= 2 and cur_net is not None and nets[-2] is not None:
        d_net = metric_obj(cur_net - nets[-2], unit="contracts")
        d_long = metric_obj(cur_long - mm_longs[-2], unit="contracts") if (cur_long is not None and mm_longs[-2] is not None) else metric_obj(None, "no_prev")
        d_short = metric_obj(cur_short - mm_shorts[-2], unit="contracts") if (cur_short is not None and mm_shorts[-2] is not None) else metric_obj(None, "no_prev")
    else:
        d_net = metric_obj(None, "no_prev", unit="contracts")
        d_long = metric_obj(None, "no_prev", unit="contracts")
        d_short = metric_obj(None, "no_prev", unit="contracts")

    # Weekly flow driver classification (inspired by gold-cot-lab)
    driver_zh = "未核實"
    if d_net["is_valid"] and d_long["is_valid"] and d_short["is_valid"]:
        dn, dl, ds = d_net["value"], d_long["value"], d_short["value"]
        if dn == 0:
            driver_zh = "淨倉持平"
        elif dn > 0:
            if dl > 0 and ds >= 0:
                driver_zh = "新增多頭驅動（New Longs）"
            elif dl <= 0 and ds < 0:
                driver_zh = "空頭回補驅動（Short Covering）"
            elif abs(dl) >= abs(ds):
                driver_zh = "多頭增倉為主＋空頭回補"
            else:
                driver_zh = "空頭回補為主＋多頭小幅增倉"
        else:
            if dl < 0 and ds <= 0:
                driver_zh = "多頭獲利了結（Long Liquidation）"
            elif dl >= 0 and ds > 0:
                driver_zh = "新增空頭打壓（Fresh Shorts）"
            elif abs(dl) >= abs(ds):
                driver_zh = "多頭減倉為主＋空頭加碼"
            else:
                driver_zh = "空頭加碼為主＋多頭小幅減倉"

    # Net % of Open Interest
    if cur_net is None:
        net_oi_pct = metric_obj(None, "missing_net", unit="%")
    elif cur_oi is None or cur_oi <= 0:
        net_oi_pct = metric_obj(None, "zero_oi", unit="%")
    else:
        net_oi_pct = metric_obj(cur_net / cur_oi * 100.0, unit="%")

    # Consecutive streak of weekly ΔNet direction
    streak = 0
    streak_dir = "flat"
    if len(nets) >= 2 and nets[-1] is not None and nets[-2] is not None and nets[-1] != nets[-2]:
        sign = 1 if (nets[-1] - nets[-2]) > 0 else -1
        streak_dir = "up" if sign > 0 else "down"
        for i in range(len(nets) - 1, 0, -1):
            if nets[i] is None or nets[i - 1] is None:
                break
            diff = nets[i] - nets[i - 1]
            if (diff > 0 and sign > 0) or (diff < 0 and sign < 0):
                streak += 1
            else:
                break

    def _trailing_pct_rank(window_rows: int) -> Dict[str, Any]:
        window = nets[max(0, len(nets) - window_rows):]
        valid = [v for v in window if v is not None]
        min_obs = max(2, math.ceil(window_rows * COT_MIN_COVERAGE))
        if cur_net is None or len(valid) < min_obs:
            return metric_obj(None, "insufficient_sample", unit="%", sample_size=len(valid), min_obs=min_obs)
        rank = 100.0 * sum(1 for v in valid if v <= cur_net) / len(valid)
        return metric_obj(rank, unit="%", sample_size=len(valid), min_obs=min_obs)

    def _trailing_cot_index(window_rows: int) -> Dict[str, Any]:
        window = nets[max(0, len(nets) - window_rows):]
        valid = [v for v in window if v is not None]
        min_obs = max(2, math.ceil(window_rows * COT_MIN_COVERAGE))
        if cur_net is None or len(valid) < min_obs:
            return metric_obj(None, "insufficient_sample", unit="idx", sample_size=len(valid), min_obs=min_obs)
        lo, hi = min(valid), max(valid)
        if hi == lo:
            return metric_obj(None, "flat_window", unit="idx", sample_size=len(valid), min_obs=min_obs)
        return metric_obj(100.0 * (cur_net - lo) / (hi - lo), unit="idx", sample_size=len(valid), min_obs=min_obs)

    pct_rank_3y = _trailing_pct_rank(3 * REPORTS_PER_YEAR)
    pct_rank_5y = _trailing_pct_rank(5 * REPORTS_PER_YEAR)
    cot_idx_26w = _trailing_cot_index(26)
    cot_idx_52w = _trailing_cot_index(52)

    # 4-Quadrant Price vs COT Divergence (aligned on published_date for strict PIT)
    pit_prices = _align_price_pit(price_series, pub_dates)
    divergence_zh = "unknown"
    divergence_valid = False
    divergence_reason: Optional[str] = "no_price"
    if len(pit_prices) >= 5 and pit_prices[-1] is not None and pit_prices[-5] is not None and d_net["is_valid"]:
        p_delta = pit_prices[-1] - pit_prices[-5]
        dn = d_net["value"]
        if dn == 0 or p_delta == 0:
            divergence_reason = "flat_change"
        else:
            divergence_valid = True
            divergence_reason = None
            if p_delta > 0 and dn > 0:
                divergence_zh = "趨勢與倉位一致（上漲增倉）"
            elif p_delta > 0 and dn < 0:
                divergence_zh = "價格與倉位背離（上漲減倉）"
            elif p_delta < 0 and dn < 0:
                divergence_zh = "趨勢與倉位一致（下跌減倉）"
            else:
                divergence_zh = "價格與倉位背離（下跌增倉）"

    # Crowding Hard Warning rule: 3Y >= 90% OR 5Y >= 90%
    r3 = pct_rank_3y["value"]
    r5 = pct_rank_5y["value"]
    crowding_hard_warning = bool(
        (r3 is not None and r3 >= COT_CROWDING_THRESHOLD_PCT)
        or (r5 is not None and r5 >= COT_CROWDING_THRESHOLD_PCT)
    )
    crowding_zone = "未核實"
    ref_rank = r3 if r3 is not None else r5
    if ref_rank is not None:
        if crowding_hard_warning:
            crowding_zone = "極端高位擁擠（≥90% 硬警告）"
        elif ref_rank >= 75.0:
            crowding_zone = "偏高擁擠區（75%–90%）"
        elif ref_rank <= 15.0:
            crowding_zone = "極端低位出清（≤15%）"
        elif ref_rank <= 30.0:
            crowding_zone = "偏低安全區（15%–30%）"
        else:
            crowding_zone = "中性區間（30%–75%）"

    # Producer/Merchant & Swap dealer net positions
    pm_l, pm_s = last.get("prod_merc_long"), last.get("prod_merc_short")
    sw_l, sw_s = last.get("swap_long"), last.get("swap_short")
    prod_merc_net = metric_obj(float(pm_l) - float(pm_s), unit="contracts") if (isinstance(pm_l, (int, float)) and isinstance(pm_s, (int, float))) else metric_obj(None, "missing_input", unit="contracts")
    swap_net = metric_obj(float(sw_l) - float(sw_s), unit="contracts") if (isinstance(sw_l, (int, float)) and isinstance(sw_s, (int, float))) else metric_obj(None, "missing_input", unit="contracts")

    return {
        "is_valid": cur_net is not None,
        "invalid_reason": None if cur_net is not None else "missing_latest_mm_positions",
        "market_code": cot_raw.get("market_code"),
        "contract_size_oz": cot_raw.get("contract_size_oz"),
        "report_date_tuesday": last.get("report_date"),
        "published_at_friday": last.get("published_at"),
        "published_date": pub_dates[-1] if pub_dates else None,
        "pit_check": {
            "passed": len(pit_violations) == 0,
            "violations": len(pit_violations),
            "samples": pit_violations[:5],
        },
        "row_count": len(ordered),
        "latest": {
            "open_interest": metric_obj(cur_oi, "missing_oi", unit="contracts"),
            "mm_long": metric_obj(cur_long, "missing_mm_long", unit="contracts"),
            "mm_short": metric_obj(cur_short, "missing_mm_short", unit="contracts"),
            "mm_net": metric_obj(cur_net, "missing_mm_net", unit="contracts"),
            "d_net": d_net,
            "d_long": d_long,
            "d_short": d_short,
            "weekly_driver_zh": driver_zh,
            "net_oi_pct": net_oi_pct,
            "net_streak_weeks": streak,
            "net_streak_dir": streak_dir,
            "prod_merc_net": prod_merc_net,
            "swap_net": swap_net,
            "conc_gross_le4_short_pct": metric_obj(last.get("conc_gross_le4_short_pct"), "missing_input", unit="%"),
            "conc_gross_le8_short_pct": metric_obj(last.get("conc_gross_le8_short_pct"), "missing_input", unit="%"),
        },
        "percentiles": {
            "pct_rank_3y": pct_rank_3y,
            "pct_rank_5y": pct_rank_5y,
            "cot_index_26w": cot_idx_26w,
            "cot_index_52w": cot_idx_52w,
        },
        "divergence": {
            "label_zh": divergence_zh,
            "is_valid": divergence_valid,
            "invalid_reason": divergence_reason,
            "pit_aligned_price": pit_prices[-1] if pit_prices else None,
        },
        "crowding_zone_zh": crowding_zone,
        "crowding_hard_warning": crowding_hard_warning,
        "crowding_threshold_pct": COT_CROWDING_THRESHOLD_PCT,
    }


# ---------------------------------------------------------------------------
# 2. Strict Same-Day SGE–COMEX–USD/CNY Spread Engine (inspired by market-terminal)
# ---------------------------------------------------------------------------

def compute_sge_same_day_spread(
    asset: str,
    sge_block: Dict[str, Any],
    comex_series: List[Dict[str, Any]],
    usdcny_series: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Pair SGE daily price, COMEX close, and USD/CNY close strictly on the exact same date."""
    sge_rows = sge_block.get("series") or []
    vat = float(sge_block.get("vat_rate") if sge_block.get("vat_rate") is not None else (0.0 if asset == "XAU" else 0.13))
    comex_map = series_to_map(comex_series, "close")
    fx_map = series_to_map(usdcny_series, "close")

    base_missing = {
        "symbol": sge_block.get("symbol") or ("Au99.99" if asset == "XAU" else "Ag(T+D)"),
        "vat_rate": vat,
        "pairing_rule": "exact_same_day_sge_comex_usdcny",
        "is_valid": False,
        "paired_days": 0,
        "latest": {
            "date": None,
            "sge_cny": None,
            "usdcny": None,
            "comex_usd_oz": None,
            "sge_usd_oz_raw": None,
            "sge_usd_oz_ex_vat": None,
            "spread_usd_raw": metric_obj(None, "unpaired_same_day_fx", unit="USD/oz"),
            "spread_pct_raw": metric_obj(None, "unpaired_same_day_fx", unit="%"),
            "spread_usd_ex_vat": metric_obj(None, "unpaired_same_day_fx", unit="USD/oz"),
            "spread_pct_ex_vat": metric_obj(None, "unpaired_same_day_fx", unit="%"),
        },
        "avg_20d_spread_usd_ex_vat": metric_obj(None, "unpaired_same_day_fx", unit="USD/oz"),
        "avg_20d_spread_pct_ex_vat": metric_obj(None, "unpaired_same_day_fx", unit="%"),
    }

    if not sge_rows:
        return {**base_missing, "invalid_reason": sge_block.get("invalid_reason") or "missing_sge_series"}
    if not comex_map:
        return {**base_missing, "invalid_reason": "missing_comex_series"}
    if not fx_map:
        return {**base_missing, "invalid_reason": "missing_usdcny_series"}

    paired: List[Dict[str, Any]] = []
    for row in sorted(sge_rows, key=lambda r: str(r.get("date") or "")):
        d = str(row.get("date") or "")[:10]
        cny = row.get("price")
        comex = comex_map.get(d)
        fx = fx_map.get(d)
        if not isinstance(cny, (int, float)) or cny <= 0 or comex is None or comex <= 0 or fx is None or fx <= 0:
            continue
        if asset == "XAU":
            # Au99.99 is CNY per gram, 0% VAT
            sge_raw = float(cny) * GRAMS_PER_TROY_OZ / fx
        else:
            # Ag(T+D) is CNY per kg, 13% China VAT
            sge_raw = float(cny) / fx / TROY_OZ_PER_KG
        sge_ex_vat = sge_raw / (1.0 + vat)
        paired.append({
            "date": d,
            "sge_cny": round(float(cny), 4),
            "usdcny": round(fx, 4),
            "comex_usd_oz": round(comex, 4),
            "sge_usd_oz_raw": round(sge_raw, 4),
            "sge_usd_oz_ex_vat": round(sge_ex_vat, 4),
            "spread_usd_raw": round(sge_raw - comex, 4),
            "spread_pct_raw": round((sge_raw / comex - 1.0) * 100.0, 4),
            "spread_usd_ex_vat": round(sge_ex_vat - comex, 4),
            "spread_pct_ex_vat": round((sge_ex_vat / comex - 1.0) * 100.0, 4),
        })

    if not paired:
        return {**base_missing, "invalid_reason": "unpaired_same_day_fx"}

    last = paired[-1]
    tail20 = paired[-20:]
    avg20_usd = metric_obj(sum(r["spread_usd_ex_vat"] for r in tail20) / len(tail20), unit="USD/oz", sample_size=len(tail20)) if len(tail20) >= 5 else metric_obj(None, "insufficient_sample", unit="USD/oz", sample_size=len(tail20))
    avg20_pct = metric_obj(sum(r["spread_pct_ex_vat"] for r in tail20) / len(tail20), unit="%", sample_size=len(tail20)) if len(tail20) >= 5 else metric_obj(None, "insufficient_sample", unit="%", sample_size=len(tail20))

    return {
        "symbol": base_missing["symbol"],
        "vat_rate": vat,
        "pairing_rule": "exact_same_day_sge_comex_usdcny",
        "is_valid": True,
        "invalid_reason": None,
        "paired_days": len(paired),
        "latest": {
            "date": last["date"],
            "sge_cny": last["sge_cny"],
            "usdcny": last["usdcny"],
            "comex_usd_oz": last["comex_usd_oz"],
            "sge_usd_oz_raw": last["sge_usd_oz_raw"],
            "sge_usd_oz_ex_vat": last["sge_usd_oz_ex_vat"],
            "spread_usd_raw": metric_obj(last["spread_usd_raw"], unit="USD/oz"),
            "spread_pct_raw": metric_obj(last["spread_pct_raw"], unit="%"),
            "spread_usd_ex_vat": metric_obj(last["spread_usd_ex_vat"], unit="USD/oz"),
            "spread_pct_ex_vat": metric_obj(last["spread_pct_ex_vat"], unit="%"),
        },
        "avg_20d_spread_usd_ex_vat": avg20_usd,
        "avg_20d_spread_pct_ex_vat": avg20_pct,
        "recent_series": tail20,
    }


# ---------------------------------------------------------------------------
# 3. Post-2022 Dual-Regime Auto-Detection (WGC GRAM + Chinese 3-Pillar)
# ---------------------------------------------------------------------------

def detect_dual_regime(
    macro: Dict[str, Any],
    sge_spread: Dict[str, Any],
    etf_flow_60d_tonnes: Dict[str, Any],
    cb_tonnes_ttm: Optional[float],
) -> Dict[str, Any]:
    gold_series = ((macro.get("market") or {}).get("gold_futures") or {}).get("series") or []
    tips_series = ((macro.get("fred") or {}).get("DFII10") or {}).get("series") or []
    dxy_series = ((macro.get("market") or {}).get("dxy") or {}).get("series") or []

    gold_map = series_to_map(gold_series, "close")
    tips_map = series_to_map(tips_series, "value")
    dxy_map = series_to_map(dxy_series, "close")

    def _aligned_corr(m1: Dict[str, float], m2: Dict[str, float], win: int) -> Dict[str, Any]:
        common = sorted(set(m1.keys()) & set(m2.keys()))
        sub = common[-win:]
        xs = [m1[d] for d in sub]
        ys = [m2[d] for d in sub]
        r, reason = pearson_corr(xs, ys)
        return metric_obj(r, reason, sample_size=len(sub))

    corr_60d_tips = _aligned_corr(gold_map, tips_map, 60)
    corr_120d_tips = _aligned_corr(gold_map, tips_map, 120)
    corr_60d_dxy = _aligned_corr(gold_map, dxy_map, 60)
    corr_120d_dxy = _aligned_corr(gold_map, dxy_map, 120)

    c_tips = corr_60d_tips["value"]
    sge_usd = ((sge_spread.get("latest") or {}).get("spread_usd_ex_vat") or {}).get("value")
    sge_pct = ((sge_spread.get("latest") or {}).get("spread_pct_ex_vat") or {}).get("value")
    gld_flow = etf_flow_60d_tonnes.get("value")

    sovereign_floor_active = bool(
        (cb_tonnes_ttm is not None and cb_tonnes_ttm >= 800.0)
        or (sge_usd is not None and sge_usd >= 10.0)
        or (sge_pct is not None and sge_pct >= 0.40)
    )
    tips_decoupled = bool(c_tips is not None and c_tips > -0.15)
    western_rate_bound = bool(c_tips is not None and c_tips <= -0.35)

    if tips_decoupled and sovereign_floor_active:
        regime_code = "SOVEREIGN_PHYSICAL_DOMINANT"
        regime_zh = "主權央行／上海實物定價主導（後 2022 脫鉤機制）"
        summary_zh = "金價與 10Y TIPS 實質利率負相關明顯鈍化／脫鉤，主權央行購金或上海實物溢價提供剛性買盤底線。"
    elif western_rate_bound and not (sge_usd is not None and sge_usd >= 15.0):
        regime_code = "WESTERN_FINANCIAL_DOMINANT"
        regime_zh = "西方金融定價主導（TIPS / DXY / ETF 傳統框架）"
        summary_zh = "金價與 10Y TIPS 實質利率維持強負相關，邊際定價權回到聯準會實質利率、美元與歐美 ETF 申贖。"
    elif c_tips is None and sovereign_floor_active:
        regime_code = "SOVEREIGN_PHYSICAL_DOMINANT"
        regime_zh = "主權央行／上海實物定價主導（相關性樣本不足，實物端主導）"
        summary_zh = "TIPS 滾動相關性樣本不足，但央行購金與上海實物溢價強勢支撐實物定價邏輯。"
    else:
        regime_code = "HYBRID_TRANSITION"
        regime_zh = "雙機制過渡／東西方拉鋸（金融與實物雙輪驅動）"
        summary_zh = "西方實質利率／美元與主權央行／亞洲實物需求同時作用，須並重兩套定價信號。"

    return {
        "regime_code": regime_code,
        "regime_zh": regime_zh,
        "summary_zh": summary_zh,
        "signals": {
            "corr_60d_gold_tips10y": corr_60d_tips,
            "corr_120d_gold_tips10y": corr_120d_tips,
            "corr_60d_gold_dxy": corr_60d_dxy,
            "corr_120d_gold_dxy": corr_120d_dxy,
            "tips_decoupled": tips_decoupled,
            "sovereign_floor_active": sovereign_floor_active,
            "central_bank_net_purchases_tonnes_ttm": cb_tonnes_ttm,
            "gld_flow_60d_tonnes": gld_flow,
        },
        "wgc_gram_4factors": {
            "economic_expansion": "追蹤全球名義增長、銅金比與亞洲珠寶／光伏工業實物消費動能",
            "risk_and_uncertainty": "追蹤 VIX、高收益債利差（HY OAS）與主權財政／地緣風險溢價",
            "opportunity_cost": "追蹤 10Y TIPS 實質利率（DFII10）、美元指數（DXY）與聯邦基金利率路徑",
            "momentum": "追蹤 CFTC Managed Money 倉位動能、GLD/SLV 噸位流向與技術均線動量",
        },
        "chinese_three_pillars": {
            "monetary_credit_hedge": "貨幣屬性（主權信用對沖、去美元化、全球 M2 與央行儲備多元化）",
            "financial_real_rate": "金融屬性（10Y TIPS 實質利率機會成本、DXY 與西方 ETF 資金流）",
            "commodity_physical_sd": "商品屬性（實物供需缺口、COMEX/SGE 庫存價差、白銀光伏與 AI 工業剛需、AISC 成本底線）",
        },
    }


# ---------------------------------------------------------------------------
# 4. Physical Microstructure & Cross-Asset / AISC Engines
# ---------------------------------------------------------------------------

def compute_physical_metrics(
    asset: str,
    physical_raw: Dict[str, Any],
    cot_metrics: Dict[str, Any],
    macro: Dict[str, Any],
) -> Dict[str, Any]:
    comex_raw = physical_raw.get("comex_inventory") or {}
    etf_raw = physical_raw.get("etf_holdings") or {}
    sge_raw = physical_raw.get("sge") or {}
    struct_wrap = physical_raw.get("structural_cache") or {}
    struct_data = struct_wrap.get("data") or {}

    reg_oz = comex_raw.get("registered_oz") if comex_raw.get("is_valid") else None
    elig_oz = comex_raw.get("eligible_oz") if comex_raw.get("is_valid") else None
    tot_oz = comex_raw.get("total_oz") if comex_raw.get("is_valid") else None

    if isinstance(reg_oz, (int, float)) and isinstance(tot_oz, (int, float)) and tot_oz > 0:
        reg_share = metric_obj(reg_oz / tot_oz * 100.0, unit="%")
    else:
        reg_share = metric_obj(None, "missing_comex_inventory", unit="%")

    oi_val = ((cot_metrics.get("latest") or {}).get("open_interest") or {}).get("value")
    contract_size = 100.0 if asset == "XAU" else 5000.0
    if oi_val is None:
        paper_phys = metric_obj(None, "missing_open_interest", unit="x")
    elif reg_oz is None or reg_oz <= 0:
        paper_phys = metric_obj(None, "zero_or_missing_registered", unit="x")
    else:
        paper_phys = metric_obj((oi_val * contract_size) / reg_oz, unit="x")

    etf_series = etf_raw.get("series") or []
    etf_latest = metric_obj(etf_raw.get("latest_tonnes"), etf_raw.get("invalid_reason") or "missing_etf_tonnes", unit="tonnes")
    etf_flow_30d = trailing_change(etf_series, "tonnes", 20)
    etf_flow_60d = trailing_change(etf_series, "tonnes", 40)

    comex_price_series = ((macro.get("market") or {}).get("gold_futures" if asset == "XAU" else "silver_futures") or {}).get("series") or []
    usdcny_series = ((macro.get("market") or {}).get("usdcny") or {}).get("series") or []
    sge_spread = compute_sge_same_day_spread(asset, sge_raw, comex_price_series, usdcny_series)

    # Check structural cache staleness
    cache_updated = struct_wrap.get("cache_updated_at")
    stale_limit = int(struct_wrap.get("staleness_days_limit") or 180)
    cache_stale = False
    if cache_updated:
        try:
            as_of_d = dt.date.fromisoformat(str(macro.get("as_of") or dt.date.today().isoformat())[:10])
            upd_d = dt.date.fromisoformat(str(cache_updated)[:10])
            cache_stale = (as_of_d - upd_d).days > stale_limit
        except ValueError:
            cache_stale = False

    return {
        "comex": {
            "is_valid": bool(comex_raw.get("is_valid")),
            "invalid_reason": comex_raw.get("invalid_reason"),
            "report_date": comex_raw.get("report_date"),
            "registered_oz": metric_obj(reg_oz, comex_raw.get("invalid_reason") or "missing_input", unit="troy_oz"),
            "eligible_oz": metric_obj(elig_oz, comex_raw.get("invalid_reason") or "missing_input", unit="troy_oz"),
            "total_oz": metric_obj(tot_oz, comex_raw.get("invalid_reason") or "missing_input", unit="troy_oz"),
            "registered_share_pct": reg_share,
            "paper_to_physical_ratio": paper_phys,
            "reconciled": comex_raw.get("reconciled"),
        },
        "etf_holdings": {
            "ticker": etf_raw.get("ticker") or ("GLD" if asset == "XAU" else "SLV"),
            "as_of": etf_raw.get("as_of"),
            "latest_tonnes": etf_latest,
            "flow_30d_tonnes": etf_flow_30d,
            "flow_60d_tonnes": etf_flow_60d,
        },
        "sge_spread": sge_spread,
        "structural": {
            "cache_updated_at": cache_updated,
            "is_stale": cache_stale,
            "data": struct_data,
        },
    }


def compute_cross_asset_and_aisc(
    asset: str,
    spot_obj: Dict[str, Any],
    macro: Dict[str, Any],
    structural_data: Dict[str, Any],
) -> Dict[str, Any]:
    mkt = macro.get("market") or {}
    xau_spot = extract_spot("XAU", macro)
    xag_spot = extract_spot("XAG", macro)

    # Gold/Silver Ratio (GSR) + 3Y/5Y trailing percentile
    gold_map = series_to_map((mkt.get("gold_futures") or {}).get("series") or [], "close")
    silver_map = series_to_map((mkt.get("silver_futures") or {}).get("series") or [], "close")
    common_gs = sorted(set(gold_map.keys()) & set(silver_map.keys()))
    gsr_hist = [gold_map[d] / silver_map[d] for d in common_gs if silver_map[d] > 0]

    if xau_spot["is_valid"] and xag_spot["is_valid"] and xag_spot["value"] > 0:
        cur_gsr_val = xau_spot["value"] / xag_spot["value"]
        gsr_current = metric_obj(cur_gsr_val, unit="ratio")
    elif gsr_hist:
        cur_gsr_val = gsr_hist[-1]
        gsr_current = metric_obj(cur_gsr_val, unit="ratio")
    else:
        cur_gsr_val = None
        gsr_current = metric_obj(None, "missing_gold_or_silver_price", unit="ratio")

    if cur_gsr_val is not None and len(gsr_hist) >= 60:
        tail3y = gsr_hist[-756:]
        gsr_pct_3y = metric_obj(100.0 * sum(1 for v in tail3y if v <= cur_gsr_val) / len(tail3y), unit="%", sample_size=len(tail3y))
        mean_g = statistics.mean(tail3y)
        std_g = statistics.stdev(tail3y) if len(tail3y) >= 2 else 0.0
        gsr_z = metric_obj((cur_gsr_val - mean_g) / std_g, unit="z") if std_g > 1e-9 else metric_obj(None, "flat_window", unit="z")
        gsr_mean_3y = metric_obj(mean_g, unit="ratio")
    else:
        gsr_pct_3y = metric_obj(None, "insufficient_sample", unit="%")
        gsr_z = metric_obj(None, "insufficient_sample", unit="z")
        gsr_mean_3y = metric_obj(None, "insufficient_sample", unit="ratio")

    gsr_regime_zh = "未核實"
    if cur_gsr_val is not None:
        if cur_gsr_val >= 85.0:
            gsr_regime_zh = "高位極值區（GSR ≥ 85：白銀相對黃金歷史折價，須排查衰退陷阱）"
        elif cur_gsr_val >= 75.0:
            gsr_regime_zh = "偏高區間（GSR 75–85：白銀具均值回歸空間）"
        elif cur_gsr_val >= 60.0:
            gsr_regime_zh = "長期均衡區間（GSR 60–75）"
        else:
            gsr_regime_zh = "低位偏緊區（GSR < 60：白銀相對黃金已充分反映彈性）"

    def _ratio(num: Optional[float], mkt_key: str) -> Dict[str, Any]:
        den = ((mkt.get(mkt_key) or {}).get("latest") or {}).get("close")
        if num is None or not isinstance(den, (int, float)) or den <= 0:
            return metric_obj(None, f"missing_{mkt_key}", unit="ratio")
        return metric_obj(num / float(den), unit="ratio")

    spot_val = spot_obj["value"]
    gold_copper = _ratio(xau_spot["value"], "copper_futures")
    gold_oil = _ratio(xau_spot["value"], "wti_crude")
    gold_spx = _ratio(xau_spot["value"], "spx")
    silver_copper = _ratio(xag_spot["value"], "copper_futures")

    # AISC cost floor
    if asset == "XAU":
        aisc_med = structural_data.get("aisc_global_median_usd_oz")
        aisc_p90 = structural_data.get("aisc_global_p90_usd_oz")
        byproduct_note = "全球金礦以原生金為主，AISC P90 構成較硬的中長期成本底線。"
    else:
        aisc_med = structural_data.get("primary_silver_aisc_median_usd_oz")
        aisc_p90 = structural_data.get("primary_silver_aisc_p90_usd_oz")
        by_share = structural_data.get("byproduct_mine_supply_share_pct")
        byproduct_note = f"全球約 {by_share or 70}% 白銀為銅／鉛／鋅／金礦伴生產出，原生銀礦 AISC 屬於較軟成本參考底線。"

    if spot_val is not None and isinstance(aisc_med, (int, float)) and aisc_med > 0:
        price_to_med = metric_obj(spot_val / float(aisc_med), unit="x")
    else:
        price_to_med = metric_obj(None, "missing_aisc_median", unit="x")

    if spot_val is not None and isinstance(aisc_p90, (int, float)) and aisc_p90 > 0:
        price_to_p90 = metric_obj(spot_val / float(aisc_p90), unit="x")
        buffer_p90_pct = metric_obj((spot_val / float(aisc_p90) - 1.0) * 100.0, unit="%")
    else:
        price_to_p90 = metric_obj(None, "missing_aisc_p90", unit="x")
        buffer_p90_pct = metric_obj(None, "missing_aisc_p90", unit="%")

    return {
        "gsr": {
            "current": gsr_current,
            "mean_3y": gsr_mean_3y,
            "pct_rank_3y": gsr_pct_3y,
            "z_score_3y": gsr_z,
            "regime_zh": gsr_regime_zh,
        },
        "ratios": {
            "gold_to_copper": gold_copper,
            "gold_to_wti": gold_oil,
            "gold_to_spx": gold_spx,
            "silver_to_copper": silver_copper,
        },
        "aisc": {
            "median_usd_oz": metric_obj(aisc_med, "missing_aisc_median", unit="USD/oz"),
            "p90_usd_oz": metric_obj(aisc_p90, "missing_aisc_p90", unit="USD/oz"),
            "price_to_median": price_to_med,
            "price_to_p90": price_to_p90,
            "buffer_above_p90_pct": buffer_p90_pct,
            "note_zh": byproduct_note,
            "source": structural_data.get("aisc_source"),
        },
    }


# ---------------------------------------------------------------------------
# 5. Five-Pillar 100-Point Macro & Structural Tailwind Scoring Engine
# ---------------------------------------------------------------------------

def _avg_scores(scores: List[Tuple[str, float]]) -> Tuple[Optional[float], List[str]]:
    if not scores:
        return None, []
    return round(sum(s for _, s in scores) / len(scores), 2), [k for k, _ in scores]


def score_single_asset(
    asset: str,
    macro: Dict[str, Any],
    cot_raw: Dict[str, Any],
    physical_raw: Dict[str, Any],
) -> Dict[str, Any]:
    asset = asset.upper()
    if asset not in ("XAU", "XAG"):
        raise ValueError(f"Unsupported asset: {asset}")

    spot = extract_spot(asset, macro)
    mkt = macro.get("market") or {}
    fred = macro.get("fred") or {}
    price_series = (mkt.get("gold_futures" if asset == "XAU" else "silver_futures") or {}).get("series") or []

    # Macro snapshot indicators
    tips_latest = ((fred.get("DFII10") or {}).get("latest") or {}).get("value")
    tips_chg_60d = trailing_change((fred.get("DFII10") or {}).get("series") or [], "value", 40)
    dxy_latest = ((mkt.get("dxy") or {}).get("latest") or {}).get("close")
    dxy_ret_60d = trailing_return_pct((mkt.get("dxy") or {}).get("series") or [], "close", 40)
    vix_latest = ((mkt.get("vix") or {}).get("latest") or {}).get("close")
    hy_oas_latest = ((fred.get("BAMLH0A0HYM2") or {}).get("latest") or {}).get("value")
    breakeven_latest = ((fred.get("T10YIE") or {}).get("latest") or {}).get("value")
    dff_latest = ((fred.get("DFF") or {}).get("latest") or {}).get("value")
    vol_60d = realized_annual_vol_pct(price_series, "close", 60)
    ret_60d = trailing_return_pct(price_series, "close", 40)
    ret_252d = trailing_return_pct(price_series, "close", 250)

    # COT, Physical, Dual-Regime, Cross-Asset
    cot = compute_cot_metrics(cot_raw, price_series)
    physical = compute_physical_metrics(asset, physical_raw, cot, macro)
    struct_data = (physical.get("structural") or {}).get("data") or {}
    cb_tonnes = struct_data.get("central_bank_net_purchases_tonnes_ttm") if asset == "XAU" else None
    dual_regime = detect_dual_regime(
        macro,
        physical["sge_spread"],
        physical["etf_holdings"]["flow_60d_tonnes"],
        cb_tonnes,
    )
    cross_asset = compute_cross_asset_and_aisc(asset, spot, macro, struct_data)

    hard_warnings: List[Dict[str, Any]] = []
    data_warnings: List[str] = []

    if not cot["pit_check"]["passed"]:
        data_warnings.append(f"CFTC PIT date check failed ({cot['pit_check']['violations']} violation(s))")
    if (physical["structural"] or {}).get("is_stale"):
        data_warnings.append("structural_cache.json exceeds staleness_days_limit; refresh quarterly WGC/Silver Institute data")
    if not physical["sge_spread"]["is_valid"]:
        data_warnings.append(f"SGE same-day spread unavailable: {physical['sge_spread']['invalid_reason']}")

    # ---------------- Pillar 1: Macro Opportunity Cost ----------------
    p1_subs: List[Tuple[str, float]] = []
    if isinstance(tips_latest, (int, float)):
        if asset == "XAU" and dual_regime["regime_code"] == "SOVEREIGN_PHYSICAL_DOMINANT":
            # Post-2022 sovereign regime dampens TIPS headwind penalty (floor 45 instead of 10)
            s_tips = linear_score(float(tips_latest), 3.0, -0.5, 45.0, 95.0)
        else:
            s_tips = linear_score(float(tips_latest), 2.8, -0.5, 10.0, 95.0)
        p1_subs.append(("tips_10y_level", s_tips))
    if tips_chg_60d["is_valid"]:
        # Falling real yield = tailwind
        p1_subs.append(("tips_10y_60d_delta", linear_score(tips_chg_60d["value"], 0.60, -0.60, 15.0, 92.0)))
    if isinstance(dxy_latest, (int, float)):
        p1_subs.append(("dxy_level", linear_score(float(dxy_latest), 112.0, 92.0, 15.0, 90.0)))
    if dxy_ret_60d["is_valid"]:
        p1_subs.append(("dxy_60d_ret", linear_score(dxy_ret_60d["value"], 6.0, -6.0, 15.0, 90.0)))
    if isinstance(vix_latest, (int, float)):
        # For Gold, elevated risk/VIX is mild tailwind; for Silver, extreme VIX (>32) hurts industrial demand
        if asset == "XAU":
            p1_subs.append(("vix_risk_bid", linear_score(float(vix_latest), 12.0, 32.0, 45.0, 88.0)))
        else:
            s_vix = linear_score(float(vix_latest), 12.0, 22.0, 55.0, 75.0) if vix_latest <= 22.0 else linear_score(float(vix_latest), 22.0, 40.0, 75.0, 25.0)
            p1_subs.append(("vix_industrial_risk", s_vix))
    p1_score, p1_used = _avg_scores(p1_subs)

    # ---------------- Pillar 2: Sovereign / Industrial Structural S&D ----------------
    p2_subs: List[Tuple[str, float]] = []
    if asset == "XAU":
        if isinstance(cb_tonnes, (int, float)):
            # Pre-2022 avg ~473t, post-2022 structural regime >=1,000t
            p2_subs.append(("central_bank_ttm_tonnes", linear_score(float(cb_tonnes), 300.0, 1100.0, 25.0, 96.0)))
        cb_3y = struct_data.get("central_bank_3y_avg_tonnes")
        if isinstance(cb_3y, (int, float)):
            p2_subs.append(("central_bank_3y_avg", linear_score(float(cb_3y), 350.0, 1050.0, 30.0, 94.0)))
        if dual_regime["regime_code"] == "SOVEREIGN_PHYSICAL_DOMINANT":
            p2_subs.append(("sovereign_regime_confirmation", 88.0))
        elif dual_regime["regime_code"] == "HYBRID_TRANSITION":
            p2_subs.append(("sovereign_regime_confirmation", 65.0))
        else:
            p2_subs.append(("sovereign_regime_confirmation", 48.0))
    else:
        # Silver: Silver Institute structural deficit + industrial/PV share + copper momentum
        bal = struct_data.get("supply_demand_balance_moz")
        if isinstance(bal, (int, float)):
            # Deeper deficit (negative Moz) = stronger structural tailwind
            p2_subs.append(("silver_balance_moz", linear_score(float(bal), 50.0, -220.0, 20.0, 95.0)))
        ind_share = struct_data.get("industrial_demand_share_pct")
        if isinstance(ind_share, (int, float)):
            p2_subs.append(("industrial_share_pct", linear_score(float(ind_share), 45.0, 62.0, 40.0, 90.0)))
        def_yrs = struct_data.get("consecutive_deficit_years")
        if isinstance(def_yrs, (int, float)):
            p2_subs.append(("consecutive_deficit_years", linear_score(float(def_yrs), 0.0, 6.0, 30.0, 92.0)))
        cu_ret = trailing_return_pct((mkt.get("copper_futures") or {}).get("series") or [], "close", 40)
        if cu_ret["is_valid"]:
            p2_subs.append(("copper_60d_industrial_pulse", linear_score(cu_ret["value"], -12.0, 15.0, 20.0, 90.0)))
    p2_score, p2_used = _avg_scores(p2_subs)

    # ---------------- Pillar 3: COT Positioning & Crowding (Hard Cap <=35 at >=90%) ----------------
    p3_subs: List[Tuple[str, float]] = []
    r3 = cot["percentiles"]["pct_rank_3y"]["value"] if cot["is_valid"] else None
    r5 = cot["percentiles"]["pct_rank_5y"]["value"] if cot["is_valid"] else None
    ref_rank = r3 if r3 is not None else r5
    if ref_rank is not None:
        # Contrarian crowding lens: low-to-moderate rank (25-65%) is healthy runway; >=90% is dangerous crowding
        if ref_rank <= 50.0:
            s_rank = linear_score(ref_rank, 5.0, 50.0, 88.0, 72.0)
        else:
            s_rank = linear_score(ref_rank, 50.0, 95.0, 72.0, 20.0)
        p3_subs.append(("cot_pct_rank", s_rank))
    if cot["is_valid"] and cot["latest"]["d_long"]["is_valid"] and cot["latest"]["d_short"]["is_valid"]:
        dl = cot["latest"]["d_long"]["value"]
        ds = cot["latest"]["d_short"]["value"]
        # Healthy trend: fresh longs without extreme short squeeze exhaustion
        if dl > 0 and ds <= 0:
            p3_subs.append(("cot_flow_quality", 74.0))
        elif dl > 0 and ds > 0:
            p3_subs.append(("cot_flow_quality", 62.0))
        elif dl < 0 and ds < 0:
            p3_subs.append(("cot_flow_quality", 54.0))
        else:
            p3_subs.append(("cot_flow_quality", 42.0))
    if cot["is_valid"] and cot["latest"]["net_oi_pct"]["is_valid"]:
        noi = cot["latest"]["net_oi_pct"]["value"]
        p3_subs.append(("cot_net_oi_pct", linear_score(noi, 45.0, 5.0, 25.0, 85.0)))

    p3_uncapped, p3_used = _avg_scores(p3_subs)
    p3_score = p3_uncapped
    p3_capped = False
    if cot.get("crowding_hard_warning"):
        hard_warnings.append({
            "code": "COT_CROWDING_GE_90",
            "severity": "HARD_WARNING",
            "pillar": "cot_positioning",
            "cap_value": COT_CROWDING_SCORE_CAP,
            "pct_rank_3y": r3,
            "pct_rank_5y": r5,
            "reason_zh": (
                f"CFTC Managed Money 淨倉分位觸及極端擁擠紅線（3Y={r3}% / 5Y={r5}% ≥ 90%），"
                f"自動觸發擁擠硬警告並將 COT 倉位支柱得分上限鎖定於 ≤ {COT_CROWDING_SCORE_CAP:.0f} 分。"
            ),
        })
        if p3_score is None or p3_score > COT_CROWDING_SCORE_CAP:
            p3_score = COT_CROWDING_SCORE_CAP
            p3_capped = True

    # ---------------- Pillar 4: Physical Microstructure ----------------
    p4_subs: List[Tuple[str, float]] = []
    sge_pct = ((physical["sge_spread"].get("latest") or {}).get("spread_pct_ex_vat") or {}).get("value")
    if sge_pct is not None:
        # Positive ex-VAT Shanghai premium = physical pull from East
        p4_subs.append(("sge_ex_vat_spread_pct", linear_score(sge_pct, -1.5, 2.0, 20.0, 92.0)))
    etf_f60 = physical["etf_holdings"]["flow_60d_tonnes"]["value"]
    if etf_f60 is not None:
        hi_flow = 45.0 if asset == "XAU" else 600.0
        p4_subs.append(("etf_60d_tonnes_flow", linear_score(etf_f60, -hi_flow, hi_flow, 22.0, 90.0)))
    pp_ratio = physical["comex"]["paper_to_physical_ratio"]["value"]
    if pp_ratio is not None:
        # Higher paper/registered ratio = tighter physical deliverable backing (higher squeeze convexity)
        hi_pp = 8.0 if asset == "XAU" else 12.0
        p4_subs.append(("comex_paper_to_physical", linear_score(pp_ratio, 1.0, hi_pp, 42.0, 88.0)))
    reg_share_v = physical["comex"]["registered_share_pct"]["value"]
    if reg_share_v is not None:
        # Low registered share = tight immediately deliverable pool
        p4_subs.append(("comex_registered_tightness", linear_score(reg_share_v, 65.0, 15.0, 40.0, 86.0)))
    p4_score, p4_used = _avg_scores(p4_subs)

    # ---------------- Pillar 5: Cross-Asset Ratios & AISC Cost Floor ----------------
    p5_subs: List[Tuple[str, float]] = []
    gsr_val = cross_asset["gsr"]["current"]["value"]
    if gsr_val is not None:
        if asset == "XAG":
            # Higher GSR = silver historically cheaper vs gold (mean-reversion tailwind)
            p5_subs.append(("gsr_relative_value", linear_score(gsr_val, 55.0, 92.0, 25.0, 92.0)))
        else:
            # Moderate GSR supportive; extreme high GSR indicates macro stress bid for gold
            p5_subs.append(("gsr_macro_stress", linear_score(gsr_val, 55.0, 90.0, 50.0, 80.0)))
    p_p90 = cross_asset["aisc"]["price_to_p90"]["value"]
    if p_p90 is not None:
        # Closer to P90 cost floor (1.0x-1.2x) = stronger downside margin of safety; >2.0x = extended above cost curve
        p5_subs.append(("aisc_p90_cost_floor", linear_score(p_p90, 2.2, 1.05, 32.0, 92.0)))
    p5_score, p5_used = _avg_scores(p5_subs)

    # ---------------- Weighted Composite with Missing-Pillar Re-normalization ----------------
    base_weights = PILLAR_WEIGHTS[asset]
    raw_pillars = {
        "macro_opportunity_cost": {"score": p1_score, "submetrics_used": p1_used, "capped": False, "uncapped_score": p1_score},
        "sovereign_industrial_sd": {"score": p2_score, "submetrics_used": p2_used, "capped": False, "uncapped_score": p2_score},
        "cot_positioning": {"score": p3_score, "submetrics_used": p3_used, "capped": p3_capped, "uncapped_score": p3_uncapped},
        "physical_microstructure": {"score": p4_score, "submetrics_used": p4_used, "capped": False, "uncapped_score": p4_score},
        "cross_asset_aisc": {"score": p5_score, "submetrics_used": p5_used, "capped": False, "uncapped_score": p5_score},
    }

    valid_weight_sum = sum(base_weights[k] for k, v in raw_pillars.items() if v["score"] is not None)
    pillars_out: Dict[str, Any] = {}
    weighted_total = 0.0
    valid_pillar_count = 0

    for k, bw in base_weights.items():
        info = raw_pillars[k]
        sc = info["score"]
        if sc is not None and valid_weight_sum > 0:
            eff_w = bw / valid_weight_sum
            contrib = sc * eff_w
            weighted_total += contrib
            valid_pillar_count += 1
            pillars_out[k] = {
                "label_zh": PILLAR_LABELS_ZH[k],
                "base_weight": bw,
                "effective_weight": round(eff_w, 4),
                "score": round(sc, 2),
                "uncapped_score": round(info["uncapped_score"], 2) if info["uncapped_score"] is not None else None,
                "weighted_contribution": round(contrib, 2),
                "capped": info["capped"],
                "is_valid": True,
                "invalid_reason": None,
                "submetrics_used": info["submetrics_used"],
            }
        else:
            data_warnings.append(f"Pillar '{k}' has no valid submetrics; excluded and remaining weights re-normalized")
            pillars_out[k] = {
                "label_zh": PILLAR_LABELS_ZH[k],
                "base_weight": bw,
                "effective_weight": 0.0,
                "score": None,
                "uncapped_score": None,
                "weighted_contribution": None,
                "capped": False,
                "is_valid": False,
                "invalid_reason": "missing_all_submetrics",
                "submetrics_used": [],
            }

    total_score = round(weighted_total, 1) if valid_pillar_count > 0 else None
    confidence = "HIGH" if valid_pillar_count == 5 else ("MEDIUM" if valid_pillar_count >= 3 else "LOW")

    if total_score is None:
        rating_zh, rating_level = "數據不足（暫不評分）", "warn"
    elif total_score >= 75.0:
        rating_zh, rating_level = "強順風配置", "pos"
    elif total_score >= 62.0:
        rating_zh, rating_level = "順風偏多", "accent"
    elif total_score >= 48.0:
        rating_zh, rating_level = "中性震盪", "warn"
    elif total_score >= 35.0:
        rating_zh, rating_level = "逆風謹慎", "warn"
    else:
        rating_zh, rating_level = "高度逆風／擁擠警示", "neg"

    if cot.get("crowding_hard_warning") and rating_level == "pos":
        # Never paint bright green without crowding caution when COT >= 90%
        rating_zh = "順風但倉位極端擁擠（嚴控追高）"
        rating_level = "warn"

    return {
        "schema_version": CALCULATION_VERSION,
        "mode": "SINGLE_ASSET",
        "asset": asset,
        "name_zh": "黃金（XAU）" if asset == "XAU" else "白銀（XAG）",
        "as_of": macro.get("as_of") or dt.date.today().isoformat(),
        "price_forecast_policy": "STRICTLY_FORBIDDEN_NO_TARGET_PRICE",
        "spot": spot,
        "macro_snapshot": {
            "tips_10y_pct": metric_obj(tips_latest, "missing_DFII10", unit="%"),
            "tips_10y_60d_delta_pp": tips_chg_60d,
            "breakeven_10y_pct": metric_obj(breakeven_latest, "missing_T10YIE", unit="%"),
            "fed_funds_pct": metric_obj(dff_latest, "missing_DFF", unit="%"),
            "dxy": metric_obj(dxy_latest, "missing_DXY"),
            "dxy_60d_ret_pct": dxy_ret_60d,
            "vix": metric_obj(vix_latest, "missing_VIX"),
            "hy_oas_pct": metric_obj(hy_oas_latest, "missing_BAMLH0A0HYM2", unit="%"),
            "realized_vol_60d_pct": vol_60d,
            "price_ret_60d_pct": ret_60d,
            "price_ret_252d_pct": ret_252d,
        },
        "dual_regime": dual_regime,
        "cot": cot,
        "physical": physical,
        "cross_asset_and_aisc": cross_asset,
        "scorecard": {
            "tailwind_index_100": total_score,
            "rating_zh": rating_zh,
            "rating_level": rating_level,
            "confidence": confidence,
            "valid_pillars": valid_pillar_count,
            "total_pillars": 5,
            "pillars": pillars_out,
            "hard_warnings_triggered": hard_warnings,
            "data_warnings": data_warnings,
        },
    }


def score_gold_vs_silver(
    macro: Dict[str, Any],
    cot_xau: Dict[str, Any],
    cot_xag: Dict[str, Any],
    phys_xau: Dict[str, Any],
    phys_xag: Dict[str, Any],
) -> Dict[str, Any]:
    xau = score_single_asset("XAU", macro, cot_xau, phys_xau)
    xag = score_single_asset("XAG", macro, cot_xag, phys_xag)

    s_xau = xau["scorecard"]["tailwind_index_100"]
    s_xag = xag["scorecard"]["tailwind_index_100"]
    score_diff = round(s_xau - s_xag, 1) if (s_xau is not None and s_xag is not None) else None

    vol_xau = xau["macro_snapshot"]["realized_vol_60d_pct"]["value"]
    vol_xag = xag["macro_snapshot"]["realized_vol_60d_pct"]["value"]
    vol_ratio = metric_obj(vol_xag / vol_xau, unit="x") if (vol_xau and vol_xau > 0 and vol_xag is not None) else metric_obj(None, "insufficient_vol", unit="x")

    gsr = xau["cross_asset_and_aisc"]["gsr"]
    gsr_cur = gsr["current"]["value"]

    if score_diff is None:
        tilt_zh, rating_level = "數據不足（暫不判斷相對傾斜）", "warn"
    elif score_diff >= 8.0:
        tilt_zh, rating_level = "黃金主權防禦優先（XAU 順風顯著領先）", "accent"
    elif score_diff <= -8.0:
        tilt_zh, rating_level = "白銀結構彈性佔優（XAG 順風領先，須控高波）", "pos"
    else:
        tilt_zh, rating_level = "金銀均衡雙配置（黃金打底＋白銀衛星彈性）", "accent"

    combined_score = round((s_xau + s_xag) / 2.0, 1) if (s_xau is not None and s_xag is not None) else (s_xau or s_xag)
    all_warnings = list(xau["scorecard"]["hard_warnings_triggered"]) + list(xag["scorecard"]["hard_warnings_triggered"])

    return {
        "schema_version": CALCULATION_VERSION,
        "mode": "GOLD_VS_SILVER_GSR",
        "asset": "XAU_vs_XAG",
        "name_zh": "黃金 vs 白銀＋金銀比（GSR）聯動對比",
        "as_of": macro.get("as_of") or dt.date.today().isoformat(),
        "price_forecast_policy": "STRICTLY_FORBIDDEN_NO_TARGET_PRICE",
        "gsr": gsr,
        "relative_metrics": {
            "xau_tailwind_100": s_xau,
            "xag_tailwind_100": s_xag,
            "xau_minus_xag_points": score_diff,
            "silver_to_gold_vol_ratio_60d": vol_ratio,
            "gsr_current": gsr_cur,
            "relative_tilt_zh": tilt_zh,
        },
        "scorecard": {
            "tailwind_index_100": combined_score,
            "rating_zh": tilt_zh,
            "rating_level": rating_level,
            "confidence": "HIGH" if (xau["scorecard"]["confidence"] == "HIGH" and xag["scorecard"]["confidence"] == "HIGH") else "MEDIUM",
            "hard_warnings_triggered": all_warnings,
            "data_warnings": xau["scorecard"]["data_warnings"] + xag["scorecard"]["data_warnings"],
        },
        "gold": xau,
        "silver": xag,
    }


def _load_json(path: Optional[str]) -> Dict[str, Any]:
    if not path:
        return {}
    p = Path(path)
    if not p.exists():
        return {}
    return json.loads(p.read_text(encoding="utf-8"))


def _load_schema_contract() -> Dict[str, Any]:
    if SCHEMA_CONTRACT_PATH.exists():
        try:
            return json.loads(SCHEMA_CONTRACT_PATH.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def validate_physical_contracts(physical: Dict[str, Any], asset: str) -> List[str]:
    """Validate COMEX unit == 'troy_oz' and SGE unit contract when valid."""
    cfg = _load_schema_contract()
    errors: List[str] = []

    comex_cfg = cfg.get("comex_inventory") or {"unit": "troy_oz", "require_reconciled": True}
    expected_comex_unit = comex_cfg.get("unit", "troy_oz")
    comex = physical.get("comex_inventory") or {}
    if comex.get("is_valid"):
        actual_unit = comex.get("unit")
        if actual_unit != expected_comex_unit:
            errors.append(
                f"comex_unit_mismatch:{asset}:actual={actual_unit!r},expected={expected_comex_unit!r}"
            )
        if comex_cfg.get("require_reconciled", True) and comex.get("reconciled") is False:
            errors.append(f"comex_inventory_not_reconciled:{asset}")

    sge_cfg = (cfg.get("sge") or {}).get(asset) or {
        "unit": "cny_per_g" if asset == "XAU" else "cny_per_kg",
    }
    expected_sge_unit = sge_cfg.get("unit")
    sge = physical.get("sge") or {}
    if sge.get("is_valid") and expected_sge_unit:
        actual_sge_unit = sge.get("unit")
        if actual_sge_unit != expected_sge_unit:
            errors.append(
                f"sge_unit_mismatch:{asset}:actual={actual_sge_unit!r},expected={expected_sge_unit!r}"
            )

    return errors


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Pure-stdlib 100-Point Precious Metals Tailwind Engine (Option C)")
    parser.add_argument("--asset", required=True, choices=["XAU", "XAG", "XAU_vs_XAG"], help="Target asset or comparison mode")
    parser.add_argument("--macro", required=True, help="Path to raw_macro.json")
    parser.add_argument("--cot", required=True, help="Path to raw_cot.json (Gold COT in XAU_vs_XAG mode)")
    parser.add_argument("--physical", required=True, help="Path to raw_physical.json (Gold physical in XAU_vs_XAG mode)")
    parser.add_argument("--cot-silver", default=None, help="Path to Silver raw_cot.json (required for XAU_vs_XAG)")
    parser.add_argument("--physical-silver", default=None, help="Path to Silver raw_physical.json (required for XAU_vs_XAG)")
    parser.add_argument("--output", required=True, help="Output path for verified_metrics.json")
    parser.add_argument("--manifest", default=None, help="Optional upstream manifest.json path (auto-checks sibling next to --macro if present)")
    parser.add_argument("--allow-degraded", action="store_true", help="Proceed even if upstream manifest is stale or unit contract fails")
    args = parser.parse_args(argv)

    # Phase 1 upstream manifest freshness gate
    manifest_to_check: Optional[Path] = None
    if args.manifest:
        manifest_to_check = Path(args.manifest)
    else:
        sibling = Path(args.macro).resolve().parent / "manifest.json"
        if sibling.exists():
            manifest_to_check = sibling

    if manifest_to_check is not None:
        ok, manifest_info = data_guard.verify_upstream_manifest(
            manifest_to_check,
            allow_degraded=args.allow_degraded,
        )
        if not ok:
            freshness = manifest_info.get("freshness") or {}
            reason = manifest_info.get("error") or freshness.get("reasons") or freshness.get("status")
            print(
                f"[BLOCKED] Upstream manifest gate failed ({manifest_to_check}): {reason}",
                file=sys.stderr,
            )
            return data_guard.EXIT_DATA_GATE_BLOCKED

    macro = _load_json(args.macro)
    cot = _load_json(args.cot)
    physical = _load_json(args.physical)

    # Phase 1 physical unit & currency contract gate
    contract_errors: List[str] = []
    if args.asset == "XAU_vs_XAG":
        cot_ag = _load_json(args.cot_silver)
        phys_ag = _load_json(args.physical_silver)
        contract_errors.extend(validate_physical_contracts(physical, "XAU"))
        contract_errors.extend(validate_physical_contracts(phys_ag, "XAG"))
    else:
        contract_errors.extend(validate_physical_contracts(physical, args.asset))

    if contract_errors and not args.allow_degraded:
        print(
            f"[BLOCKED] Physical unit/currency contract violation: {'; '.join(contract_errors)}",
            file=sys.stderr,
        )
        return data_guard.EXIT_DATA_GATE_BLOCKED

    if args.asset == "XAU_vs_XAG":
        result = score_gold_vs_silver(macro, cot, cot_ag, physical, phys_ag)
    else:
        result = score_single_asset(args.asset, macro, cot, physical)

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    sc = result["scorecard"]
    print(
        f"[OK] Verified ({args.asset}) -> {out_path} | "
        f"Tailwind={sc['tailwind_index_100']}/100 ({sc['rating_zh']}) | "
        f"HardWarnings={len(sc['hard_warnings_triggered'])}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
