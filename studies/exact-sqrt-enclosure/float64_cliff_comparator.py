#!/usr/bin/env python3
"""Falsified IEEE-754 binary64 comparator for Venturi precision-cliff cases.

This module is intentionally segregated from venturi_sqrt_enclosure.py and is
never imported by the exact-Q certifier. It evaluates the suite's point cases
using standard Python float (IEEE-754 binary64) and math.sqrt, plus a naive
corner-only box check, to verify that each precision-cliff case and the
unimodal interior-cavitation box actually flip sign relative to the exact-Q
certified ground truth.

Zero bare asserts; pure Python stdlib.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from fractions import Fraction as Q
import json
import math
from pathlib import Path
import sys
from typing import Sequence

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import venturi_sqrt_enclosure as vse


def require(condition: bool, reason: str) -> None:
    """Fail-closed check safe under Python -O."""
    if not condition:
        raise ValueError(reason)


def q_to_f64(x: Q) -> float:
    return float(x.numerator) / float(x.denominator)


@dataclass(frozen=True)
class Float64PointEval:
    case_id: str
    exact_verdict: str
    exact_flags: int
    f64_verdict: str
    f64_flags: int
    m_cav_f64: float
    dv_cav_f64: float
    mach2_f64: float
    chi_f64: float
    flipped: bool


def eval_point_f64(spec: vse.VenturiCaseSpec, exact_res: vse.CaseResult) -> Float64PointEval:
    """Evaluate a point Venturi specification in naive IEEE-754 binary64."""
    require(spec.is_point, f"expected point spec for {spec.case_id}")
    beta = q_to_f64(spec.beta.lo)
    rho = q_to_f64(spec.rho.lo)
    p1 = q_to_f64(spec.p1.lo)
    pv = q_to_f64(spec.pv.lo)
    dp = q_to_f64(spec.dp_perm.lo)
    zc = q_to_f64(spec.zeta_c.lo)
    kf = q_to_f64(spec.k_f.lo)
    al = q_to_f64(spec.alpha.lo)
    a_sq = q_to_f64(spec.a_sound_sq.lo)
    mach_max = q_to_f64(spec.mach_max)
    v_ref = q_to_f64(spec.v_ref)
    alpha_cap = q_to_f64(spec.alpha_cap)

    r = beta * beta
    k_tot = zc + (1.0 - r) * (1.0 - r) + kf + al
    k_contr = 1.0 - r * r + zc
    q2 = dp / k_tot
    v2 = math.sqrt((2.0 * q2) / rho)
    v1 = r * v2
    p2 = p1 - k_contr * q2
    m_cav = p2 - pv
    v2_cav = math.sqrt((2.0 * (p1 - pv)) / (rho * k_contr))
    dv_cav = v2_cav - v2
    mach2 = math.sqrt((2.0 * q2) / (rho * a_sq))
    chi = v1 / v_ref

    flags = 0
    if m_cav <= 0.0 or dv_cav <= 0.0:
        flags |= vse.FLAG_CAVITATION
    if mach2 > mach_max:
        flags |= vse.FLAG_MACH
    if chi < 1.0:
        flags |= vse.FLAG_DISCHARGE
    if al > alpha_cap:
        flags |= vse.FLAG_EXTRACTION

    verdict = vse.VERDICT_VIOLATION if flags != 0 else vse.VERDICT_SAFE
    return Float64PointEval(
        case_id=spec.case_id,
        exact_verdict=exact_res.verdict,
        exact_flags=exact_res.flags,
        f64_verdict=verdict,
        f64_flags=flags,
        m_cav_f64=m_cav,
        dv_cav_f64=dv_cav,
        mach2_f64=mach2,
        chi_f64=chi,
        flipped=(verdict != exact_res.verdict),
    )


def eval_corner_only_box(spec: vse.VenturiCaseSpec) -> dict[str, object]:
    """Evaluate only the beta endpoints of a box with exact arithmetic."""
    corner_margins: dict[str, str] = {}
    corner_safe = True
    for side, beta_q in (("beta_lo", spec.beta.lo), ("beta_hi", spec.beta.hi)):
        pt_spec = vse.VenturiCaseSpec(
            case_id=f"{spec.case_id}_{side}",
            kind_tag="corner_probe",
            beta=vse.pt_iv(beta_q),
            rho=spec.rho,
            p1=spec.p1,
            pv=spec.pv,
            dp_perm=spec.dp_perm,
            zeta_c=spec.zeta_c,
            k_f=spec.k_f,
            alpha=spec.alpha,
            a_sound_sq=spec.a_sound_sq,
            mach_max=spec.mach_max,
            v_ref=spec.v_ref,
            alpha_cap=spec.alpha_cap,
        )
        res = vse.enclose_venturi_case(pt_spec)
        corner_margins[side] = vse.wire_q(res.m_cav.lo)
        if res.verdict != vse.VERDICT_SAFE:
            corner_safe = False
    return {
        "case_id": spec.case_id,
        "corner_only_verdict": vse.VERDICT_SAFE if corner_safe else vse.VERDICT_VIOLATION,
        "corner_m_cav_lo": corner_margins,
    }


def run_comparison(input_path: Path | None = None) -> dict[str, object]:
    """Run binary64 precision-cliff and naive-corner falsification checks."""
    if input_path is not None:
        suite = vse.parse_suite_input(input_path.read_bytes())
    else:
        suite = vse.build_default_suite()

    by_id_spec = {c.case_id: c for c in suite.cases}
    by_id_res = {c.case_id: vse.enclose_venturi_case(c, suite.bits) for c in suite.cases}

    point_evals: list[Float64PointEval] = []
    for spec in suite.cases:
        if spec.is_point:
            point_evals.append(eval_point_f64(spec, by_id_res[spec.case_id]))

    by_id_f64 = {ev.case_id: ev for ev in point_evals}

    # Verify all 4 binary64 precision-cliff sign flips reproducibly on host IEEE-754 hardware.
    c1 = by_id_f64["cliff_cav_false_safe"]
    require(
        c1.exact_verdict == vse.VERDICT_VIOLATION
        and c1.exact_flags == vse.FLAG_CAVITATION
        and c1.f64_verdict == vse.VERDICT_SAFE
        and c1.m_cav_f64 > 0.0
        and c1.dv_cav_f64 > 0.0,
        f"cliff_cav_false_safe did not flip both P2 and v2 in binary64: {c1}",
    )

    c2 = by_id_f64["cliff_cav_false_alarm"]
    require(
        c2.exact_verdict == vse.VERDICT_SAFE
        and c2.exact_flags == 0
        and c2.f64_verdict == vse.VERDICT_VIOLATION
        and c2.m_cav_f64 < 0.0
        and c2.dv_cav_f64 < 0.0,
        f"cliff_cav_false_alarm did not flip both P2 and v2 in binary64: {c2}",
    )

    c3 = by_id_f64["cliff_mach_false_safe"]
    require(
        c3.exact_verdict == vse.VERDICT_VIOLATION
        and c3.exact_flags == vse.FLAG_MACH
        and c3.f64_verdict == vse.VERDICT_SAFE
        and c3.mach2_f64 <= q_to_f64(by_id_spec["cliff_mach_false_safe"].mach_max),
        f"cliff_mach_false_safe did not flip in binary64: {c3}",
    )

    c4 = by_id_f64["cliff_discharge_false_safe"]
    require(
        c4.exact_verdict == vse.VERDICT_VIOLATION
        and c4.exact_flags == vse.FLAG_DISCHARGE
        and c4.f64_verdict == vse.VERDICT_SAFE
        and c4.chi_f64 >= 1.0,
        f"cliff_discharge_false_safe did not flip in binary64: {c4}",
    )

    # Verify unimodal interior-cavitation box beats naive corner-only evaluation.
    box_spec = by_id_spec["box_corner_safe_interior_cav"]
    box_res = by_id_res["box_corner_safe_interior_cav"]
    corner_check = eval_corner_only_box(box_spec)
    require(
        box_res.verdict == vse.VERDICT_VIOLATION
        and (box_res.flags & vse.FLAG_INTERIOR_CAV) != 0
        and box_res.interior.has_witness
        and box_res.interior.m_cav_wit < 0
        and corner_check["corner_only_verdict"] == vse.VERDICT_SAFE,
        f"box_corner_safe_interior_cav corner-vs-interior divergence failed: {corner_check}",
    )

    flipped_ids = [ev.case_id for ev in point_evals if ev.flipped]
    return {
        "ieee754_float_radix": sys.float_info.radix,
        "ieee754_float_mant_dig": sys.float_info.mant_dig,
        "point_cases_evaluated": len(point_evals),
        "binary64_verdict_flips": len(flipped_ids),
        "flipped_case_ids": flipped_ids,
        "cliffs": [
            {
                "case_id": ev.case_id,
                "exact_verdict": ev.exact_verdict,
                "exact_flags": ev.exact_flags,
                "f64_verdict": ev.f64_verdict,
                "f64_flags": ev.f64_flags,
                "m_cav_f64": repr(ev.m_cav_f64),
                "dv_cav_f64": repr(ev.dv_cav_f64),
                "mach2_f64": repr(ev.mach2_f64),
                "chi_f64": repr(ev.chi_f64),
            }
            for ev in (c1, c2, c3, c4)
        ],
        "interior_cavitation_box": {
            "case_id": box_spec.case_id,
            "exact_verdict": box_res.verdict,
            "exact_flags": box_res.flags,
            "beta_wit": vse.wire_q(box_res.interior.beta_wit),
            "m_cav_wit_pa": vse.wire_q(box_res.interior.m_cav_wit),
            "corner_only_verdict": corner_check["corner_only_verdict"],
            "corner_m_cav_lo": corner_check["corner_m_cav_lo"],
        },
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=None, help="optional suite_input.vsq path")
    parser.add_argument("--json", action="store_true", help="emit JSON report")
    args = parser.parse_args(argv)
    try:
        report = run_comparison(args.input)
        if args.json:
            print(json.dumps(report, indent=2, sort_keys=True))
        else:
            print(
                f"float64 comparator verified: {report['binary64_verdict_flips']} binary64 flips "
                f"across {report['point_cases_evaluated']} point cases + 1 corner-safe interior cavitation box"
            )
        return 0
    except (OSError, ValueError) as exc:
        print(f"comparator failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
