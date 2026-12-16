#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Isolated unittest suite for studies/venturi-physical-operators (zero bare asserts)."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

_STUDY_DIR = Path(__file__).resolve().parent
if str(_STUDY_DIR) not in sys.path:
    sys.path.insert(0, str(_STUDY_DIR))

import verify_venturi_operators as vvo  # noqa: E402


class TestVenturiPhysicalOperators(unittest.TestCase):
    def test_full_verifier_deterministic(self) -> None:
        r1 = vvo.run_all_checks()
        r2 = vvo.run_all_checks()
        self.assertTrue(r1["overall_pass"])
        self.assertEqual(r1, r2)

    def test_porpoise_and_coprime(self) -> None:
        p = vvo.verify_venturi_porpoise_clamp()
        self.assertTrue(p["porpoise_separation_ok"])
        self.assertEqual(p["amp_unclamped_exact"], "15/1")
        self.assertEqual(p["amp_clamped_settled_exact"], "0/1")
        self.assertGreaterEqual(p["clamps_clamped"], 1)
        self.assertEqual(p["amp_low_floor_exact"], "15/1")

        c = vvo.verify_coprime_blade_antiresonance()
        self.assertTrue(c["coprime_separation_ok"])
        self.assertEqual(c["amp_drop_7_11_vs_8_8_exact"], "8/1")
        self.assertEqual(c["power_drop_7_11_vs_8_8_exact"], "64/1")

    def test_oswatitsch_whitcomb_betz_cavitation(self) -> None:
        o = vvo.verify_oswatitsch_and_whitcomb()
        self.assertTrue(o["all_ok"])
        self.assertEqual(o["skew_penalty_exact"], "7/4")
        self.assertEqual(o["whitcomb_unwaisted_exact"], "46/1")
        self.assertEqual(o["whitcomb_waisted_exact"], "0/1")

        b = vvo.verify_betz_extraction_and_choking()
        self.assertTrue(b["betz_all_ok"])
        self.assertEqual(b["betz_max_cp_exact"], "16/27")
        self.assertEqual(b["cp_at_2_3_outside_validity_exact"], "8/27")

        cav = vvo.verify_had4_cavitation_shroud()
        self.assertTrue(cav["cavitation_cured_ok"])
        self.assertEqual(cav["cav_margin_raw"], -2)
        self.assertEqual(cav["cav_margin_shroud"], 10)

    def test_receiving_gate_controls(self) -> None:
        g = vvo.verify_planted_controls(
            vvo.verify_venturi_porpoise_clamp(),
            vvo.verify_coprime_blade_antiresonance(),
            vvo.verify_oswatitsch_and_whitcomb(),
            vvo.verify_betz_extraction_and_choking(),
            vvo.verify_had4_cavitation_shroud(),
        )
        self.assertTrue(g["all_controls_ok"])
        self.assertEqual(g["gate_faults_rejected"], 6)
        self.assertTrue(g["arithmetic_guard_rejected"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
