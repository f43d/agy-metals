#!/usr/bin/env python3
"""
Free ($0) Keyless CFTC Disaggregated COT Fetcher (Strict PIT)

Source:
  CFTC Public Reporting Environment (Socrata Open Data API, zero API key required):
    Dataset ID: 72hh-3qpy (Disaggregated Futures-Only Reports)
    Gold COMEX CFTC Contract Market Code:   088691
    Silver COMEX CFTC Contract Market Code: 084691

Strict PIT & Missing-Data Discipline (inspired by ydsgangge-ux/gold-cot-lab):
  - Distinguishes Tuesday `report_date` from Friday 15:30 ET `published_at`
    (automatically shifts Friday release to Monday if Friday is a US federal holiday,
    strictly guaranteeing published_at > report_date).
  - Never backfills missing tokens ("", "NA", None) with 0; preserves None vs 0.
  - Preserves both Managed Money Long and Short legs so verify_metals_metrics.py
    can decompose weekly ΔNet into ΔLong and ΔShort.

Usage:
  uv run --python 3.12 --with requests \
    python3 scripts/fetch_metals_cot.py --asset XAU --out workspace/XAU/raw_cot.json
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

CFTC_SOCRATA_URL = "https://publicreporting.cftc.gov/resource/72hh-3qpy.json"
USER_AGENT = "agy-metals/1.0 (https://github.com/f43d/agy-metals)"
NY_TZ = ZoneInfo("America/New_York")

ASSET_CODES = {
    "XAU": {"market_code": "088691", "name": "COMEX Gold", "contract_size_oz": 100},
    "GOLD": {"market_code": "088691", "name": "COMEX Gold", "contract_size_oz": 100},
    "XAG": {"market_code": "084691", "name": "COMEX Silver", "contract_size_oz": 5000},
    "SILVER": {"market_code": "084691", "name": "COMEX Silver", "contract_size_oz": 5000},
}

MISSING_TOKENS = {"", "-", "--", "NA", "N/A", "n/a", "null", "NULL", "None", "none"}


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> dt.date:
    first = dt.date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + dt.timedelta(days=offset + (n - 1) * 7)


def _last_weekday(year: int, month: int, weekday: int) -> dt.date:
    next_month = dt.date(year + 1, 1, 1) if month == 12 else dt.date(year, month + 1, 1)
    last = next_month - dt.timedelta(days=1)
    offset = (last.weekday() - weekday) % 7
    return last - dt.timedelta(days=offset)


def _observed(d: dt.date) -> dt.date:
    if d.weekday() == 5:  # Saturday -> Friday
        return d - dt.timedelta(days=1)
    if d.weekday() == 6:  # Sunday -> Monday
        return d + dt.timedelta(days=1)
    return d


def is_us_federal_holiday(d: dt.date) -> bool:
    """Standard US federal holidays affecting CFTC Friday 15:30 ET COT release."""
    y = d.year
    holidays = {
        _observed(dt.date(y, 1, 1)),            # New Year's Day
        _nth_weekday(y, 1, 0, 3),               # MLK Day
        _nth_weekday(y, 2, 0, 3),               # Presidents' Day
        _last_weekday(y, 5, 0),                 # Memorial Day
        _observed(dt.date(y, 6, 19)),           # Juneteenth
        _observed(dt.date(y, 7, 4)),            # Independence Day
        _nth_weekday(y, 9, 0, 1),               # Labor Day
        _nth_weekday(y, 10, 0, 2),              # Columbus Day
        _observed(dt.date(y, 11, 11)),          # Veterans Day
        _nth_weekday(y, 11, 3, 4),              # Thanksgiving
        _observed(dt.date(y, 12, 25)),          # Christmas
    }
    # Good Friday (CFTC/US markets closed) via Meeus/Jones/Butcher Easter algorithm
    a = y % 19
    b = y // 100
    c = y % 100
    d_e = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d_e - g + 15) % 30
    i = c // 4
    k = c % 4
    l_e = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_e) // 451
    month = (h + l_e - 7 * m + 114) // 31
    day = ((h + l_e - 7 * m + 114) % 31) + 1
    easter = dt.date(y, month, day)
    holidays.add(easter - dt.timedelta(days=2))  # Good Friday
    return d in holidays


def derive_published_at(report_date: dt.date) -> dt.datetime:
    """Derive CFTC PIT release timestamp: Friday 15:30 ET (next business day if holiday)."""
    # Normally report_date is Tuesday (+3 days = Friday); advance to next Friday if shifted
    days_to_fri = (4 - report_date.weekday()) % 7
    if days_to_fri == 0:
        days_to_fri = 3
    pub_date = report_date + dt.timedelta(days=days_to_fri)
    while pub_date.weekday() >= 5 or is_us_federal_holiday(pub_date):
        pub_date += dt.timedelta(days=1)
    return dt.datetime(pub_date.year, pub_date.month, pub_date.day, 15, 30, 0, tzinfo=NY_TZ)


def parse_opt_int(raw: Any) -> Optional[int]:
    if raw is None:
        return None
    s = str(raw).strip().replace(",", "")
    if s in MISSING_TOKENS:
        return None
    try:
        return int(float(s))
    except ValueError:
        return None


def parse_opt_float(raw: Any) -> Optional[float]:
    if raw is None:
        return None
    s = str(raw).strip().replace(",", "")
    if s in MISSING_TOKENS:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def normalize_socrata_row(row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    raw_date = str(row.get("report_date_as_yyyy_mm_dd") or "").strip()
    if len(raw_date) < 10:
        return None
    try:
        rdate = dt.date.fromisoformat(raw_date[:10])
    except ValueError:
        return None
    pub_dt = derive_published_at(rdate)

    # Note CFTC Socrata schema uses double underscore on swap__positions_short_all
    swap_short = parse_opt_int(
        row.get("swap__positions_short_all")
        if row.get("swap__positions_short_all") is not None
        else row.get("swap_positions_short_all")
    )
    swap_spread = parse_opt_int(
        row.get("swap__positions_spread_all")
        if row.get("swap__positions_spread_all") is not None
        else row.get("swap_positions_spread_all")
    )

    return {
        "report_date": rdate.isoformat(),
        "published_at": pub_dt.isoformat(),
        "published_date": pub_dt.date().isoformat(),
        "published_at_source": "derived_friday_1530_et",
        "market_code": str(row.get("cftc_contract_market_code") or "").strip(),
        "market_name": str(row.get("market_and_exchange_names") or "").strip(),
        "open_interest": parse_opt_int(row.get("open_interest_all")),
        "mm_long": parse_opt_int(row.get("m_money_positions_long_all")),
        "mm_short": parse_opt_int(row.get("m_money_positions_short_all")),
        "mm_spread": parse_opt_int(row.get("m_money_positions_spread_all")),
        "prod_merc_long": parse_opt_int(row.get("prod_merc_positions_long_all")),
        "prod_merc_short": parse_opt_int(row.get("prod_merc_positions_short_all")),
        "swap_long": parse_opt_int(row.get("swap_positions_long_all")),
        "swap_short": swap_short,
        "swap_spread": swap_spread,
        "other_rept_long": parse_opt_int(row.get("other_rept_positions_long_all")),
        "other_rept_short": parse_opt_int(row.get("other_rept_positions_short_all")),
        "nonrept_long": parse_opt_int(row.get("nonrept_positions_long_all")),
        "nonrept_short": parse_opt_int(row.get("nonrept_positions_short_all")),
        "conc_gross_le4_long_pct": parse_opt_float(row.get("conc_gross_le_4_tdr_long_all")),
        "conc_gross_le4_short_pct": parse_opt_float(row.get("conc_gross_le_4_tdr_short_all")),
        "conc_gross_le8_long_pct": parse_opt_float(row.get("conc_gross_le_8_tdr_long_all")),
        "conc_gross_le8_short_pct": parse_opt_float(row.get("conc_gross_le_8_tdr_short_all")),
    }


def fetch_cftc_cot(asset: str, limit: int = 350) -> Dict[str, Any]:
    import requests

    meta = ASSET_CODES.get(asset.upper())
    if not meta:
        raise ValueError(f"Unsupported asset for CFTC COT: {asset} (use XAU or XAG)")

    code = meta["market_code"]
    params = {
        "$where": f"cftc_contract_market_code='{code}'",
        "$order": "report_date_as_yyyy_mm_dd DESC",
        "$limit": str(limit),
    }
    try:
        resp = requests.get(
            CFTC_SOCRATA_URL,
            params=params,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            timeout=25,
        )
        resp.raise_for_status()
        raw_rows = resp.json()
        if not isinstance(raw_rows, list):
            raise ValueError("Unexpected Socrata response shape")
    except Exception as exc:
        return {
            "schema_version": "1.0.0",
            "asset": "XAU" if code == "088691" else "XAG",
            "market_code": code,
            "contract_size_oz": meta["contract_size_oz"],
            "source": f"CFTC Public Socrata API ({CFTC_SOCRATA_URL})",
            "fetched_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "is_valid": False,
            "invalid_reason": f"fetch_error:{type(exc).__name__}",
            "rows": [],
        }

    by_date: Dict[str, Dict[str, Any]] = {}
    for r in raw_rows:
        norm = normalize_socrata_row(r)
        if norm and norm["report_date"] not in by_date:
            by_date[norm["report_date"]] = norm

    ordered = [by_date[k] for k in sorted(by_date.keys())]
    return {
        "schema_version": "1.0.0",
        "asset": "XAU" if code == "088691" else "XAG",
        "market_code": code,
        "contract_name": meta["name"],
        "contract_size_oz": meta["contract_size_oz"],
        "source": f"CFTC Disaggregated Futures-Only Socrata 72hh-3qpy (code {code})",
        "fetched_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "is_valid": len(ordered) > 0,
        "invalid_reason": None if ordered else "empty_cftc_response",
        "row_count": len(ordered),
        "date_range": [ordered[0]["report_date"], ordered[-1]["report_date"]] if ordered else None,
        "rows": ordered,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch keyless CFTC Disaggregated COT data (strict PIT)")
    parser.add_argument("--asset", required=True, choices=["XAU", "XAG", "GOLD", "SILVER"], help="Metal asset")
    parser.add_argument("--out", required=True, help="Output JSON path (e.g., workspace/XAU/raw_cot.json)")
    parser.add_argument("--limit", type=int, default=350, help="Number of weekly reports to fetch (default: 350, ~6.7y)")
    args = parser.parse_args()

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = fetch_cftc_cot(args.asset, limit=args.limit)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[OK] CFTC COT ({payload['asset']}/{payload['market_code']}) written -> {out_path} ({len(payload['rows'])} weeks)")
    return 0 if payload.get("is_valid") else 2


if __name__ == "__main__":
    sys.exit(main())
