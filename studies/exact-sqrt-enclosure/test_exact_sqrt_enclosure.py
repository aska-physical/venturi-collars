#!/usr/bin/env python3
"""Unit and mathematical-invariant tests for the Venturi exact-sqrt certifier.

Verifies strict isqrt bracketing, exact rational-square detection (including
non-decimal thirds), exact rational monotonicity and containment across all 94
certified cases, the unimodal corner-safe interior-cavitation counterexample,
the coupled fan-curve operating-envelope identity, fail-closed parser guards,
and reproducible IEEE-754 binary64 precision-cliff flips.

Zero floating-point literals, zero ast.Div, zero bare asserts, pure stdlib.
"""

from __future__ import annotations

from fractions import Fraction as Q
import json
from math import isqrt
from pathlib import Path
import subprocess
import sys
import unittest

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import venturi_sqrt_enclosure as vse


def _exact_point_eval(
    beta: Q,
    rho: Q,
    p1: Q,
    pv: Q,
    dp_perm: Q,
    zeta_c: Q,
    k_f: Q,
    alpha: Q,
    a_sound_sq: Q,
    v_ref: Q,
) -> dict[str, Q]:
    """Evaluate exact rational point algebraic quantities (zero floats)."""
    one = Q(1, 1)
    two = Q(2, 1)
    r = vse.qsq(beta)
    k_tot = zeta_c + vse.qsq(one - r) + k_f + alpha
    k_contr = one - vse.qsq(r) + zeta_c
    q2 = vse.qdiv(dp_perm, k_tot)
    v2_sq = vse.qdiv(two * q2, rho)
    v1_sq = vse.qsq(r) * v2_sq
    contr_drop = k_contr * q2
    p2 = p1 - contr_drop
    subcool = p1 - pv
    m_cav = p2 - pv
    sigma_cav = vse.qdiv(subcool, q2) - k_contr
    v2_cav_sq = vse.qdiv(two * subcool, rho * k_contr)
    mach2_sq = vse.qdiv(v2_sq, a_sound_sq)
    chi_sq = vse.qdiv(v1_sq, vse.qsq(v_ref))
    eta_sq = vse.qdiv(contr_drop, subcool)
    one_m_r2 = one - vse.qsq(r)
    cd_sq = vse.qdiv(one_m_r2, one_m_r2 + zeta_c)
    phi_sq = vse.qdiv(one, k_contr)
    return {
        "r": r,
        "k_tot": k_tot,
        "k_contr": k_contr,
        "q2": q2,
        "v2_sq": v2_sq,
        "v1_sq": v1_sq,
        "p2": p2,
        "m_cav": m_cav,
        "sigma_cav": sigma_cav,
        "v2_cav_sq": v2_cav_sq,
        "mach2_sq": mach2_sq,
        "chi_sq": chi_sq,
        "eta_sq": eta_sq,
        "cd_sq": cd_sq,
        "phi_sq": phi_sq,
    }


class TestStrictIsqrtBracketing(unittest.TestCase):
    def test_exact_rational_squares_including_non_decimal_thirds(self) -> None:
        exact_pairs = (
            (Q(0, 1), Q(0, 1)),
            (Q(1, 9), Q(1, 3)),
            (Q(9, 4), Q(3, 2)),
            (Q(16, 9), Q(4, 3)),
            (Q(49, 9), Q(7, 3)),
            (Q(9, 100), Q(3, 10)),
            (Q(121, 169), Q(11, 13)),
            (Q(10000, 9), Q(100, 3)),
        )
        for z, expected in exact_pairs:
            for bits in (16, 40, 120, 160):
                br = vse.sqrt_bracket(z, bits)
                self.assertTrue(br.exact_square, f"expected exact_square for {z}")
                self.assertEqual(br.lo, expected)
                self.assertEqual(br.hi, expected)
                self.assertEqual(vse.qsq(br.lo), z)
            br_dec = vse.sqrt_bracket_decimal_grid(z)
            self.assertTrue(br_dec.exact_square)
            self.assertEqual(br_dec.lo, expected)
            self.assertEqual(br_dec.hi, expected)

    def test_non_decimal_square_missed_by_naive_decimal_grid_floor(self) -> None:
        # Demonstrate why exact rational squareness must be tested before grid flooring:
        # 1/9 has exact root 1/3, which is not representable at denominator 10^6.
        grid = 10**6
        n = isqrt((1 * grid * grid) // 9)
        self.assertNotEqual(Q(n, grid) * Q(n, grid), Q(1, 9))
        br = vse.sqrt_bracket(Q(1, 9))
        self.assertTrue(br.exact_square)
        self.assertEqual(br.lo, Q(1, 3))
        self.assertEqual(br.hi, Q(1, 3))

    def test_strict_inequality_on_non_squares(self) -> None:
        non_squares = (
            Q(7, 3),
            Q(343, 12),
            Q(2, 1),
            Q(810, 727),
            Q(810, 1103),
            Q(10, 9),
            Q(235616381, 2000),
        )
        for z in non_squares:
            for bits in (16, 64, 120, 160):
                br = vse.sqrt_bracket(z, bits)
                self.assertFalse(br.exact_square, f"unexpected exact_square for {z}")
                self.assertLess(vse.qsq(br.lo), z)
                self.assertLess(z, vse.qsq(br.hi))
                self.assertEqual(br.hi - br.lo, Q(1, 1 << bits))

    def test_invalid_radicand_and_types_rejected(self) -> None:
        with self.assertRaises(ValueError):
            vse.sqrt_bracket(Q(-1, 4))
        with self.assertRaises(ValueError):
            vse.sqrt_bracket(Q(2, 1), bits=8)
        with self.assertRaises(ValueError):
            vse.sqrt_bracket(Q(2, 1), bits=200)
        with self.assertRaises(ValueError):
            vse.exact_q(True)  # type: ignore[arg-type]


class TestSuiteMonotonicityAndContainment(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.input_bytes = _HERE.joinpath("suite_input.vsq").read_bytes()
        cls.cert_bytes = _HERE.joinpath("certified_enclosures.vsq").read_bytes()
        cls.suite = vse.parse_suite_input(cls.input_bytes)
        cls.results = {c.case_id: vse.enclose_venturi_case(c, cls.suite.bits) for c in cls.suite.cases}
        cls.specs = {c.case_id: c for c in cls.suite.cases}

    def test_suite_counts_and_certificate_replay(self) -> None:
        summary = vse.verify_certificate(self.input_bytes, self.cert_bytes)
        self.assertEqual(len(self.suite.roots), 12)
        self.assertEqual(len(self.suite.cases), 94)
        n_safe = sum(1 for r in self.results.values() if r.verdict == vse.VERDICT_SAFE)
        n_viol = sum(1 for r in self.results.values() if r.verdict == vse.VERDICT_VIOLATION)
        n_unres = sum(1 for r in self.results.values() if r.verdict == vse.VERDICT_UNRESOLVED)
        n_rand_safe = sum(
            1 for c in self.suite.cases if c.case_id.startswith("rand_safe_") and self.results[c.case_id].verdict == vse.VERDICT_SAFE
        )
        n_rand_viol = sum(
            1
            for c in self.suite.cases
            if c.case_id.startswith("rand_viol_") and self.results[c.case_id].verdict == vse.VERDICT_VIOLATION
        )
        self.assertGreaterEqual(n_safe, 50)
        self.assertGreaterEqual(n_viol, 15)
        self.assertEqual(n_rand_safe, 60)
        self.assertEqual(n_rand_viol, 16)
        self.assertEqual(n_safe, 67)
        self.assertEqual(n_viol, 26)
        self.assertEqual(n_unres, 1)
        self.assertIn("cases=94 safe=67 violation=26 unresolved=1 interior_cav=1", summary)

    def test_monotonicity_and_containment_across_all_94_cases(self) -> None:
        for spec in self.suite.cases:
            res = self.results[spec.case_id]
            # Build exact rational sample points spanning corners, quarter-points, and interior witness.
            if spec.is_point:
                beta_pts = (spec.beta.lo,)
                param_profiles = (
                    (
                        spec.rho.lo,
                        spec.p1.lo,
                        spec.pv.lo,
                        spec.dp_perm.lo,
                        spec.zeta_c.lo,
                        spec.k_f.lo,
                        spec.alpha.lo,
                        spec.a_sound_sq.lo,
                    ),
                )
            else:
                span = spec.beta.hi - spec.beta.lo
                beta_list = [
                    spec.beta.lo,
                    spec.beta.lo + span * Q(1, 4),
                    spec.beta.lo + span * Q(1, 2),
                    spec.beta.lo + span * Q(3, 4),
                    spec.beta.hi,
                ]
                if res.interior.has_witness:
                    beta_list.append(res.interior.beta_wit)
                beta_pts = tuple(beta_list)
                # Include worst-case cavitation, worst-case Mach, worst-case choke, and midpoint profiles.
                def mid(iv: vse.IV) -> Q:
                    return (iv.lo + iv.hi) * Q(1, 2)

                param_profiles = (
                    (spec.rho.lo, spec.p1.lo, spec.pv.hi, spec.dp_perm.hi, spec.zeta_c.lo, spec.k_f.lo, spec.alpha.lo, spec.a_sound_sq.lo),
                    (spec.rho.hi, spec.p1.hi, spec.pv.lo, spec.dp_perm.lo, spec.zeta_c.hi, spec.k_f.hi, spec.alpha.hi, spec.a_sound_sq.hi),
                    (spec.rho.lo, spec.p1.lo, spec.pv.hi, spec.dp_perm.hi, spec.zeta_c.hi, spec.k_f.lo, spec.alpha.lo, spec.a_sound_sq.lo),
                    (spec.rho.hi, spec.p1.lo, spec.pv.hi, spec.dp_perm.lo, spec.zeta_c.hi, spec.k_f.hi, spec.alpha.hi, spec.a_sound_sq.hi),
                    (
                        mid(spec.rho),
                        mid(spec.p1),
                        mid(spec.pv),
                        mid(spec.dp_perm),
                        mid(spec.zeta_c),
                        mid(spec.k_f),
                        mid(spec.alpha),
                        mid(spec.a_sound_sq),
                    ),
                )

            for beta_p in beta_pts:
                for rho_p, p1_p, pv_p, dp_p, zc_p, kf_p, al_p, a_sq_p in param_profiles:
                    ev = _exact_point_eval(beta_p, rho_p, p1_p, pv_p, dp_p, zc_p, kf_p, al_p, a_sq_p, spec.v_ref)

                    # Algebraic identities at every exact realization.
                    self.assertEqual(ev["v1_sq"], vse.qsq(ev["r"]) * ev["v2_sq"])
                    self.assertEqual(ev["phi_sq"] * ev["k_contr"], Q(1, 1))
                    self.assertEqual(ev["phi_sq"] * (Q(1, 1) - vse.qsq(ev["r"])), ev["cd_sq"])

                    # Equivalence of the 4 cavitation criteria at every exact point.
                    self.assertEqual(ev["m_cav"] > 0, ev["sigma_cav"] > 0)
                    self.assertEqual(ev["m_cav"] > 0, ev["eta_sq"] < Q(1, 1))
                    self.assertEqual(ev["m_cav"] > 0, ev["v2_sq"] < ev["v2_cav_sq"])

                    # Direct rational interval containment.
                    self.assertLessEqual(res.k_tot.lo, ev["k_tot"], spec.case_id)
                    self.assertLessEqual(ev["k_tot"], res.k_tot.hi, spec.case_id)
                    self.assertLessEqual(res.k_contr.lo, ev["k_contr"], spec.case_id)
                    self.assertLessEqual(ev["k_contr"], res.k_contr.hi, spec.case_id)
                    self.assertLessEqual(res.q2.lo, ev["q2"], spec.case_id)
                    self.assertLessEqual(ev["q2"], res.q2.hi, spec.case_id)
                    self.assertLessEqual(res.p2.lo, ev["p2"], spec.case_id)
                    self.assertLessEqual(ev["p2"], res.p2.hi, spec.case_id)
                    self.assertLessEqual(res.m_cav.lo, ev["m_cav"], spec.case_id)
                    self.assertLessEqual(ev["m_cav"], res.m_cav.hi, spec.case_id)
                    self.assertLessEqual(res.sigma_cav.lo, ev["sigma_cav"], spec.case_id)
                    self.assertLessEqual(ev["sigma_cav"], res.sigma_cav.hi, spec.case_id)

                    # Exact squared containment for EVERY radical enclosure: L^2 <= x_true^2 <= U^2.
                    for siv, key in (
                        (res.v2, "v2_sq"),
                        (res.v1, "v1_sq"),
                        (res.v2_cav, "v2_cav_sq"),
                        (res.mach2, "mach2_sq"),
                        (res.chi, "chi_sq"),
                        (res.eta_cav, "eta_sq"),
                        (res.cd, "cd_sq"),
                        (res.phi_iso, "phi_sq"),
                    ):
                        self.assertLessEqual(vse.qsq(siv.lo), ev[key], f"{spec.case_id}.{key} lo")
                        self.assertLessEqual(ev[key], vse.qsq(siv.hi), f"{spec.case_id}.{key} hi")

                    # Soundness of SAFE verdict across every realization in the box.
                    if res.verdict == vse.VERDICT_SAFE:
                        self.assertGreater(ev["m_cav"], Q(0, 1), f"SAFE box cavitated: {spec.case_id}")
                        self.assertLessEqual(ev["mach2_sq"], vse.qsq(spec.mach_max), f"SAFE box Mach exceeded: {spec.case_id}")
                        self.assertGreaterEqual(ev["chi_sq"], Q(1, 1), f"SAFE box choked: {spec.case_id}")
                        self.assertLessEqual(al_p, spec.alpha_cap, f"SAFE box Betz exceeded: {spec.case_id}")

    def test_corner_safe_interior_cavitation_box(self) -> None:
        spec = self.specs["box_corner_safe_interior_cav"]
        res = self.results["box_corner_safe_interior_cav"]
        self.assertEqual(res.verdict, vse.VERDICT_VIOLATION)
        self.assertEqual(res.flags, vse.FLAG_INTERIOR_CAV)
        self.assertTrue(res.interior.has_witness)
        self.assertLess(spec.beta.lo, res.interior.beta_wit)
        self.assertLess(res.interior.beta_wit, spec.beta.hi)
        self.assertLess(res.interior.m_cav_wit, Q(-5300, 1))

        # Verify both endpoints strictly pass all safety gates with > +6600 Pa cavitation margin.
        for corner_beta in (spec.beta.lo, spec.beta.hi):
            ev = _exact_point_eval(
                corner_beta,
                spec.rho.lo,
                spec.p1.lo,
                spec.pv.hi,
                spec.dp_perm.hi,
                spec.zeta_c.lo,
                spec.k_f.lo,
                spec.alpha.lo,
                spec.a_sound_sq.lo,
                spec.v_ref,
            )
            self.assertGreater(ev["m_cav"], Q(6600, 1))
            self.assertLessEqual(ev["mach2_sq"], vse.qsq(spec.mach_max))
            self.assertGreaterEqual(ev["chi_sq"], Q(1, 1))

        # Verify exact cavitation margin at beta_wit matches reported m_cav_wit.
        ev_wit = _exact_point_eval(
            res.interior.beta_wit,
            spec.rho.lo,
            spec.p1.lo,
            spec.pv.hi,
            spec.dp_perm.hi,
            spec.zeta_c.lo,
            spec.k_f.lo,
            spec.alpha.lo,
            spec.a_sound_sq.lo,
            spec.v_ref,
        )
        self.assertEqual(ev_wit["m_cav"], res.interior.m_cav_wit)

    def test_coupled_fan_curve_equilibrium_identity(self) -> None:
        # Single-stage coupled fan-curve bridge: rho=6/5, u_ref=4, H=36, G=78/5, K_f=2/27,
        # beta=4/5 (r=16/25), alpha=1/9 gives load=332/45, s=36/(78/5 + 332/45)=810/517,
        # and chi^2 == s identically.
        spec = self.specs["venturi_coupled_safe_single"]
        res = self.results["venturi_coupled_safe_single"]
        self.assertEqual(res.verdict, vse.VERDICT_SAFE)
        self.assertEqual(res.flags, 0)
        ev = _exact_point_eval(
            spec.beta.lo,
            spec.rho.lo,
            spec.p1.lo,
            spec.pv.lo,
            spec.dp_perm.lo,
            spec.zeta_c.lo,
            spec.k_f.lo,
            spec.alpha.lo,
            spec.a_sound_sq.lo,
            spec.v_ref,
        )
        expected_s = Q(810, 517)
        self.assertEqual(ev["chi_sq"], expected_s)
        self.assertLess(vse.qsq(res.chi.lo), expected_s)
        self.assertLess(expected_s, vse.qsq(res.chi.hi))

        self.assertEqual(self.results["venturi_coupled_choked_high_load"].verdict, vse.VERDICT_VIOLATION)
        self.assertNotEqual(self.results["venturi_coupled_choked_high_load"].flags & vse.FLAG_DISCHARGE, 0)
        self.assertEqual(self.results["venturi_coupled_betz_violation"].verdict, vse.VERDICT_VIOLATION)
        self.assertNotEqual(self.results["venturi_coupled_betz_violation"].flags & vse.FLAG_EXTRACTION, 0)
        self.assertEqual(self.results["venturi_coupled_mach_violation"].verdict, vse.VERDICT_VIOLATION)
        self.assertNotEqual(self.results["venturi_coupled_mach_violation"].flags & vse.FLAG_MACH, 0)

    def test_exact_rational_roots_case_zero_width(self) -> None:
        res = self.results["exact_rational_roots_1_3"]
        self.assertEqual(res.verdict, vse.VERDICT_SAFE)
        for siv, expected in (
            (res.v2, Q(10, 3)),
            (res.v1, Q(6, 5)),
            (res.mach2, Q(1, 30)),
            (res.chi, Q(4, 3)),
            (res.cd, Q(1, 1)),
        ):
            self.assertTrue(siv.exact_lo and siv.exact_hi)
            self.assertEqual(siv.lo, expected)
            self.assertEqual(siv.hi, expected)

    def test_parser_fail_closed_on_malformed_inputs(self) -> None:
        valid_lines = self.input_bytes.decode("ascii").splitlines()

        def mutate_line(needle: str, replacement: str) -> bytes:
            out = list(valid_lines)
            for idx, ln in enumerate(out):
                if ln == needle:
                    out[idx] = replacement
                    return ("\n".join(out) + "\n").encode("ascii")
            raise RuntimeError(f"needle {needle!r} not found")

        bad_payloads = (
            b"VENTURI_SQRT_IN 2\n",
            self.input_bytes.replace(b"\n", b"\r\n", 1),
            self.input_bytes + b"trailing\n",
            mutate_line("root venturi_exact_1_9 1/9", "root venturi_exact_1_9 2/18"),
            mutate_line("root venturi_exact_0 0/1", "root venturi_exact_0 -0/1"),
            mutate_line("beta 2/3 2/3", "beta 1/1 1/1"),
            mutate_line("beta 2/3 2/3", "beta 0/1 2/3"),
            mutate_line("beta 79/100 81/100", "beta 81/100 79/100"),
            mutate_line("Pv 2339/1 2339/1", "Pv 101325/1 101325/1"),
        )
        for bad in bad_payloads:
            with self.assertRaises(ValueError):
                vse.parse_suite_input(bad)

    def test_float64_cliff_comparator_reproduces_flips(self) -> None:
        proc = subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                str(_HERE.joinpath("float64_cliff_comparator.py")),
                "--input",
                str(_HERE.joinpath("suite_input.vsq")),
                "--json",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, "")
        report = json.loads(proc.stdout)
        self.assertGreaterEqual(report["binary64_verdict_flips"], 4)
        for cid in (
            "cliff_cav_false_safe",
            "cliff_cav_false_alarm",
            "cliff_mach_false_safe",
            "cliff_discharge_false_safe",
            "exact_mach_ceiling",
        ):
            self.assertIn(cid, report["flipped_case_ids"])
        self.assertEqual(report["interior_cavitation_box"]["corner_only_verdict"], "SAFE")
        self.assertEqual(report["interior_cavitation_box"]["exact_verdict"], "VIOLATION")


if __name__ == "__main__":
    unittest.main()
