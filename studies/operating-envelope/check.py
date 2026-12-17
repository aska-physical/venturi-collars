"""Reproduce both certificates and run the regression and fault-injection suites."""

import ast
import hashlib
import os
from pathlib import Path
import resource
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PREVIOUS = ROOT / "studies/cascaded-choke-and-cycle-ventilation-audit"
MODES = (("-I", "-B"), ("-I", "-O", "-B"), ("-I", "-B", "-W", "error"))


def run(*command, cwd=HERE) -> bytes:
    result = subprocess.run(command, cwd=cwd, stdout=subprocess.PIPE, check=True)
    if sys.platform == "linux" and peak_rss() >= 250 * 1024:
        raise RuntimeError(f"RSS reached {peak_rss()} KiB after {command}")
    return result.stdout


def peak_rss() -> int:
    # On Linux RUSAGE_SELF can retain the launching shell's high-water mark
    # across exec. VmHWM belongs to this process image, in KiB.
    status = Path("/proc/self/status").read_text().splitlines()
    own = next(int(line.split()[1]) for line in status if line.startswith("VmHWM:"))
    return max(own, resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)


def build(binary: Path, extra: tuple[str, ...]) -> None:
    # Limit the compiler separately. ASan needs a large virtual shadow mapping.
    soft, hard = resource.getrlimit(resource.RLIMIT_AS)
    limit = 192 * 1024**2
    if sys.platform == "linux" and (soft == resource.RLIM_INFINITY or soft > limit):
        resource.setrlimit(resource.RLIMIT_AS, (limit, hard))
    try:
        run("gcc", "-std=c11", "-O3", "-Wall", "-Wextra", "-Werror", *extra,
            ROOT / "c/venturi_cert_verify.c", "-o", binary)
    finally:
        resource.setrlimit(resource.RLIMIT_AS, (soft, hard))


def require_equal(a, b, label: str) -> None:
    if a != b:
        raise RuntimeError(f"output mismatch for {label}")


def check_examples(binary: Path, mode: tuple[str, ...]) -> bytes:
    python = (sys.executable, *mode)
    transcript = bytearray()
    for name in ("envelope", "speed"):
        path = HERE / (name + ".cert")
        emitted = run(*python, "venturi.py", "--emit", name)
        require_equal(emitted, path.read_bytes(), name)
        summary = run(*python, "venturi.py", "--check", path)
        require_equal(summary, run(binary, path), "independent replay")
        transcript.extend(emitted + summary)
    transcript.extend(run(*python, "mutations.py", binary))
    transcript.extend(run(*python, "test_venturi.py"))
    return bytes(transcript)


def main() -> None:
    os.environ["CUDA_VISIBLE_DEVICES"] = ""
    os.environ["ASAN_OPTIONS"] = (
        "quarantine_size_mb=8:malloc_context_size=8:detect_leaks=1:halt_on_error=1"
    )
    for source in HERE.glob("*.py"):
        for node in ast.walk(ast.parse(source.read_bytes())):
            if isinstance(node, ast.Assert) or (
                isinstance(node, ast.Constant) and type(node.value) in (float, complex)
            ):
                raise RuntimeError(f"unexpected assertion or inexact literal in {source.name}")

    python = (sys.executable, *MODES[0])
    print(run(*python, "verify.py", cwd=ROOT).decode(), end="")
    run(*python, "-m", "unittest", "discover", "-s", "tests", cwd=ROOT)
    run(*python, "cascaded_cycle_ventilation_audit.py", "--check",
        "cascaded_cycle_ventilation_certificate.json", cwd=PREVIOUS)
    run(*python, "test_cascaded_cycle_ventilation_r5.py", cwd=PREVIOUS)

    sanitize = ("-g", "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
                "-fno-omit-frame-pointer", "-no-pie")
    reference = None
    with TemporaryDirectory() as tmp:
        for name, extra in (("release", ()), ("sanitized", sanitize)):
            binary = Path(tmp) / name
            build(binary, extra)
            os.environ["VENTURI_VERIFY"] = str(binary)
            for mode in MODES:
                output = check_examples(binary, mode)
                if reference is None:
                    reference = output
                require_equal(reference, output, f"{name} {mode}")
            print(name, output.splitlines()[-1].decode())
    print("Three isolated modes matched, stdout SHA256", hashlib.sha256(reference).hexdigest())
    if sys.platform == "linux":
        print(f"Peak process RSS {peak_rss()} KiB", file=sys.stderr)


if __name__ == "__main__":
    main()
