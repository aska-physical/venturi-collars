#!/usr/bin/env python3
"""Semantic mutation harness for the Venturi exact-sqrt enclosure certifier.

Generates 28 distinct non-tautological certificate mutations covering strict
isqrt bracketing, exact-square reporting, canonical wire grammar, Venturi
physics identities, IEEE-754 precision-cliff verdicts, unimodal interior
cavitation witnesses, and 3-valued gate soundness.

Every mutant must be rejected (exit != 0) by Python under -I -O -B and by
every compiled ISO C11 verifier binary passed via --c-bin.

Zero floating-point arithmetic, zero bare asserts, pure Python stdlib.
"""

from __future__ import annotations

import argparse
from fractions import Fraction as Q
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Callable, NamedTuple, Sequence

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import venturi_sqrt_enclosure as vse


def require(condition: bool, reason: str) -> None:
    """Fail-closed invariant check safe under Python -O."""
    if not condition:
        raise ValueError(reason)


class Mutant(NamedTuple):
    name: str
    category: str
    description: str
    data: bytes


def _lines(cert_bytes: bytes) -> list[str]:
    return cert_bytes.decode("ascii").splitlines()


def _join(lines: list[str]) -> bytes:
    return ("\n".join(lines) + "\n").encode("ascii")


def _find_root_idx(lines: list[str], label: str) -> int:
    prefix = f"root {label} "
    for idx, line in enumerate(lines):
        if line.startswith(prefix):
            return idx
    raise ValueError(f"root {label} not found")


def _find_case_field_idx(lines: list[str], case_id: str, field_tag: str) -> int:
    header = f"case {case_id} "
    tag_prefix = f"{field_tag} "
    in_case = False
    for idx, line in enumerate(lines):
        if line.startswith("case "):
            in_case = line.startswith(header)
            continue
        if in_case and line.startswith(tag_prefix):
            return idx
    raise ValueError(f"field {field_tag} in case {case_id} not found")


def _replace_case_field(cert_bytes: bytes, case_id: str, field_tag: str, new_line: str) -> bytes:
    ls = _lines(cert_bytes)
    idx = _find_case_field_idx(ls, case_id, field_tag)
    require(ls[idx] != new_line, f"no-op replacement on {case_id}.{field_tag}")
    ls[idx] = new_line
    return _join(ls)


def _replace_root(cert_bytes: bytes, label: str, new_line: str) -> bytes:
    ls = _lines(cert_bytes)
    idx = _find_root_idx(ls, label)
    require(ls[idx] != new_line, f"no-op replacement on root {label}")
    ls[idx] = new_line
    return _join(ls)


def _update_summary_counts(ls: list[str], delta_safe: int, delta_viol: int, delta_unres: int, delta_icav: int) -> None:
    idx = len(ls) - 1
    require(ls[idx].startswith("summary "), "missing summary line")
    parts = ls[idx].split(" ")
    kv: dict[str, int] = {}
    keys: list[str] = []
    for tok in parts[1:]:
        k, v = tok.split("=")
        keys.append(k)
        kv[k] = int(v)
    kv["safe"] += delta_safe
    kv["violation"] += delta_viol
    kv["unresolved"] += delta_unres
    kv["interior_cav"] += delta_icav
    ls[idx] = "summary " + " ".join(f"{k}={kv[k]}" for k in keys)


def _flip_verdict_and_summary(
    cert_bytes: bytes,
    case_id: str,
    new_verdict: str,
    new_flags: int,
    delta_safe: int,
    delta_viol: int,
    delta_unres: int,
    delta_icav: int = 0,
    clear_interior: bool = False,
) -> bytes:
    ls = _lines(cert_bytes)
    v_idx = _find_case_field_idx(ls, case_id, "verdict")
    ls[v_idx] = f"verdict {new_verdict} {new_flags}"
    if clear_interior:
        i_idx = _find_case_field_idx(ls, case_id, "interior")
        ls[i_idx] = "interior 0 0/1 0/1"
    _update_summary_counts(ls, delta_safe, delta_viol, delta_unres, delta_icav)
    return _join(ls)


def build_mutants(cert_bytes: bytes, bits: int = vse.DEFAULT_BITS) -> tuple[Mutant, ...]:
    """Construct all 28 distinct semantic mutants from a valid certificate."""
    step = Q(1, 1 << bits)
    orig_lines = _lines(cert_bytes)

    def root_parts(label: str) -> list[str]:
        return orig_lines[_find_root_idx(orig_lines, label)].split(" ")

    def case_parts(case_id: str, tag: str) -> list[str]:
        return orig_lines[_find_case_field_idx(orig_lines, case_id, tag)].split(" ")

    mutants: list[Mutant] = []

    def add(name: str, category: str, description: str, fn: Callable[[], bytes]) -> None:
        mut = fn()
        require(mut != cert_bytes, f"mutant {name} is identical to valid certificate")
        mutants.append(Mutant(name=name, category=category, description=description, data=mut))

    # --- Category A: Strict isqrt bracketing & exact-square kill gates (6) ---
    def m01() -> bytes:
        # Claim 1/9 is non-exact using a dyadic bracket around 1/3.
        s = 1 << bits
        n = s // 3
        lo = Q(n, s)
        hi = Q(n + 1, s)
        return _replace_root(
            cert_bytes,
            "venturi_exact_1_9",
            f"root venturi_exact_1_9 1/9 {vse.wire_q(lo)} {vse.wire_q(hi)} 0",
        )

    add("m01_root_exact_omitted_1_9", "isqrt", "omit exact_square flag on non-decimal rational square 1/9", m01)

    def m02() -> bytes:
        # Exact dyadic square 9/4 = (3/2)^2 with lo = 3/2 (lo^2 == z) but exact=0.
        lo = Q(3, 2)
        hi = lo + step
        return _replace_root(
            cert_bytes,
            "venturi_exact_9_4",
            f"root venturi_exact_9_4 9/4 {vse.wire_q(lo)} {vse.wire_q(hi)} 0",
        )

    add(
        "m02_root_endpoint_squares_to_radicand",
        "isqrt",
        "endpoint squares to radicand 9/4 without reporting exact_square=1",
        m02,
    )

    def m03() -> bytes:
        p = root_parts("folds_7_3")
        return _replace_root(cert_bytes, "folds_7_3", f"root folds_7_3 7/3 {p[3]} {p[3]} 1")

    add("m03_root_false_exact_on_irrational", "isqrt", "falsely claim exact_square=1 on irrational sqrt(7/3)", m03)

    def m04() -> bytes:
        p = root_parts("folds_7_3")
        return _replace_root(cert_bytes, "folds_7_3", f"root folds_7_3 7/3 {p[4]} {p[4]} 0")

    add("m04_root_inward_lower_bracket", "isqrt", "push lower bracket inward above true sqrt(7/3)", m04)

    def m05() -> bytes:
        p = root_parts("folds_343_12")
        return _replace_root(cert_bytes, "folds_343_12", f"root folds_343_12 343/12 {p[3]} {p[3]} 0")

    add("m05_root_inward_upper_bracket", "isqrt", "pull upper bracket inward below true sqrt(343/12)", m05)

    def m06() -> bytes:
        p = root_parts("irrational_2")
        hi = vse.parse_q_bytes(p[4].encode("ascii")) + step
        return _replace_root(
            cert_bytes,
            "irrational_2",
            f"root irrational_2 2/1 {p[3]} {vse.wire_q(hi)} 0",
        )

    add("m06_root_overwide_bracket", "isqrt", "widen dyadic bracket width on sqrt(2) beyond 2^-bits", m06)

    # --- Category B: Canonical wire grammar & rational well-formedness (6) ---
    add(
        "m07_unreduced_rational",
        "wire",
        "emit unreduced rational 2/6 instead of canonical 1/3",
        lambda: _replace_root(cert_bytes, "venturi_exact_1_9", "root venturi_exact_1_9 1/9 2/6 1/3 1"),
    )
    add(
        "m08_negative_zero",
        "wire",
        "emit non-canonical negative zero -0/1",
        lambda: _replace_root(cert_bytes, "venturi_exact_0", "root venturi_exact_0 0/1 -0/1 0/1 1"),
    )
    add(
        "m09_zero_denominator",
        "wire",
        "emit forbidden zero denominator 1/0",
        lambda: _replace_root(cert_bytes, "venturi_exact_1_9", "root venturi_exact_1_9 1/9 1/0 1/3 1"),
    )

    def m10() -> bytes:
        p = case_parts("box_hvac_nominal_safe", "k_tot")
        return _replace_case_field(cert_bytes, "box_hvac_nominal_safe", "k_tot", f"k_tot {p[2]} {p[1]}")

    add("m10_inverted_interval", "wire", "swap lo and hi on box_hvac_nominal_safe k_tot", m10)
    add("m11_trailing_bytes", "wire", "append trailing garbage byte after summary line", lambda: cert_bytes + b"extra\n")

    def m12() -> bytes:
        ls = _lines(cert_bytes)
        ls[0] = "VENTURI_SQRT_CERT 2"
        return _join(ls)

    add("m12_corrupted_header", "wire", "change wire protocol version header from 1 to 2", m12)

    # --- Category C: Venturi physics operators (8) ---
    def m13() -> bytes:
        p = case_parts("box_water_nominal_safe", "v2")
        hi = vse.parse_q_bytes(p[2].encode("ascii")) + Q(1, 100)
        return _replace_case_field(
            cert_bytes,
            "box_water_nominal_safe",
            "v2",
            f"v2 {p[1]} {vse.wire_q(hi)} {p[3]} {p[4]}",
        )

    add("m13_corrupted_v2_enclosure", "physics", "perturb throat velocity v2 upper bound", m13)

    def m14() -> bytes:
        # Continuity violation: set inlet velocity v1 equal to throat velocity v2 (omitting r=beta^2).
        p = case_parts("exact_rational_roots_1_3", "v2")
        return _replace_case_field(
            cert_bytes,
            "exact_rational_roots_1_3",
            "v1",
            f"v1 {p[1]} {p[2]} {p[3]} {p[4]}",
        )

    add("m14_broken_continuity_v1", "physics", "omit beta^2 continuity factor by setting v1 = v2", m14)

    def m15() -> bytes:
        # Bernoulli sign flip: replace P2 = P1 - K_contr*q2 with P1 + K_contr*q2 (larger than P1).
        p = case_parts("box_water_nominal_safe", "p2")
        lo = vse.parse_q_bytes(p[1].encode("ascii")) + Q(50000, 1)
        hi = vse.parse_q_bytes(p[2].encode("ascii")) + Q(50000, 1)
        return _replace_case_field(
            cert_bytes,
            "box_water_nominal_safe",
            "p2",
            f"p2 {vse.wire_q(lo)} {vse.wire_q(hi)}",
        )

    add("m15_reversed_bernoulli_p2", "physics", "reverse Bernoulli pressure-drop sign on throat static pressure P2", m15)

    def m16() -> bytes:
        # Drop Borda-Carnot (1 - r)^2 = 256/625 from k_tot on exact_rational_roots_1_3.
        p = case_parts("exact_rational_roots_1_3", "k_tot")
        val = vse.parse_q_bytes(p[1].encode("ascii")) - Q(256, 625)
        w = vse.wire_q(val)
        return _replace_case_field(cert_bytes, "exact_rational_roots_1_3", "k_tot", f"k_tot {w} {w}")

    add("m16_omitted_borda_carnot_ktot", "physics", "drop Borda-Carnot (1-r)^2 diffuser loss from k_tot", m16)

    def m17() -> bytes:
        # Drop contraction loss zeta_c = 1/25 from k_contr on exact_cav_inception.
        p = case_parts("exact_cav_inception", "k_contr")
        val = vse.parse_q_bytes(p[1].encode("ascii")) - Q(1, 25)
        w = vse.wire_q(val)
        return _replace_case_field(cert_bytes, "exact_cav_inception", "k_contr", f"k_contr {w} {w}")

    add("m17_omitted_zeta_c_kcontr", "physics", "drop contraction loss zeta_c from k_contr", m17)

    def m18() -> bytes:
        # Flip sign of dv_cav on cliff_cav_false_safe to hide cavitation velocity deficit.
        p = case_parts("cliff_cav_false_safe", "dv_cav")
        lo = -vse.parse_q_bytes(p[2].encode("ascii"))
        hi = -vse.parse_q_bytes(p[1].encode("ascii"))
        return _replace_case_field(
            cert_bytes,
            "cliff_cav_false_safe",
            "dv_cav",
            f"dv_cav {vse.wire_q(lo)} {vse.wire_q(hi)}",
        )

    add("m18_flipped_dv_cav_sign", "physics", "negate cavitation velocity margin dv_cav on cavitating cliff", m18)

    def m19() -> bytes:
        p = case_parts("box_all_cavitating", "sigma_cav")
        lo = vse.parse_q_bytes(p[1].encode("ascii")) + Q(1, 1)
        hi = vse.parse_q_bytes(p[2].encode("ascii")) + Q(1, 1)
        return _replace_case_field(
            cert_bytes,
            "box_all_cavitating",
            "sigma_cav",
            f"sigma_cav {vse.wire_q(lo)} {vse.wire_q(hi)}",
        )

    add("m19_falsified_sigma_cav", "physics", "shift Thoma cavitation number sigma_cav upward by +1", m19)

    def m20() -> bytes:
        # Corrupt ISO 5167 discharge factor phi_iso on exact_rational_roots_1_3 to trivial 1/1.
        return _replace_case_field(cert_bytes, "exact_rational_roots_1_3", "phi_iso", "phi_iso 1/1 1/1 1 1")

    add("m20_corrupted_iso_phi", "physics", "corrupt ISO 5167 velocity-of-approach factor phi_iso to 1/1", m20)

    # --- Category D: Precision-cliff, interior-cavitation & 3-valued gate verdicts (8) ---
    add(
        "m21_cliff_cav_false_safe_flip",
        "gate",
        "flip cavitating precision cliff verdict from VIOLATION 1 to SAFE 0",
        lambda: _flip_verdict_and_summary(cert_bytes, "cliff_cav_false_safe", "SAFE", 0, +1, -1, 0),
    )
    add(
        "m22_cliff_cav_false_alarm_flip",
        "gate",
        "flip safe precision cliff verdict from SAFE 0 to VIOLATION 1",
        lambda: _flip_verdict_and_summary(cert_bytes, "cliff_cav_false_alarm", "VIOLATION", 1, -1, +1, 0),
    )
    add(
        "m23_cliff_mach_false_safe_flip",
        "gate",
        "flip Mach-exceeding precision cliff verdict from VIOLATION 2 to SAFE 0",
        lambda: _flip_verdict_and_summary(cert_bytes, "cliff_mach_false_safe", "SAFE", 0, +1, -1, 0),
    )
    add(
        "m24_cliff_discharge_false_safe_flip",
        "gate",
        "flip choked discharge precision cliff verdict from VIOLATION 4 to SAFE 0",
        lambda: _flip_verdict_and_summary(cert_bytes, "cliff_discharge_false_safe", "SAFE", 0, +1, -1, 0),
    )
    add(
        "m25_interior_cav_marked_safe",
        "gate",
        "erase interior witness and mark corner-safe interior-cavitating box SAFE",
        lambda: _flip_verdict_and_summary(
            cert_bytes,
            "box_corner_safe_interior_cav",
            "SAFE",
            0,
            +1,
            -1,
            0,
            delta_icav=-1,
            clear_interior=True,
        ),
    )
    add(
        "m26_interior_witness_out_of_box",
        "gate",
        "place interior cavitation witness beta_wit=9/10 outside [63/100, 87/100]",
        lambda: _replace_case_field(
            cert_bytes,
            "box_corner_safe_interior_cav",
            "interior",
            "interior 1 9/10 -100/1",
        ),
    )
    add(
        "m27_unresolved_box_marked_safe",
        "gate",
        "collapse honest UNRESOLVED boundary-straddling box to SAFE 0",
        lambda: _flip_verdict_and_summary(cert_bytes, "box_boundary_straddle_unresolved", "SAFE", 0, +1, 0, -1),
    )
    add(
        "m28_betz_cap_violation_cleared",
        "gate",
        "clear Betz extraction cap VIOLATION 8 to SAFE 0",
        lambda: _flip_verdict_and_summary(cert_bytes, "venturi_coupled_betz_violation", "SAFE", 0, +1, -1, 0),
    )

    # Confirm all 28 mutants have distinct SHA-256 hashes.
    seen: set[str] = set()
    for m in mutants:
        h = hashlib.sha256(m.data).hexdigest()
        require(h not in seen, f"duplicate mutant bytes for {m.name}")
        seen.add(h)
    return tuple(mutants)


def run_mutations(
    input_path: Path,
    cert_path: Path,
    c_bins: Sequence[Path] = (),
) -> dict[str, object]:
    """Run all 28 mutants against Python verifier and every supplied C11 binary."""
    input_bytes = input_path.read_bytes()
    cert_bytes = cert_path.read_bytes()

    # Baseline valid certificate must pass Python and every C11 binary.
    vse.verify_certificate(input_bytes, cert_bytes)
    for cbin in c_bins:
        proc = subprocess.run(
            [str(cbin), "--verify", str(input_path), str(cert_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        require(proc.returncode == 0 and proc.stderr == "", f"baseline C11 verify failed for {cbin}: {proc.stderr}")

    suite = vse.parse_suite_input(input_bytes)
    mutants = build_mutants(cert_bytes, suite.bits)

    py_killed = 0
    c_killed: dict[str, int] = {str(cb): 0 for cb in c_bins}
    records: list[dict[str, object]] = []

    with tempfile.TemporaryDirectory(prefix="vse_mut_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        for m in mutants:
            py_rejected = False
            py_reason = ""
            try:
                vse.verify_certificate(input_bytes, m.data)
            except ValueError as exc:
                py_rejected = True
                py_reason = str(exc)
            require(py_rejected, f"Python verifier SURVIVED mutant {m.name}")
            py_killed += 1

            c_results: dict[str, str] = {}
            if c_bins:
                m_file = tmp_path.joinpath(f"{m.name}.vsq")
                m_file.write_bytes(m.data)
                for cbin in c_bins:
                    proc = subprocess.run(
                        [str(cbin), "--verify", str(input_path), str(m_file)],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    # Reject must be clean exit code 1 (not crash/sanitizer signal < 0 or > 1).
                    require(
                        proc.returncode == 1,
                        f"C11 binary {cbin} returned {proc.returncode} (expected 1) on {m.name}: {proc.stderr}",
                    )
                    require(
                        "AddressSanitizer" not in proc.stderr and "UndefinedBehaviorSanitizer" not in proc.stderr,
                        f"sanitizer triggered on {m.name}: {proc.stderr}",
                    )
                    c_killed[str(cbin)] += 1
                    c_results[cbin.name] = proc.stderr.strip()

            records.append(
                {
                    "name": m.name,
                    "category": m.category,
                    "description": m.description,
                    "py_rejected": py_rejected,
                    "py_reason": py_reason,
                    "c_reasons": c_results,
                }
            )

    total = len(mutants)
    require(py_killed == total, "not all mutants killed in Python")
    for k, v in c_killed.items():
        require(v == total, f"not all mutants killed in {k}")

    return {
        "total_mutants": total,
        "python_killed": py_killed,
        "c_bins_tested": len(c_bins),
        "c_killed_all": all(v == total for v in c_killed.values()),
        "mutants": records,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path(_HERE).joinpath("suite_input.vsq"))
    parser.add_argument("--cert", type=Path, default=Path(_HERE).joinpath("certified_enclosures.vsq"))
    parser.add_argument("--c-bin", type=Path, action="append", default=[], help="compiled C11 verifier binary")
    parser.add_argument("--json", action="store_true", help="emit JSON report")
    args = parser.parse_args(argv)
    try:
        report = run_mutations(args.input, args.cert, args.c_bin)
        if args.json:
            print(json.dumps(report, indent=2, sort_keys=True))
        else:
            print(
                f"mutations verified: {report['python_killed']}/{report['total_mutants']} killed in Python "
                f"(c_bins={report['c_bins_tested']}, c_all_killed={report['c_killed_all']})"
            )
        return 0
    except (OSError, ValueError) as exc:
        print(f"mutation harness failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
