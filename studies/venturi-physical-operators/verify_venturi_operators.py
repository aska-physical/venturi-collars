#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Exact-Q physical-mechanism checker for aska-physical/venturi-collars.

Scope: MODEL / CHECKER only (dock#8). Zero bench or wind-tunnel claims.
Strict pure-Q arithmetic:
  - Pure Python 3 stdlib only (`argparse`, `fractions.Fraction`, `hashlib`, `json`, `math`, `sys`).
  - Zero float literals, zero float() calls, zero `/` (ast.Div), zero bare asserts.
  - Verifies five exact operators tied directly to collar acoustics, multi-stage recovery,
    choking, porpoising, and cavitation suppression:
      1. Discrete Venturi stall-reattach 2-cycle porpoising (15/1) vs physical floor clamp (0/1).
      2. Coprime rotor-stator / staggered reed anti-resonance gcd(B, V) = 1 (64/1 tonal power cut
         for (7, 11) vs resonant (8, 8)).
      3. Oswatitsch 1/N^2 multi-stage pressure recovery, skew (3/4, 1/4) 7/4 penalty, fixed
         per-stage overhead knee C(16) > C(6), and Whitcomb throat curvature (46/1 -> 0/1).
      4. Betz 16/27 actuator extraction ceiling, exact cubic factor identity across 97 rational
         induction points, a = 2/3 choking (8/27), and physical domain necessity (a = 2).
      5. Hadamard-4 exact norm-preserving cavitation-margin shroud (-2 -> +10).
"""
from __future__ import annotations

import argparse
from fractions import Fraction
import hashlib
import json
import math
import sys


def q_str(q: Fraction) -> str:
    return str(q.numerator) + "/" + str(q.denominator)


def q_div(a: Fraction, b: Fraction) -> Fraction:
    if b.numerator == 0:
        raise ZeroDivisionError("exact rational division by zero")
    return Fraction(a.numerator * b.denominator, a.denominator * b.numerator)


def q_abs(q: Fraction) -> Fraction:
    return -q if q < Fraction(0, 1) else q


def verify_venturi_porpoise_clamp() -> dict:
    """Discrete Venturi stall-reattach 2-cycle oscillation vs physical floor clamp."""
    # Exact 2-cycle stall-reattach recurrence on ride/collar clearance h_t:
    # Unclamped: h > h_stall triggers Venturi suction drop (-15), h <= h_stall stalls and rebounds (+15).
    h_stall = Fraction(10, 1)
    h_unclamped = Fraction(20, 1)
    unclamped_trace = [h_unclamped]
    stalls_unclamped = 0
    for _ in range(8):
        if h_unclamped > h_stall:
            h_unclamped = h_unclamped - Fraction(15, 1)
        else:
            stalls_unclamped = stalls_unclamped + 1
            h_unclamped = h_unclamped + Fraction(15, 1)
        unclamped_trace.append(h_unclamped)

    amp_unclamped = max(unclamped_trace) - min(unclamped_trace)

    # Physical floor clamp h >= h_min = 12 > h_stall keeps flow attached with 0/1 oscillation amplitude
    h_floor = Fraction(12, 1)
    h_clamped = Fraction(12, 1)
    clamped_trace = [h_clamped]
    stalls_clamped = 0
    for _ in range(8):
        if h_clamped > h_stall:
            nxt = h_clamped - Fraction(15, 1)
            h_clamped = h_floor if nxt < h_floor else nxt
        else:
            stalls_clamped = stalls_clamped + 1
            h_clamped = h_clamped + Fraction(15, 1)
        clamped_trace.append(h_clamped)

    amp_clamped = max(clamped_trace) - min(clamped_trace)
    return {
        "amp_unclamped_exact": q_str(amp_unclamped),
        "amp_clamped_exact": q_str(amp_clamped),
        "stalls_unclamped": stalls_unclamped,
        "stalls_clamped": stalls_clamped,
        "porpoise_separation_ok": (
            amp_unclamped == Fraction(15, 1)
            and amp_clamped == Fraction(0, 1)
            and stalls_unclamped == 4
            and stalls_clamped == 0
        ),
    }


def verify_coprime_blade_antiresonance() -> dict:
    """Exact synchronous blade-passing impulse count gcd(B, V) and tonal power scaling."""
    coprime_pairs = ((5, 7), (7, 11), (11, 13))
    resonant_pairs = ((6, 6), (8, 8), (12, 12))

    all_coprime_unit = True
    for b, v in coprime_pairs:
        if math.gcd(b, v) != 1 or math.lcm(b, v) != b * v:
            all_coprime_unit = False

    all_resonant_full = True
    for b, v in resonant_pairs:
        if math.gcd(b, v) != b:
            all_resonant_full = False

    # (7, 11) vs (8, 8): simultaneous coincidence amplitude 1 vs 8 -> 8/1 amp, 64/1 tonal power cut
    amp_ratio = Fraction(math.gcd(8, 8), math.gcd(7, 11))
    power_ratio = amp_ratio * amp_ratio
    return {
        "all_coprime_pairs_gcd_one": all_coprime_unit,
        "all_resonant_pairs_collapse": all_resonant_full,
        "amp_drop_7_11_vs_8_8_exact": q_str(amp_ratio),
        "power_drop_7_11_vs_8_8_exact": q_str(power_ratio),
        "coprime_separation_ok": (
            all_coprime_unit
            and all_resonant_full
            and amp_ratio == Fraction(8, 1)
            and power_ratio == Fraction(64, 1)
        ),
    }


def verify_oswatitsch_and_whitcomb() -> dict:
    """Exact Oswatitsch 1/N^2 multi-stage pressure recovery, overhead knee, and Whitcomb smoothness."""
    stage_rows = []
    all_zero_res = True
    for n in (1, 2, 4, 8, 16):
        step = Fraction(1, n)
        cubic = Fraction(n, 1) * step * step * step
        quad = Fraction(n, 1) * step * step
        if cubic != Fraction(1, n * n) or quad != Fraction(1, n):
            all_zero_res = False
        stage_rows.append({
            "n_stages": n,
            "cubic_loss_exact": q_str(cubic),
            "quadratic_loss_exact": q_str(quad),
        })

    # Unequal split (3/4, 1/4) vs equal (1/2, 1/2)
    skew = Fraction(3, 4) ** 3 + Fraction(1, 4) ** 3
    equal = Fraction(1, 2) ** 3 + Fraction(1, 2) ** 3
    skew_ratio = q_div(skew, equal)

    # Fixed per-stage friction/duct overhead c0 = 1/100 -> C(16) > C(6)
    c0 = Fraction(1, 100)
    cost_n6 = Fraction(1, 36) + Fraction(6, 1) * c0
    cost_n16 = Fraction(1, 256) + Fraction(16, 1) * c0

    # Whitcomb area-rule discrete 2nd-difference curvature energy across collar throat stations
    base_area = (10, 12, 14, 16, 18, 20, 22)
    bump = (0, 0, 2, 5, 2, 0, 0)

    def _curv(seq: tuple[int, ...]) -> Fraction:
        acc = Fraction(0, 1)
        idx = 1
        while idx < len(seq) - 1:
            d2 = Fraction(seq[idx + 1] - 2 * seq[idx] + seq[idx - 1], 1)
            acc = acc + d2 * d2
            idx = idx + 1
        return acc

    unwaisted = tuple(base_area[i] + bump[i] for i in range(len(base_area)))
    waisted_total = tuple((base_area[i] - bump[i]) + bump[i] for i in range(len(base_area)))
    j_base = _curv(base_area)
    j_unwaisted = _curv(unwaisted)
    j_waisted = _curv(waisted_total)

    return {
        "stage_rows": stage_rows,
        "oswatitsch_zero_residual_ok": all_zero_res,
        "skew_loss_exact": q_str(skew),
        "equal_loss_exact": q_str(equal),
        "skew_penalty_exact": q_str(skew_ratio),
        "overhead_cost_n6_exact": q_str(cost_n6),
        "overhead_cost_n16_exact": q_str(cost_n16),
        "overhead_knee_inversion_ok": cost_n16 > cost_n6,
        "whitcomb_unwaisted_exact": q_str(j_unwaisted),
        "whitcomb_waisted_exact": q_str(j_waisted),
        "whitcomb_annihilation_ok": (
            j_base == Fraction(0, 1)
            and j_unwaisted == Fraction(46, 1)
            and j_waisted == Fraction(0, 1)
        ),
        "all_ok": (
            all_zero_res
            and skew == Fraction(7, 16)
            and equal == Fraction(1, 4)
            and skew_ratio == Fraction(7, 4)
            and cost_n16 > cost_n6
            and j_unwaisted == Fraction(46, 1)
            and j_waisted == Fraction(0, 1)
        ),
    }


def verify_betz_extraction_and_choking() -> dict:
    """Exact-Q Betz 16/27 cubic factor identity over 97 induction points + choking/domain controls."""
    identity_all_ok = True
    max_cp = Fraction(-1, 1)
    max_pts: list[Fraction] = []
    for k in range(97):
        a = Fraction(k, 96)
        oma = Fraction(1, 1) - a
        cp = Fraction(4, 1) * a * oma * oma
        lhs = Fraction(16, 1) - Fraction(108, 1) * a * oma * oma
        rhs = Fraction(4, 1) * (Fraction(3, 1) * a - Fraction(1, 1)) ** 2 * (
            Fraction(4, 1) - Fraction(3, 1) * a
        )
        if lhs != rhs:
            identity_all_ok = False
        if cp > max_cp:
            max_cp = cp
            max_pts = [a]
        elif cp == max_cp:
            max_pts.append(a)

    # Choking at a = 2/3 -> C_p = 8/27 (50% of Betz ceiling)
    a_choke = Fraction(2, 3)
    cp_choke = Fraction(4, 1) * a_choke * (Fraction(1, 1) - a_choke) ** 2
    # Unphysical domain control a = 2 -> C_p = 8/1 > 16/27 (proving 4 - 3a >= 0 is necessary)
    a_unphys = Fraction(2, 1)
    cp_unphys = Fraction(4, 1) * a_unphys * (Fraction(1, 1) - a_unphys) ** 2

    return {
        "grid_points": 97,
        "identity_all_97_ok": identity_all_ok,
        "betz_max_cp_exact": q_str(max_cp),
        "betz_unique_argmax_exact": q_str(max_pts[0]) if len(max_pts) == 1 else "NON_UNIQUE",
        "choke_cp_at_2_3_exact": q_str(cp_choke),
        "unphysical_cp_at_2_exact": q_str(cp_unphys),
        "betz_all_ok": (
            identity_all_ok
            and max_cp == Fraction(16, 27)
            and max_pts == [Fraction(1, 3)]
            and cp_choke == Fraction(8, 27)
            and cp_unphys == Fraction(8, 1)
            and cp_unphys > Fraction(16, 27)
        ),
    }


def verify_had4_cavitation_shroud() -> dict:
    """Exact Hadamard-4 norm preservation and cavitation margin curing (-2 -> +10)."""
    x = (4, 0, 0, 0)
    y = (
        x[0] + x[1] + x[2] + x[3],
        x[0] - x[1] + x[2] - x[3],
        x[0] + x[1] - x[2] - x[3],
        x[0] - x[1] - x[2] + x[3],
    )
    x_norm_sq = sum(v * v for v in x)
    y_norm_sq = sum(v * v for v in y)
    # Normalized peak velocity squared: raw max(x_i^2)=16 vs Had4/2 max((y_i/2)^2)=4
    vsq_raw = max(v * v for v in x)
    vsq_shroud = max(v * v for v in y) // 4
    # Cavitation margin: 2*(p_inf - p_v) - sigma_c * rho * v^2 with p_inf=9, p_v=2, sigma_c=rho=1
    cav_raw = 2 * (9 - 2) - vsq_raw
    cav_shroud = 2 * (9 - 2) - vsq_shroud
    return {
        "had4_norm_conserved_ok": y_norm_sq == 4 * x_norm_sq,
        "cav_margin_raw": cav_raw,
        "cav_margin_shroud": cav_shroud,
        "cavitation_cured_ok": (y_norm_sq == 4 * x_norm_sq and cav_raw == -2 and cav_shroud == 10),
    }


def evaluate_collar_gate(
    *,
    porpoise_amp: Fraction,
    blade_gcd: int,
    whitcomb_curvature: Fraction,
    induction_a: Fraction,
    cavitation_margin: int,
) -> dict:
    """dock#8 receiving-side exact-Q pass/fail collar gate."""
    reasons: list[str] = []
    if porpoise_amp != Fraction(0, 1):
        reasons.append("PORPOISE_LIMIT_CYCLE_UNCLAMPED")
    if blade_gcd != 1:
        reasons.append("NON_COPRIME_TONAL_RESONANCE")
    if whitcomb_curvature != Fraction(0, 1):
        reasons.append("NONZERO_WHITCOMB_THROAT_CURVATURE")
    if induction_a <= Fraction(0, 1) or induction_a > Fraction(1, 2):
        reasons.append("INDUCTION_OUTSIDE_UNCONGESTED_DOMAIN")
    if cavitation_margin <= 0:
        reasons.append("CAVITATION_MARGIN_NONPOSITIVE")
    return {
        "passed": len(reasons) == 0,
        "failed_reasons": reasons,
    }


def verify_planted_controls() -> dict:
    good = evaluate_collar_gate(
        porpoise_amp=Fraction(0, 1),
        blade_gcd=1,
        whitcomb_curvature=Fraction(0, 1),
        induction_a=Fraction(1, 3),
        cavitation_margin=10,
    )
    controls = [
        ("unclamped_porpoise", evaluate_collar_gate(porpoise_amp=Fraction(15, 1), blade_gcd=1, whitcomb_curvature=Fraction(0, 1), induction_a=Fraction(1, 3), cavitation_margin=10), "PORPOISE_LIMIT_CYCLE_UNCLAMPED"),
        ("resonant_8_8_blades", evaluate_collar_gate(porpoise_amp=Fraction(0, 1), blade_gcd=8, whitcomb_curvature=Fraction(0, 1), induction_a=Fraction(1, 3), cavitation_margin=10), "NON_COPRIME_TONAL_RESONANCE"),
        ("unwaisted_throat", evaluate_collar_gate(porpoise_amp=Fraction(0, 1), blade_gcd=1, whitcomb_curvature=Fraction(46, 1), induction_a=Fraction(1, 3), cavitation_margin=10), "NONZERO_WHITCOMB_THROAT_CURVATURE"),
        ("choked_induction_2_3", evaluate_collar_gate(porpoise_amp=Fraction(0, 1), blade_gcd=1, whitcomb_curvature=Fraction(0, 1), induction_a=Fraction(2, 3), cavitation_margin=10), "INDUCTION_OUTSIDE_UNCONGESTED_DOMAIN"),
        ("unshrouded_cavitation", evaluate_collar_gate(porpoise_amp=Fraction(0, 1), blade_gcd=1, whitcomb_curvature=Fraction(0, 1), induction_a=Fraction(1, 3), cavitation_margin=-2), "CAVITATION_MARGIN_NONPOSITIVE"),
    ]
    rejected = 0
    for _name, gate, expected_code in controls:
        if (not gate["passed"]) and (expected_code in gate["failed_reasons"]):
            rejected = rejected + 1
    # 6th control: exact division by zero fails closed
    try:
        q_div(Fraction(1, 1), Fraction(0, 1))
    except ZeroDivisionError:
        rejected = rejected + 1

    return {
        "nominal_gate_passed": good["passed"],
        "planted_faults_rejected": rejected,
        "all_6_controls_ok": good["passed"] and rejected == 6,
    }


def run_all_checks() -> dict:
    porp = verify_venturi_porpoise_clamp()
    cop = verify_coprime_blade_antiresonance()
    osw = verify_oswatitsch_and_whitcomb()
    betz = verify_betz_extraction_and_choking()
    cav = verify_had4_cavitation_shroud()
    ctrl = verify_planted_controls()
    overall = (
        porp["porpoise_separation_ok"]
        and cop["coprime_separation_ok"]
        and osw["all_ok"]
        and betz["betz_all_ok"]
        and cav["cavitation_cured_ok"]
        and ctrl["all_6_controls_ok"]
    )
    return {
        "schema": "venturi_collars.physical_operators.v1",
        "claim_scope": "MODEL_AND_CHECKER_ONLY",
        "overall_pass": overall,
        "porpoise_clamp": porp,
        "coprime_antiresonance": cop,
        "oswatitsch_whitcomb": osw,
        "betz_extraction": betz,
        "had4_cavitation": cav,
        "gate_controls": ctrl,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Verify exact-Q Venturi physical operators.")
    ap.add_argument("--check", action="store_true", help="Exit non-zero if any check fails.")
    args = ap.parse_args(argv)
    payload = run_all_checks()
    raw = (json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n").encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()
    sys.stdout.write(json.dumps({"payload_sha256": digest, "result": payload}, sort_keys=True, indent=2, ensure_ascii=True) + "\n")
    if args.check and not payload["overall_pass"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
