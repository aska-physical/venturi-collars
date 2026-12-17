"""Exact operating points and replayable certificates for collars in series."""

import argparse
from dataclasses import dataclass, fields
from fractions import Fraction as Q
from io import BytesIO
from math import isqrt
from pathlib import Path
import re
import sys
from typing import NamedTuple, Sequence

GRID = 10**6
MAX_INT = 2**127 - 1
MAX_BYTES = 4 * 1024 * 1024
ALPHA_CAP = Q(16, 27)
MACH_LIMIT = 343 * Q(3, 10)
ACH, RESERVE, STATIC, SPEED, MACH, EXTRACTION = 1, 2, 4, 8, 16, 32
EMPTY, CLOSED, HALF_OPEN = 0, 1, 2


def require(condition: bool, reason: str) -> None:
    if not condition:
        raise ValueError(reason)


def exact(x: Q | int) -> Q:
    require(type(x) in (int, Q), "expected a rational or integer")
    return Q(x)


@dataclass(frozen=True)
class Plant:
    rho: Q
    area: Q
    volume: Q
    ach: Q
    head: Q
    fan: Q
    duct: Q
    reserve: Q
    cap: Q
    vmax: Q
    friction: Q

    def __post_init__(self) -> None:
        for field in fields(self):
            object.__setattr__(self, field.name, exact(getattr(self, field.name)))
        require(min(self.rho, self.area, self.volume, self.ach, self.vmax) > 0,
                "nonpositive flow input")
        require(0 < self.cap < self.head, "need 0 < static budget < shutoff head")
        require(min(self.fan, self.duct, self.reserve, self.friction) >= 0 and self.base > 0,
                "invalid resistance or reserve")

    @property
    def base(self) -> Q:
        return self.fan + self.duct

    @property
    def reference(self) -> tuple[Q, Q, Q, Q]:
        q = self.volume * self.ach / 3600
        u = q / self.area
        return q, u, self.rho * q, self.rho * u**2 / 2


class Stage(NamedTuple):
    ratio: Q
    alpha: Q
    w: Q
    drop: Q
    mix: Q
    friction: Q
    recovery: Q
    extraction: Q


class Balance(NamedTuple):
    loss: Q
    extraction: Q
    s: Q
    margin: Q
    headroom: Q
    static_margin: Q
    alpha_ach: Q
    alpha_static: Q


class Window(NamedTuple):
    """Admissible last turbine settings, with the prefix held fixed."""
    alpha_fan: Q
    lower: Q
    upper: Q
    kind: int

    def contains(self, alpha: Q) -> bool:
        a = exact(alpha)
        return self.kind != EMPTY and self.lower <= a and (
            a < self.upper or (self.kind == CLOSED and a == self.upper)
        )


class Bounds(NamedTuple):
    lo: Q
    hi: Q
    qlo: Q
    qhi: Q
    plo: Q
    phi: Q


class Case(NamedTuple):
    stages: tuple[Stage, ...]
    balance: Balance
    window: Window
    bounds: Bounds
    flags: int
    optimum: bool

    @property
    def score(self) -> Q:
        """Squared hydraulic power divided by the common required flow squared."""
        return self.balance.extraction**2 * self.balance.s**3


Design = Sequence[tuple[Q, Q]]


def root_bounds(s: Q) -> tuple[Q, Q]:
    """Adjacent grid points bracketing sqrt(s), coincident at a grid root."""
    s = exact(s)
    require(s >= 0, "negative radicand")
    k = isqrt(s.numerator * GRID**2 // s.denominator)
    lo = Q(k, GRID)
    return lo, lo if lo**2 == s else Q(k + 1, GRID)


def last_window(p: Plant, stages: Sequence[Stage], b: Balance, peak: Q) -> Window:
    # Speed imposes a minimum load. Both pressure budgets impose strict maxima.
    _, _, _, d = p.reference
    t = stages[-1].drop + d
    alpha_fan = b.alpha_ach - p.reserve / t
    v = min(p.vmax, MACH_LIMIT)
    lower = max(Q(0), b.alpha_ach + p.head * ((peak / v)**2 - 1) / t)
    strict = min(alpha_fan, b.alpha_static)
    upper = min(ALPHA_CAP, strict)
    kind = CLOSED if upper < strict else HALF_OPEN
    if (lower > upper or (lower == upper and kind == HALF_OPEN)
            or any(row.alpha > ALPHA_CAP for row in stages[:-1])):
        kind = EMPTY
    return Window(alpha_fan, lower, upper, kind)


def operating_point(p: Plant, design: Design) -> Case:
    """Evaluate one series chain. Pressure coefficients refer to required flow."""
    require(1 <= len(design) <= 16, "expected 1 to 16 stages")
    q, u, mass, d = p.reference
    stages = []
    for ratio, alpha in design:
        r, a = exact(ratio), exact(alpha)
        require(0 < r <= 1 and a >= 0, "invalid throat ratio or extraction")
        w = u / r
        t = p.rho * w**2 / 2
        drop = t - d
        mix = p.rho * (w - u)**2 / 2
        recovery = drop - mix
        require(p.rho * p.area * r * w == mass, "mass imbalance")
        require(0 <= recovery <= drop and recovery == p.rho * u * (w - u),
                "inconsistent diffuser recovery")
        stages.append(Stage(r, a, w, drop, mix, p.friction * t, recovery, a * t))

    loss = sum(row.mix + row.friction for row in stages)
    extraction = sum(row.extraction for row in stages)
    load = loss + extraction
    s = p.head / (p.base + load)
    require(p.head - p.fan * s == (p.duct + load) * s, "fan balance")
    margin = p.head - p.base - load
    headroom = margin - p.reserve
    spare = p.cap - load * s

    # Change the last turbine alone while keeping the upstream train installed.
    last = stages[-1]
    throat_head = last.drop + d
    alpha_ach = last.alpha + margin / throat_head
    limit = p.cap * p.base / (p.head - p.cap)
    alpha_static = last.alpha + (limit - load) / throat_head
    balance = Balance(loss, extraction, s, margin, headroom, spare, alpha_ach, alpha_static)

    lo, hi = root_bounds(s)
    pressure = extraction * s
    bounds = Bounds(lo, hi, q * lo, q * hi, q * lo * pressure, q * hi * pressure)
    peak = max(row.w for row in stages)
    speed2 = peak**2 * s
    flags = 0
    for bit, failed in (
        (ACH, margin < 0), (RESERVE, headroom <= 0), (STATIC, spare <= 0),
        (SPEED, speed2 > p.vmax**2), (MACH, speed2 > MACH_LIMIT**2),
        (EXTRACTION, any(row.alpha > ALPHA_CAP for row in stages)),
    ):
        if failed:
            flags |= bit

    window = last_window(p, stages, balance, peak)
    require(window.contains(last.alpha) == (flags == 0), "inconsistent feasible interval")

    # Sufficient global maximum test for this stage count (proof in README).
    optimum = False
    if not flags and all(row.ratio == last.ratio and row.alpha == ALPHA_CAP for row in stages):
        y = 1 / last.ratio
        g = p.base / (len(stages) * d)
        derivative = 2 * (1 + g) - y - (1 + p.friction + ALPHA_CAP) * y**2
        optimum = derivative >= 0 and (
            derivative == 0 or speed2 == min(p.vmax, MACH_LIMIT)**2
        )
    return Case(tuple(stages), balance, window, bounds, flags, optimum)


def wire(x: Q) -> str:
    require(max(abs(x.numerator), x.denominator) <= MAX_INT, "wire integer overflow")
    return f"{x.numerator}/{x.denominator}"


def record(tag: str, values: Sequence[Q]) -> str:
    return tag + " " + " ".join(map(wire, values))


def certify(p: Plant, designs: Sequence[Design]) -> bytes:
    """Export a catalogue, including honest failure witnesses and exact ranking."""
    require(1 <= len(designs) <= 256, "expected 1 to 256 cases")
    lines = ["VENTURI 1", record("plant", tuple(getattr(p, f.name) for f in fields(p))),
             record("reference", p.reference), f"cases {len(designs)}"]
    best = optimum = 0
    top = Q(-1)
    for index, design in enumerate(designs, 1):
        case = operating_point(p, design)
        lines.append(f"case {len(case.stages)}")
        lines.extend(record("stage", row) for row in case.stages)
        lines.extend((record("balance", case.balance),
                      record("window", case.window[:3]) + f" {case.window.kind}",
                      record("bounds", case.bounds), f"flags {case.flags}"))
        if case.optimum and not optimum:
            optimum = index
        if not case.flags:
            score = case.score
            if score > top:
                best, top = index, score
    lines.extend((f"optimum {optimum}", f"best {best}"))
    data = ("\n".join(lines) + "\n").encode("ascii")
    require(len(data) <= MAX_BYTES, "certificate too large")
    return data


def parse_q(token: bytes) -> Q:
    require(re.fullmatch(rb"-?[0-9]{1,39}/[1-9][0-9]{0,38}", token) is not None,
            "invalid rational")
    n, d = token.split(b"/")
    x = Q(int(n), int(d))
    require(wire(x).encode("ascii") == token, "noncanonical rational")
    return x


def verify(data: bytes) -> int:
    """Read only the free inputs, regenerate and compare every byte of the proof."""
    require(type(data) is bytes and len(data) <= MAX_BYTES, "invalid certificate size")
    stream = BytesIO(data)

    def row(tag: bytes, size: int) -> list[bytes]:
        line = stream.readline(1024)
        tokens = line[:-1].split(b" ")
        require(line.endswith(b"\n") and tokens[0] == tag and len(tokens) == size + 1,
                f"invalid {tag.decode()} row")
        return tokens[1:]

    def count(tag: bytes, limit: int) -> int:
        token, = row(tag, 1)
        require(1 <= len(token) <= 3 and token.isdigit() and 1 <= int(token) <= limit,
                f"invalid {tag.decode()} count")
        return int(token)

    require(stream.readline(16) == b"VENTURI 1\n", "invalid version")
    plant = Plant(*map(parse_q, row(b"plant", 11)))
    row(b"reference", 4)
    designs = []
    for _ in range(count(b"cases", 256)):
        design = []
        for _ in range(count(b"case", 16)):
            r, alpha = row(b"stage", 8)[:2]
            design.append((parse_q(r), parse_q(alpha)))
        designs.append(design)
        row(b"balance", 8)
        row(b"window", 4)
        row(b"bounds", 6)
        row(b"flags", 1)
    row(b"optimum", 1)
    best, = row(b"best", 1)
    require(not stream.read(1), "trailing bytes")
    expected = certify(plant, designs)
    if data != expected:
        for i, (actual, wanted) in enumerate(zip(BytesIO(data), BytesIO(expected)), 1):
            if actual != wanted:
                raise ValueError(f"certificate mismatch at line {i}")
        raise ValueError("certificate length mismatch")
    return int(best)


def example(name: str) -> bytes:
    """Reproducible model inputs, independent of the checked-in witnesses."""
    if name == "envelope":
        plant = Plant(Q(6, 5), Q(3, 100), 72, 6, 36, 6, Q(48, 5), Q(6, 5),
                      Q(135, 7), 9, Q(2, 27))
        single = [(Q(1, 2), Q(1, 9))]
        designs = [single, single * 2]
        # Immediately below, on and above static, reserve and ACH boundaries.
        for k in (125, 152, 179):
            designs.extend([[(Q(1, 2), Q(j, 864))] for j in (k - 1, k, k + 1)])
        designs.extend([
            [(Q(1, 2), Q(0))],
            [(Q(2, 3), Q(3, 5))],
            [(Q(2, 3), ALPHA_CAP)],
            [(Q(3, 4), Q(1, 4)), (Q(2, 3), Q(1, 6))],
            [(Q(2, 3), Q(1, 9))] * 3,
        ])
    elif name == "speed":
        plant = Plant(Q(6, 5), Q(3, 100), 72, 6, Q(856, 15), 6, Q(48, 5),
                      Q(6, 5), 30, 6, Q(2, 27))
        designs = [[(r, a)] * 2 for r in (Q(9, 10), Q(8, 9), Q(7, 8))
                   for a in (Q(1, 2), ALPHA_CAP)]
    else:
        raise ValueError("unknown example")
    return certify(plant, designs)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--emit", choices=("envelope", "speed"), help="write example to stdout")
    action.add_argument("--check", metavar="FILE", help="replay certificate, or - for stdin")
    args = parser.parse_args()
    try:
        if args.emit:
            sys.stdout.buffer.write(example(args.emit))
        else:
            if args.check == "-":
                data = sys.stdin.buffer.read(MAX_BYTES + 1)
            else:
                with Path(args.check).open("rb") as stream:
                    data = stream.read(MAX_BYTES + 1)
            best = verify(data)
            print(f"verified {data.count(b'case ')} cases, best {best}")
        return 0
    except (OSError, ValueError) as exc:
        print(f"rejected: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
