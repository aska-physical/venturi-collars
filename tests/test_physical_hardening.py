#!/usr/bin/env python3
"""Zero-bare-assert R5 physical hardening regression tests for aska-physical/venturi-collars (v1.2.0).

Verifies:
  1. Pure dimensionless supercritical Hopf amplitude scaling (deleted v1.0.0's unexplained '+ 6.0' m^2/s^2
     denominator constant), updating 1.8 m/s model output from 1.341 -> 1.991 mm and 0.104 -> 0.229 mW
     (and verifying Control #6 directly guards default evaluate_venturi_collar).
  2. Continuous Gibson/Idelchik conical expansion + conservative in-repo area-ratio stall-intensification
     heuristic and sharp-edged orifice/baffle vena-contracta transition heuristic (zero 8 deg or 15 deg
     step cliffs; interior friction/stall optimum near 4 deg; strict K increase with both 2*theta past
     optimum and area ratio AR=1/beta).
  3. Fail-closed incompressible throat Mach validity gate (Ma_throat <= 0.30) and overflow-safe
     strict_finite_pow guards converting extreme library OverflowErrors into CheckFailure.
  4. Reed bending stiffness split: the PVDF films, not the M55J core, carry most of it.
  5. Zero bare assert statements across verify.py and this test file.
"""

from __future__ import annotations

import ast
import math
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import verify


class TestVenturiCollarsPhysicalHardening(unittest.TestCase):
    def test_zero_bare_asserts_in_verify_and_tests(self) -> None:
        for rel in ("verify.py", "tests/test_physical_hardening.py", "tests/test_verify_O_safety.py", "tests/test_verify_nan_zoneb.py"):
            tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
            self.assertEqual([n.lineno for n in ast.walk(tree) if isinstance(n, ast.Assert)], [], f"bare assert in {rel}")

    def test_supercritical_hopf_amplitude_deletes_naked_plus6(self) -> None:
        # Clean dimensionless Hopf factor at 1.8 m/s turndown vs legacy U_sat = sqrt(6)
        r_clean = verify.evaluate_venturi_collar(0.20, 0.64, 7.0, 1.8, hybrid_em_coil=True)
        r_legacy = verify.evaluate_venturi_collar(0.20, 0.64, 7.0, 1.8, hybrid_em_coil=True, U_sat_m_s=math.sqrt(6.0))

        self.assertAlmostEqual(r_clean["tip_amp_mm"], 1.991, places=3)
        self.assertAlmostEqual(r_legacy["tip_amp_mm"], 1.341, places=3)
        self.assertAlmostEqual(r_clean["P_total_harvested_mW"], 0.2291, places=3)
        self.assertAlmostEqual(r_legacy["P_total_harvested_mW"], 0.1040, places=3)

        # Power scales strictly as amplitude squared: (1.341 / 1.991)^2 ~= 0.4538
        amp_sq_ratio = (r_legacy["tip_amp_mm"] / r_clean["tip_amp_mm"]) ** 2
        pwr_ratio = r_legacy["P_total_harvested_mW"] / r_clean["P_total_harvested_mW"]
        self.assertAlmostEqual(pwr_ratio, amp_sq_ratio, delta=0.002)
        self.assertLess(pwr_ratio, 0.46)

        # Dimensional invariance check: doubling both U_t, U_c, and U_sat leaves vel_factor invariant
        vf1 = verify.supercritical_vel_factor(3.0, 2.0, U_sat_m_s=1.5)
        vf2 = verify.supercritical_vel_factor(6.0, 4.0, U_sat_m_s=3.0)
        self.assertAlmostEqual(vf1, vf2, places=12)

        # Sub-critical throat speed returns exactly 0.0
        self.assertEqual(verify.supercritical_vel_factor(2.0, 2.23), 0.0)
        self.assertEqual(verify.supercritical_vel_factor(2.23, 2.23), 0.0)

    def test_diffuser_stall_is_continuous_and_depends_on_angle_and_area_ratio(self) -> None:
        # 1. Straight duct beta=1.0 gives exact zero minor loss even at theta=0.0
        k_straight, stall_straight = verify.compute_venturi_loss_coeff(1.0, 0.0)
        self.assertEqual(k_straight, 0.0)
        self.assertEqual(stall_straight, 0.0)

        # 2. C0 continuity across former 8 deg cliff AND 15 deg vena-contracta transition AND 45..90 deg
        for boundary in (8.0, 15.0, 45.0):
            k_lo, _ = verify.compute_venturi_loss_coeff(0.64, boundary)
            k_hi, _ = verify.compute_venturi_loss_coeff(0.64, boundary + 0.01)
            self.assertLess(abs(k_hi - k_lo), 0.002, msg=f"discontinuity detected near {boundary} deg: {k_lo} -> {k_hi}")

        # 90 deg flat orifice plate does not overflow tan(pi/2)
        k_90, s_90 = verify.compute_venturi_loss_coeff(0.64, 90.0)
        self.assertTrue(math.isfinite(k_90) and k_90 > 2.0)
        self.assertEqual(s_90, 1.0)

        # 3. Physical interior friction-vs-stall optimum near 4 deg, then strictly increasing with stall
        k_1, _ = verify.compute_venturi_loss_coeff(0.64, 1.0)
        k_4, _ = verify.compute_venturi_loss_coeff(0.64, 4.0)
        k_7, _ = verify.compute_venturi_loss_coeff(0.64, 7.0)
        k_10, _ = verify.compute_venturi_loss_coeff(0.64, 10.0)
        k_15, _ = verify.compute_venturi_loss_coeff(0.64, 15.0)
        k_25, _ = verify.compute_venturi_loss_coeff(0.64, 25.0)
        k_45, _ = verify.compute_venturi_loss_coeff(0.64, 45.0)
        self.assertGreater(k_1, k_4)
        self.assertLess(k_4, k_7)
        self.assertLess(k_7, k_10)
        self.assertLess(k_10, k_15)
        self.assertLess(k_15, k_25)
        self.assertLess(k_25, k_45)

        # 4. In-repo area-ratio stall-intensification heuristic: at 10 deg, higher AR (smaller beta) has higher stall factor
        _, stall_b80 = verify.compute_venturi_loss_coeff(0.80, 10.0)
        _, stall_b64 = verify.compute_venturi_loss_coeff(0.64, 10.0)
        _, stall_b50 = verify.compute_venturi_loss_coeff(0.50, 10.0)
        _, stall_b35 = verify.compute_venturi_loss_coeff(0.35, 10.0)
        self.assertLess(stall_b80, stall_b64)
        self.assertLess(stall_b64, stall_b50)
        self.assertLess(stall_b50, stall_b35)

    def test_extreme_overflow_inputs_raise_checkfailure(self) -> None:
        with self.assertRaises(verify.CheckFailure):
            verify.compute_venturi_loss_coeff(1e-200, 7.0)
        with self.assertRaises(verify.CheckFailure):
            verify.evaluate_venturi_collar(0.2, 1e-200, 7.0, 0.0)
        with self.assertRaises(verify.CheckFailure):
            verify.evaluate_venturi_collar(0.2, 0.64, 7.0, 4.0, U_sat_m_s=1e200)
        with self.assertRaises(verify.CheckFailure):
            verify.supercritical_vel_factor(4.0, 2.0, U_sat_m_s=1e200)

    def test_control6_guards_default_u_sat_zero(self) -> None:
        orig_eval = verify.evaluate_venturi_collar

        def poisoned_default_eval(*args, **kwargs):
            if "U_sat_m_s" not in kwargs:
                kwargs["U_sat_m_s"] = math.sqrt(6.0)
            return orig_eval(*args, **kwargs)

        try:
            verify.evaluate_venturi_collar = poisoned_default_eval
            with self.assertRaises(verify.CheckFailure) as ctx:
                verify.run_verification()
            self.assertIn("unexplained_plus6_denominator_preserves_turndown_harvest_within_50pct", str(ctx.exception))
        finally:
            verify.evaluate_venturi_collar = orig_eval

    def test_incompressible_mach_gate_and_angle_bounds_fail_closed(self) -> None:
        # Tight contraction beta=0.05 at 6.0 m/s -> U_throat = 120 m/s, Ma = 0.350 > 0.30 -> rejected!
        with self.assertRaises(verify.CheckFailure) as ctx1:
            verify.evaluate_venturi_collar(0.20, 0.05, 7.0, 6.0, hybrid_em_coil=True)
        self.assertIn("Mach", str(ctx1.exception))

        # Supersonic throat beta=0.01 at 6.0 m/s -> U_throat = 600 m/s, Ma = 1.75 -> rejected!
        with self.assertRaises(verify.CheckFailure) as ctx2:
            verify.evaluate_venturi_collar(0.20, 0.01, 7.0, 6.0, hybrid_em_coil=True)
        self.assertIn("Mach", str(ctx2.exception))

        # High duct speed crossing exact Ma = 0.30 boundary
        u_just_below = 0.299 * verify.A_SOUND_M_S * 0.64
        u_just_above = 0.301 * verify.A_SOUND_M_S * 0.64
        r_ok = verify.evaluate_venturi_collar(0.20, 0.64, 7.0, u_just_below, hybrid_em_coil=True)
        self.assertLess(r_ok["Ma_throat"], 0.30)
        with self.assertRaises(verify.CheckFailure) as ctx3:
            verify.evaluate_venturi_collar(0.20, 0.64, 7.0, u_just_above, hybrid_em_coil=True)
        self.assertIn("Mach", str(ctx3.exception))

        # Invalid angles and saturation speed fail closed
        for bad_call in (
            (0.20, 0.64, 0.0, 4.0, True, 6, 0.0),      # beta < 1 with 0 deg diffuser cannot expand in finite length
            (0.20, 0.64, 90.1, 4.0, True, 6, 0.0),     # > 90 deg diffuser half-angle
            (0.20, 0.64, 7.0, 4.0, True, 6, -1.0),     # negative U_sat
            (0.20, 0.64, 7.0, 4.0, True, 6, float("nan")),
            (0.20, 0.64, 7.0, 4.0, True, 6, float("inf")),
        ):
            with self.assertRaises(verify.CheckFailure):
                verify.evaluate_venturi_collar(*bad_call)

    def test_reed_stiffness_is_mostly_pvdf_not_carbon(self) -> None:
        cert = verify.run_verification()
        split = cert["reed_bending_stiffness_split"]
        # Independent route: films = solid 203 um strip minus the 35 um core slot.
        w, tc, h = 0.030, 35e-6, 35e-6 + 2.0 * 84e-6
        ei_core = 95.0e9 * w * tc**3 / 12.0
        ei_films = 2.8e9 * w * (h**3 - tc**3) / 12.0
        self.assertAlmostEqual(split["EI_carbon_core_uN_m2"], ei_core * 1e6, places=3)
        self.assertAlmostEqual(split["EI_pvdf_films_uN_m2"], ei_films * 1e6, places=3)
        self.assertAlmostEqual(split["carbon_share_of_EI"], ei_core / (ei_core + ei_films), places=4)
        self.assertAlmostEqual(split["carbon_share_of_EI"], 0.1488, places=4)
        # Even with the core at its stiffest +-30 bound the films still carry most of the bending.
        self.assertLess(split["E_core_pm30_edges_free_GPa"], split["E_core_used_GPa"])
        self.assertLess(split["E_core_used_GPa"], split["E_core_pm30_edges_held_GPa"])
        self.assertAlmostEqual(split["carbon_share_of_EI_edges_free"], 0.0977, places=4)
        self.assertAlmostEqual(split["carbon_share_of_EI_edges_held"], 0.2638, places=4)
        ei_along = ei_core * 338.0 / 95.0
        self.assertAlmostEqual(split["carbon_share_of_EI_all_fibers_along_reed"], ei_along / (ei_along + ei_films), places=4)
        self.assertAlmostEqual(split["E_pvdf_below_which_core_carries_half_GPa"], 2.8 * ei_core / ei_films, places=3)
        # The published peak strain is at the PVDF face; the carbon sees 17.5 / 101.5 of it.
        self.assertAlmostEqual(cert["hybrid_cfrp_pcb_coil_sweep"][2]["peak_cfrp_strain_pct"], split["peak_pvdf_surface_strain_at_tip_stop_pct"], places=4)
        self.assertAlmostEqual(split["peak_carbon_strain_at_tip_stop_pct"], 0.0292 * 17.5 / 101.5, places=4)

    def test_angle_ply_bounds_limits(self) -> None:
        free0, held0 = verify.angle_ply_modulus_bounds(0.0)
        self.assertAlmostEqual(free0, 338.0e9, delta=1.0)
        self.assertGreater(held0, free0)
        self.assertAlmostEqual(verify.angle_ply_modulus_bounds(90.0)[0], 6.4e9, delta=1.0)
        # +-45: free modulus = 4 G / (1 + G / A) with A = (Q11 + Q22 + 2 Q12) / 4
        d = 1.0 - 0.28**2 * 6.4 / 338.0
        a = (338.0 + 6.4 + 2.0 * 0.28 * 6.4) / d / 4.0
        self.assertAlmostEqual(verify.angle_ply_modulus_bounds(45.0)[0] / 1e9, 4.0 * 4.4 / (1.0 + 4.4 / a), places=6)

    def test_carbon_spring_control_trips_when_the_core_does_dominate(self) -> None:
        # A 0.45 GPa film is below the 0.49 GPa break-even, so the core then carries over half of EI.
        orig = verify.E_PVDF_PA
        try:
            verify.E_PVDF_PA = 0.45e9
            with self.assertRaises(verify.CheckFailure) as ctx:
                verify.run_verification()
            self.assertIn("carbon_core_is_the_main_bending_spring_of_the_reed", str(ctx.exception))
        finally:
            verify.E_PVDF_PA = orig

    def test_typed_in_power_inputs_are_recorded(self) -> None:
        p = verify.run_verification()["power_setting_assumptions"]
        # 1.8 m/s duct = 2.8125 m/s throat; onset reaches it at 0.95 * 2.8125 / 2.2329
        self.assertAlmostEqual(p["onset_prefactor_above_which_1p8ms_gives_zero"], 1.197, places=3)
        try:
            verify.ONSET_PREFACTOR = 1.196
            self.assertGreater(verify.evaluate_venturi_collar(0.20, 0.64, 7.0, 1.8)["tip_amp_mm"], 0.0)
            verify.ONSET_PREFACTOR = 1.198
            self.assertEqual(verify.evaluate_venturi_collar(0.20, 0.64, 7.0, 1.8)["P_total_harvested_mW"], 0.0)
            verify.ONSET_PREFACTOR = 2.1
            self.assertAlmostEqual(verify.evaluate_venturi_collar(0.20, 0.64, 7.0, 4.0)["P_total_harvested_mW"], p["P_total_at_4ms_if_onset_prefactor_2p1_mW"], places=3)
        finally:
            verify.ONSET_PREFACTOR = 0.95
        # Matched-load coil damper k^2/(2R) = 0.0407 N s/m against 2 m omega with 0.529 g at 5.32 Hz
        zeta = (1.85**2 / 84.0) / (2.0 * 5.294e-4 * 2.0 * math.pi * 5.322)
        self.assertAlmostEqual(p["coil_damping_ratio_at_matched_load_not_in_model"], zeta, delta=0.01)
        self.assertGreater(zeta, 1.0)
        self.assertAlmostEqual(p["coil_share_of_power_at_4ms"], 1.0 - 0.0277 / 0.9244, places=3)
        self.assertGreater(p["tip_amp_without_stop_at_4ms_mm"], p["assumed_tip_stop_mm"])

    def test_certificate_controls_and_diagnostics_are_consistent(self) -> None:
        cert = verify.run_verification()
        self.assertEqual(cert["certificate_version"], "1.2.0")
        self.assertEqual(len(cert["must_fail_controls"]), 9)
        self.assertTrue(all(c["rejected"] for c in cert["must_fail_controls"]))
        diag = cert["physical_hardening_diagnostics"]
        self.assertLess(diag["turndown_1p8ms_legacy_plus6_power_ratio"], 0.46)
        self.assertLess(diag["diffuser_loss_4deg_opt_K"], diag["diffuser_loss_7deg_design_K"])
        self.assertLess(diag["diffuser_loss_7deg_design_K"], diag["diffuser_loss_15deg_stall_K"])
        self.assertLess(diag["diffuser_loss_15deg_stall_K"], diag["diffuser_loss_25deg_stall_K"])


if __name__ == "__main__":
    unittest.main()
