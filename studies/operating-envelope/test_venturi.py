"""Physical identities, sharp boundaries and dual replay of generated catalogues."""

from dataclasses import replace
from fractions import Fraction as Q
from itertools import product
import os
from pathlib import Path
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import venturi as v

PLANT = v.Plant(Q(6, 5), Q(3, 100), 72, 6, 36, 6, Q(48, 5), Q(6, 5),
                Q(135, 7), 9, Q(2, 27))
SPEED_PLANT = replace(PLANT, head=Q(856, 15), cap=30, vmax=6)
HALF = Q(1, 2)
C = Q(16, 27)


class TestEnvelope(unittest.TestCase):
    def replay(self, p, designs, expected):
        data = v.certify(p, designs)
        self.assertEqual(v.verify(data), expected)
        binary = os.environ.get("VENTURI_VERIFY")
        if binary:
            result = subprocess.run([binary, "-"], input=data, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stderr, b"")
            self.assertEqual(result.stdout,
                             f"verified {len(designs)} cases, best {expected}\n".encode())

    def test_examples(self):
        for name, best in (("envelope", 14), ("speed", 4)):
            data = HERE.joinpath(name + ".cert").read_bytes()
            self.assertEqual(v.example(name), data)
            self.assertEqual(v.verify(data), best)
            self.assertIn(f"optimum {best}\n".encode(), data)

    def test_invalid_domains(self):
        for field, x in (("area", 0), ("rho", -1), ("volume", 0), ("friction", -1),
                         ("cap", 36), ("reserve", -1), ("vmax", True), ("ach", "6")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                replace(PLANT, **{field: x})
        for design in ([], [(0, 0)], [(2, 0)], [(1, -1)], [(1, False)], [(1, 0)] * 17):
            with self.assertRaises(ValueError):
                v.operating_point(PLANT, design)
        for catalogue in ([], [[(1, 0)]] * 257):
            with self.assertRaises(ValueError):
                v.certify(PLANT, catalogue)
        with self.assertRaises(ValueError):
            v.verify(b"x" * (v.MAX_BYTES + 1))

    def test_exact_root_and_neighbours(self):
        self.assertEqual(v.root_bounds(0), (0, 0))
        self.assertEqual(v.root_bounds(Q(9, 4)), (Q(3, 2), Q(3, 2)))
        with self.assertRaises(ValueError):
            v.root_bounds(-1)
        for s in (Q(1, 10**30), Q(2), Q(1, 9), Q(10**30 - 1), Q(10**30 + 1)):
            lo, hi = v.root_bounds(s)
            self.assertLess(lo**2, s)
            self.assertLess(s, hi**2)
            self.assertEqual(hi - lo, Q(1, 10**6))

    def test_mixed_chain_energy_and_mass(self):
        design = [(Q(3, 4), Q(1, 4)), (Q(2, 3), Q(1, 6))]
        point = v.operating_point(PLANT, design)
        q, u, mass, d = PLANT.reference
        self.assertEqual((q, u, mass, d), (Q(3, 25), 4, Q(18, 125), Q(48, 5)))
        b = point.balance
        pressure = PLANT.head - PLANT.fan * b.s
        for stage in point.stages:
            self.assertEqual(PLANT.rho * PLANT.area * stage.ratio * stage.w, mass)
            self.assertEqual(stage.mix, (d + stage.drop) * (1 - stage.ratio)**2)
            self.assertGreaterEqual(stage.drop - stage.recovery + stage.friction, stage.mix)
            pressure -= (stage.drop + stage.extraction + stage.friction - stage.recovery) * b.s
        self.assertEqual(pressure, PLANT.duct * b.s)
        self.assertLess(point.bounds.plo**2, q**2 * point.score)
        self.assertLess(q**2 * point.score, point.bounds.phi**2)
        # Order preserves the equilibrium but changes the adjustable turbine.
        reverse = v.operating_point(PLANT, design[::-1])
        self.assertEqual(point.bounds, reverse.bounds)
        self.assertNotEqual(point.window, reverse.window)
        self.replay(PLANT, [design, design[::-1]], 1)

    def test_minimal_cascade_family(self):
        designs = []
        for k in range(96, 125):
            design = [(HALF, Q(k, 864))]
            one = v.operating_point(PLANT, design)
            two = v.operating_point(PLANT, design * 2)
            self.assertEqual(one.flags, 0)
            self.assertEqual(two.flags, v.ACH | v.RESERVE | v.STATIC)
            self.assertEqual(two.window.kind, v.EMPTY)
            self.assertGreater(two.bounds.plo, 0)
            self.assertLess(two.bounds.phi, 2 * one.bounds.plo)
            # If mixing vanished, the same pair would pass both pressure gates.
            fake_load = 2 * (one.stages[0].friction + one.stages[0].extraction)
            fake_s = PLANT.head / (PLANT.base + fake_load)
            self.assertLess(fake_load + PLANT.base + PLANT.reserve, PLANT.head)
            self.assertLess(fake_load * fake_s, PLANT.cap)
            self.assertLess(8**2 * fake_s, PLANT.vmax**2)
            self.assertGreater(fake_s**3 * two.balance.extraction**2, two.score)
            designs.extend([design, design * 2])
        self.replay(PLANT, designs, len(designs) - 1)

    def test_pressure_boundaries(self):
        designs = []
        expected = {9: (8, 0, 0), 125: (0, 4, 4), 152: (4, 6, 6), 179: (6, 6, 7)}
        for k, flags in expected.items():
            points = []
            for j in (k - 1, k, k + 1):
                design = [(HALF, Q(j, 864))]
                designs.append(design)
                point = v.operating_point(PLANT, design)
                self.assertEqual(point.window,
                                 v.Window(Q(19, 108), Q(1, 96), Q(125, 864), v.HALF_OPEN))
                self.assertEqual(point.balance.alpha_ach, Q(179, 864))
                points.append(point)
            self.assertEqual(tuple(p.flags for p in points), flags)
        self.assertEqual(points[1].bounds.qlo, points[1].bounds.qhi)
        self.assertEqual(points[1].bounds.plo, Q(358, 375))
        self.replay(PLANT, designs, 4)

    def test_reserve_equality_alone_and_empty_open_endpoint(self):
        p = replace(PLANT, cap=30)
        design = [(HALF, Q(19, 108))]
        self.assertEqual(v.operating_point(p, design).flags, v.RESERVE)
        self.replay(p, [design], 0)
        # Force the speed floor to coincide with a strict fan boundary.
        p = replace(PLANT, reserve=Q(36) * (1 - Q(8, 9)**2))
        point = v.operating_point(p, [(HALF, Q(1, 96))])
        self.assertEqual(point.window.lower, point.window.upper)
        self.assertEqual(point.window.kind, v.EMPTY)
        self.replay(p, [[(HALF, Q(1, 96))]], 0)

    def test_mach_boundary(self):
        for delta in (-1, 0, 1):
            head = Q(1029, 10)**2 + Q(delta, 10**8)
            p = v.Plant(2, 1, 3600, 1, head, 1, 0, 0, 1, 200, 0)
            point = v.operating_point(p, [(1, 0)])
            self.assertEqual(point.flags, v.MACH if delta > 0 else 0)
            self.replay(p, [[(1, 0)]], 0 if delta > 0 else 1)

    def test_prefix_cap_and_maximum_size(self):
        p = v.Plant(2, 1, 3600, 1, 10, 1, 1, 0, 8, 10, 0)
        invalid = [(1, 1), (1, Q(1, 4))]
        prefix = v.operating_point(p, invalid)
        self.assertEqual(prefix.flags, v.EXTRACTION)
        self.assertEqual(prefix.window.kind, v.EMPTY)
        self.assertLess(prefix.window.lower, prefix.window.upper)
        last = v.operating_point(p, invalid[::-1])
        self.assertEqual(last.window.kind, v.CLOSED)
        self.replay(p, [invalid, invalid[::-1]], 0)
        self.replay(p, [[(1, 0)] * 16] * 256, 1)

    def test_exact_ranking_despite_overlap(self):
        designs = [[(HALF, Q(1, 9) + Q(i, 10**7))] for i in (0, 1, 1)]
        a, b, _ = [v.operating_point(PLANT, d) for d in designs]
        self.assertLess(b.bounds.plo, a.bounds.phi)
        self.assertGreater(b.score, a.score)
        self.replay(PLANT, designs, 2)

    def test_continuous_optima_against_mixed_catalogues(self):
        for p, n, ratio, power2 in (
            (PLANT, 1, Q(2, 3), Q(32768, 10125)),
            (SPEED_PLANT, 2, Q(8, 9), Q(512, 125)**2),
        ):
            target = [(ratio, C)] * n
            point = v.operating_point(p, target)
            self.assertTrue(point.optimum)
            self.assertEqual(p.reference[0]**2 * point.score, power2)
            if n == 2:
                self.assertEqual(point.window.lower, C)
                self.assertEqual(point.window.upper, C)
                self.assertEqual(point.window.kind, v.CLOSED)
            stages = list(product((Q(3, 5), Q(2, 3), Q(8, 9), 1), (0, HALF, C)))
            catalogue = [target] + list(product(stages, repeat=n))
            for design in catalogue[1:]:
                other = v.operating_point(p, design)
                if other.flags == 0 and list(design) != target:
                    self.assertLess(other.score, point.score)
                    self.assertFalse(other.optimum)
            self.replay(p, catalogue, 1)


if __name__ == "__main__":
    unittest.main()
