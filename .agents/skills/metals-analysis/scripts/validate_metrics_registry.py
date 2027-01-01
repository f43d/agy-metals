#!/usr/bin/env python3
"""
Pure-Stdlib Apache Ossie (v0.3.0.dev0) Metric Registry Validator for f43d/agy-metals.

Zero third-party dependencies (100% Python stdlib):
  1. Parses human-readable block YAML (plus JSON-in-YAML fallback) with duplicate-key detection.
  2. Validates Apache Ossie v0.3.0.dev0 flat semantic-model structure & AGY_CERTIFIED governance metadata.
  3. Verifies exact constant & formula parity between scripts/metrics_registry.yaml and
     scripts/verify_metals_metrics.py without modifying any proprietary scoring logic.

Usage:
  python3 scripts/validate_metrics_registry.py
  python3 scripts/validate_metrics_registry.py --check-fixtures
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent


def _find_repo_root(start: Path) -> Path:
    for p in (start, *start.parents):
        if (p / "tests").is_dir() and (p / "AGENTS.md").is_file():
            return p
    return start.parent


REPO_ROOT = _find_repo_root(SCRIPT_DIR)
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))


# ---------------------------------------------------------------------------
# Pure-Stdlib YAML Subset Parser (Block Mappings, Sequences, Scalars, Comments)
# ---------------------------------------------------------------------------

def _strip_comment(line: str) -> str:
    """Strip inline # comments outside single/double quotes."""
    in_single = False
    in_double = False
    escaped = False
    for idx, ch in enumerate(line):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_double:
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if idx == 0 or line[idx - 1].isspace():
                return line[:idx].rstrip()
    return line.rstrip()


def _split_top_level(text: str, sep: str = ",") -> List[str]:
    parts: List[str] = []
    buf: List[str] = []
    depth = 0
    in_single = False
    in_double = False
    escaped = False
    for ch in text:
        if escaped:
            buf.append(ch)
            escaped = False
            continue
        if ch == "\\" and in_double:
            buf.append(ch)
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif not in_single and not in_double:
            if ch in "[{":
                depth += 1
            elif ch in "]}":
                depth -= 1
            elif ch == sep and depth == 0:
                parts.append("".join(buf).strip())
                buf = []
                continue
        buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _parse_scalar(raw: str) -> Any:
    val = raw.strip()
    if val == "":
        return ""
    if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
        if val.startswith('"'):
            return json.loads(val)
        return val[1:-1].replace("''", "'")
    if val.startswith("[") and val.endswith("]"):
        inner = val[1:-1].strip()
        if not inner:
            return []
        return [_parse_scalar(item) for item in _split_top_level(inner, ",")]
    if val.startswith("{") and val.endswith("}"):
        inner = val[1:-1].strip()
        if not inner:
            return {}
        out: Dict[str, Any] = {}
        for item in _split_top_level(inner, ","):
            k, v = _split_key_value(item)
            if k in out:
                raise ValueError(f"Duplicate key in inline mapping: {k}")
            out[k] = _parse_scalar(v)
        return out
    low = val.lower()
    if low in ("null", "~"):
        return None
    if low == "true":
        return True
    if low == "false":
        return False
    try:
        if val.startswith(("0x", "0X")):
            return int(val, 16)
        if "." not in val and "e" not in low:
            return int(val)
        return float(val)
    except ValueError:
        return val


def _split_key_value(text: str) -> Tuple[str, str]:
    """Split 'key: value' on the first unquoted colon followed by space or EOL."""
    in_single = False
    in_double = False
    escaped = False
    for idx, ch in enumerate(text):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_double:
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == ":" and not in_single and not in_double:
            if idx + 1 == len(text) or text[idx + 1].isspace():
                key_raw = text[:idx].strip()
                val_raw = text[idx + 1:].strip()
                key = str(_parse_scalar(key_raw))
                return key, val_raw
    raise ValueError(f"Invalid YAML mapping entry (missing ': '): {text!r}")


def parse_yaml_stdlib(text: str) -> Any:
    """Parse a clean YAML 1.2 document (or JSON-in-YAML) using only Python stdlib."""
    stripped = text.lstrip("\ufeff").strip()
    if not stripped:
        return {}
    if stripped.startswith(("{", "[")):
        return json.loads(stripped)

    tokens: List[Tuple[int, str]] = []
    for raw_line in text.lstrip("\ufeff").splitlines():
        cleaned = _strip_comment(raw_line)
        if not cleaned.strip():
            continue
        indent = len(cleaned) - len(cleaned.lstrip(" "))
        if "\t" in cleaned[:indent]:
            raise ValueError(f"Tab indentation not permitted in YAML: {raw_line!r}")
        tokens.append((indent, cleaned[indent:]))

    def parse_block(idx: int, min_indent: int) -> Tuple[Any, int]:
        if idx >= len(tokens):
            return None, idx
        cur_indent, cur_text = tokens[idx]
        if cur_indent < min_indent:
            return None, idx
        if cur_text == "-" or cur_text.startswith("- "):
            return parse_seq(idx, cur_indent)
        return parse_map(idx, cur_indent)

    def parse_seq(idx: int, seq_indent: int) -> Tuple[List[Any], int]:
        items: List[Any] = []
        while idx < len(tokens):
            indent, text_line = tokens[idx]
            if indent < seq_indent:
                break
            if indent != seq_indent or not (text_line == "-" or text_line.startswith("- ")):
                break
            rest = text_line[1:].strip()
            idx += 1
            if not rest:
                val, idx = parse_block(idx, seq_indent + 1)
                items.append(val)
                continue
            # Check for inline mapping start on sequence item line: "- key: val"
            has_kv = False
            try:
                k, v = _split_key_value(rest)
                has_kv = True
            except ValueError:
                has_kv = False
            if has_kv:
                entry: Dict[str, Any] = {}
                item_map_indent = seq_indent + 2
                if v == "":
                    child, idx = parse_block(idx, item_map_indent + 1)
                    entry[k] = child
                else:
                    entry[k] = _parse_scalar(v)
                # Consume any sibling keys aligned at >= item_map_indent
                if idx < len(tokens) and tokens[idx][0] >= item_map_indent:
                    sibling_indent = tokens[idx][0]
                    while idx < len(tokens) and tokens[idx][0] == sibling_indent:
                        s_text = tokens[idx][1]
                        if s_text == "-" or s_text.startswith("- "):
                            break
                        sk, sv = _split_key_value(s_text)
                        if sk in entry:
                            raise ValueError(f"Duplicate YAML key: {sk}")
                        idx += 1
                        if sv == "":
                            child, idx = parse_block(idx, sibling_indent + 1)
                            entry[sk] = child
                        else:
                            entry[sk] = _parse_scalar(sv)
                items.append(entry)
            else:
                items.append(_parse_scalar(rest))
        return items, idx

    def parse_map(idx: int, map_indent: int) -> Tuple[Dict[str, Any], int]:
        mapping: Dict[str, Any] = {}
        while idx < len(tokens):
            indent, text_line = tokens[idx]
            if indent < map_indent:
                break
            if indent != map_indent:
                raise ValueError(f"Unexpected indentation ({indent} vs {map_indent}): {text_line!r}")
            if text_line == "-" or text_line.startswith("- "):
                break
            k, v = _split_key_value(text_line)
            if k in mapping:
                raise ValueError(f"Duplicate YAML key: {k}")
            idx += 1
            if v == "":
                child, idx = parse_block(idx, map_indent + 1)
                mapping[k] = child
            else:
                mapping[k] = _parse_scalar(v)
        return mapping, idx

    result, next_idx = parse_block(0, 0)
    if next_idx != len(tokens):
        raise ValueError(f"Unconsumed trailing YAML content at token {next_idx}: {tokens[next_idx]!r}")
    return result


def load_registry(path: Path) -> Dict[str, Any]:
    data = parse_yaml_stdlib(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Registry root must be a YAML mapping")
    return data


# ---------------------------------------------------------------------------
# Apache Ossie v0.3.0.dev0 Structural & Governance Validator
# ---------------------------------------------------------------------------

def get_agy_extension(metric: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    for ext in metric.get("custom_extensions") or []:
        if isinstance(ext, dict) and ext.get("vendor_name") == "AGY_CERTIFIED":
            data = ext.get("data")
            if isinstance(data, dict):
                return data
    return None


def validate_ossie_structure(registry: Dict[str, Any], expected_min_metrics: int = 15) -> List[str]:
    errors: List[str] = []
    if "semantic_model" in registry:
        errors.append("Legacy 'semantic_model' wrapper found; Apache Ossie v0.3.0.dev0 requires flat root keys.")
    for key in ("version", "name", "description", "datasets", "metrics", "ai_context"):
        if key not in registry or registry[key] is None:
            errors.append(f"Missing required Apache Ossie root key: '{key}'")

    version = str(registry.get("version") or "")
    if not version.startswith("0.3."):
        errors.append(f"Expected Apache Ossie 0.3.x version, got '{version}'")

    datasets = registry.get("datasets") or []
    if not isinstance(datasets, list) or not datasets:
        errors.append("'datasets' must be a non-empty list")
    else:
        ds_names = set()
        for ds in datasets:
            ds_name = ds.get("name")
            if not ds_name:
                errors.append("Dataset missing 'name'")
            elif ds_name in ds_names:
                errors.append(f"Duplicate dataset name: '{ds_name}'")
            ds_names.add(ds_name)
            if not ds.get("source"):
                errors.append(f"Dataset '{ds_name}' missing 'source'")
            fields = ds.get("fields") or []
            if not isinstance(fields, list) or not fields:
                errors.append(f"Dataset '{ds_name}' must declare at least one field")
            f_names = set()
            for f in fields:
                fn = f.get("name")
                if not fn:
                    errors.append(f"Dataset '{ds_name}' has a field missing 'name'")
                elif fn in f_names:
                    errors.append(f"Dataset '{ds_name}' has duplicate field '{fn}'")
                f_names.add(fn)

    metrics = registry.get("metrics") or []
    if not isinstance(metrics, list) or len(metrics) < expected_min_metrics:
        errors.append(f"Expected at least {expected_min_metrics} certified metrics, found {len(metrics) if isinstance(metrics, list) else 0}")
    else:
        m_names = set()
        for m in metrics:
            mn = m.get("name")
            if not mn:
                errors.append("Metric missing 'name'")
                continue
            if mn in m_names:
                errors.append(f"Duplicate metric name: '{mn}'")
            m_names.add(mn)
            if not m.get("description"):
                errors.append(f"Metric '{mn}' missing 'description'")
            expr = m.get("expression") or {}
            dialects = expr.get("dialects") or []
            dialect_names = {d.get("dialect") for d in dialects if isinstance(d, dict) and d.get("expression")}
            if "ANSI_SQL" not in dialect_names or "PYTHON_STDLIB" not in dialect_names:
                errors.append(f"Metric '{mn}' must define both ANSI_SQL and PYTHON_STDLIB expression dialects")
            if not isinstance(m.get("ai_context"), dict) or not m["ai_context"].get("instructions"):
                errors.append(f"Metric '{mn}' missing structured 'ai_context.instructions'")
            ext = get_agy_extension(m)
            if ext is None:
                errors.append(f"Metric '{mn}' missing AGY_CERTIFIED custom_extension")
            else:
                if ext.get("tier") != "certified":
                    errors.append(f"Metric '{mn}' AGY_CERTIFIED tier must be 'certified'")
                for req_k in ("owner", "unit", "output_json_path", "tolerance", "null_policy"):
                    if req_k not in ext:
                        errors.append(f"Metric '{mn}' AGY_CERTIFIED missing '{req_k}'")

    return errors


# ---------------------------------------------------------------------------
# Deterministic Parity Verification Against verify_metals_metrics.py
# ---------------------------------------------------------------------------

def _get_nested(obj: Dict[str, Any], dot_path: str) -> Any:
    cur: Any = obj
    for part in dot_path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def _close(a: Optional[float], b: Optional[float], tol: float) -> bool:
    if a is None or b is None:
        return False
    return math.isclose(float(a), float(b), abs_tol=tol)


def verify_metals_parity(
    registry: Dict[str, Any],
    macro: Dict[str, Any],
    cot_xau: Dict[str, Any],
    physical_xau: Dict[str, Any],
    cot_xag: Dict[str, Any],
    physical_xag: Dict[str, Any],
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Verify every certified metric in metrics_registry.yaml matches verify_metals_metrics.py."""
    import verify_metals_metrics as vmm  # noqa: E402

    res_xau = vmm.score_single_asset("XAU", macro, cot_xau, physical_xau)
    res_xag = vmm.score_single_asset("XAG", macro, cot_xag, physical_xag)
    results_by_asset = {"XAU": res_xau, "XAG": res_xag}
    metrics_by_name = {m["name"]: m for m in registry.get("metrics") or []}

    checks: List[Dict[str, Any]] = []
    failures: List[str] = []

    def record(name: str, passed: bool, detail: str) -> None:
        checks.append({"metric": name, "passed": passed, "detail": detail})
        if not passed:
            failures.append(f"{name}: {detail}")

    # 1. gold_silver_ratio
    ext = get_agy_extension(metrics_by_name["gold_silver_ratio"]) or {}
    tol = float(ext.get("tolerance", 0.01))
    xau_spot = res_xau["spot"]["value"]
    xag_spot = res_xag["spot"]["value"]
    expected_gsr = xau_spot / xag_spot
    actual_gsr = _get_nested(res_xau, ext["output_json_path"])
    record("gold_silver_ratio", _close(expected_gsr, actual_gsr, tol), f"expected={expected_gsr:.4f}, actual={actual_gsr}")

    # 2. sge_au9999_spread_usd_ex_vat (XAU, 0% VAT)
    ext = get_agy_extension(metrics_by_name["sge_au9999_spread_usd_ex_vat"]) or {}
    tol = float(ext.get("tolerance", 0.01))
    const_ok = math.isclose(float(ext["grams_per_troy_oz"]), vmm.GRAMS_PER_TROY_OZ, abs_tol=1e-7) and float(ext["vat_rate"]) == 0.0
    sge_xau = res_xau["physical"]["sge_spread"]["latest"]
    exp_xau_sge = (sge_xau["sge_cny"] * float(ext["grams_per_troy_oz"]) / sge_xau["usdcny"]) - sge_xau["comex_usd_oz"]
    act_xau_sge = _get_nested(res_xau, ext["output_json_path"])
    record("sge_au9999_spread_usd_ex_vat", const_ok and _close(exp_xau_sge, act_xau_sge, tol), f"const_ok={const_ok}, expected={exp_xau_sge:.4f}, actual={act_xau_sge}")

    # 3. sge_ag_td_spread_usd_raw (XAG raw)
    ext = get_agy_extension(metrics_by_name["sge_ag_td_spread_usd_raw"]) or {}
    tol = float(ext.get("tolerance", 0.01))
    sge_xag = res_xag["physical"]["sge_spread"]["latest"]
    const_ok = math.isclose(float(ext["troy_oz_per_kg"]), vmm.TROY_OZ_PER_KG, abs_tol=1e-7)
    exp_ag_raw = (sge_xag["sge_cny"] / sge_xag["usdcny"] / float(ext["troy_oz_per_kg"])) - sge_xag["comex_usd_oz"]
    act_ag_raw = _get_nested(res_xag, ext["output_json_path"])
    record("sge_ag_td_spread_usd_raw", const_ok and _close(exp_ag_raw, act_ag_raw, tol), f"const_ok={const_ok}, expected={exp_ag_raw:.4f}, actual={act_ag_raw}")

    # 4. sge_ag_td_spread_usd_ex_vat (XAG 13% China VAT)
    ext = get_agy_extension(metrics_by_name["sge_ag_td_spread_usd_ex_vat"]) or {}
    tol = float(ext.get("tolerance", 0.01))
    vat_ok = math.isclose(float(ext["vat_rate"]), 0.13, abs_tol=1e-9) and math.isclose(float(res_xag["physical"]["sge_spread"]["vat_rate"]), 0.13, abs_tol=1e-9)
    exp_ag_ex = ((sge_xag["sge_cny"] / sge_xag["usdcny"] / float(ext["troy_oz_per_kg"])) / (1.0 + float(ext["vat_rate"]))) - sge_xag["comex_usd_oz"]
    act_ag_ex = _get_nested(res_xag, ext["output_json_path"])
    record("sge_ag_td_spread_usd_ex_vat", vat_ok and _close(exp_ag_ex, act_ag_ex, tol), f"vat_ok={vat_ok}, expected={exp_ag_ex:.4f}, actual={act_ag_ex}")

    # 5. sge_spread_pct_ex_vat (XAU & XAG)
    ext = get_agy_extension(metrics_by_name["sge_spread_pct_ex_vat"]) or {}
    tol = float(ext.get("tolerance", 0.01))
    pct_ok = True
    details = []
    for asset, res in results_by_asset.items():
        lat = res["physical"]["sge_spread"]["latest"]
        exp_pct = (lat["sge_usd_oz_ex_vat"] / lat["comex_usd_oz"] - 1.0) * 100.0
        act_pct = _get_nested(res, ext["output_json_path"])
        ok = _close(exp_pct, act_pct, tol)
        pct_ok = pct_ok and ok
        details.append(f"{asset}:{exp_pct:.4f} vs {act_pct}")
    record("sge_spread_pct_ex_vat", pct_ok, ", ".join(details))

    # 6. comex_registered_share_pct
    ext = get_agy_extension(metrics_by_name["comex_registered_share_pct"]) or {}
    tol = float(ext.get("tolerance", 0.01))
    reg_ok = True
    details = []
    for asset, res in results_by_asset.items():
        cmx = res["physical"]["comex"]
        exp_sh = (cmx["registered_oz"]["value"] / cmx["total_oz"]["value"]) * 100.0
        act_sh = _get_nested(res, ext["output_json_path"])
        ok = _close(exp_sh, act_sh, tol)
        reg_ok = reg_ok and ok
        details.append(f"{asset}:{exp_sh:.4f} vs {act_sh}")
    record("comex_registered_share_pct", reg_ok, ", ".join(details))

    # 7. comex_paper_to_physical_ratio
    ext = get_agy_extension(metrics_by_name["comex_paper_to_physical_ratio"]) or {}
    tol = float(ext.get("tolerance", 0.01))
    p2p_ok = True
    details = []
    for asset, res in results_by_asset.items():
        c_oz = float(ext["gold_contract_oz"]) if asset == "XAU" else float(ext["silver_contract_oz"])
        oi = res["cot"]["latest"]["open_interest"]["value"]
        reg = res["physical"]["comex"]["registered_oz"]["value"]
        exp_p2p = (oi * c_oz) / reg
        act_p2p = _get_nested(res, ext["output_json_path"])
        ok = _close(exp_p2p, act_p2p, tol)
        p2p_ok = p2p_ok and ok
        details.append(f"{asset}:{exp_p2p:.4f} vs {act_p2p}")
    record("comex_paper_to_physical_ratio", p2p_ok, ", ".join(details))

    # 8-12. CFTC COT mm_net, d_long, d_short, d_net identity, net_oi_pct
    for m_name, fn_desc in (
        ("cot_managed_money_net", "mm_long - mm_short"),
        ("cot_managed_money_delta_long", "mm_long_curr - mm_long_prev"),
        ("cot_managed_money_delta_short", "mm_short_curr - mm_short_prev"),
        ("cot_managed_money_delta_net_identity", "d_long - d_short == d_net"),
        ("cot_net_pct_open_interest", "mm_net / open_interest * 100"),
    ):
        ext = get_agy_extension(metrics_by_name[m_name]) or {}
        tol = float(ext.get("tolerance", 0.01))
        ok_all = True
        details = []
        for asset, cot_raw in (("XAU", cot_xau), ("XAG", cot_xag)):
            res = results_by_asset[asset]
            rows = sorted(cot_raw["rows"], key=lambda r: r["report_date"])
            prev_r, curr_r = rows[-2], rows[-1]
            act = _get_nested(res, ext["output_json_path"])
            if m_name == "cot_managed_money_net":
                exp = float(curr_r["mm_long"]) - float(curr_r["mm_short"])
            elif m_name == "cot_managed_money_delta_long":
                exp = float(curr_r["mm_long"]) - float(prev_r["mm_long"])
            elif m_name == "cot_managed_money_delta_short":
                exp = float(curr_r["mm_short"]) - float(prev_r["mm_short"])
            elif m_name == "cot_managed_money_delta_net_identity":
                dl = res["cot"]["latest"]["d_long"]["value"]
                ds = res["cot"]["latest"]["d_short"]["value"]
                exp = dl - ds
            else:
                exp = ((float(curr_r["mm_long"]) - float(curr_r["mm_short"])) / float(curr_r["open_interest"])) * 100.0
            ok = _close(exp, act, tol)
            ok_all = ok_all and ok
            details.append(f"{asset}:{exp:.4f} vs {act}")
        record(m_name, ok_all, f"{fn_desc} ({', '.join(details)})")

    # 13. cot_crowding_percentile_3y_5y
    ext = get_agy_extension(metrics_by_name["cot_crowding_percentile_3y_5y"]) or {}
    const_ok = (
        int(ext["reports_per_year"]) == vmm.REPORTS_PER_YEAR
        and math.isclose(float(ext["min_coverage"]), vmm.COT_MIN_COVERAGE, abs_tol=1e-9)
        and math.isclose(float(ext["crowding_threshold_pct"]), vmm.COT_CROWDING_THRESHOLD_PCT, abs_tol=1e-9)
        and math.isclose(float(ext["crowding_score_cap"]), vmm.COT_CROWDING_SCORE_CAP, abs_tol=1e-9)
    )
    # XAG fixture triggers >=90% crowding warning & Pillar 3 cap <= 35.0
    xag_p3 = res_xag["scorecard"]["pillars"]["cot_positioning"]
    cap_ok = (not res_xag["cot"]["crowding_hard_warning"]) or (xag_p3["score"] <= float(ext["crowding_score_cap"]))
    record("cot_crowding_percentile_3y_5y", const_ok and cap_ok, f"const_ok={const_ok}, xag_crowding={res_xag['cot']['crowding_hard_warning']}, xag_p3={xag_p3['score']}")

    # 14. dual_regime_pillar_weights
    ext = get_agy_extension(metrics_by_name["dual_regime_pillar_weights"]) or {}
    tol = float(ext.get("tolerance", 0.0001))
    w_ok = True
    for asset, key in (("XAU", "xau_weights"), ("XAG", "xag_weights")):
        reg_w = ext.get(key) or {}
        code_w = vmm.PILLAR_WEIGHTS[asset]
        if set(reg_w.keys()) != set(code_w.keys()):
            w_ok = False
        elif not math.isclose(sum(float(v) for v in reg_w.values()), 1.0, abs_tol=tol):
            w_ok = False
        else:
            for pk, pv in reg_w.items():
                if not math.isclose(float(pv), float(code_w[pk]), abs_tol=tol):
                    w_ok = False
                sc_w = results_by_asset[asset]["scorecard"]["pillars"][pk]["base_weight"]
                if not math.isclose(float(pv), float(sc_w), abs_tol=tol):
                    w_ok = False
    record("dual_regime_pillar_weights", w_ok, f"XAU={vmm.PILLAR_WEIGHTS['XAU']}, XAG={vmm.PILLAR_WEIGHTS['XAG']}")

    # 15. aisc_p90_cost_buffer_pct
    ext = get_agy_extension(metrics_by_name["aisc_p90_cost_buffer_pct"]) or {}
    tol = float(ext.get("tolerance", 0.01))
    aisc_ok = True
    details = []
    for asset, res in results_by_asset.items():
        spot_v = res["spot"]["value"]
        p90 = res["cross_asset_and_aisc"]["aisc"]["p90_usd_oz"]["value"]
        exp_buf = (spot_v / p90 - 1.0) * 100.0
        act_buf = _get_nested(res, ext["output_json_path"])
        ok = _close(exp_buf, act_buf, tol)
        aisc_ok = aisc_ok and ok
        details.append(f"{asset}:{exp_buf:.4f} vs {act_buf}")
    record("aisc_p90_cost_buffer_pct", aisc_ok, ", ".join(details))

    return checks, failures


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Validate Apache Ossie metrics_registry.yaml for agy-metals.")
    parser.add_argument("--registry", default=str(SCRIPT_DIR / "metrics_registry.yaml"))
    parser.add_argument("--check-fixtures", action="store_true", help="Run formula parity checks against offline fixtures.")
    args = parser.parse_args(argv)

    registry = load_registry(Path(args.registry))
    errors = validate_ossie_structure(registry, expected_min_metrics=15)
    if errors:
        for err in errors:
            print(f"[FAIL] {err}", file=sys.stderr)
        return 1

    print(f"[OK] Apache Ossie v{registry['version']} structure valid ({len(registry['metrics'])} certified metrics)")

    if args.check_fixtures:
        fx_dir = REPO_ROOT / "tests" / "fixtures"
        macro = json.loads((fx_dir / "sample_macro.json").read_text(encoding="utf-8"))
        cot_xau = json.loads((fx_dir / "sample_cot_xau.json").read_text(encoding="utf-8"))
        phys_xau = json.loads((fx_dir / "sample_physical_xau.json").read_text(encoding="utf-8"))
        cot_xag = json.loads((fx_dir / "sample_cot_xag.json").read_text(encoding="utf-8"))
        phys_xag = json.loads((fx_dir / "sample_physical_xag.json").read_text(encoding="utf-8"))
        checks, failures = verify_metals_parity(registry, macro, cot_xau, phys_xau, cot_xag, phys_xag)
        for chk in checks:
            tag = "PASS" if chk["passed"] else "FAIL"
            print(f"  [{tag}] {chk['metric']} — {chk['detail']}")
        if failures:
            print(f"[FAIL] {len(failures)} parity check(s) failed.", file=sys.stderr)
            return 1
        print(f"[OK] All {len(checks)} certified metric parity checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
