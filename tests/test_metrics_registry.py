#!/usr/bin/env python3
"""
Offline Unit & Parity Tests for agy-metals Apache Ossie Certified Metric Registry.
Compatible with both `python3 -m unittest` and `pytest`.
"""

from __future__ import annotations

import copy
import json
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
FIXTURES_DIR = REPO_ROOT / "tests" / "fixtures"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import validate_metrics_registry as vmr  # noqa: E402


class TestMetalsMetricRegistry(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry_path = SCRIPTS_DIR / "metrics_registry.yaml"
        cls.registry = vmr.load_registry(cls.registry_path)
        cls.macro = json.loads((FIXTURES_DIR / "sample_macro.json").read_text(encoding="utf-8"))
        cls.cot_xau = json.loads((FIXTURES_DIR / "sample_cot_xau.json").read_text(encoding="utf-8"))
        cls.phys_xau = json.loads((FIXTURES_DIR / "sample_physical_xau.json").read_text(encoding="utf-8"))
        cls.cot_xag = json.loads((FIXTURES_DIR / "sample_cot_xag.json").read_text(encoding="utf-8"))
        cls.phys_xag = json.loads((FIXTURES_DIR / "sample_physical_xag.json").read_text(encoding="utf-8"))

    def test_ossie_structure_and_15_certified_metrics(self) -> None:
        errors = vmr.validate_ossie_structure(self.registry, expected_min_metrics=15)
        self.assertEqual(errors, [], f"Registry structure errors: {errors}")
        self.assertEqual(len(self.registry["metrics"]), 15)
        self.assertTrue(str(self.registry["version"]).startswith("0.3."))

    def test_all_15_formulas_match_verify_metals_metrics(self) -> None:
        checks, failures = vmr.verify_metals_parity(
            self.registry,
            self.macro,
            self.cot_xau,
            self.phys_xau,
            self.cot_xag,
            self.phys_xag,
        )
        self.assertEqual(len(checks), 15)
        self.assertEqual(failures, [], f"Formula parity failures: {failures}")

    def test_negative_vat_drift_is_caught(self) -> None:
        mutated = copy.deepcopy(self.registry)
        for m in mutated["metrics"]:
            if m["name"] == "sge_ag_td_spread_usd_ex_vat":
                vmr.get_agy_extension(m)["vat_rate"] = 0.10
        _, failures = vmr.verify_metals_parity(
            mutated,
            self.macro,
            self.cot_xau,
            self.phys_xau,
            self.cot_xag,
            self.phys_xag,
        )
        self.assertTrue(
            any("sge_ag_td_spread_usd_ex_vat" in f for f in failures),
            f"Expected VAT drift failure, got: {failures}",
        )

    def test_negative_weight_drift_is_caught(self) -> None:
        mutated = copy.deepcopy(self.registry)
        for m in mutated["metrics"]:
            if m["name"] == "dual_regime_pillar_weights":
                vmr.get_agy_extension(m)["xau_weights"]["macro_opportunity_cost"] = 0.40
        _, failures = vmr.verify_metals_parity(
            mutated,
            self.macro,
            self.cot_xau,
            self.phys_xau,
            self.cot_xag,
            self.phys_xag,
        )
        self.assertTrue(
            any("dual_regime_pillar_weights" in f for f in failures),
            f"Expected pillar weight drift failure, got: {failures}",
        )

    def test_parser_rejects_duplicate_keys_and_legacy_wrapper(self) -> None:
        with self.assertRaises(ValueError):
            vmr.parse_yaml_stdlib('version: "0.3.0.dev0"\nversion: "0.3.0.dev0"\n')

        bad = copy.deepcopy(self.registry)
        bad["semantic_model"] = {"name": "legacy"}
        errors = vmr.validate_ossie_structure(bad, expected_min_metrics=15)
        self.assertTrue(any("semantic_model" in e for e in errors))

    def test_cli_check_fixtures_exits_zero(self) -> None:
        rc = vmr.main(["--registry", str(self.registry_path), "--check-fixtures"])
        self.assertEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()
