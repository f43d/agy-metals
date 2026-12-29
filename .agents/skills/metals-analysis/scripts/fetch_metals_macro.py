#!/usr/bin/env python3
"""
Free ($0) Macro, Spot & Cross-Asset Fetcher for Gold (XAU) & Silver (XAG)

Sources (zero paid APIs):
  1. FRED public CSV endpoints (or optional FRED_API_KEY JSON API):
     DFII10 (10Y TIPS real yield), DGS10 (10Y nominal), T10YIE (10Y breakeven),
     DTWEXBGS (broad USD index), DFF (Fed Funds), BAMLH0A0HYM2 (HY OAS), M2SL (M2)
  2. yfinance daily history (5y):
     GC=F (COMEX Gold), SI=F (COMEX Silver), DX-Y.NYB (DXY), ^VIX, ^GSPC,
     HG=F (Copper), CL=F (WTI Crude), CNY=X (USD/CNY for same-day SGE pairing),
     GLD, SLV, GDX, SIL
  3. gold-api.com free live spot quotes (/price/XAU, /price/XAG)

Strict Null Discipline:
  Any failed/missing source emits value=None + invalid_reason; never substitutes 0.

Usage:
  uv run --python 3.12 --with yfinance --with requests \
    python3 scripts/fetch_metals_macro.py --out workspace/XAU/raw_macro.json
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

USER_AGENT = "agy-metals/1.0 (https://github.com/f43d/agy-metals)"

FRED_SERIES = {
    "DFII10": "10Y TIPS Real Yield (%)",
    "DGS10": "10Y US Treasury Nominal Yield (%)",
    "T10YIE": "10Y Breakeven Inflation Rate (%)",
    "DTWEXBGS": "Nominal Broad US Dollar Index",
    "DFF": "Effective Federal Funds Rate (%)",
    "BAMLH0A0HYM2": "ICE BofA US High Yield OAS (%)",
    "M2SL": "US M2 Money Stock (USD Billions)",
}

YF_TICKERS = {
    "gold_futures": "GC=F",
    "silver_futures": "SI=F",
    "dxy": "DX-Y.NYB",
    "vix": "^VIX",
    "spx": "^GSPC",
    "copper_futures": "HG=F",
    "wti_crude": "CL=F",
    "usdcny": "CNY=X",
    "gld": "GLD",
    "slv": "SLV",
    "gdx": "GDX",
    "sil": "SIL",
}


def _safe_float(raw: Any) -> Optional[float]:
    if raw is None:
        return None
    s = str(raw).strip()
    if s in ("", ".", "NA", "N/A", "nan", "NaN", "None", "null"):
        return None
    try:
        v = float(s)
    except ValueError:
        return None
    if v != v:  # NaN check
        return None
    return v


def fetch_fred_series(series_id: str, lookback_days: int = 1850) -> Dict[str, Any]:
    """Fetch FRED daily/monthly series via keyless CSV or optional FRED_API_KEY."""
    import requests

    start_date = (dt.date.today() - dt.timedelta(days=lookback_days)).isoformat()
    api_key = os.environ.get("FRED_API_KEY", "").strip()
    headers = {"User-Agent": USER_AGENT}
    rows: List[Dict[str, Any]] = []
    method = "fred_csv"

    try:
        if api_key:
            method = "fred_api"
            url = "https://api.stlouisfed.org/fred/series/observations"
            params = {
                "series_id": series_id,
                "api_key": api_key,
                "file_type": "json",
                "observation_start": start_date,
            }
            resp = requests.get(url, params=params, headers=headers, timeout=20)
            resp.raise_for_status()
            obs = resp.json().get("observations") or []
            for item in obs:
                val = _safe_float(item.get("value"))
                if val is not None and item.get("date"):
                    rows.append({"date": item["date"], "value": round(val, 6)})
        else:
            url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}&cosd={start_date}"
            resp = requests.get(url, headers=headers, timeout=20)
            resp.raise_for_status()
            reader = csv.reader(io.StringIO(resp.text))
            header = next(reader, None)
            if not header or len(header) < 2:
                return {
                    "series_id": series_id,
                    "label": FRED_SERIES.get(series_id, series_id),
                    "source": method,
                    "is_valid": False,
                    "invalid_reason": "malformed_fred_csv",
                    "latest": None,
                    "series": [],
                }
            for r in reader:
                if len(r) < 2:
                    continue
                val = _safe_float(r[1])
                if val is not None and len(r[0]) == 10:
                    rows.append({"date": r[0], "value": round(val, 6)})
    except Exception as exc:
        return {
            "series_id": series_id,
            "label": FRED_SERIES.get(series_id, series_id),
            "source": method,
            "is_valid": False,
            "invalid_reason": f"fetch_error:{type(exc).__name__}",
            "latest": None,
            "series": [],
        }

    if not rows:
        return {
            "series_id": series_id,
            "label": FRED_SERIES.get(series_id, series_id),
            "source": method,
            "is_valid": False,
            "invalid_reason": "empty_fred_series",
            "latest": None,
            "series": [],
        }

    rows.sort(key=lambda x: x["date"])
    return {
        "series_id": series_id,
        "label": FRED_SERIES.get(series_id, series_id),
        "source": method,
        "is_valid": True,
        "invalid_reason": None,
        "latest": rows[-1],
        "obs_count": len(rows),
        "series": rows,
    }


def fetch_gold_api_spot(symbol: str) -> Dict[str, Any]:
    """Fetch live spot quote from keyless gold-api.com."""
    import requests

    url = f"https://api.gold-api.com/price/{symbol.upper()}"
    try:
        resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=15)
        resp.raise_for_status()
        payload = resp.json()
        price = _safe_float(payload.get("price"))
        if price is None or price <= 0:
            return {
                "symbol": symbol.upper(),
                "source": "gold-api.com",
                "price_usd_oz": None,
                "updated_at": payload.get("updatedAt"),
                "is_valid": False,
                "invalid_reason": "invalid_spot_price",
            }
        return {
            "symbol": symbol.upper(),
            "source": "gold-api.com",
            "price_usd_oz": round(price, 4),
            "updated_at": payload.get("updatedAt"),
            "is_valid": True,
            "invalid_reason": None,
        }
    except Exception as exc:
        return {
            "symbol": symbol.upper(),
            "source": "gold-api.com",
            "price_usd_oz": None,
            "updated_at": None,
            "is_valid": False,
            "invalid_reason": f"fetch_error:{type(exc).__name__}",
        }


def fetch_yfinance_history(period: str = "5y") -> Dict[str, Any]:
    """Fetch daily closes for futures, DXY, VIX, SPX, Copper, Oil, USD/CNY & ETFs."""
    import yfinance as yf

    out: Dict[str, Any] = {}
    for key, ticker in YF_TICKERS.items():
        try:
            hist = yf.Ticker(ticker).history(period=period, interval="1d", auto_adjust=False)
            if hist is None or hist.empty:
                out[key] = {
                    "ticker": ticker,
                    "is_valid": False,
                    "invalid_reason": "empty_yfinance_history",
                    "latest": None,
                    "series": [],
                }
                continue
            rows: List[Dict[str, Any]] = []
            for idx, row in hist.iterrows():
                close = _safe_float(row.get("Close"))
                if close is None or close <= 0:
                    continue
                d_str = idx.strftime("%Y-%m-%d")
                rows.append({"date": d_str, "close": round(close, 6)})
            rows.sort(key=lambda x: x["date"])
            if not rows:
                out[key] = {
                    "ticker": ticker,
                    "is_valid": False,
                    "invalid_reason": "no_positive_closes",
                    "latest": None,
                    "series": [],
                }
                continue
            out[key] = {
                "ticker": ticker,
                "is_valid": True,
                "invalid_reason": None,
                "latest": rows[-1],
                "obs_count": len(rows),
                "series": rows,
            }
        except Exception as exc:
            out[key] = {
                "ticker": ticker,
                "is_valid": False,
                "invalid_reason": f"fetch_error:{type(exc).__name__}",
                "latest": None,
                "series": [],
            }
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch free macro, spot, and cross-asset data for Gold & Silver")
    parser.add_argument("--out", required=True, help="Output JSON path (e.g., workspace/XAU/raw_macro.json)")
    parser.add_argument("--period", default="5y", help="yfinance history period (default: 5y)")
    parser.add_argument("--lookback-days", type=int, default=1850, help="FRED lookback days (default: 1850)")
    args = parser.parse_args()

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    fred_data = {sid: fetch_fred_series(sid, args.lookback_days) for sid in FRED_SERIES}
    spot_data = {sym: fetch_gold_api_spot(sym) for sym in ("XAU", "XAG")}
    market_data = fetch_yfinance_history(args.period)

    payload = {
        "schema_version": "1.0.0",
        "fetched_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "as_of": dt.date.today().isoformat(),
        "sources": {
            "fred": "FRED CSV / API (Federal Reserve Bank of St. Louis)",
            "yfinance": "Yahoo Finance daily futures & cross-asset closes",
            "spot": "gold-api.com keyless spot quotes",
        },
        "spot": spot_data,
        "fred": fred_data,
        "market": market_data,
    }

    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    valid_fred = sum(1 for v in fred_data.values() if v.get("is_valid"))
    valid_mkt = sum(1 for v in market_data.values() if v.get("is_valid"))
    print(f"[OK] Macro written -> {out_path} (FRED {valid_fred}/{len(fred_data)}, Market {valid_mkt}/{len(market_data)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
