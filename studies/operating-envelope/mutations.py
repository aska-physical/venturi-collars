"""Replay the same corrupted V1 witnesses in Python and a separately built C verifier."""

from fractions import Fraction as Q
from hashlib import sha256
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import venturi


def mutants(data: bytes):
    rows = data.decode("ascii").splitlines()

    def indices(tag):
        return [i for i, row in enumerate(rows) if row.startswith(tag + " ")]

    def values(i):
        return tuple(map(Q, rows[i].split()[1:]))

    def edit(i, *changes):
        fields = rows[i].split()
        for column, value in changes:
            if isinstance(value, Q):
                value = f"{value.numerator}/{value.denominator}"
            fields[column] = str(value)
        lines = rows.copy()
        lines[i] = " ".join(fields)
        return ("\n".join(lines) + "\n").encode("ascii")

    # The first case is a single collar. The second repeats it in series.
    plant, = indices("plant")
    ref, = indices("reference")
    stage, _, downstream, *_ = indices("stage")
    balances = indices("balance")
    single, pair = balances[:2]
    window, empty, *_ = indices("window")
    bounds = indices("bounds")[0]
    flags = indices("flags")
    q, u, mass, d = values(ref)
    r, alpha, w, drop, mix, friction, recovery, turbine = values(stage)
    loss, extraction, s, margin, _, _, _, _ = values(single)
    _, _, _, deficit, _, static, ach_limit, static_limit = values(pair)
    lo, hi, qlo, qhi, plo, phi = values(bounds)

    if not (lo < hi and deficit < 0 and static < 0
            and values(balances[3])[5] == values(balances[6])[4] == values(balances[9])[3] == 0):
        raise RuntimeError("expected cascade and boundary witnesses are missing")

    def flip(case, bit):
        i = flags[case - 1]
        return edit(i, (1, int(rows[i].split()[1]) ^ bit))

    yield "mass imbalance", edit(ref, (3, mass * r))
    yield "wrong inlet dynamic pressure", edit(ref, (4, d + drop))
    yield "no throat acceleration", edit(stage, (3, u))
    yield "reversed Bernoulli drop", edit(stage, (4, -drop))
    yield "negative Borda-Carnot loss", edit(stage, (5, -mix))
    yield "ignored wall friction", edit(stage, (6, Q(0)))
    yield "perfect diffuser", edit(stage, (5, Q(0)), (7, drop))
    yield "wrong recovery sign", edit(stage, (7, -recovery))
    yield "extraction at inlet velocity", edit(stage, (8, alpha * d))
    yield "downstream mass leak", edit(downstream, (3, w * 2))
    yield "dropped second loss", edit(pair, (1, loss))
    yield "dropped second turbine", edit(pair, (2, extraction))
    yield "single-collar flow superposition", edit(pair, (3, s))
    yield "inverted choke deficit", edit(pair, (4, -deficit))
    yield "omitted fan reserve", edit(single, (5, margin))
    yield "inverted static deficit", edit(pair, (6, -static))
    yield "raised choke threshold", edit(pair, (7, ach_limit + 1))
    yield "raised static threshold", edit(pair, (8, static_limit + 1))
    yield "move reserve cutoff to ACH cutoff", edit(window, (1, values(single)[6]))
    yield "omit minimum load for speed", edit(window, (2, Q(0)))
    yield "allow load up to reserve cutoff", edit(window, (3, values(window)[0]))
    yield "close strict budget endpoint", edit(window, (4, 1))
    yield "invent feasible interval", edit(empty, (4, 2))
    yield "round lower root inward", edit(bounds, (1, hi), (3, qhi), (5, phi))
    yield "round upper root inward", edit(bounds, (2, lo), (4, qlo), (6, plo))
    wide = hi + Q(1, 10**6)
    yield "overwide root", edit(bounds, (2, wide), (4, q * wide), (6, q * wide * s * turbine))
    yield "inverted flow interval", edit(bounds, (3, qhi), (4, qlo))
    yield "power at required flow", edit(bounds, (5, q * turbine), (6, q * turbine))
    yield "count wall loss as useful power", edit(bounds, (6, phi + qhi * s * friction))
    yield "inverted power interval", edit(bounds, (5, phi), (6, plo))
    # Cases 4, 7 and 10 land exactly on the respective pressure boundaries.
    yield "hide ACH violation", flip(2, 1)
    yield "accept equality at static cap", flip(4, 4)
    yield "drop fan headroom guard", flip(7, 2)
    yield "mark ACH equality as shortfall", flip(10, 1)
    yield "ignore velocity limit", flip(12, 8)
    yield "false Mach failure", flip(1, 16)
    yield "ignore extraction cap", flip(13, 32)
    yield "false continuous optimum", edit(-2, (1, 1))
    yield "select choked design", edit(-1, (1, 2))
    yield "select suboptimal safe design", edit(-1, (1, 1))
    yield "zero duct area", edit(plant, (2, Q(0)))
    yield "zero throat", edit(stage, (1, Q(0)))
    yield "negative turbine load", edit(stage, (2, -alpha))
    yield "integer parse overflow", edit(plant, (1, Q(2**127)))
    maximum = Q(2**127 - 1)
    yield "required flow overflow", edit(plant, (3, maximum), (4, maximum))
    yield "zero denominator", edit(ref, (1, "1/0"))
    yield "unreduced fraction", edit(ref, (1, f"{2 * q.numerator}/{2 * q.denominator}"))
    yield "negative zero", edit(balances[9], (4, "-0/1"))
    yield "nonfinite", edit(ref, (1, "NaN"))
    yield "negative denominator", edit(stage, (1, f"-{r.numerator}/-{r.denominator}"))
    yield "unknown version", edit(0, (1, 2))
    yield "wrong cascade length", edit(indices("case")[1], (1, 1))
    yield "truncated cascade", data[:data.index(b"case 2\n") + 7]
    yield "trailing bytes", data + b"\x00best 0\n"
    yield "missing final LF", data[:-1]


def replay(binary: str, data: bytes, name: str, expected: int) -> None:
    result = subprocess.run([binary, "-"], input=data, capture_output=True, timeout=10)
    if (result.returncode != expected or bool(result.stderr) != bool(expected)
            or b"Sanitizer" in result.stderr or b"runtime error:" in result.stderr):
        raise RuntimeError(f"C replay failed for {name} ({result.returncode}) {result.stderr!r}")


def main(binary: str) -> None:
    data = HERE.joinpath("envelope.cert").read_bytes()
    venturi.verify(data)
    replay(binary, data, "positive control", 0)
    seen = {sha256(data).digest()}
    for name, changed in mutants(data):
        digest = sha256(changed).digest()
        if digest in seen:
            raise RuntimeError(f"duplicate or ineffective mutation {name}")
        seen.add(digest)
        try:
            venturi.verify(changed)
        except ValueError:
            pass
        else:
            raise RuntimeError(f"Python accepted {name}")
        replay(binary, changed, name, 1)
    count = len(seen) - 1
    if count < 55:
        raise RuntimeError("mutation coverage regressed")
    print(f"Python and C each rejected {count}/{count} distinct mutants")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: mutations.py C_BINARY")
    main(sys.argv[1])
