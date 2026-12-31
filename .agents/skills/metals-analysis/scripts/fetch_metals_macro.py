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
from typing import Any, Dict, List, Optional, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import data_guard  # noqa: E402

SCHEMA_CONTRACT_PATH = SCRIPT_DIR / "schema_contract.json"
VENUES_PATH = SCRIPT_DIR / "calendars" / "metals_venues.json"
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


def _parse_now_utc(raw: Optional[str]) -> dt.datetime:
    if not raw:
        return dt.datetime.now(dt.timezone.utc)
    s = raw.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    parsed = dt.datetime.fromisoformat(s)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def _load_schema_contract() -> Dict[str, Any]:
    if SCHEMA_CONTRACT_PATH.exists():
        try:
            return json.loads(SCHEMA_CONTRACT_PATH.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def _is_html_bytes(raw_bytes: bytes, content_type: str = "") -> bool:
    if "text/html" in (content_type or "").lower():
        return True
    head = (raw_bytes or b"")[:512].lstrip().lower()
    return head.startswith(b"<!doctype html") or head.startswith(b"<html") or b"<html" in head


def _http_get_validated(
    url: str,
    *,
    params: Optional[Dict[str, Any]] = None,
    headers: Optional[Dict[str, str]] = None,
    timeout: int = 20,
    expect_json: bool = False,
    required_fields: Tuple[str, ...] = (),
) -> Tuple[bytes, int, Dict[str, str], str]:
    """Fetch HTTP response via data_guard.fetch_with_retry with Drill B/C fail-fast checks."""
    import requests

    def _do_get() -> Tuple[bytes, int, Dict[str, str], str]:
        try:
            resp = requests.get(url, params=params, headers=headers, timeout=timeout)
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as exc:
            raise data_guard.TransientFetchError(f"network_error:{type(exc).__name__}") from exc

        raw_bytes = resp.content if resp.content is not None else resp.text.encode("utf-8")
        resp_headers = dict(getattr(resp, "headers", {}) or {})
        ct = resp_headers.get("Content-Type") or resp_headers.get("content-type") or ""
        status = int(resp.status_code)
        final_url = getattr(resp, "url", None) or url

        # Drill C: HTML payload (even on HTTP 502/200) is non-retryable -> 0 retries
        if _is_html_bytes(raw_bytes, ct):
            raise data_guard.NonRetryableFetchError(f"html_payload_instead_of_data:http_{status}")

        if status == 429 or status >= 500:
            raise data_guard.TransientFetchError(f"http_{status}")
        if status >= 400:
            raise data_guard.NonRetryableFetchError(f"http_{status}")

        if not raw_bytes or not raw_bytes.strip():
            raise data_guard.NonRetryableFetchError("empty_payload")

        if expect_json:
            check = data_guard.validate_payload_and_schema(
                raw_bytes,
                content_type=ct or "application/json",
                required_fields=required_fields,
            )
            if not check["is_valid"]:
                raise data_guard.NonRetryableFetchError(",".join(check["errors"]))

        return raw_bytes, status, resp_headers, final_url

    return data_guard.fetch_with_retry(_do_get)


def fetch_fred_series(
    series_id: str,
    lookback_days: int = 1850,
    raw_collector: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Fetch FRED daily/monthly series via keyless CSV or optional FRED_API_KEY."""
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
            raw_bytes, status, resp_headers, final_url = _http_get_validated(
                url,
                params=params,
                headers=headers,
                timeout=20,
                expect_json=True,
                required_fields=("observations",),
            )
            if raw_collector is not None:
                raw_collector.append({
                    "source_name": f"fred_{series_id}",
                    "raw_bytes": raw_bytes,
                    "http_status": status,
                    "url": final_url,
                    "headers": resp_headers,
                })
            parsed = json.loads(raw_bytes.decode("utf-8"))
            obs = parsed.get("observations") or []
            if not isinstance(obs, list) or len(obs) == 0:
                raise data_guard.NonRetryableFetchError("empty_json_container")
            for item in obs:
                val = _safe_float(item.get("value"))
                if val is not None and item.get("date"):
                    rows.append({"date": item["date"], "value": round(val, 6)})
        else:
            url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}&cosd={start_date}"
            raw_bytes, status, resp_headers, final_url = _http_get_validated(
                url,
                headers=headers,
                timeout=20,
                expect_json=False,
            )
            if raw_collector is not None:
                raw_collector.append({
                    "source_name": f"fred_{series_id}",
                    "raw_bytes": raw_bytes,
                    "http_status": status,
                    "url": final_url,
                    "headers": resp_headers,
                })
            text = raw_bytes.decode("utf-8", errors="replace").strip()
            if text in ("[]", "{}"):
                raise data_guard.NonRetryableFetchError("empty_json_container")
            reader = csv.reader(io.StringIO(text))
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
    except data_guard.NonRetryableFetchError as exc:
        return {
            "series_id": series_id,
            "label": FRED_SERIES.get(series_id, series_id),
            "source": method,
            "is_valid": False,
            "invalid_reason": f"non_retryable:{exc}",
            "latest": None,
            "series": [],
        }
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


def fetch_gold_api_spot(
    symbol: str,
    raw_collector: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Fetch live spot quote from keyless gold-api.com."""
    url = f"https://api.gold-api.com/price/{symbol.upper()}"
    try:
        raw_bytes, status, resp_headers, final_url = _http_get_validated(
            url,
            headers={"User-Agent": USER_AGENT},
            timeout=15,
            expect_json=True,
            required_fields=("price",),
        )
        if raw_collector is not None:
            raw_collector.append({
                "source_name": f"spot_{symbol.upper()}",
                "raw_bytes": raw_bytes,
                "http_status": status,
                "url": final_url,
                "headers": resp_headers,
            })
        payload = json.loads(raw_bytes.decode("utf-8"))
        price = _safe_float(payload.get("price"))
        if price is None or price <= 0:
            return {
                "symbol": symbol.upper(),
                "source": "gold-api.com",
                "unit": "usd_per_troy_oz",
                "price_usd_oz": None,
                "updated_at": payload.get("updatedAt"),
                "is_valid": False,
                "invalid_reason": "invalid_spot_price",
            }
        return {
            "symbol": symbol.upper(),
            "source": "gold-api.com",
            "unit": "usd_per_troy_oz",
            "price_usd_oz": round(price, 4),
            "updated_at": payload.get("updatedAt"),
            "is_valid": True,
            "invalid_reason": None,
        }
    except data_guard.NonRetryableFetchError as exc:
        return {
            "symbol": symbol.upper(),
            "source": "gold-api.com",
            "unit": "usd_per_troy_oz",
            "price_usd_oz": None,
            "updated_at": None,
            "is_valid": False,
            "invalid_reason": f"non_retryable:{exc}",
        }
    except Exception as exc:
        return {
            "symbol": symbol.upper(),
            "source": "gold-api.com",
            "unit": "usd_per_troy_oz",
            "price_usd_oz": None,
            "updated_at": None,
            "is_valid": False,
            "invalid_reason": f"fetch_error:{type(exc).__name__}",
        }


def fetch_yfinance_history(period: str = "5y") -> Dict[str, Any]:
    """Fetch daily closes for futures, DXY, VIX, SPX, Copper, Oil, USD/CNY & ETFs."""
    import yfinance as yf

    contract = _load_schema_contract()
    mkt_contract = contract.get("market_history") or {}
    req_cols = mkt_contract.get("required_columns") or ["Close"]
    forbidden_cols = mkt_contract.get("forbidden_fallback_columns") or ["Adj Close", "Close_Price", "Last"]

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

            cols = [str(c) for c in getattr(hist, "columns", [])]
            missing_cols = [c for c in req_cols if c not in cols]
            if missing_cols:
                bad_present = [c for c in forbidden_cols if c in cols]
                reason = f"schema_drift:missing_{','.join(missing_cols)}"
                if bad_present:
                    reason += f":forbidden_fallback={','.join(bad_present)}"
                out[key] = {
                    "ticker": ticker,
                    "is_valid": False,
                    "invalid_reason": reason,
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


def _determine_actual_as_of(
    fred_data: Dict[str, Any],
    market_data: Dict[str, Any],
    spot_data: Dict[str, Any],
) -> Optional[str]:
    """Derive actual_as_of from COMEX gold futures, falling back to market/FRED/spot dates."""
    gf = market_data.get("gold_futures") or {}
    if gf.get("is_valid") and (gf.get("latest") or {}).get("date"):
        return str(gf["latest"]["date"])[:10]

    mkt_dates = [
        str(v["latest"]["date"])[:10]
        for v in market_data.values()
        if v.get("is_valid") and (v.get("latest") or {}).get("date")
    ]
    if mkt_dates:
        return max(mkt_dates)

    fred_dates = [
        str(v["latest"]["date"])[:10]
        for v in fred_data.values()
        if v.get("is_valid") and (v.get("latest") or {}).get("date")
    ]
    if fred_dates:
        return max(fred_dates)

    spot_dates = [
        str(v.get("updated_at") or "")[:10]
        for v in spot_data.values()
        if v.get("is_valid") and len(str(v.get("updated_at") or "")) >= 10
    ]
    if spot_dates:
        return max(spot_dates)
    return None


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Fetch free macro, spot, and cross-asset data for Gold & Silver")
    parser.add_argument("--out", required=True, help="Output JSON path (e.g., workspace/XAU/raw_macro.json)")
    parser.add_argument("--period", default="5y", help="yfinance history period (default: 5y)")
    parser.add_argument("--lookback-days", type=int, default=1850, help="FRED lookback days (default: 1850)")
    parser.add_argument("--raw-dir", default="data/raw", help="Immutable raw snapshot directory (default: data/raw)")
    parser.add_argument("--now-utc", default=None, help="Override UTC timestamp (ISO-8601) for freshness gating")
    parser.add_argument("--allow-degraded", action="store_true", help="Exit 0 even if freshness/quality gate fails")
    args = parser.parse_args(argv)

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    now_utc = _parse_now_utc(args.now_utc)
    expected_as_of, calendar_quality = data_guard.compute_expected_as_of(now_utc, venue="COMEX")

    raw_collector: List[Dict[str, Any]] = []
    fred_data = {sid: fetch_fred_series(sid, args.lookback_days, raw_collector=raw_collector) for sid in FRED_SERIES}
    spot_data = {sym: fetch_gold_api_spot(sym, raw_collector=raw_collector) for sym in ("XAU", "XAG")}
    market_data = fetch_yfinance_history(args.period)

    actual_as_of = _determine_actual_as_of(fred_data, market_data, spot_data)
    snap_as_of = actual_as_of or expected_as_of

    # Save immutable raw snapshots under POSIX lock
    raw_dir = Path(args.raw_dir)
    lock_path = raw_dir / ".metals_macro.lock"
    input_artifacts: List[Dict[str, Any]] = []
    with data_guard.acquire_snapshot_lock(lock_path):
        for item in raw_collector:
            meta = data_guard.save_immutable_snapshot(
                raw_dir=raw_dir,
                as_of=snap_as_of,
                source_name=item["source_name"],
                raw_bytes=item["raw_bytes"],
                http_status=item["http_status"],
                url=item["url"],
                headers=item.get("headers"),
                fetched_utc=now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
            )
            input_artifacts.append(meta)

        # Snapshot normalized yfinance market payload for auditability
        mkt_bytes = json.dumps(market_data, ensure_ascii=False, sort_keys=True).encode("utf-8")
        mkt_meta = data_guard.save_immutable_snapshot(
            raw_dir=raw_dir,
            as_of=snap_as_of,
            source_name="yfinance_market",
            raw_bytes=mkt_bytes,
            http_status=200,
            url="https://query1.finance.yahoo.com/yfinance/history",
            headers={"User-Agent": USER_AGENT},
            fetched_utc=now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        )
        input_artifacts.append(mkt_meta)

    # Quality checks (Drill A/B/C)
    quality_checks: List[Dict[str, Any]] = []

    schema_drift_tickers = [
        k for k, v in market_data.items()
        if str(v.get("invalid_reason") or "").startswith("schema_drift:")
    ]
    quality_checks.append({
        "name": "market_schema_no_column_drift",
        "passed": len(schema_drift_tickers) == 0,
        "detail": "ok" if not schema_drift_tickers else f"schema_drift:{','.join(schema_drift_tickers)}",
    })

    non_retryable_fred = [
        sid for sid, v in fred_data.items()
        if str(v.get("invalid_reason") or "").startswith("non_retryable:")
        or v.get("invalid_reason") in ("empty_fred_series", "malformed_fred_csv")
    ]
    quality_checks.append({
        "name": "fred_payloads_valid",
        "passed": len(non_retryable_fred) == 0,
        "detail": "ok" if not non_retryable_fred else f"invalid_fred:{','.join(non_retryable_fred)}",
    })

    non_retryable_spot = [
        sym for sym, v in spot_data.items()
        if str(v.get("invalid_reason") or "").startswith("non_retryable:")
    ]
    quality_checks.append({
        "name": "spot_payloads_valid",
        "passed": len(non_retryable_spot) == 0,
        "detail": "ok" if not non_retryable_spot else f"invalid_spot:{','.join(non_retryable_spot)}",
    })

    dfii10 = fred_data.get("DFII10") or {}
    dfii10_date = (dfii10.get("latest") or {}).get("date")
    dfii10_fresh = False
    if dfii10.get("is_valid") and dfii10_date:
        lag_days = (dt.date.fromisoformat(expected_as_of) - dt.date.fromisoformat(str(dfii10_date)[:10])).days
        dfii10_fresh = lag_days <= 4
    quality_checks.append({
        "name": "fred_dfii10_freshness",
        "passed": dfii10_fresh,
        "detail": f"dfii10_date={dfii10_date},expected_as_of={expected_as_of}",
    })

    quality_errors = sum(1 for c in quality_checks if not c["passed"])
    valid_fred = sum(1 for v in fred_data.values() if v.get("is_valid"))
    valid_mkt = sum(1 for v in market_data.values() if v.get("is_valid"))
    valid_spot = sum(1 for v in spot_data.values() if v.get("is_valid"))
    total_series = len(fred_data) + len(market_data) + len(spot_data)
    coverage = (valid_fred + valid_mkt + valid_spot) / total_series if total_series else 0.0
    core_refresh_ok = bool(dfii10.get("is_valid")) and bool((market_data.get("gold_futures") or {}).get("is_valid"))

    freshness = data_guard.evaluate_freshness(
        actual_as_of=actual_as_of,
        expected_as_of=expected_as_of,
        core_refresh_ok=core_refresh_ok,
        required_field_coverage=coverage,
        min_coverage=0.70,
        quality_errors=quality_errors,
    )

    payload = {
        "schema_version": "1.0.0",
        "fetched_at_utc": now_utc.isoformat(),
        "as_of": snap_as_of,
        "expected_as_of": expected_as_of,
        "freshness": freshness,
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

    row_count = sum(len(v.get("series") or []) for v in fred_data.values()) + sum(
        len(v.get("series") or []) for v in market_data.values()
    )
    data_guard.write_manifest_and_quality(
        out_dir=out_path.parent,
        as_of=snap_as_of,
        input_artifacts=input_artifacts,
        row_count=row_count,
        symbol_count=total_series,
        freshness=freshness,
        quality_checks=quality_checks,
        calendar_quality=calendar_quality,
        extra={"venue": "COMEX", "script": "fetch_metals_macro.py"},
    )

    status_tag = "OK" if freshness["passed"] else ("DEGRADED" if args.allow_degraded else "BLOCKED")
    print(
        f"[{status_tag}] Macro written -> {out_path} "
        f"(FRED {valid_fred}/{len(fred_data)}, Market {valid_mkt}/{len(market_data)}, "
        f"freshness={freshness['status']})"
    )
    if not freshness["passed"] and not args.allow_degraded:
        return data_guard.EXIT_DATA_GATE_BLOCKED
    return data_guard.EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
