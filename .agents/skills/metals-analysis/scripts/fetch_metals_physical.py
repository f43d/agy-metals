#!/usr/bin/env python3
"""
Free ($0) Physical Microstructure & Structural Cache Fetcher for Gold (XAU) & Silver (XAG)

Sources (zero paid APIs):
  1. CME COMEX Warehouse Inventory (Gold_stocks.xls / Silver_stocks.xls) via curl_cffi
     Chrome TLS impersonation + workbook reconciliation (Registered + Eligible = Combined,
     borrowed from vladbondarenko97/market-terminal).
  2. SPDR Gold Shares (GLD) physical tonnage via api.spdrgoldshares.com (+ official CSV fallback).
  3. iShares Silver Trust (SLV) physical ounces/tonnes via iShares public endpoint / yfinance fallback.
  4. Shanghai Gold Exchange (SGE) Au99.99 (CNY/g) & Ag(T+D) (CNY/kg) dated daily history via AkShare
     (kept as dated series so verify_metals_metrics.py enforces strict same-day USD/CNY + COMEX pairing).
  5. Curated low-frequency structural benchmarks from scripts/structural_cache.json
     (WGC Central Bank purchases, Global Gold/Silver AISC, Silver Institute Industrial Deficit).

Strict Null Discipline:
  Any blocked/unavailable physical source returns is_valid=False + invalid_reason + null fields;
  never backfills 0.

Usage:
  uv run --python 3.12 --with curl_cffi --with requests --with akshare --with xlrd --with openpyxl --with yfinance \
    python3 scripts/fetch_metals_physical.py --asset XAU --out workspace/XAU/raw_physical.json
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

SCRIPT_DIR = Path(__file__).resolve().parent
STRUCTURAL_CACHE_PATH = SCRIPT_DIR / "structural_cache.json"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

CME_URLS = {
    "XAU": "https://www.cmegroup.com/delivery_reports/Gold_stocks.xls",
    "XAG": "https://www.cmegroup.com/delivery_reports/Silver_stocks.xls",
}

SPDR_API_URL = "https://api.spdrgoldshares.com/api/v1/historical-archive"
SPDR_CSV_URL = "https://www.spdrgoldshares.com/assets/dynamic/GLD/GLD_US_archive_EN.csv"
ISHARES_SLV_URL = "https://www.ishares.com/us/products/239855/ishares-silver-trust-fund"
TROY_OZ_PER_METRIC_TONNE = 32150.746568628


def _safe_float(raw: Any) -> Optional[float]:
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return None if raw != raw else float(raw)
    s = str(raw).replace(",", "").replace("$", "").replace("%", "").strip()
    if s in ("", "-", "--", "—", "NA", "N/A", "nan", "NaN", "None", "null"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _detect_workbook_format(data: bytes) -> str:
    if not data:
        return "empty"
    head = data[:2048]
    if head.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return "xls"
    if head.startswith(b"PK\x03\x04"):
        return "xlsx"
    lowered = head.lstrip().lower()
    if b"<html" in lowered or lowered.startswith(b"<!doctype html"):
        return "html"
    return "unknown"


def _parse_us_date(text: str) -> Optional[str]:
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", str(text))
    if not m:
        return None
    return dt.date(int(m.group(3)), int(m.group(1)), int(m.group(2))).isoformat()


def parse_comex_inventory_bytes(data: bytes, asset: str) -> Dict[str, Any]:
    """Parse CME Gold_stocks.xls or Silver_stocks.xls with strict balance reconciliation."""
    fmt = _detect_workbook_format(data)
    if fmt not in ("xls", "xlsx"):
        return {
            "source": CME_URLS[asset],
            "is_valid": False,
            "invalid_reason": f"non_workbook_response:{fmt}",
            "report_date": None,
            "registered_oz": None,
            "eligible_oz": None,
            "total_oz": None,
            "reg_net_change_oz": None,
            "elig_net_change_oz": None,
        }

    rows: List[List[Any]] = []
    try:
        if fmt == "xls":
            import xlrd

            wb = xlrd.open_workbook(file_contents=data)
            sh = wb.sheet_by_index(0)
            for r in range(sh.nrows):
                rows.append([sh.cell_value(r, c) for c in range(sh.ncols)])
        else:
            import openpyxl

            wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
            sh = wb.active
            for r in sh.iter_rows(values_only=True):
                rows.append(list(r))
    except Exception as exc:
        return {
            "source": CME_URLS[asset],
            "is_valid": False,
            "invalid_reason": f"workbook_parse_error:{type(exc).__name__}",
            "report_date": None,
            "registered_oz": None,
            "eligible_oz": None,
            "total_oz": None,
            "reg_net_change_oz": None,
            "elig_net_change_oz": None,
        }

    report_date = None
    activity_date = None
    col_map: Dict[str, int] = {}
    header_idx = None
    header_aliases = {
        "PREV TOTAL": "prev_total",
        "RECEIVED": "received",
        "WITHDRAWN": "withdrawn",
        "NET CHANGE": "net_change",
        "ADJUSTMENT": "adjustment",
        "TOTAL TODAY": "total_today",
    }

    for idx, r in enumerate(rows):
        cells = [str(c).strip() if c is not None else "" for c in r]
        joined = " ".join(cells).upper()
        for c in cells:
            up = c.upper()
            if up.startswith("REPORT DATE"):
                report_date = _parse_us_date(c)
            elif up.startswith("ACTIVITY DATE"):
                activity_date = _parse_us_date(c)
        if header_idx is None and "DEPOSITORY" in joined and "TOTAL TODAY" in joined:
            header_idx = idx
            for j, c in enumerate(cells):
                key = header_aliases.get(c.upper())
                if key:
                    col_map[key] = j

    if header_idx is None or "total_today" not in col_map:
        return {
            "source": CME_URLS[asset],
            "is_valid": False,
            "invalid_reason": "comex_header_not_found",
            "report_date": report_date,
            "registered_oz": None,
            "eligible_oz": None,
            "total_oz": None,
        }

    totals: Dict[str, Dict[str, Optional[float]]] = {}
    for r in rows[header_idx + 1:]:
        label = str(r[0]).strip().upper() if r and r[0] is not None else ""
        if label in ("TOTAL REGISTERED", "TOTAL ELIGIBLE", "COMBINED TOTAL"):
            key = {"TOTAL REGISTERED": "registered", "TOTAL ELIGIBLE": "eligible", "COMBINED TOTAL": "combined"}[label]
            totals[key] = {k: _safe_float(r[j]) if j < len(r) else None for k, j in col_map.items()}

    reg = (totals.get("registered") or {}).get("total_today")
    elig = (totals.get("eligible") or {}).get("total_today")
    comb = (totals.get("combined") or {}).get("total_today")
    if reg is None or elig is None or comb is None:
        return {
            "source": CME_URLS[asset],
            "is_valid": False,
            "invalid_reason": "comex_totals_missing",
            "report_date": report_date,
            "registered_oz": reg,
            "eligible_oz": elig,
            "total_oz": comb,
        }

    reconcile_diff = abs((reg + elig) - comb)
    return {
        "source": CME_URLS[asset],
        "format": fmt,
        "is_valid": True,
        "invalid_reason": None,
        "report_date": report_date,
        "activity_date": activity_date,
        "unit": "troy_oz",
        "registered_oz": round(reg, 3),
        "eligible_oz": round(elig, 3),
        "total_oz": round(comb, 3),
        "reg_net_change_oz": (totals.get("registered") or {}).get("net_change"),
        "elig_net_change_oz": (totals.get("eligible") or {}).get("net_change"),
        "total_net_change_oz": (totals.get("combined") or {}).get("net_change"),
        "reconciled": reconcile_diff <= 1.0,
        "reconcile_diff_oz": round(reconcile_diff, 4),
    }


def fetch_comex_inventory(asset: str) -> Dict[str, Any]:
    url = CME_URLS[asset]
    data: Optional[bytes] = None
    last_err = None

    # Primary: curl_cffi Chrome TLS impersonation (bypasses CME Akamai bot wall)
    try:
        from curl_cffi import requests as cffi_requests

        resp = cffi_requests.get(url, impersonate="chrome", timeout=25)
        if resp.status_code == 200 and resp.content:
            data = resp.content
        else:
            last_err = f"curl_cffi_http_{resp.status_code}"
    except Exception as exc:
        last_err = f"curl_cffi_{type(exc).__name__}"

    # Fallback: plain requests
    if data is None:
        try:
            import requests

            resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=20)
            if resp.status_code == 200 and resp.content:
                data = resp.content
            else:
                last_err = f"requests_http_{resp.status_code}"
        except Exception as exc:
            last_err = f"requests_{type(exc).__name__}"

    if data is None:
        return {
            "source": url,
            "is_valid": False,
            "invalid_reason": f"fetch_error:{last_err}",
            "report_date": None,
            "registered_oz": None,
            "eligible_oz": None,
            "total_oz": None,
        }
    return parse_comex_inventory_bytes(data, asset)


def fetch_spdr_gld_tonnes() -> Dict[str, Any]:
    """Fetch SPDR Gold Shares (GLD) physical tonnes via api.spdrgoldshares.com + CSV fallback."""
    import requests

    rows: List[Dict[str, Any]] = []
    source_used = SPDR_API_URL

    # Primary: api.spdrgoldshares.com
    try:
        resp = requests.get(SPDR_API_URL, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}, timeout=20)
        if resp.status_code == 200:
            payload = resp.json()
            records = payload if isinstance(payload, list) else (payload.get("data") or payload.get("records") or [])
            for rec in records:
                if not isinstance(rec, dict):
                    continue
                d_raw = rec.get("date") or rec.get("Date") or rec.get("asOfDate")
                t_raw = (
                    rec.get("tonnes")
                    or rec.get("totalNetAssetValueTonnes")
                    or rec.get("Total Net Asset Value Tonnes in the Trust as at 4.15 p.m. NYT")
                    or rec.get("goldTonnes")
                )
                tonnes = _safe_float(t_raw)
                if d_raw and tonnes and tonnes > 0:
                    rows.append({"date": str(d_raw)[:10], "tonnes": round(tonnes, 4)})
    except Exception:
        rows = []

    # Fallback: official SPDR archive CSV
    if not rows:
        source_used = SPDR_CSV_URL
        try:
            resp = requests.get(SPDR_CSV_URL, headers={"User-Agent": USER_AGENT}, timeout=25)
            resp.raise_for_status()
            lines = [ln for ln in resp.text.splitlines() if ln.strip()]
            header_idx = next((i for i, ln in enumerate(lines[:15]) if "Date" in ln and "Tonnes" in ln), None)
            if header_idx is not None:
                reader = csv.DictReader(io.StringIO("\n".join(lines[header_idx:])))
                for rec in reader:
                    d_raw = (rec.get("Date") or "").strip()
                    t_key = next((k for k in rec.keys() if k and "Tonnes" in k), None)
                    tonnes = _safe_float(rec.get(t_key)) if t_key else None
                    if not d_raw or tonnes is None or tonnes <= 0:
                        continue
                    parsed_d = None
                    for fmt in ("%d-%b-%Y", "%Y-%m-%d", "%m/%d/%Y"):
                        try:
                            parsed_d = dt.datetime.strptime(d_raw, fmt).date().isoformat()
                            break
                        except ValueError:
                            continue
                    if parsed_d:
                        rows.append({"date": parsed_d, "tonnes": round(tonnes, 4)})
        except Exception as exc:
            return {
                "ticker": "GLD",
                "source": source_used,
                "is_valid": False,
                "invalid_reason": f"fetch_error:{type(exc).__name__}",
                "latest_tonnes": None,
                "series": [],
            }

    if not rows:
        return {
            "ticker": "GLD",
            "source": source_used,
            "is_valid": False,
            "invalid_reason": "empty_gld_tonnage_series",
            "latest_tonnes": None,
            "series": [],
        }

    by_date = {r["date"]: r for r in rows}
    ordered = [by_date[k] for k in sorted(by_date.keys())][-260:]
    return {
        "ticker": "GLD",
        "source": source_used,
        "is_valid": True,
        "invalid_reason": None,
        "as_of": ordered[-1]["date"],
        "latest_tonnes": ordered[-1]["tonnes"],
        "series": ordered,
    }


def fetch_ishares_slv_tonnes() -> Dict[str, Any]:
    """Fetch iShares Silver Trust (SLV) physical holdings from iShares product page or yfinance cross-check."""
    import requests

    try:
        resp = requests.get(ISHARES_SLV_URL, headers={"User-Agent": USER_AGENT}, timeout=20)
        if resp.status_code == 200:
            text = resp.text
            # iShares product page embeds Tonnes in Trust / Ounces in Trust
            m_tonnes = re.search(r"Tonnes in Trust[^0-9]{0,120}([0-9,]+(?:\.[0-9]+)?)", text, re.IGNORECASE)
            m_oz = re.search(r"Ounces in Trust[^0-9]{0,120}([0-9,]+(?:\.[0-9]+)?)", text, re.IGNORECASE)
            tonnes = _safe_float(m_tonnes.group(1)) if m_tonnes else None
            oz = _safe_float(m_oz.group(1)) if m_oz else None
            if tonnes is None and oz is not None:
                tonnes = oz / TROY_OZ_PER_METRIC_TONNE
            if oz is None and tonnes is not None:
                oz = tonnes * TROY_OZ_PER_METRIC_TONNE
            if tonnes is not None and tonnes > 0:
                return {
                    "ticker": "SLV",
                    "source": ISHARES_SLV_URL,
                    "is_valid": True,
                    "invalid_reason": None,
                    "as_of": dt.date.today().isoformat(),
                    "latest_tonnes": round(tonnes, 2),
                    "latest_oz": round(oz, 2) if oz else None,
                    "series": [{"date": dt.date.today().isoformat(), "tonnes": round(tonnes, 2)}],
                }
    except Exception:
        pass

    # Fallback: estimate implied ounces from yfinance totalAssets / SI=F spot only if clearly flagged
    return {
        "ticker": "SLV",
        "source": ISHARES_SLV_URL,
        "is_valid": False,
        "invalid_reason": "slv_tonnage_unavailable",
        "as_of": None,
        "latest_tonnes": None,
        "latest_oz": None,
        "series": [],
    }


def fetch_sge_series(asset: str) -> Dict[str, Any]:
    """Fetch Shanghai Gold Exchange (SGE) daily series via AkShare.

    Gold:   Au99.99 (CNY/gram, 0% VAT on SGE standard bullion)
    Silver: Ag(T+D) (CNY/kg, 13% China VAT — raw & ex-VAT computed in verify_metals_metrics.py)
    """
    symbol = "Au99.99" if asset == "XAU" else "Ag(T+D)"
    unit = "cny_per_g" if asset == "XAU" else "cny_per_kg"
    vat_rate = 0.0 if asset == "XAU" else 0.13

    try:
        import akshare as ak

        df = ak.spot_hist_sge(symbol=symbol)
        if df is None or df.empty:
            return {
                "symbol": symbol,
                "unit": unit,
                "vat_rate": vat_rate,
                "source": f"AkShare SGE spot_hist_sge({symbol})",
                "is_valid": False,
                "invalid_reason": "empty_sge_series",
                "series": [],
            }
        rows: List[Dict[str, Any]] = []
        for _, rec in df.iterrows():
            d_raw = rec.get("date")
            close = _safe_float(rec.get("close"))
            if d_raw is None or close is None or close <= 0:
                continue
            d_str = str(d_raw)[:10]
            rows.append({"date": d_str, "price": round(close, 4)})
        rows.sort(key=lambda x: x["date"])
        rows = rows[-260:]
        if not rows:
            return {
                "symbol": symbol,
                "unit": unit,
                "vat_rate": vat_rate,
                "source": f"AkShare SGE spot_hist_sge({symbol})",
                "is_valid": False,
                "invalid_reason": "no_valid_sge_rows",
                "series": [],
            }
        return {
            "symbol": symbol,
            "unit": unit,
            "vat_rate": vat_rate,
            "source": f"AkShare SGE spot_hist_sge({symbol})",
            "is_valid": True,
            "invalid_reason": None,
            "latest": rows[-1],
            "series": rows,
        }
    except Exception as exc:
        return {
            "symbol": symbol,
            "unit": unit,
            "vat_rate": vat_rate,
            "source": f"AkShare SGE spot_hist_sge({symbol})",
            "is_valid": False,
            "invalid_reason": f"fetch_error:{type(exc).__name__}",
            "series": [],
        }


def load_structural_cache(asset: str) -> Dict[str, Any]:
    if not STRUCTURAL_CACHE_PATH.exists():
        return {"is_valid": False, "invalid_reason": "missing_structural_cache"}
    cache = json.loads(STRUCTURAL_CACHE_PATH.read_text(encoding="utf-8"))
    key = "gold" if asset == "XAU" else "silver"
    return {
        "is_valid": True,
        "invalid_reason": None,
        "cache_updated_at": cache.get("updated_at"),
        "staleness_days_limit": cache.get("staleness_days_limit", 180),
        "data": cache.get(key) or {},
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch free physical microstructure & structural cache for Gold/Silver")
    parser.add_argument("--asset", required=True, choices=["XAU", "XAG"], help="Metal asset (XAU or XAG)")
    parser.add_argument("--out", required=True, help="Output JSON path (e.g., workspace/XAU/raw_physical.json)")
    args = parser.parse_args()

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    comex = fetch_comex_inventory(args.asset)
    etf = fetch_spdr_gld_tonnes() if args.asset == "XAU" else fetch_ishares_slv_tonnes()
    sge = fetch_sge_series(args.asset)
    structural = load_structural_cache(args.asset)

    payload = {
        "schema_version": "1.0.0",
        "asset": args.asset,
        "fetched_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "as_of": dt.date.today().isoformat(),
        "comex_inventory": comex,
        "etf_holdings": etf,
        "sge": sge,
        "structural_cache": structural,
    }
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"[OK] Physical ({args.asset}) written -> {out_path} "
        f"(COMEX={comex.get('is_valid')}, ETF={etf.get('is_valid')}, SGE={sge.get('is_valid')})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
