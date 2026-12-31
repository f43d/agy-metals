"""Comprehensive offline unit & integration tests for agy-metals Option C pipeline.

Covers:
  1. Gold post-2022 Dual-Regime detection (Sovereign/Physical vs Western Financial)
  2. Silver industrial structural deficit, differentiated weights, and 13% China VAT SGE spread
  3. CFTC Disaggregated COT strict PIT (Tuesday -> Friday + holiday shift), ΔLong/ΔShort,
     and COT >=90% automatic crowding hard warning & Pillar 3 cap <= 35
  4. Strict missing-data null + invalid_reason enforcement (never substituting 0; unpaired SGE FX;
     flat COT window; missing-pillar weight re-normalization)
  5. Gold vs Silver + GSR linked comparison (XAU_vs_XAG)
  6. Chicago Booth blinded pass identity stripping
  7. Deterministic number gate + forbidden target-price detector + chart ID / crowding checks
  8. Offline ECharts HTML & Google NotebookLM Markdown 4-format report builder
  9. Scaffold integrity (strictly read-only metals-auditor, scripts symlink, check_rules_sync)
"""

from __future__ import annotations

import copy
import datetime as dt
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / ".agents" / "skills" / "metals-analysis" / "scripts"
FIXTURES_DIR = REPO_ROOT / "tests" / "fixtures"

sys.path.insert(0, str(SCRIPTS_DIR))

import blind_metals_metrics as blind_mod  # noqa: E402
import build_metals_report as build_mod  # noqa: E402
import check_metals_numbers as gate_mod  # noqa: E402
import fetch_metals_cot as cot_fetch_mod  # noqa: E402
import verify_metals_metrics as verify_mod  # noqa: E402


def _load_fixture(name: str) -> dict:
    return json.loads((FIXTURES_DIR / name).read_text(encoding="utf-8"))


class TestMetalsPipeline(unittest.TestCase):
    def setUp(self) -> None:
        self.macro = _load_fixture("sample_macro.json")
        self.cot_xau = _load_fixture("sample_cot_xau.json")
        self.cot_xag = _load_fixture("sample_cot_xag.json")
        self.phys_xau = _load_fixture("sample_physical_xau.json")
        self.phys_xag = _load_fixture("sample_physical_xag.json")

    def test_1_gold_sovereign_dual_regime_and_weights(self) -> None:
        res = verify_mod.score_single_asset("XAU", self.macro, self.cot_xau, self.phys_xau)
        self.assertEqual(res["asset"], "XAU")
        self.assertEqual(res["price_forecast_policy"], "STRICTLY_FORBIDDEN_NO_TARGET_PRICE")
        self.assertEqual(res["dual_regime"]["regime_code"], "SOVEREIGN_PHYSICAL_DOMINANT")
        self.assertTrue(res["dual_regime"]["signals"]["tips_decoupled"])
        self.assertTrue(res["dual_regime"]["signals"]["sovereign_floor_active"])

        # Differentiated Gold weights: 25/25/20/15/15
        pillars = res["scorecard"]["pillars"]
        self.assertAlmostEqual(pillars["macro_opportunity_cost"]["base_weight"], 0.25)
        self.assertAlmostEqual(pillars["sovereign_industrial_sd"]["base_weight"], 0.25)
        self.assertAlmostEqual(pillars["cot_positioning"]["base_weight"], 0.20)
        self.assertAlmostEqual(pillars["physical_microstructure"]["base_weight"], 0.15)
        self.assertAlmostEqual(pillars["cross_asset_aisc"]["base_weight"], 0.15)
        self.assertEqual(res["scorecard"]["confidence"], "HIGH")
        self.assertFalse(res["cot"]["crowding_hard_warning"])

        # Same-day SGE Au99.99 spread (~+$18/oz, 0% VAT)
        sge = res["physical"]["sge_spread"]
        self.assertTrue(sge["is_valid"])
        self.assertAlmostEqual(sge["latest"]["spread_usd_ex_vat"]["value"], 18.0, delta=0.15)
        self.assertAlmostEqual(sge["latest"]["spread_usd_raw"]["value"], 18.0, delta=0.15)

        # Strict PIT & ΔLong / ΔShort decomposition
        self.assertTrue(res["cot"]["pit_check"]["passed"])
        self.assertEqual(res["cot"]["latest"]["d_long"]["value"], 8500.0)
        self.assertEqual(res["cot"]["latest"]["d_short"]["value"], -2500.0)
        self.assertEqual(res["cot"]["latest"]["d_net"]["value"], 11000.0)

        # COMEX paper-to-physical (520,000 * 100 / 8,200,000 = 6.3415x)
        self.assertAlmostEqual(res["physical"]["comex"]["paper_to_physical_ratio"]["value"], 6.3415, delta=0.01)

    def test_2_gold_western_financial_regime_auto_switch(self) -> None:
        macro_west = copy.deepcopy(self.macro)
        phys_west = copy.deepcopy(self.phys_xau)

        # Make Gold strongly inversely correlated with 10Y TIPS (r ~ -0.99)
        for i, row in enumerate(macro_west["fred"]["DFII10"]["series"]):
            row["value"] = round(2.50 - i * 0.015, 4)
        macro_west["fred"]["DFII10"]["latest"] = macro_west["fred"]["DFII10"]["series"][-1]
        for i, row in enumerate(macro_west["market"]["gold_futures"]["series"]):
            row["close"] = round(2200.0 + i * 8.0, 2)
        macro_west["market"]["gold_futures"]["latest"] = macro_west["market"]["gold_futures"]["series"][-1]

        # Lower SGE premium to ~$2/oz and central bank buying to pre-2022 pace (450t)
        fx_map = {r["date"]: r["close"] for r in macro_west["market"]["usdcny"]["series"]}
        au_map = {r["date"]: r["close"] for r in macro_west["market"]["gold_futures"]["series"]}
        for row in phys_west["sge"]["series"]:
            d = row["date"]
            row["price"] = round((au_map[d] + 2.0) * fx_map[d] / 31.1034768, 4)
        phys_west["structural_cache"]["data"]["central_bank_net_purchases_tonnes_ttm"] = 450.0

        res = verify_mod.score_single_asset("XAU", macro_west, self.cot_xau, phys_west)
        self.assertEqual(res["dual_regime"]["regime_code"], "WESTERN_FINANCIAL_DOMINANT")
        self.assertLessEqual(res["dual_regime"]["signals"]["corr_60d_gold_tips10y"]["value"], -0.35)

    def test_3_silver_industrial_deficit_vat_and_cot_ge_90_cap(self) -> None:
        res = verify_mod.score_single_asset("XAG", self.macro, self.cot_xag, self.phys_xag)
        self.assertEqual(res["asset"], "XAG")

        # Differentiated Silver weights: 15/30/20/20/15
        pillars = res["scorecard"]["pillars"]
        self.assertAlmostEqual(pillars["macro_opportunity_cost"]["base_weight"], 0.15)
        self.assertAlmostEqual(pillars["sovereign_industrial_sd"]["base_weight"], 0.30)
        self.assertAlmostEqual(pillars["cot_positioning"]["base_weight"], 0.20)
        self.assertAlmostEqual(pillars["physical_microstructure"]["base_weight"], 0.20)
        self.assertAlmostEqual(pillars["cross_asset_aisc"]["base_weight"], 0.15)

        # Industrial deficit drives strong Pillar 2 score (>75)
        self.assertGreater(pillars["sovereign_industrial_sd"]["score"], 75.0)

        # Silver 13% VAT raw vs ex-VAT SGE spread
        sge_lat = res["physical"]["sge_spread"]["latest"]
        self.assertTrue(res["physical"]["sge_spread"]["is_valid"])
        self.assertAlmostEqual(sge_lat["spread_usd_ex_vat"]["value"], 1.20, delta=0.05)
        self.assertGreater(sge_lat["spread_usd_raw"]["value"], sge_lat["spread_usd_ex_vat"]["value"] + 3.0)

        # COMEX Silver paper-to-physical (165,000 * 5,000 / 65,000,000 = 12.6923x)
        self.assertAlmostEqual(res["physical"]["comex"]["paper_to_physical_ratio"]["value"], 12.6923, delta=0.01)

        # COT >=90% hard warning & Pillar 3 score capped at <= 35.0
        self.assertTrue(res["cot"]["crowding_hard_warning"])
        self.assertGreaterEqual(res["cot"]["percentiles"]["pct_rank_3y"]["value"], 90.0)
        self.assertGreaterEqual(res["cot"]["percentiles"]["pct_rank_5y"]["value"], 90.0)
        self.assertLessEqual(pillars["cot_positioning"]["score"], 35.0)
        codes = [w["code"] for w in res["scorecard"]["hard_warnings_triggered"]]
        self.assertIn("COT_CROWDING_GE_90", codes)

        # Silver byproduct AISC caveat present
        self.assertIn("伴生", res["cross_asset_and_aisc"]["aisc"]["note_zh"])

    def test_4_pit_holiday_release_derivation(self) -> None:
        # Tuesday 2026-06-30 -> Friday 2026-07-03 is observed Independence Day holiday -> shifts to Monday 2026-07-06
        pub = cot_fetch_mod.derive_published_at(dt.date(2026, 6, 30))
        self.assertEqual(pub.date(), dt.date(2026, 7, 6))
        self.assertGreater(pub.date(), dt.date(2026, 6, 30))

        # Normal Tuesday 2026-12-15 -> Friday 2026-12-18
        pub_normal = cot_fetch_mod.derive_published_at(dt.date(2026, 12, 15))
        self.assertEqual(pub_normal.date(), dt.date(2026, 12, 18))

    def test_5_strict_null_and_unpaired_sge_never_zero(self) -> None:
        macro_sparse = copy.deepcopy(self.macro)
        phys_broken = copy.deepcopy(self.phys_xau)
        cot_flat = copy.deepcopy(self.cot_xau)

        # Break SGE same-day pairing by shifting every SGE date to weekend/unmatched year
        for r in phys_broken["sge"]["series"]:
            r["date"] = "2020-01-01"
        phys_broken["comex_inventory"]["is_valid"] = False
        phys_broken["comex_inventory"]["invalid_reason"] = "fetch_error:akamai_blocked"
        phys_broken["etf_holdings"]["latest_tonnes"] = None
        phys_broken["etf_holdings"]["series"] = []

        # Make COT flat window + zero OI on last row
        for r in cot_flat["rows"]:
            r["mm_long"] = 100000
            r["mm_short"] = 50000
        cot_flat["rows"][-1]["open_interest"] = 0

        res = verify_mod.score_single_asset("XAU", macro_sparse, cot_flat, phys_broken)

        # SGE must be null + unpaired_same_day_fx (NEVER 0)
        self.assertFalse(res["physical"]["sge_spread"]["is_valid"])
        self.assertEqual(res["physical"]["sge_spread"]["invalid_reason"], "unpaired_same_day_fx")
        self.assertIsNone(res["physical"]["sge_spread"]["latest"]["spread_usd_ex_vat"]["value"])

        # Zero OI -> net_oi_pct must be None + zero_oi (NEVER 0)
        self.assertIsNone(res["cot"]["latest"]["net_oi_pct"]["value"])
        self.assertEqual(res["cot"]["latest"]["net_oi_pct"]["invalid_reason"], "zero_oi")

        # Flat COT window -> cot_index_52w must be None + flat_window (NEVER 0)
        self.assertIsNone(res["cot"]["percentiles"]["cot_index_52w"]["value"])
        self.assertEqual(res["cot"]["percentiles"]["cot_index_52w"]["invalid_reason"], "flat_window")

        # Entire Pillar 4 missing -> score is None, remaining weights re-normalized to 1.0, confidence MEDIUM
        p4 = res["scorecard"]["pillars"]["physical_microstructure"]
        self.assertFalse(p4["is_valid"])
        self.assertIsNone(p4["score"])
        self.assertEqual(p4["invalid_reason"], "missing_all_submetrics")
        eff_sum = sum(p["effective_weight"] for p in res["scorecard"]["pillars"].values() if p["is_valid"])
        self.assertAlmostEqual(eff_sum, 1.0, places=3)
        self.assertEqual(res["scorecard"]["confidence"], "MEDIUM")

    def test_6_gold_vs_silver_gsr_and_blinded_pass(self) -> None:
        pair = verify_mod.score_gold_vs_silver(self.macro, self.cot_xau, self.cot_xag, self.phys_xau, self.phys_xag)
        self.assertEqual(pair["mode"], "GOLD_VS_SILVER_GSR")
        self.assertAlmostEqual(pair["gsr"]["current"]["value"], 2850.0 / 33.20, delta=0.05)
        self.assertIsNotNone(pair["relative_metrics"]["xau_minus_xag_points"])
        self.assertTrue(pair["relative_metrics"]["silver_to_gold_vol_ratio_60d"]["is_valid"])
        # Silver crowding hard warning propagates to pair scorecard
        self.assertTrue(any(w["code"] == "COT_CROWDING_GE_90" for w in pair["scorecard"]["hard_warnings_triggered"]))

        # Blinded pass strips asset names while preserving numeric scorecard
        blinded_xau = blind_mod.build_blinded(pair["gold"])
        blinded_json = json.dumps(blinded_xau, ensure_ascii=False)
        self.assertEqual(blinded_xau["anonymized_id"], "METAL_CANDIDATE_X")
        self.assertNotIn("XAU", blinded_json)
        self.assertNotIn("黃金", blinded_json)
        self.assertEqual(blinded_xau["scorecard_anonymized"]["tailwind_index_100"], pair["gold"]["scorecard"]["tailwind_index_100"])

    def test_7_number_gate_and_4format_html_notebooklm_render(self) -> None:
        res_xag = verify_mod.score_single_asset("XAG", self.macro, self.cot_xag, self.phys_xag)
        score = res_xag["scorecard"]["tailwind_index_100"]
        p2 = res_xag["scorecard"]["pillars"]["sovereign_industrial_sd"]["score"]
        p3 = res_xag["scorecard"]["pillars"]["cot_positioning"]["score"]
        rank3 = res_xag["cot"]["percentiles"]["pct_rank_3y"]["value"]
        pp = res_xag["physical"]["comex"]["paper_to_physical_ratio"]["value"]
        gsr = res_xag["cross_asset_and_aisc"]["gsr"]["current"]["value"]

        charts = {
            "charts": [
                {
                    "id": "fig1",
                    "title": "白銀五大支柱順風得分",
                    "height": 240,
                    "source": "verified_metrics.json",
                    "note": "COT 支柱觸發 ≥90% 擁擠硬上限 ≤ 35 分",
                    "option": {
                        "xAxis": {"type": "category", "data": ["宏觀", "工業供需", "COT 倉位", "實物結構", "比值/成本"]},
                        "yAxis": {"type": "value", "max": 100},
                        "series": [{"name": "支柱得分", "type": "bar", "data": [55, p2, p3, 72, 68]}],
                    },
                }
            ]
        }

        good_md = f"""---
title: XAG（白銀）雙機制宏觀與實物結構深度報告
subtitle: 工業赤字與實物逼倉結構｜嚴格 PIT 口徑｜數據截至 2026-12-28
rating: {res_xag["scorecard"]["rating_zh"]}
rating_level: {res_xag["scorecard"]["rating_level"]}
score: {score} / 100
score_note: 已觸發 COT ≥90% 擁擠硬警告，支柱三上限 ≤ 35 分
valuation: 現貨參考 US$33.20/oz｜AISC P90 US$25.4/oz（非目標價）
chips: XAG｜工業赤字｜COT 3Y {rank3}%｜GSR {gsr}
---

> [!NEG] 擁擠硬警告：CFTC 白銀 Managed Money 3Y 分位達 {rank3}%（≥ 90%），COT 倉位支柱得分上限鎖定於 ≤ 35 分（核實值 {p3} 分）。本報告嚴禁預測目標銀價。

## 第 1 章｜核心指標與結構順風

[[kpi]]
| 指標 | 數值 | 說明 |
|---|---|---|
| 順風總分 | {score} 分 | 差異化白銀權重 |
| 工業供需支柱 | {p2} 分 | 結構赤字 -182 Moz |
| COT 倉位支柱 | {p3} 分 | 觸發擁擠硬警告上限 ≤ 35 分 |
| COMEX 紙實物倍數 | {pp} 倍 | 每口 5000 oz |
| 金銀比 GSR | {gsr} 倍 | 白銀相對歷史折價 |
| 現貨參考價 | US$33.20/oz | 嚴禁預測目標銀價 |

[[fig:fig1]]
"""

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "workspace" / "XAG"
            out_dir = Path(tmp) / "output"
            ws.mkdir(parents=True)
            (ws / "verified_metrics.json").write_text(json.dumps(res_xag, ensure_ascii=False, indent=2), encoding="utf-8")
            (ws / "charts_zh_v1.json").write_text(json.dumps(charts, ensure_ascii=False, indent=2), encoding="utf-8")
            report_path = ws / "report_zh_v1.md"
            report_path.write_text(good_md, encoding="utf-8")

            # 1) Good report passes numeric & guardrail gate
            rc, gate_md = gate_mod.check_report(ws, report_path)
            self.assertEqual(rc, 0, msg=gate_md)
            self.assertIn("`PASS`", gate_md)

            # 2) Target-price forecast MUST fail gate as BLOCKER
            bad_tp = good_md + "\n分析師認為白銀年底目標價 $55/oz。\n"
            report_path.write_text(bad_tp, encoding="utf-8")
            rc_tp, gate_tp = gate_mod.check_report(ws, report_path)
            self.assertEqual(rc_tp, 2)
            self.assertIn("FORBIDDEN_TARGET_PRICE", gate_tp)

            # 3) Fabricated unmatched figure MUST fail gate
            bad_num = good_md + "\n未經核實的庫存變化達 87.65%。\n"
            report_path.write_text(bad_num, encoding="utf-8")
            rc_num, gate_num = gate_mod.check_report(ws, report_path)
            self.assertEqual(rc_num, 2)
            self.assertIn("87.65%", gate_num)

            # 4) Missing chart ID MUST fail gate
            bad_fig = good_md + "\n[[fig:fig99]]\n"
            report_path.write_text(bad_fig, encoding="utf-8")
            rc_fig, gate_fig = gate_mod.check_report(ws, report_path)
            self.assertEqual(rc_fig, 2)
            self.assertIn("fig99", gate_fig)

            # 5) Restore clean report and render HTML + NotebookLM MD via build_metals_report.py --no-pdf
            report_path.write_text(good_md, encoding="utf-8")
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "build_metals_report.py"),
                    "--asset", "XAG",
                    "--workspace", str(ws),
                    "--out-dir", str(out_dir),
                    "--no-pdf",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr + proc.stdout)

            html_files = list(out_dir.glob("*_metals_zh_report.html"))
            nb_files = list(out_dir.glob("XAG_*分.md"))
            self.assertEqual(len(html_files), 1)
            self.assertEqual(len(nb_files), 1)

            html_text = html_files[0].read_text(encoding="utf-8")
            self.assertIn("echarts", html_text.lower())
            self.assertIn("Noto Sans CJK TC", html_text)
            self.assertIn("白銀五大支柱順風得分", html_text)

            nb_text = nb_files[0].read_text(encoding="utf-8")
            self.assertIn("結構化索引卡", nb_text)
            self.assertIn("圖表數據摘要：白銀五大支柱順風得分", nb_text)
            self.assertNotIn("[[fig:fig1]]", nb_text)
            self.assertNotIn("[[kpi]]", nb_text)
            self.assertIn("嚴禁預測目標金價／銀價", nb_text)

    def test_8_scaffold_integrity_and_readonly_auditor(self) -> None:
        # scripts symlink points to .agents/skills/metals-analysis/scripts
        scripts_link = REPO_ROOT / "scripts"
        self.assertTrue(scripts_link.is_symlink())
        self.assertEqual(scripts_link.resolve(), SCRIPTS_DIR.resolve())

        # metals-auditor MUST be strictly read-only (only view_file & send_message)
        auditor_text = (REPO_ROOT / ".agents" / "agents" / "metals-auditor.md").read_text(encoding="utf-8")
        self.assertIn("- view_file", auditor_text)
        self.assertIn("- send_message", auditor_text)
        self.assertNotIn("- write_to_file", auditor_text)
        self.assertNotIn("- run_command", auditor_text)
        self.assertNotIn("- replace_file_content", auditor_text)

        # check_rules_sync.py must exit 0
        sync_proc = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "check_rules_sync.py")],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(sync_proc.returncode, 0, msg=sync_proc.stdout + sync_proc.stderr)


class _FakeResponse:
    def __init__(
        self,
        body: bytes | str,
        status_code: int = 200,
        headers: dict | None = None,
        url: str = "https://example.test/data",
    ) -> None:
        self.content = body.encode("utf-8") if isinstance(body, str) else body
        self.text = body if isinstance(body, str) else body.decode("utf-8", errors="replace")
        self.status_code = status_code
        self.headers = headers or {}
        self.url = url

    def json(self):
        return json.loads(self.content.decode("utf-8"))

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class _FakeIndexDate:
    def __init__(self, iso_date: str) -> None:
        self._d = iso_date

    def strftime(self, fmt: str) -> str:
        return self._d


class _FakeDataFrame:
    def __init__(self, columns: list[str], rows: list[tuple[str, dict]]) -> None:
        self.columns = columns
        self._rows = rows
        self.empty = len(rows) == 0

    def iterrows(self):
        for d_str, row_dict in self._rows:
            yield _FakeIndexDate(d_str), row_dict


def _make_fake_requests_module(get_fn):
    import types

    mod = types.ModuleType("requests")
    exc_mod = types.ModuleType("requests.exceptions")

    class _Timeout(Exception):
        pass

    class _ConnectionError(Exception):
        pass

    exc_mod.Timeout = _Timeout
    exc_mod.ConnectionError = _ConnectionError
    mod.exceptions = exc_mod
    mod.get = get_fn
    return mod


def _make_fake_yfinance_module(df_factory):
    import types

    mod = types.ModuleType("yfinance")

    class _Ticker:
        def __init__(self, ticker: str) -> None:
            self._ticker = ticker

        def history(self, period: str = "5y", interval: str = "1d", auto_adjust: bool = False):
            return df_factory(self._ticker)

    mod.Ticker = _Ticker
    return mod


class TestPhase1MetalsDrills(unittest.TestCase):
    """Phase 1 operational data-integrity drills (Drills A, B, C, D) — 100% offline."""

    def setUp(self) -> None:
        import data_guard as dg_mod
        import fetch_metals_macro as macro_fetch_mod
        import fetch_metals_physical as phys_fetch_mod

        self.dg = dg_mod
        self.macro_mod = macro_fetch_mod
        self.phys_mod = phys_fetch_mod
        self.cot_mod = cot_fetch_mod
        self.macro_fixture = _load_fixture("sample_macro.json")
        self.cot_xau_fixture = _load_fixture("sample_cot_xau.json")
        self.phys_xau_fixture = _load_fixture("sample_physical_xau.json")

    def test_drill_a_stale_macro_and_cot_block_pipeline(self) -> None:
        """Drill A: Stale HTTP 200 macro/COT feed -> exits 2, blocks verify_metals_metrics.py with exit 2."""
        from unittest import mock

        stale_date = "2026-12-10"
        now_utc_arg = "2026-12-24T23:00:00Z"  # COMEX cutoff 22:00 UTC passed -> expected_as_of = 2026-12-24

        def fake_get(url, params=None, headers=None, timeout=20):
            if "fredgraph.csv" in url:
                csv_body = f"DATE,VALUE\n2026-12-09,2.10\n{stale_date},2.15\n"
                return _FakeResponse(csv_body, status_code=200, headers={"Content-Type": "text/csv"}, url=url)
            if "api.gold-api.com" in url:
                body = json.dumps({"price": 2850.0, "updatedAt": f"{stale_date}T20:00:00Z"})
                return _FakeResponse(body, status_code=200, headers={"Content-Type": "application/json"}, url=url)
            raise AssertionError(f"Unexpected URL: {url}")

        fake_req = _make_fake_requests_module(fake_get)
        fake_yf = _make_fake_yfinance_module(
            lambda _t: _FakeDataFrame(["Close"], [(stale_date, {"Close": 2850.0})])
        )

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "ws"
            raw_dir = Path(tmp) / "raw"
            macro_out = ws / "raw_macro.json"
            with mock.patch.dict(sys.modules, {"requests": fake_req, "yfinance": fake_yf}):
                rc = self.macro_mod.main([
                    "--out", str(macro_out),
                    "--raw-dir", str(raw_dir),
                    "--now-utc", now_utc_arg,
                ])
            self.assertEqual(rc, 2)
            manifest_path = ws / "manifest.json"
            self.assertTrue(manifest_path.exists())
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest["freshness"]["status"], "stale")
            self.assertFalse(manifest["freshness"]["passed"])

            # Downstream verify_metals_metrics.py auto-checks sibling manifest.json and blocks with exit 2
            cot_path = ws / "raw_cot.json"
            phys_path = ws / "raw_physical.json"
            ver_out = ws / "verified_metrics.json"
            cot_path.write_text(json.dumps(self.cot_xau_fixture), encoding="utf-8")
            phys_path.write_text(json.dumps(self.phys_xau_fixture), encoding="utf-8")

            rc_verify = verify_mod.main([
                "--asset", "XAU",
                "--macro", str(macro_out),
                "--cot", str(cot_path),
                "--physical", str(phys_path),
                "--output", str(ver_out),
            ])
            self.assertEqual(rc_verify, 2)
            self.assertFalse(ver_out.exists())

            # With --allow-degraded, verify_metals_metrics.py proceeds
            macro_out.write_text(json.dumps(self.macro_fixture), encoding="utf-8")
            rc_degraded = verify_mod.main([
                "--asset", "XAU",
                "--macro", str(macro_out),
                "--cot", str(cot_path),
                "--physical", str(phys_path),
                "--output", str(ver_out),
                "--allow-degraded",
            ])
            self.assertEqual(rc_degraded, 0)
            self.assertTrue(ver_out.exists())

            # Stale HTTP 200 CFTC COT (>1 release cycle behind) -> exits 2
            cot_ws = Path(tmp) / "cot_ws"
            cot_stale_out = cot_ws / "raw_cot.json"
            stale_cftc_rows = [
                {
                    "report_date_as_yyyy_mm_dd": "2026-12-01",
                    "cftc_contract_market_code": "088691",
                    "market_and_exchange_names": "GOLD - COMMODITY EXCHANGE INC.",
                    "open_interest_all": "520000",
                    "m_money_positions_long_all": "210000",
                    "m_money_positions_short_all": "54000",
                }
            ]
            fake_cftc_req = _make_fake_requests_module(
                lambda url, params=None, headers=None, timeout=25: _FakeResponse(
                    json.dumps(stale_cftc_rows),
                    status_code=200,
                    headers={"Content-Type": "application/json"},
                    url=url,
                )
            )
            with mock.patch.dict(sys.modules, {"requests": fake_cftc_req}):
                rc_cot_stale = self.cot_mod.main([
                    "--asset", "XAU",
                    "--out", str(cot_stale_out),
                    "--raw-dir", str(raw_dir),
                    "--now-utc", now_utc_arg,
                ])
            self.assertEqual(rc_cot_stale, 2)
            cot_manifest = json.loads((cot_ws / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(cot_manifest["freshness"]["status"], "stale")
            self.assertTrue(cot_manifest["input_artifacts"])
            self.assertEqual(len(cot_manifest["input_artifacts"][0]["sha256"]), 64)

    def test_drill_b_renamed_close_column_and_unit_contract_mismatch(self) -> None:
        """Drill B: Renamed Close column & unit-contract mismatch (cny_per_kg vs cny_per_g, wrong COMEX unit) -> exit 2."""
        from unittest import mock

        fresh_date = "2026-12-24"
        now_utc_arg = "2026-12-24T23:00:00Z"

        def fake_get(url, params=None, headers=None, timeout=20):
            if "fredgraph.csv" in url:
                return _FakeResponse(
                    f"DATE,VALUE\n{fresh_date},2.15\n",
                    status_code=200,
                    headers={"Content-Type": "text/csv"},
                    url=url,
                )
            if "api.gold-api.com" in url:
                return _FakeResponse(
                    json.dumps({"price": 2850.0, "updatedAt": f"{fresh_date}T21:00:00Z"}),
                    status_code=200,
                    headers={"Content-Type": "application/json"},
                    url=url,
                )
            raise AssertionError(f"Unexpected URL: {url}")

        # yfinance returns renamed column "Close_Price" / "Adj Close" instead of "Close"
        fake_req = _make_fake_requests_module(fake_get)
        fake_yf = _make_fake_yfinance_module(
            lambda _t: _FakeDataFrame(["Adj Close", "Close_Price"], [(fresh_date, {"Adj Close": 2850.0, "Close_Price": 2850.0})])
        )

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "ws"
            raw_dir = Path(tmp) / "raw"
            macro_out = ws / "raw_macro.json"
            with mock.patch.dict(sys.modules, {"requests": fake_req, "yfinance": fake_yf}):
                rc = self.macro_mod.main([
                    "--out", str(macro_out),
                    "--raw-dir", str(raw_dir),
                    "--now-utc", now_utc_arg,
                ])
            self.assertEqual(rc, 2)
            payload = json.loads(macro_out.read_text(encoding="utf-8"))
            self.assertIn("schema_drift:missing_Close", payload["market"]["gold_futures"]["invalid_reason"])

            # Unit-contract mismatch in fetch_metals_physical validator
            bad_comex = copy.deepcopy(self.phys_xau_fixture["comex_inventory"])
            bad_comex["unit"] = "kilograms"
            bad_sge = copy.deepcopy(self.phys_xau_fixture["sge"])
            bad_sge["unit"] = "cny_per_kg"  # XAU must be cny_per_g
            errs = self.phys_mod.validate_physical_unit_contract(
                bad_comex, bad_sge, self.phys_xau_fixture["etf_holdings"], "XAU"
            )
            self.assertTrue(any("comex_unit_mismatch" in e for e in errs))
            self.assertTrue(any("sge_unit_mismatch" in e for e in errs))

            # verify_metals_metrics.py blocks with exit 2 on wrong COMEX unit
            bad_phys_path = Path(tmp) / "bad_phys.json"
            macro_path = Path(tmp) / "macro.json"
            cot_path = Path(tmp) / "cot.json"
            ver_out = Path(tmp) / "verified.json"
            bad_phys = copy.deepcopy(self.phys_xau_fixture)
            bad_phys["comex_inventory"]["unit"] = "metric_tonnes"
            bad_phys_path.write_text(json.dumps(bad_phys), encoding="utf-8")
            macro_path.write_text(json.dumps(self.macro_fixture), encoding="utf-8")
            cot_path.write_text(json.dumps(self.cot_xau_fixture), encoding="utf-8")

            rc_unit = verify_mod.main([
                "--asset", "XAU",
                "--macro", str(macro_path),
                "--cot", str(cot_path),
                "--physical", str(bad_phys_path),
                "--output", str(ver_out),
            ])
            self.assertEqual(rc_unit, 2)
            self.assertFalse(ver_out.exists())

    def test_drill_c_html_502_on_cme_xls_and_empty_json_zero_retries(self) -> None:
        """Drill C: HTML 502 on CME .xls or empty [] on CFTC/FRED -> exits 2 with 0 retries."""
        import types
        from unittest import mock

        # 1) HTML 502 on CME .xls -> 0 retries, exits 2
        cme_calls = {"count": 0}
        html_502 = b"<!DOCTYPE html><html><head><title>502 Bad Gateway</title></head><body>502</body></html>"

        def fake_cme_get(url, **kwargs):
            cme_calls["count"] += 1
            return _FakeResponse(html_502, status_code=502, headers={"Content-Type": "text/html"}, url=url)

        fake_cffi = types.ModuleType("curl_cffi")
        fake_cffi_req = types.ModuleType("curl_cffi.requests")
        fake_cffi_req.get = fake_cme_get
        fake_cffi.requests = fake_cffi_req

        fake_req_for_phys = _make_fake_requests_module(
            lambda url, **kwargs: _FakeResponse("[]", status_code=200, headers={"Content-Type": "application/json"}, url=url)
        )
        fake_ak = types.ModuleType("akshare")
        fake_ak.spot_hist_sge = lambda symbol="Au99.99": _FakeDataFrame(["date", "close"], [])

        with tempfile.TemporaryDirectory() as tmp:
            phys_ws = Path(tmp) / "phys_ws"
            raw_dir = Path(tmp) / "raw"
            phys_out = phys_ws / "raw_physical.json"
            with mock.patch.dict(
                sys.modules,
                {
                    "curl_cffi": fake_cffi,
                    "curl_cffi.requests": fake_cffi_req,
                    "requests": fake_req_for_phys,
                    "akshare": fake_ak,
                },
            ):
                rc_phys = self.phys_mod.main([
                    "--asset", "XAU",
                    "--out", str(phys_out),
                    "--raw-dir", str(raw_dir),
                    "--now-utc", "2026-12-24T23:00:00Z",
                ])
            self.assertEqual(rc_phys, 2)
            self.assertEqual(cme_calls["count"], 1, "HTML 502 on CME .xls must fail fast with 0 retries")

            # 2) Empty [] on CFTC Socrata -> 0 retries, exits 2
            cftc_calls = {"count": 0}

            def fake_cftc_empty(url, params=None, headers=None, timeout=25):
                cftc_calls["count"] += 1
                return _FakeResponse("[]", status_code=200, headers={"Content-Type": "application/json"}, url=url)

            cot_ws = Path(tmp) / "cot_ws"
            cot_out = cot_ws / "raw_cot.json"
            with mock.patch.dict(sys.modules, {"requests": _make_fake_requests_module(fake_cftc_empty)}):
                rc_cot = self.cot_mod.main([
                    "--asset", "XAU",
                    "--out", str(cot_out),
                    "--raw-dir", str(raw_dir),
                    "--now-utc", "2026-12-24T23:00:00Z",
                ])
            self.assertEqual(rc_cot, 2)
            self.assertEqual(cftc_calls["count"], 1, "Empty [] on CFTC must fail fast with 0 retries")

            # 3) Empty [] on FRED -> 0 retries, non_retryable
            fred_calls = {"count": 0}

            def fake_fred_empty(url, params=None, headers=None, timeout=20):
                fred_calls["count"] += 1
                return _FakeResponse("[]", status_code=200, headers={"Content-Type": "application/json"}, url=url)

            with mock.patch.dict(sys.modules, {"requests": _make_fake_requests_module(fake_fred_empty)}):
                fred_res = self.macro_mod.fetch_fred_series("DFII10")
            self.assertFalse(fred_res["is_valid"])
            self.assertIn("non_retryable", str(fred_res["invalid_reason"]))
            self.assertEqual(fred_calls["count"], 1, "Empty [] on FRED must fail fast with 0 retries")

    def test_drill_d_concurrent_snapshot_lock_dedup_and_venue_cutoffs(self) -> None:
        """Drill D: Concurrent snapshot reuse under lock + dedup ledger + venue UTC cutoff checks."""
        import threading

        with tempfile.TemporaryDirectory() as tmp:
            raw_dir = Path(tmp) / "raw"
            lock_path = raw_dir / ".metals.lock"
            results: list[dict] = []
            payload_bytes = b'{"series":"DFII10","value":2.15}'
            secret_url = "https://api.stlouisfed.org/fred/series/observations?series_id=DFII10&api_key=SUPERSECRET999"

            def worker() -> None:
                with self.dg.acquire_snapshot_lock(lock_path, timeout_sec=10.0):
                    meta = self.dg.save_immutable_snapshot(
                        raw_dir=raw_dir,
                        as_of="2026-12-24",
                        source_name="fred_DFII10",
                        raw_bytes=payload_bytes,
                        http_status=200,
                        url=secret_url,
                        headers={"Authorization": "Bearer TOPSECRET", "Content-Type": "application/json"},
                    )
                    results.append(meta)

            threads = [threading.Thread(target=worker) for _ in range(4)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()

            self.assertEqual(len(results), 4)
            shas = {r["sha256"] for r in results}
            self.assertEqual(len(shas), 1)
            reused_flags = [r["reused"] for r in results]
            self.assertEqual(reused_flags.count(False), 1)
            self.assertEqual(reused_flags.count(True), 3)
            # Secrets must be redacted in *.meta.json
            meta_text = (raw_dir / "2026-12-24" / "fred_DFII10.meta.json").read_text(encoding="utf-8")
            self.assertNotIn("SUPERSECRET999", meta_text)
            self.assertNotIn("TOPSECRET", meta_text)
            self.assertIn("REDACTED", meta_text)

            # Dedup ledger
            ledger = Path(tmp) / "dedup_ledger.json"
            self.assertTrue(self.dg.check_and_record_dedup(ledger, "telegram", "metals_daily", "2026-12-24", "report"))
            self.assertFalse(self.dg.check_and_record_dedup(ledger, "telegram", "metals_daily", "2026-12-24", "report"))

        # Venue UTC cutoff checks & config files
        venues_cfg = json.loads((SCRIPTS_DIR / "calendars" / "metals_venues.json").read_text(encoding="utf-8"))
        self.assertEqual(venues_cfg["venues"]["COMEX"]["cutoff_utc"], "22:00")
        self.assertEqual(venues_cfg["venues"]["LBMA"]["cutoff_utc"], "15:30")
        self.assertEqual(venues_cfg["venues"]["SGE"]["day_session_cutoff_utc"], "07:30")
        self.assertEqual(venues_cfg["venues"]["SGE"]["night_session_cutoff_utc"], "18:30")
        self.assertEqual(venues_cfg["venues"]["CFTC"]["cutoff_et"], "15:30")

        contract_cfg = json.loads((SCRIPTS_DIR / "schema_contract.json").read_text(encoding="utf-8"))
        self.assertEqual(contract_cfg["comex_inventory"]["unit"], "troy_oz")
        self.assertEqual(contract_cfg["sge"]["XAU"]["unit"], "cny_per_g")
        self.assertEqual(contract_cfg["sge"]["XAG"]["unit"], "cny_per_kg")

        # COMEX cutoff 22:00 UTC: before cutoff -> previous trading day; after cutoff -> same day
        exp_before, _ = self.dg.compute_expected_as_of(dt.datetime(2026, 12, 24, 21, 59, tzinfo=dt.timezone.utc), venue="COMEX")
        exp_after, _ = self.dg.compute_expected_as_of(dt.datetime(2026, 12, 24, 22, 0, tzinfo=dt.timezone.utc), venue="COMEX")
        self.assertEqual(exp_before, "2026-12-23")
        self.assertEqual(exp_after, "2026-12-24")

        # LBMA cutoff 15:30 UTC
        lbma_before, _ = self.dg.compute_expected_as_of(dt.datetime(2026, 12, 24, 15, 29, tzinfo=dt.timezone.utc), venue="LBMA")
        lbma_after, _ = self.dg.compute_expected_as_of(dt.datetime(2026, 12, 24, 15, 30, tzinfo=dt.timezone.utc), venue="LBMA")
        self.assertEqual(lbma_before, "2026-12-23")
        self.assertEqual(lbma_after, "2026-12-24")

        # SGE day cutoff 07:30 UTC
        sge_before, _ = self.dg.compute_expected_as_of(dt.datetime(2026, 12, 24, 7, 29, tzinfo=dt.timezone.utc), venue="SGE")
        sge_after, _ = self.dg.compute_expected_as_of(dt.datetime(2026, 12, 24, 7, 30, tzinfo=dt.timezone.utc), venue="SGE")
        self.assertEqual(sge_before, "2026-12-23")
        self.assertEqual(sge_after, "2026-12-24")


if __name__ == "__main__":
    unittest.main()
