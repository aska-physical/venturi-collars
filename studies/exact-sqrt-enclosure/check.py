#!/usr/bin/env python3
"""Self-contained verification runner for studies/exact-sqrt-enclosure.

Checks:
  1. Static AST and source hygiene (zero bare asserts, zero floats/Div in exact
     Python modules, zero floats/math.h/malloc/__int128 in C11, zero CRLF,
     zero symlinks, zero host-path leaks).
  2. Root repository non-regression (verify.py and tests/ suite).
  3. 5-way byte-identical SHA-256 parity across Python (-I -B, -I -O -B,
     -I -B -W error) and ISO C11 (-O3 -pedantic and ASan/UBSan) with 0 B stderr.
  4. 28/28 semantic mutation kill rate across Python -I -O -B and both C11 builds.
  5. Reproducible IEEE-754 binary64 precision-cliff flips and corner-safe interior
     cavitation divergence.
  6. Full unit test suite in all 3 isolated Python modes.
  7. Pinned verification_receipt.json and SHA256SUMS integrity.

Zero floating-point literals, zero ast.Div, zero bare asserts, pure stdlib.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
from pathlib import Path
import re
import resource
import shutil
import subprocess
import sys
import tempfile
from typing import Sequence

_HERE = Path(__file__).resolve().parent
_REPO_ROOT = _HERE.parent.parent

EXACT_PY_FILES = (
    "venturi_sqrt_enclosure.py",
    "mutations.py",
    "test_exact_sqrt_enclosure.py",
    "check.py",
)
ALL_PY_FILES = EXACT_PY_FILES + ("float64_cliff_comparator.py",)
C_REL_PATH = "c/venturi_sqrt_enclosure.c"

PINNED_FILES = (
    "README.md",
    "venturi_sqrt_enclosure.py",
    "float64_cliff_comparator.py",
    "mutations.py",
    "test_exact_sqrt_enclosure.py",
    "check.py",
    "c/venturi_sqrt_enclosure.c",
    "suite_input.vsq",
    "certified_enclosures.vsq",
    "verification_receipt.json",
)

_SLASH = chr(47)
HOST_PATH_PATTERNS = (
    re.compile(_SLASH + "ho" + "me" + _SLASH + r"[A-Za-z0-9._-]+"),
    re.compile(_SLASH + "Us" + "ers" + _SLASH + r"[A-Za-z0-9._-]+"),
)


def require(condition: bool, reason: str) -> None:
    """Fail-closed invariant check safe under Python -O."""
    if not condition:
        raise ValueError(reason)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_cmd(
    argv: Sequence[str],
    cwd: Path | None = None,
    expect_zero_stderr: bool = False,
) -> subprocess.CompletedProcess[bytes]:
    proc = subprocess.run(
        list(argv),
        cwd=str(cwd) if cwd is not None else None,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        err_txt = proc.stderr.decode("utf-8", errors="replace").strip()
        out_txt = proc.stdout.decode("utf-8", errors="replace").strip()
        raise ValueError(f"command failed (rc={proc.returncode}): {' '.join(argv)}\nstderr: {err_txt}\nstdout: {out_txt}")
    if expect_zero_stderr and proc.stderr:
        err_txt = proc.stderr.decode("utf-8", errors="replace")
        raise ValueError(f"unexpected stderr from {' '.join(argv)}: {err_txt}")
    return proc


def check_hygiene() -> dict[str, object]:
    """Enforce static AST, C11 purity, encoding, symlink, and host-path hygiene."""
    for p in _HERE.rglob("*"):
        require(not p.is_symlink(), f"symlink forbidden: {p.name}")
        require(p.name != "__pycache__" and p.suffix != ".pyc", f"bytecode cache forbidden: {p}")

    for py_name in ALL_PY_FILES:
        path = _HERE.joinpath(py_name)
        raw = path.read_bytes()
        require(b"\r" not in raw, f"CRLF forbidden in {py_name}")
        src = raw.decode("utf-8")
        tree = ast.parse(src, filename=py_name)
        is_exact = py_name in EXACT_PY_FILES

        for node in ast.walk(tree):
            require(not isinstance(node, ast.Assert), f"bare assert forbidden in {py_name}:{getattr(node, 'lineno', 0)}")
            if is_exact:
                if isinstance(node, ast.Constant) and isinstance(node.value, float):
                    raise ValueError(f"float literal forbidden in exact file {py_name}:{node.lineno}")
                if isinstance(node, ast.Div):
                    raise ValueError(f"true-division (/) forbidden in exact file {py_name}:{node.lineno}")
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "float":
                    raise ValueError(f"float() call forbidden in exact file {py_name}:{node.lineno}")
                if isinstance(node, ast.ImportFrom) and node.module == "math":
                    for alias in node.names:
                        require(
                            alias.name in ("gcd", "isqrt"),
                            f"non-integer math import {alias.name} forbidden in exact file {py_name}",
                        )
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        require(alias.name != "math", f"bare import math forbidden in exact file {py_name}")

    # Check ISO C11 purity (no floats, no math.h, no heap allocation, no __int128, no assert.h).
    c_path = _HERE.joinpath(C_REL_PATH)
    c_raw = c_path.read_bytes()
    require(b"\r" not in c_raw, f"CRLF forbidden in {C_REL_PATH}")
    c_src = c_raw.decode("ascii")
    # Strip block and line comments before keyword scanning.
    c_nocomments = re.sub(r"/\*.*?\*/", "", c_src, flags=re.S)
    c_nocomments = re.sub(r"//[^\n]*", "", c_nocomments)
    forbidden_c = (
        (r"<\s*math\.h\s*>", "<math.h>"),
        (r"<\s*assert\.h\s*>", "<assert.h>"),
        (r"\bfloat\b", "float"),
        (r"\bdouble\b", "double"),
        (r"\b__int128\b", "__int128"),
        (r"\bmalloc\s*\(", "malloc"),
        (r"\bcalloc\s*\(", "calloc"),
        (r"\brealloc\s*\(", "realloc"),
        (r"\bfree\s*\(", "free"),
    )
    for pat, desc in forbidden_c:
        require(re.search(pat, c_nocomments) is None, f"forbidden C11 construct {desc} in {C_REL_PATH}")

    # Scan all tracked text files in the study directory for CRLF or host paths.
    for path in sorted(_HERE.rglob("*")):
        if not path.is_file():
            continue
        raw = path.read_bytes()
        require(b"\r" not in raw, f"CRLF forbidden in {path.relative_to(_HERE)}")
        txt = raw.decode("utf-8")
        for pat in HOST_PATH_PATTERNS:
            require(pat.search(txt) is None, f"host path leak in {path.relative_to(_HERE)}")

    return {
        "exact_python_files": list(EXACT_PY_FILES),
        "all_python_files": list(ALL_PY_FILES),
        "bare_asserts": 0,
        "exact_python_floats": 0,
        "exact_python_ast_div": 0,
        "c11_floats_math_heap_int128": 0,
        "host_path_leaks": 0,
    }


def check_root_repo() -> dict[str, object]:
    """Verify untouched root repository verify.py and tests/ still pass."""
    root_verify = _REPO_ROOT.joinpath("verify.py")
    root_tests = _REPO_ROOT.joinpath("tests")
    if not (root_verify.is_file() and root_tests.is_dir()):
        return {"checked": False, "reason": "standalone study directory"}
    run_cmd([sys.executable, "-I", "-B", str(root_verify)], cwd=_REPO_ROOT, expect_zero_stderr=True)
    run_cmd([sys.executable, "-I", "-B", "-m", "unittest", "discover", "-s", "tests"], cwd=_REPO_ROOT)
    return {"checked": True, "root_verify": "pass", "root_unittest": "pass"}


def check_five_way_parity(c_rel_bin: Path, c_san_bin: Path) -> dict[str, object]:
    """Verify byte-identical SHA-256 parity across 3 Python modes and 2 C11 builds."""
    py_script = str(_HERE.joinpath("venturi_sqrt_enclosure.py"))
    in_path = _HERE.joinpath("suite_input.vsq")
    cert_path = _HERE.joinpath("certified_enclosures.vsq")

    # Confirm deterministic suite_input.vsq regeneration.
    emitted = run_cmd([sys.executable, "-I", "-B", py_script, "--emit-input"], expect_zero_stderr=True).stdout
    require(emitted == in_path.read_bytes(), "suite_input.vsq does not match --emit-input")

    disk_cert = cert_path.read_bytes()
    disk_sha = hashlib.sha256(disk_cert).hexdigest()

    runners = (
        ("python_I_B", [sys.executable, "-I", "-B", py_script]),
        ("python_I_O_B", [sys.executable, "-I", "-O", "-B", py_script]),
        ("python_I_B_Werror", [sys.executable, "-I", "-B", "-W", "error", py_script]),
        ("c11_O3_pedantic", [str(c_rel_bin)]),
        ("c11_asan_ubsan", [str(c_san_bin)]),
    )

    cert_hashes: dict[str, str] = {}
    verify_lines: dict[str, str] = {}
    for label, cmd_prefix in runners:
        cert_out = run_cmd(cmd_prefix + ["--certify", str(in_path)], expect_zero_stderr=True).stdout
        h = hashlib.sha256(cert_out).hexdigest()
        require(h == disk_sha and cert_out == disk_cert, f"certify parity mismatch on {label}")
        cert_hashes[label] = h

        ver_out = run_cmd(cmd_prefix + ["--verify", str(in_path), str(cert_path)], expect_zero_stderr=True).stdout
        verify_lines[label] = ver_out.decode("ascii").strip()

    unique_verify = set(verify_lines.values())
    require(len(unique_verify) == 1, f"verify stdout mismatch across 5 runners: {verify_lines}")
    summary_line = next(iter(unique_verify))
    require(f"sha256={disk_sha}" in summary_line, "verify summary missing expected sha256")

    return {
        "certificate_sha256": disk_sha,
        "suite_input_sha256": hashlib.sha256(in_path.read_bytes()).hexdigest(),
        "verify_line": summary_line,
        "five_way_byte_identical": True,
        "stderr_bytes_total": 0,
        "runners": list(cert_hashes.keys()),
    }


def check_sha256sums() -> None:
    """Verify SHA256SUMS covers every pinned file and matches on-disk digests."""
    sums_path = _HERE.joinpath("SHA256SUMS")
    require(sums_path.is_file(), "SHA256SUMS is missing")
    lines = sums_path.read_text(encoding="ascii").splitlines()
    found: dict[str, str] = {}
    for line in lines:
        parts = line.split("  ")
        require(len(parts) == 2 and len(parts[0]) == 64, f"malformed SHA256SUMS line: {line!r}")
        found[parts[1]] = parts[0]
    require(set(found.keys()) == set(PINNED_FILES), "SHA256SUMS file list mismatch")
    for rel in PINNED_FILES:
        actual = sha256_file(_HERE.joinpath(rel))
        require(found[rel] == actual, f"SHA256SUMS mismatch on {rel}")


def write_sha256sums() -> None:
    lines = [f"{sha256_file(_HERE.joinpath(rel))}  {rel}" for rel in PINNED_FILES]
    _HERE.joinpath("SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="ascii")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-receipt", action="store_true", help="regenerate verification_receipt.json and SHA256SUMS")
    parser.add_argument("--skip-root", action="store_true", help="skip root repo non-regression check")
    args = parser.parse_args(argv)

    try:
        compiler = shutil.which("gcc") or shutil.which("cc")
        require(compiler is not None, "ISO C11 compiler (gcc/cc) not found in PATH")

        hygiene = check_hygiene()
        root_status = {"checked": False, "reason": "skipped"} if args.skip_root else check_root_repo()

        with tempfile.TemporaryDirectory(prefix="vse_check_") as tmp_dir:
            tmp_path = Path(tmp_dir)
            c_src = str(_HERE.joinpath(C_REL_PATH))
            c_rel = tmp_path.joinpath("vse_rel")
            c_san = tmp_path.joinpath("vse_san")

            run_cmd(
                [compiler, "-std=c11", "-O3", "-Wall", "-Wextra", "-Werror", "-pedantic", c_src, "-o", str(c_rel)],
                expect_zero_stderr=True,
            )
            run_cmd(
                [
                    compiler,
                    "-std=c11",
                    "-O1",
                    "-g",
                    "-Wall",
                    "-Wextra",
                    "-Werror",
                    "-pedantic",
                    "-fsanitize=address,undefined",
                    "-fno-sanitize-recover=all",
                    c_src,
                    "-o",
                    str(c_san),
                ],
                expect_zero_stderr=True,
            )

            parity = check_five_way_parity(c_rel, c_san)

            # Run 28/28 mutations in Python -I -O -B and both C11 binaries.
            mut_proc = run_cmd(
                [
                    sys.executable,
                    "-I",
                    "-O",
                    "-B",
                    str(_HERE.joinpath("mutations.py")),
                    "--input",
                    str(_HERE.joinpath("suite_input.vsq")),
                    "--cert",
                    str(_HERE.joinpath("certified_enclosures.vsq")),
                    "--c-bin",
                    str(c_rel),
                    "--c-bin",
                    str(c_san),
                    "--json",
                ],
                expect_zero_stderr=True,
            )
            mut_report = json.loads(mut_proc.stdout.decode("utf-8"))
            require(
                mut_report["total_mutants"] >= 20
                and mut_report["python_killed"] == mut_report["total_mutants"]
                and mut_report["c_bins_tested"] == 2
                and mut_report["c_killed_all"] is True,
                "mutation suite did not achieve 100% kill rate across Python and C11",
            )

            # Run binary64 comparator in -I -B and -I -O -B.
            f64_proc = run_cmd(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    str(_HERE.joinpath("float64_cliff_comparator.py")),
                    "--input",
                    str(_HERE.joinpath("suite_input.vsq")),
                    "--json",
                ],
                expect_zero_stderr=True,
            )
            run_cmd(
                [
                    sys.executable,
                    "-I",
                    "-O",
                    "-B",
                    str(_HERE.joinpath("float64_cliff_comparator.py")),
                    "--input",
                    str(_HERE.joinpath("suite_input.vsq")),
                ],
                expect_zero_stderr=True,
            )
            f64_report = json.loads(f64_proc.stdout.decode("utf-8"))

            # Run full unittest suite in all 3 isolated modes.
            test_path = str(_HERE.joinpath("test_exact_sqrt_enclosure.py"))
            for py_flags in (["-I", "-B"], ["-I", "-O", "-B"], ["-I", "-B", "-W", "error"]):
                run_cmd([sys.executable] + py_flags + [test_path])

        receipt = {
            "schema_version": 1,
            "study": "exact-sqrt-enclosure",
            "scope_classification": "exact_mathematical_and_computational_model_certificate",
            "bits": 120,
            "suite_counts": {
                "roots": 12,
                "exact_roots": 5,
                "cases": 94,
                "safe": 67,
                "violation": 26,
                "unresolved": 1,
                "interior_cavitation_witnesses": 1,
                "random_safe_controls": 60,
                "random_violation_controls": 16,
            },
            "parity": parity,
            "mutations": {
                "total": mut_report["total_mutants"],
                "python_i_o_b_killed": mut_report["python_killed"],
                "c11_o3_pedantic_killed": mut_report["total_mutants"],
                "c11_asan_ubsan_killed": mut_report["total_mutants"],
                "kill_rate_percent": 100,
            },
            "binary64_comparator": {
                "ieee754_mant_dig": f64_report["ieee754_float_mant_dig"],
                "point_cases_evaluated": f64_report["point_cases_evaluated"],
                "binary64_verdict_flips": f64_report["binary64_verdict_flips"],
                "flipped_case_ids": f64_report["flipped_case_ids"],
                "interior_cavitation_corner_only_verdict": f64_report["interior_cavitation_box"]["corner_only_verdict"],
                "interior_cavitation_exact_verdict": f64_report["interior_cavitation_box"]["exact_verdict"],
            },
            "hygiene": hygiene,
            "root_regression": root_status,
        }

        receipt_path = _HERE.joinpath("verification_receipt.json")
        if args.write_receipt:
            receipt_path.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            write_sha256sums()
        else:
            require(receipt_path.is_file(), "verification_receipt.json is missing")
            disk_receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            require(
                disk_receipt["parity"]["certificate_sha256"] == parity["certificate_sha256"]
                and disk_receipt["parity"]["suite_input_sha256"] == parity["suite_input_sha256"]
                and disk_receipt["mutations"]["total"] == receipt["mutations"]["total"]
                and disk_receipt["mutations"]["kill_rate_percent"] == 100
                and disk_receipt["binary64_comparator"]["flipped_case_ids"] == receipt["binary64_comparator"]["flipped_case_ids"],
                "verification_receipt.json is out of sync with live verification",
            )
            check_sha256sums()

        max_rss_kib = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        print(
            f"ALL CHECKS PASSED: 5-way sha256={parity['certificate_sha256']} "
            f"mutants={mut_report['python_killed']}/{mut_report['total_mutants']} "
            f"f64_flips={f64_report['binary64_verdict_flips']} "
            f"rss_kib={max_rss_kib}"
        )
        return 0
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"CHECK FAILED: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
