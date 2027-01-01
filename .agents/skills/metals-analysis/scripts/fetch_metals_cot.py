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
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import data_guard  # noqa: E402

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


def expected_cftc_release_schedule(now_utc: dt.datetime) -> Tuple[dt.date, dt.datetime, dt.datetime]:
    """Return (expected_report_tuesday, expected_published_at, grace_prev_cycle_published_at)."""
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=dt.timezone.utc)
    now_ny = now_utc.astimezone(NY_TZ)
    # Find most recent Tuesday <= now_ny.date()
    days_since_tue = (now_ny.date().weekday() - 1) % 7
    tue = now_ny.date() - dt.timedelta(days=days_since_tue)
    while derive_published_at(tue) > now_ny:
        tue -= dt.timedelta(days=7)
    expected_pub = derive_published_at(tue)
    prev_pub = derive_published_at(tue - dt.timedelta(days=7))
    return tue, expected_pub, prev_pub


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


def fetch_cftc_cot(
    asset: str,
    limit: int = 350,
    raw_collector: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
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

    def _do_get() -> Tuple[bytes, int, Dict[str, str], str, List[Dict[str, Any]]]:
        try:
            resp = requests.get(
                CFTC_SOCRATA_URL,
                params=params,
                headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
                timeout=25,
            )
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as exc:
            raise data_guard.TransientFetchError(f"network_error:{type(exc).__name__}") from exc

        raw_bytes = resp.content if resp.content is not None else resp.text.encode("utf-8")
        resp_headers = dict(getattr(resp, "headers", {}) or {})
        ct = resp_headers.get("Content-Type") or resp_headers.get("content-type") or ""
        status = int(resp.status_code)
        final_url = getattr(resp, "url", None) or CFTC_SOCRATA_URL

        # Drill C: HTML payload (even 502) fails fast with 0 retries
        head = raw_bytes[:512].lstrip().lower()
        if "text/html" in ct.lower() or head.startswith(b"<!doctype html") or head.startswith(b"<html") or b"<html" in head:
            raise data_guard.NonRetryableFetchError(f"html_payload_instead_of_data:http_{status}")

        if status == 429 or status >= 500:
            raise data_guard.TransientFetchError(f"http_{status}")
        if status >= 400:
            raise data_guard.NonRetryableFetchError(f"http_{status}")

        check = data_guard.validate_payload_and_schema(
            raw_bytes,
            content_type=ct or "application/json",
            required_fields=("report_date_as_yyyy_mm_dd", "cftc_contract_market_code"),
        )
        if not check["is_valid"]:
            raise data_guard.NonRetryableFetchError(",".join(check["errors"]))

        parsed = check["parsed"]
        if not isinstance(parsed, list):
            raise data_guard.NonRetryableFetchError("unexpected_socrata_response_shape")

        return raw_bytes, status, resp_headers, final_url, parsed

    try:
        raw_bytes, status, resp_headers, final_url, raw_rows = data_guard.fetch_with_retry(_do_get)
        if raw_collector is not None:
            raw_collector.append({
                "source_name": f"cftc_cot_{code}",
                "raw_bytes": raw_bytes,
                "http_status": status,
                "url": final_url,
                "headers": resp_headers,
            })
    except data_guard.NonRetryableFetchError as exc:
        return {
            "schema_version": "1.0.0",
            "asset": "XAU" if code == "088691" else "XAG",
            "market_code": code,
            "contract_size_oz": meta["contract_size_oz"],
            "source": f"CFTC Public Socrata API ({CFTC_SOCRATA_URL})",
            "fetched_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "is_valid": False,
            "invalid_reason": f"non_retryable:{exc}",
            "rows": [],
        }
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


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Fetch keyless CFTC Disaggregated COT data (strict PIT)")
    parser.add_argument("--asset", required=True, choices=["XAU", "XAG", "GOLD", "SILVER"], help="Metal asset")
    parser.add_argument("--out", required=True, help="Output JSON path (e.g., workspace/XAU/raw_cot.json)")
    parser.add_argument("--limit", type=int, default=350, help="Number of weekly reports to fetch (default: 350, ~6.7y)")
    parser.add_argument("--raw-dir", default="data/raw", help="Immutable raw snapshot directory (default: data/raw)")
    parser.add_argument("--now-utc", default=None, help="Override UTC timestamp (ISO-8601) for freshness gating")
    parser.add_argument("--allow-degraded", action="store_true", help="Exit 0 even if freshness/quality gate fails")
    args = parser.parse_args(argv)

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    now_utc = _parse_now_utc(args.now_utc)

    raw_collector: List[Dict[str, Any]] = []
    payload = fetch_cftc_cot(args.asset, limit=args.limit, raw_collector=raw_collector)

    exp_tue, expected_pub, prev_cycle_pub = expected_cftc_release_schedule(now_utc)
    rows = payload.get("rows") or []
    latest_row = rows[-1] if rows else None
    latest_pub_iso = latest_row.get("published_at") if latest_row else None
    latest_pub_dt: Optional[dt.datetime] = None
    if latest_pub_iso:
        try:
            latest_pub_dt = dt.datetime.fromisoformat(latest_pub_iso)
        except ValueError:
            latest_pub_dt = None

    actual_as_of = latest_pub_dt.date().isoformat() if latest_pub_dt else None
    grace_expected_as_of = prev_cycle_pub.date().isoformat()
    snap_as_of = actual_as_of or expected_pub.date().isoformat()

    # Save raw Socrata JSON snapshot under POSIX lock
    raw_dir = Path(args.raw_dir)
    lock_path = raw_dir / f".metals_cot_{payload['market_code']}.lock"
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

    pit_ok = all(r["published_date"] > r["report_date"] for r in rows) if rows else False
    within_one_cycle = bool(latest_pub_dt is not None and latest_pub_dt >= prev_cycle_pub)

    quality_checks: List[Dict[str, Any]] = [
        {
            "name": "cftc_payload_valid",
            "passed": bool(payload.get("is_valid")),
            "detail": "ok" if payload.get("is_valid") else str(payload.get("invalid_reason")),
        },
        {
            "name": "cftc_strict_pit_order",
            "passed": pit_ok,
            "detail": "ok" if pit_ok else "pit_violation_or_empty",
        },
        {
            "name": "cftc_release_cycle_freshness",
            "passed": within_one_cycle,
            "detail": (
                f"latest_published_at={latest_pub_iso}, "
                f"expected_latest={expected_pub.isoformat()}, "
                f"grace_cutoff={prev_cycle_pub.isoformat()}"
            ),
        },
    ]
    quality_errors = sum(1 for c in quality_checks if not c["passed"])

    freshness = data_guard.evaluate_freshness(
        actual_as_of=actual_as_of,
        expected_as_of=grace_expected_as_of,
        core_refresh_ok=bool(payload.get("is_valid")),
        required_field_coverage=1.0 if payload.get("is_valid") else 0.0,
        min_coverage=0.95,
        quality_errors=quality_errors,
    )

    payload["fetched_at_utc"] = now_utc.isoformat()
    payload["expected_report_date"] = exp_tue.isoformat()
    payload["expected_published_at"] = expected_pub.isoformat()
    payload["freshness"] = freshness

    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    data_guard.write_manifest_and_quality(
        out_dir=out_path.parent,
        as_of=snap_as_of,
        input_artifacts=input_artifacts,
        row_count=len(rows),
        symbol_count=1,
        freshness=freshness,
        quality_checks=quality_checks,
        calendar_quality="us_federal_holiday_pit",
        extra={
            "venue": "CFTC",
            "asset": payload["asset"],
            "market_code": payload["market_code"],
            "expected_published_at": expected_pub.isoformat(),
            "grace_cutoff_published_at": prev_cycle_pub.isoformat(),
            "script": "fetch_metals_cot.py",
        },
    )

    status_tag = "OK" if freshness["passed"] else ("DEGRADED" if args.allow_degraded else "BLOCKED")
    print(
        f"[{status_tag}] CFTC COT ({payload['asset']}/{payload['market_code']}) written -> {out_path} "
        f"({len(rows)} weeks, freshness={freshness['status']})"
    )
    if not freshness["passed"] and not args.allow_degraded:
        return data_guard.EXIT_DATA_GATE_BLOCKED
    return data_guard.EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
