#!/usr/bin/env python3
"""Exact-Q strict integer square-root enclosure certifier for Venturi collars.

Transfers strict rational isqrt endpoint bracketing onto Venturi collar
Bernoulli, continuity, throat static pressure, cavitation-margin, Mach-ceiling,
and discharge-ratio equations across sharp operating points and continuous
manufacturing/operating tolerance boxes.

Zero floating-point arithmetic, zero bare asserts, pure Python stdlib.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from fractions import Fraction as Q
import hashlib
from io import BytesIO
from math import gcd, isqrt
from pathlib import Path
import re
import sys
from typing import NamedTuple, Sequence

DEFAULT_BITS = 120
MIN_BITS = 16
MAX_BITS = 160
MAX_ROOTS = 64
MAX_CASES = 256
MAX_BYTES = 4 * 1024 * 1024
WITNESS_DELTA_BITS = 40
WITNESS_BETA_BITS = 24
DECIMAL_GRID = 10**6

ALPHA_BETZ_CAP = Q(16, 27)

FLAG_CAVITATION = 1
FLAG_MACH = 2
FLAG_DISCHARGE = 4
FLAG_EXTRACTION = 8
FLAG_INTERIOR_CAV = 16
ALL_FLAGS_MASK = (
    FLAG_CAVITATION
    | FLAG_MACH
    | FLAG_DISCHARGE
    | FLAG_EXTRACTION
    | FLAG_INTERIOR_CAV
)

VERDICT_SAFE = "SAFE"
VERDICT_VIOLATION = "VIOLATION"
VERDICT_UNRESOLVED = "UNRESOLVED"

TOKEN_Q_RE = re.compile(rb"-?(?:0|[1-9][0-9]*)/[1-9][0-9]*")
TOKEN_UINT_RE = re.compile(rb"0|[1-9][0-9]*")
TOKEN_LABEL_RE = re.compile(rb"[A-Za-z0-9_.-]{1,64}")


def require(condition: bool, reason: str) -> None:
    """Fail-closed invariant check safe under Python -O."""
    if not condition:
        raise ValueError(reason)


def exact_q(value: Q | int) -> Q:
    """Validate and convert an exact int or Fraction (rejecting bool and float)."""
    require(type(value) in (int, Q), f"expected exact int or Fraction, got {type(value).__name__}")
    return value if type(value) is Q else Q(value, 1)


def qdiv(a: Q, b: Q) -> Q:
    """Exact rational division without using true-division (/)."""
    a = exact_q(a)
    b = exact_q(b)
    require(b.numerator != 0, "division by zero")
    return Q(a.numerator * b.denominator, a.denominator * b.numerator)


def qsq(a: Q) -> Q:
    """Exact square of a rational number."""
    a = exact_q(a)
    return Q(a.numerator * a.numerator, a.denominator * a.denominator)


def wire_q(x: Q) -> str:
    """Format a canonical reduced rational string p/q."""
    x = exact_q(x)
    return f"{x.numerator}/{x.denominator}"


def parse_q_bytes(token: bytes) -> Q:
    """Parse and strictly canonical-check a rational token p/q."""
    require(TOKEN_Q_RE.fullmatch(token) is not None, f"malformed rational token {token!r}")
    num_b, den_b = token.split(b"/")
    require(num_b != b"-0", "negative zero forbidden")
    n = int(num_b)
    d = int(den_b)
    require(d > 0, "nonpositive denominator")
    require(gcd(abs(n), d) == 1, f"unreduced rational {token!r}")
    return Q(n, d)


def parse_uint_bytes(token: bytes, low: int, high: int, label: str) -> int:
    """Parse canonical unsigned integer in [low, high]."""
    require(TOKEN_UINT_RE.fullmatch(token) is not None, f"malformed {label}")
    val = int(token)
    require(low <= val <= high, f"{label} out of range [{low}, {high}]")
    return val


def parse_label_bytes(token: bytes, label: str) -> str:
    """Parse bounded ASCII identifier token."""
    require(TOKEN_LABEL_RE.fullmatch(token) is not None, f"malformed {label}")
    return token.decode("ascii")


class SqrtBracket(NamedTuple):
    """Exact or strict dyadic interval bracket for sqrt(z)."""

    lo: Q
    hi: Q
    exact_square: bool


class IV(NamedTuple):
    """Closed exact rational interval [lo, hi] with lo <= hi."""

    lo: Q
    hi: Q


class SqrtIV(NamedTuple):
    """Certified interval produced by strict isqrt bracketing."""

    lo: Q
    hi: Q
    exact_lo: bool
    exact_hi: bool


def make_iv(lo: Q | int, hi: Q | int) -> IV:
    """Construct validated closed rational interval [lo, hi]."""
    lo_q = exact_q(lo)
    hi_q = exact_q(hi)
    require(lo_q <= hi_q, "inverted interval: lo > hi")
    return IV(lo_q, hi_q)


def pt_iv(val: Q | int) -> IV:
    """Construct degenerate point interval [val, val]."""
    q = exact_q(val)
    return IV(q, q)


def is_point_iv(iv: IV) -> bool:
    return iv.lo == iv.hi


def sqrt_bracket(z: Q, bits: int = DEFAULT_BITS) -> SqrtBracket:
    """Strict integer isqrt bracket for sqrt(z) at dyadic scale S = 2^bits.

    If z = p/q (reduced) is an exact rational square (p = a^2, q = c^2),
    returns exact point bracket [a/c, a/c] with exact_square=True.
    Otherwise returns [n/S, (n+1)/S] with exact_square=False and verifies the
    strict endpoint inequalities q * n^2 < p * S^2 < q * (n+1)^2 so no
    endpoint can ever square to the radicand without being reported exact.
    """
    z = exact_q(z)
    require(type(bits) is int and MIN_BITS <= bits <= MAX_BITS, "invalid bits scale")
    require(z >= 0, "negative radicand")

    p = z.numerator
    q = z.denominator
    rp = isqrt(p)
    rq = isqrt(q)
    if rp * rp == p and rq * rq == q:
        root = Q(rp, rq)
        require(qsq(root) == z, "exact square self-check failed")
        return SqrtBracket(root, root, True)

    shift = 2 * bits
    scaled_p = p << shift
    n = isqrt(scaled_p // q)
    n1 = n + 1
    lhs = q * n * n
    rhs = q * n1 * n1
    require(lhs < scaled_p < rhs, "strict square-root bracket inequality failed")

    scale = 1 << bits
    lo = Q(n, scale)
    hi = Q(n1, scale)
    require(qsq(lo) < z < qsq(hi), "strict rational endpoint square check failed")
    return SqrtBracket(lo, hi, False)


def sqrt_bracket_decimal_grid(z: Q, grid: int = DECIMAL_GRID) -> SqrtBracket:
    """Strict square-root bracket on a fixed decimal grid for legacy comparison.

    Unlike fixed-grid floor checks that miss non-decimal rational squares such
    as 1/9 = (1/3)^2, this checks exact rational squareness first before
    falling back to strict adjacent grid points.
    """
    z = exact_q(z)
    require(type(grid) is int and grid >= 1, "invalid grid")
    require(z >= 0, "negative radicand")
    p = z.numerator
    q = z.denominator
    rp = isqrt(p)
    rq = isqrt(q)
    if rp * rp == p and rq * rq == q:
        root = Q(rp, rq)
        return SqrtBracket(root, root, True)
    scaled_p = p * grid * grid
    n = isqrt(scaled_p // q)
    n1 = n + 1
    require(q * n * n < scaled_p < q * n1 * n1, "strict decimal bracket failed")
    return SqrtBracket(Q(n, grid), Q(n1, grid), False)


def iv_sqrt(x: IV, bits: int = DEFAULT_BITS) -> SqrtIV:
    """Monotone outward strict isqrt enclosure for sqrt([lo, hi])."""
    require(x.lo >= 0, "negative interval radicand")
    b_lo = sqrt_bracket(x.lo, bits)
    if x.lo == x.hi:
        b_hi = b_lo
    else:
        b_hi = sqrt_bracket(x.hi, bits)
    require(b_lo.lo <= b_hi.hi, "sqrt interval inversion")
    require(qsq(b_lo.lo) <= x.lo and x.hi <= qsq(b_hi.hi), "sqrt containment failed")
    return SqrtIV(b_lo.lo, b_hi.hi, b_lo.exact_square, b_hi.exact_square)


def iv_add(a: IV, b: IV) -> IV:
    return IV(a.lo + b.lo, a.hi + b.hi)


def iv_sub(a: IV, b: IV) -> IV:
    return IV(a.lo - b.hi, a.hi - b.lo)


def iv_mul_nonneg(a: IV, b: IV) -> IV:
    require(a.lo >= 0 and b.lo >= 0, "expected nonnegative intervals")
    return IV(a.lo * b.lo, a.hi * b.hi)


def iv_div_pos(a: IV, b: IV) -> IV:
    require(a.lo >= 0 and b.lo > 0, "expected nonnegative numerator and positive denominator")
    return IV(qdiv(a.lo, b.hi), qdiv(a.hi, b.lo))


@dataclass(frozen=True)
class VenturiCaseSpec:
    """Exact rational specification for a point or continuous-box Venturi collar."""

    case_id: str
    kind_tag: str
    beta: IV
    rho: IV
    p1: IV
    pv: IV
    dp_perm: IV
    zeta_c: IV
    k_f: IV
    alpha: IV
    a_sound_sq: IV
    mach_max: Q
    v_ref: Q
    alpha_cap: Q

    def __post_init__(self) -> None:
        require(TOKEN_LABEL_RE.fullmatch(self.case_id.encode("ascii")) is not None, "invalid case_id")
        require(TOKEN_LABEL_RE.fullmatch(self.kind_tag.encode("ascii")) is not None, "invalid kind_tag")
        require(self.beta.lo > 0 and self.beta.hi < 1, "beta must lie strictly in (0, 1)")
        require(self.rho.lo > 0, "rho must be positive")
        require(self.p1.lo > 0, "P1 must be positive")
        require(self.pv.lo >= 0 and self.pv.hi < self.p1.lo, "need 0 <= Pv_hi < P1_lo")
        require(self.dp_perm.lo > 0, "dp_perm must be positive")
        require(self.zeta_c.lo >= 0, "zeta_c must be nonnegative")
        require(self.k_f.lo >= 0, "K_f must be nonnegative")
        require(self.alpha.lo >= 0, "alpha must be nonnegative")
        require(self.a_sound_sq.lo > 0, "a_sound_sq must be positive")
        require(exact_q(self.mach_max) > 0, "mach_max must be positive")
        require(exact_q(self.v_ref) > 0, "v_ref must be positive")
        require(exact_q(self.alpha_cap) > 0, "alpha_cap must be positive")

    @property
    def is_point(self) -> bool:
        return all(
            is_point_iv(iv)
            for iv in (
                self.beta,
                self.rho,
                self.p1,
                self.pv,
                self.dp_perm,
                self.zeta_c,
                self.k_f,
                self.alpha,
                self.a_sound_sq,
            )
        )


class InteriorWitness(NamedTuple):
    has_witness: bool
    beta_wit: Q
    m_cav_wit: Q


class CaseResult(NamedTuple):
    case_id: str
    kind_tag: str
    k_tot: IV
    k_contr: IV
    q2: IV
    v2: SqrtIV
    v1: SqrtIV
    p2: IV
    m_cav: IV
    sigma_cav: IV
    v2_cav: SqrtIV
    dv_cav: IV
    mach2: SqrtIV
    chi: SqrtIV
    eta_cav: SqrtIV
    cd: SqrtIV
    phi_iso: SqrtIV
    interior: InteriorWitness
    verdict: str
    flags: int


class RootSpec(NamedTuple):
    label: str
    z: Q


class SuiteSpec(NamedTuple):
    bits: int
    roots: tuple[RootSpec, ...]
    cases: tuple[VenturiCaseSpec, ...]


def check_interior_cavitation_witness(spec: VenturiCaseSpec) -> InteriorWitness:
    """Check for a constructive interior cavitation witness in a beta tolerance box.

    For fixed non-beta worst-case parameters (P1_lo, Pv_hi, dp_perm_hi,
    zeta_c_lo, K_f_lo, alpha_lo), the contraction-to-total pressure-drop ratio
    Gamma(u) = (2u - u^2 + zeta_c) / (u^2 + c) with u = 1 - r and
    c = zeta_c + K_f + alpha > 0 attains a unique interior maximum at
    u* = (-(c + zeta_c) + sqrt((c + zeta_c)^2 + 4c)) / 2 in (0, 1).
    When sqrt(1 - u*) falls strictly inside (beta_lo, beta_hi), evaluate the
    exact cavitation margin at a constructive rational interior point beta_wit.
    """
    if spec.beta.lo == spec.beta.hi:
        return InteriorWitness(False, Q(0, 1), Q(0, 1))

    zc = spec.zeta_c.lo
    kf = spec.k_f.lo
    al = spec.alpha.lo
    c = zc + kf + al
    if c <= 0:
        return InteriorWitness(False, Q(0, 1), Q(0, 1))

    b_coeff = c + zc
    disc = qsq(b_coeff) + Q(4, 1) * c
    s_br = sqrt_bracket(disc, WITNESS_DELTA_BITS)
    u_star_lo = qdiv(s_br.lo - b_coeff, Q(2, 1))
    r_cand = Q(1, 1) - u_star_lo
    if not (Q(0, 1) < r_cand < Q(1, 1)):
        return InteriorWitness(False, Q(0, 1), Q(0, 1))

    beta_cand = sqrt_bracket(r_cand, WITNESS_BETA_BITS).lo
    if not (spec.beta.lo < beta_cand < spec.beta.hi):
        return InteriorWitness(False, Q(0, 1), Q(0, 1))

    r_w = qsq(beta_cand)
    one = Q(1, 1)
    k_contr_w = one - qsq(r_w) + zc
    k_tot_w = zc + qsq(one - r_w) + kf + al
    subcooling = spec.p1.lo - spec.pv.hi
    drop_w = qdiv(k_contr_w * spec.dp_perm.hi, k_tot_w)
    m_cav_w = subcooling - drop_w
    if m_cav_w <= 0:
        return InteriorWitness(True, beta_cand, m_cav_w)
    return InteriorWitness(False, Q(0, 1), Q(0, 1))


def enclose_venturi_case(spec: VenturiCaseSpec, bits: int = DEFAULT_BITS) -> CaseResult:
    """Compute certified exact-Q strict-isqrt enclosures and 3-valued verdict."""
    one = Q(1, 1)
    two = Q(2, 1)

    r_lo = qsq(spec.beta.lo)
    r_hi = qsq(spec.beta.hi)
    r_iv = IV(r_lo, r_hi)

    # Exact monotone ranges for K_tot = zeta_c + (1 - r)^2 + K_f + alpha
    # and K_contr = 1 - r^2 + zeta_c on r in (0, 1).
    u_lo = one - r_hi
    u_hi = one - r_lo
    k_tot = IV(
        spec.zeta_c.lo + qsq(u_lo) + spec.k_f.lo + spec.alpha.lo,
        spec.zeta_c.hi + qsq(u_hi) + spec.k_f.hi + spec.alpha.hi,
    )
    require(k_tot.lo > 0, "nonpositive total loss coefficient")

    k_contr = IV(
        one - qsq(r_hi) + spec.zeta_c.lo,
        one - qsq(r_lo) + spec.zeta_c.hi,
    )
    require(k_contr.lo > 0, "nonpositive contraction pressure coefficient")

    # Throat dynamic head q2 = dp_perm / K_tot.
    q2 = iv_div_pos(spec.dp_perm, k_tot)

    # Throat velocity v2 = sqrt(2 * q2 / rho).
    v2_sq = IV(qdiv(two * q2.lo, spec.rho.hi), qdiv(two * q2.hi, spec.rho.lo))
    v2 = iv_sqrt(v2_sq, bits)

    # Inlet velocity v1 = r * v2 = sqrt(2 * r^2 * dp_perm / (rho * K_tot(r))).
    # Strictly increasing in r since r^2 rises while (1 - r)^2 falls.
    v1_sq = IV(
        qdiv(two * qsq(r_lo) * spec.dp_perm.lo, spec.rho.hi * k_tot.hi),
        qdiv(two * qsq(r_hi) * spec.dp_perm.hi, spec.rho.lo * k_tot.lo),
    )
    v1 = iv_sqrt(v1_sq, bits)
    # Soundness cross-check: direct monotone v1 must agree with r * v2 enclosure.
    require(r_lo * v2.lo <= v1.hi and v1.lo <= r_hi * v2.hi, "continuity bound inconsistency")

    # Contraction drop K_contr * q2 and throat static pressure P2 = P1 - K_contr * q2.
    contr_drop = iv_mul_nonneg(k_contr, q2)
    p2 = iv_sub(spec.p1, contr_drop)

    # Static cavitation margin M_cav = P2 - Pv.
    m_cav = iv_sub(p2, spec.pv)

    # Subcooling head P1 - Pv > 0 across entire box.
    subcool = IV(spec.p1.lo - spec.pv.hi, spec.p1.hi - spec.pv.lo)
    require(subcool.lo > 0, "nonpositive subcooling head")

    # Dimensionless Thoma cavitation number sigma_cav = (P1 - Pv) / q2 - K_contr.
    sigma_cav = iv_sub(iv_div_pos(subcool, q2), k_contr)

    # Cavitation inception throat velocity v2_cav = sqrt(2 * (P1 - Pv) / (rho * K_contr)).
    v2_cav_sq = IV(
        qdiv(two * subcool.lo, spec.rho.hi * k_contr.hi),
        qdiv(two * subcool.hi, spec.rho.lo * k_contr.lo),
    )
    v2_cav = iv_sqrt(v2_cav_sq, bits)

    # Cavitation velocity margin dv_cav = v2_cav - v2.
    dv_cav = IV(v2_cav.lo - v2.hi, v2_cav.hi - v2.lo)

    # Throat Mach number Ma2 = sqrt(2 * q2 / (rho * a_sound_sq)).
    mach2_sq = IV(
        qdiv(v2_sq.lo, spec.a_sound_sq.hi),
        qdiv(v2_sq.hi, spec.a_sound_sq.lo),
    )
    mach2 = iv_sqrt(mach2_sq, bits)

    # Discharge ratio chi = Q / Q_ref = v1 / v_ref = sqrt(v1_sq / v_ref^2).
    v_ref_sq = qsq(spec.v_ref)
    chi_sq = IV(qdiv(v1_sq.lo, v_ref_sq), qdiv(v1_sq.hi, v_ref_sq))
    chi = iv_sqrt(chi_sq, bits)

    # Cavitation velocity utilization ratio eta_cav = v2 / v2_cav = sqrt(contr_drop / subcool).
    eta_sq = iv_div_pos(contr_drop, subcool)
    eta_cav = iv_sqrt(eta_sq, bits)

    # ISO 5167 discharge coefficient Cd = sqrt((1 - r^2) / (1 - r^2 + zeta_c)).
    # Decreasing in both r and zeta_c.
    one_m_rhi2 = one - qsq(r_hi)
    one_m_rlo2 = one - qsq(r_lo)
    cd_sq = IV(
        qdiv(one_m_rhi2, one_m_rhi2 + spec.zeta_c.hi),
        qdiv(one_m_rlo2, one_m_rlo2 + spec.zeta_c.lo),
    )
    cd = iv_sqrt(cd_sq, bits)

    # ISO 5167 velocity-of-approach / discharge factor Phi = Cd / sqrt(1 - beta^4) = 1 / sqrt(K_contr).
    phi_sq = IV(qdiv(one, k_contr.hi), qdiv(one, k_contr.lo))
    phi_iso = iv_sqrt(phi_sq, bits)

    # Unimodal interior cavitation witness check on continuous beta boxes.
    interior = check_interior_cavitation_witness(spec)

    # Point-case algebraic vs radical sign-agreement invariant (fail-closed).
    if spec.is_point:
        require(m_cav.lo == m_cav.hi, "point m_cav must be exact")
        if m_cav.lo > 0:
            require(dv_cav.lo > 0 and eta_cav.hi < one, "point safe cavitation radical mismatch")
        elif m_cav.hi < 0:
            require(dv_cav.hi < 0 and eta_cav.lo > one, "point cavitating radical mismatch")
        else:
            require(
                eta_cav.lo == one and eta_cav.hi == one and eta_cav.exact_lo and dv_cav.lo <= 0 <= dv_cav.hi,
                "point exact cavitation inception mismatch",
            )
        mach_lim_sq = qsq(spec.mach_max)
        if mach2_sq.lo <= mach_lim_sq:
            require(mach2.hi <= spec.mach_max, "point safe Mach radical mismatch")
        else:
            require(mach2.lo > spec.mach_max, "point violating Mach radical mismatch")
        if chi_sq.lo >= one:
            require(chi.lo >= one, "point safe discharge radical mismatch")
        else:
            require(chi.hi < one, "point choked discharge radical mismatch")

    # 3-valued gate evaluation.
    flags = 0
    unresolved = False

    # Gate 1: Cavitation (strict P2 > Pv, v2 < v2_cav, eta_cav < 1).
    if m_cav.hi <= 0 or dv_cav.hi <= 0 or eta_cav.lo >= one:
        flags |= FLAG_CAVITATION
    elif not (m_cav.lo > 0 and dv_cav.lo > 0 and eta_cav.hi < one):
        unresolved = True

    # Gate 2: Throat Mach ceiling (Ma2 <= mach_max).
    if mach2.lo > spec.mach_max:
        flags |= FLAG_MACH
    elif mach2.hi > spec.mach_max:
        unresolved = True

    # Gate 3: Discharge / ACH ventilation ratio (chi >= 1).
    if chi.hi < one:
        flags |= FLAG_DISCHARGE
    elif chi.lo < one:
        unresolved = True

    # Gate 4: Betz extraction cap (alpha <= alpha_cap).
    if spec.alpha.lo > spec.alpha_cap:
        flags |= FLAG_EXTRACTION
    elif spec.alpha.hi > spec.alpha_cap:
        unresolved = True

    # Gate 5: Constructive interior cavitation witness inside tolerance box.
    if interior.has_witness:
        flags |= FLAG_INTERIOR_CAV

    if flags != 0:
        verdict = VERDICT_VIOLATION
    elif unresolved:
        verdict = VERDICT_UNRESOLVED
    else:
        verdict = VERDICT_SAFE

    return CaseResult(
        case_id=spec.case_id,
        kind_tag=spec.kind_tag,
        k_tot=k_tot,
        k_contr=k_contr,
        q2=q2,
        v2=v2,
        v1=v1,
        p2=p2,
        m_cav=m_cav,
        sigma_cav=sigma_cav,
        v2_cav=v2_cav,
        dv_cav=dv_cav,
        mach2=mach2,
        chi=chi,
        eta_cav=eta_cav,
        cd=cd,
        phi_iso=phi_iso,
        interior=interior,
        verdict=verdict,
        flags=flags,
    )


def format_suite_input(suite: SuiteSpec) -> bytes:
    """Serialize a SuiteSpec into canonical VENTURI_SQRT_IN 1 ASCII bytes."""
    lines: list[str] = [
        "VENTURI_SQRT_IN 1",
        f"bits {suite.bits}",
        f"roots {len(suite.roots)}",
    ]
    for root in suite.roots:
        lines.append(f"root {root.label} {wire_q(root.z)}")
    lines.append(f"cases {len(suite.cases)}")
    for c in suite.cases:
        lines.append(f"case {c.case_id} {c.kind_tag}")
        for name, iv in (
            ("beta", c.beta),
            ("rho", c.rho),
            ("P1", c.p1),
            ("Pv", c.pv),
            ("dp_perm", c.dp_perm),
            ("zeta_c", c.zeta_c),
            ("K_f", c.k_f),
            ("alpha", c.alpha),
            ("a_sound_sq", c.a_sound_sq),
        ):
            lines.append(f"{name} {wire_q(iv.lo)} {wire_q(iv.hi)}")
        lines.append(f"mach_max {wire_q(c.mach_max)}")
        lines.append(f"v_ref {wire_q(c.v_ref)}")
        lines.append(f"alpha_cap {wire_q(c.alpha_cap)}")
    data = ("\n".join(lines) + "\n").encode("ascii")
    require(len(data) <= MAX_BYTES, "suite input exceeds byte limit")
    return data


def parse_suite_input(data: bytes) -> SuiteSpec:
    """Parse canonical VENTURI_SQRT_IN 1 ASCII bytes fail-closed."""
    require(type(data) is bytes and 0 < len(data) <= MAX_BYTES, "invalid input size")
    stream = BytesIO(data)

    def read_row(tag: bytes, argc: int) -> list[bytes]:
        line = stream.readline(4096)
        require(line.endswith(b"\n"), f"missing LF on {tag.decode('ascii')} row")
        tokens = line[:-1].split(b" ")
        require(len(tokens) == argc + 1 and tokens[0] == tag, f"malformed {tag.decode('ascii')} row")
        return tokens[1:]

    hdr = stream.readline(64)
    require(hdr == b"VENTURI_SQRT_IN 1\n", "invalid input header")
    bits_tok, = read_row(b"bits", 1)
    bits = parse_uint_bytes(bits_tok, MIN_BITS, MAX_BITS, "bits")

    n_roots_tok, = read_row(b"roots", 1)
    n_roots = parse_uint_bytes(n_roots_tok, 1, MAX_ROOTS, "roots count")
    roots: list[RootSpec] = []
    for _ in range(n_roots):
        lbl_b, z_b = read_row(b"root", 2)
        roots.append(RootSpec(parse_label_bytes(lbl_b, "root label"), parse_q_bytes(z_b)))

    n_cases_tok, = read_row(b"cases", 1)
    n_cases = parse_uint_bytes(n_cases_tok, 1, MAX_CASES, "cases count")
    cases: list[VenturiCaseSpec] = []
    for _ in range(n_cases):
        cid_b, kind_b = read_row(b"case", 2)
        cid = parse_label_bytes(cid_b, "case_id")
        kind = parse_label_bytes(kind_b, "kind_tag")
        ivs: dict[str, IV] = {}
        for name in ("beta", "rho", "P1", "Pv", "dp_perm", "zeta_c", "K_f", "alpha", "a_sound_sq"):
            lo_b, hi_b = read_row(name.encode("ascii"), 2)
            ivs[name] = make_iv(parse_q_bytes(lo_b), parse_q_bytes(hi_b))
        mach_b, = read_row(b"mach_max", 1)
        vref_b, = read_row(b"v_ref", 1)
        acap_b, = read_row(b"alpha_cap", 1)
        cases.append(
            VenturiCaseSpec(
                case_id=cid,
                kind_tag=kind,
                beta=ivs["beta"],
                rho=ivs["rho"],
                p1=ivs["P1"],
                pv=ivs["Pv"],
                dp_perm=ivs["dp_perm"],
                zeta_c=ivs["zeta_c"],
                k_f=ivs["K_f"],
                alpha=ivs["alpha"],
                a_sound_sq=ivs["a_sound_sq"],
                mach_max=parse_q_bytes(mach_b),
                v_ref=parse_q_bytes(vref_b),
                alpha_cap=parse_q_bytes(acap_b),
            )
        )
    require(not stream.read(1), "trailing bytes in suite input")
    return SuiteSpec(bits=bits, roots=tuple(roots), cases=tuple(cases))


def _fmt_iv(tag: str, iv: IV) -> str:
    return f"{tag} {wire_q(iv.lo)} {wire_q(iv.hi)}"


def _fmt_siv(tag: str, siv: SqrtIV) -> str:
    el = 1 if siv.exact_lo else 0
    eh = 1 if siv.exact_hi else 0
    return f"{tag} {wire_q(siv.lo)} {wire_q(siv.hi)} {el} {eh}"


def certify_suite(suite: SuiteSpec) -> bytes:
    """Evaluate every root and Venturi case and emit canonical VENTURI_SQRT_CERT 1."""
    lines: list[str] = [
        "VENTURI_SQRT_CERT 1",
        f"bits {suite.bits}",
        f"roots {len(suite.roots)}",
    ]
    exact_roots = 0
    for r in suite.roots:
        br = sqrt_bracket(r.z, suite.bits)
        ex = 1 if br.exact_square else 0
        exact_roots += ex
        lines.append(f"root {r.label} {wire_q(r.z)} {wire_q(br.lo)} {wire_q(br.hi)} {ex}")

    lines.append(f"cases {len(suite.cases)}")
    n_safe = 0
    n_viol = 0
    n_unres = 0
    n_icav = 0
    for spec in suite.cases:
        res = enclose_venturi_case(spec, suite.bits)
        if res.verdict == VERDICT_SAFE:
            n_safe += 1
        elif res.verdict == VERDICT_VIOLATION:
            n_viol += 1
        else:
            n_unres += 1
        if res.interior.has_witness:
            n_icav += 1
        hw = 1 if res.interior.has_witness else 0
        lines.extend(
            (
                f"case {res.case_id} {res.kind_tag}",
                _fmt_iv("k_tot", res.k_tot),
                _fmt_iv("k_contr", res.k_contr),
                _fmt_iv("q2", res.q2),
                _fmt_siv("v2", res.v2),
                _fmt_siv("v1", res.v1),
                _fmt_iv("p2", res.p2),
                _fmt_iv("m_cav", res.m_cav),
                _fmt_iv("sigma_cav", res.sigma_cav),
                _fmt_siv("v2_cav", res.v2_cav),
                _fmt_iv("dv_cav", res.dv_cav),
                _fmt_siv("mach2", res.mach2),
                _fmt_siv("chi", res.chi),
                _fmt_siv("eta_cav", res.eta_cav),
                _fmt_siv("cd", res.cd),
                _fmt_siv("phi_iso", res.phi_iso),
                f"interior {hw} {wire_q(res.interior.beta_wit)} {wire_q(res.interior.m_cav_wit)}",
                f"verdict {res.verdict} {res.flags}",
            )
        )
    lines.append(
        f"summary roots={len(suite.roots)} exact_roots={exact_roots} "
        f"cases={len(suite.cases)} safe={n_safe} violation={n_viol} "
        f"unresolved={n_unres} interior_cav={n_icav}"
    )
    data = ("\n".join(lines) + "\n").encode("ascii")
    require(len(data) <= MAX_BYTES, "certificate exceeds byte limit")
    return data


def verify_certificate(input_data: bytes, cert_data: bytes) -> str:
    """Strictly parse and verify a certificate against its suite input bytes.

    Checks structural grammar, canonical rationals, strict isqrt inequalities
    on every radical line (including the exact-square reporting kill gate),
    constructive interior witness containment, and full byte-for-byte replay.
    """
    require(type(cert_data) is bytes and 0 < len(cert_data) <= MAX_BYTES, "invalid cert size")
    suite = parse_suite_input(input_data)
    stream = BytesIO(cert_data)
    scale = Q(1, 1 << suite.bits)

    def read_row(tag: bytes, argc: int) -> list[bytes]:
        line = stream.readline(4096)
        require(line.endswith(b"\n"), f"missing LF on {tag.decode('ascii')} row")
        tokens = line[:-1].split(b" ")
        require(len(tokens) == argc + 1 and tokens[0] == tag, f"malformed {tag.decode('ascii')} row")
        return tokens[1:]

    def verify_bracket_endpoints(lo: Q, hi: Q, ex_flag: int, z: Q, what: str) -> None:
        require(lo >= 0 and hi >= lo, f"invalid bracket ordering on {what}")
        if ex_flag == 1:
            require(lo == hi and qsq(lo) == z, f"false exact_square claim on {what}")
        else:
            require(qsq(lo) < z < qsq(hi), f"strict endpoint square violation on {what}")
            require(hi - lo == scale, f"non-adjacent dyadic bracket width on {what}")

    require(stream.readline(64) == b"VENTURI_SQRT_CERT 1\n", "invalid cert header")
    bits_tok, = read_row(b"bits", 1)
    bits = parse_uint_bytes(bits_tok, MIN_BITS, MAX_BITS, "cert bits")
    require(bits == suite.bits, "cert bits mismatch")

    n_roots_tok, = read_row(b"roots", 1)
    n_roots = parse_uint_bytes(n_roots_tok, 1, MAX_ROOTS, "cert roots count")
    require(n_roots == len(suite.roots), "cert roots count mismatch")
    for expected_root in suite.roots:
        lbl_b, z_b, lo_b, hi_b, ex_b = read_row(b"root", 5)
        lbl = parse_label_bytes(lbl_b, "root label")
        z = parse_q_bytes(z_b)
        lo = parse_q_bytes(lo_b)
        hi = parse_q_bytes(hi_b)
        ex = parse_uint_bytes(ex_b, 0, 1, "exact flag")
        require(lbl == expected_root.label and z == expected_root.z, "root input mismatch")
        verify_bracket_endpoints(lo, hi, ex, z, f"root:{lbl}")

    n_cases_tok, = read_row(b"cases", 1)
    n_cases = parse_uint_bytes(n_cases_tok, 1, MAX_CASES, "cert cases count")
    require(n_cases == len(suite.cases), "cert cases count mismatch")

    for spec in suite.cases:
        cid_b, kind_b = read_row(b"case", 2)
        require(
            parse_label_bytes(cid_b, "case_id") == spec.case_id
            and parse_label_bytes(kind_b, "kind_tag") == spec.kind_tag,
            "case header mismatch",
        )
        for tag in ("k_tot", "k_contr", "q2"):
            lo_b, hi_b = read_row(tag.encode("ascii"), 2)
            make_iv(parse_q_bytes(lo_b), parse_q_bytes(hi_b))
        for tag in ("v2", "v1"):
            lo_b, hi_b, el_b, eh_b = read_row(tag.encode("ascii"), 4)
            make_iv(parse_q_bytes(lo_b), parse_q_bytes(hi_b))
            parse_uint_bytes(el_b, 0, 1, f"{tag} exact_lo")
            parse_uint_bytes(eh_b, 0, 1, f"{tag} exact_hi")
        for tag in ("p2", "m_cav", "sigma_cav"):
            lo_b, hi_b = read_row(tag.encode("ascii"), 2)
            make_iv(parse_q_bytes(lo_b), parse_q_bytes(hi_b))
        lo_b, hi_b, el_b, eh_b = read_row(b"v2_cav", 4)
        make_iv(parse_q_bytes(lo_b), parse_q_bytes(hi_b))
        parse_uint_bytes(el_b, 0, 1, "v2_cav exact_lo")
        parse_uint_bytes(eh_b, 0, 1, "v2_cav exact_hi")
        lo_b, hi_b = read_row(b"dv_cav", 2)
        make_iv(parse_q_bytes(lo_b), parse_q_bytes(hi_b))
        for tag in ("mach2", "chi", "eta_cav", "cd", "phi_iso"):
            lo_b, hi_b, el_b, eh_b = read_row(tag.encode("ascii"), 4)
            make_iv(parse_q_bytes(lo_b), parse_q_bytes(hi_b))
            parse_uint_bytes(el_b, 0, 1, f"{tag} exact_lo")
            parse_uint_bytes(eh_b, 0, 1, f"{tag} exact_hi")
        hw_b, bw_b, mw_b = read_row(b"interior", 3)
        hw = parse_uint_bytes(hw_b, 0, 1, "interior flag")
        bw = parse_q_bytes(bw_b)
        mw = parse_q_bytes(mw_b)
        if hw == 1:
            require(spec.beta.lo < bw < spec.beta.hi, "interior witness outside beta box")
            require(mw <= 0, "interior witness does not cavitate")
        else:
            require(bw == 0 and mw == 0, "unexpected non-zero absent witness")
        verd_b, flg_b = read_row(b"verdict", 2)
        verd = parse_label_bytes(verd_b, "verdict")
        require(verd in (VERDICT_SAFE, VERDICT_VIOLATION, VERDICT_UNRESOLVED), "unknown verdict")
        parse_uint_bytes(flg_b, 0, ALL_FLAGS_MASK, "flags")

    summary_line = stream.readline(1024)
    require(summary_line.startswith(b"summary ") and summary_line.endswith(b"\n"), "missing summary")
    require(not stream.read(1), "trailing bytes in certificate")

    expected = certify_suite(suite)
    if cert_data != expected:
        for idx, (got_l, exp_l) in enumerate(zip(BytesIO(cert_data), BytesIO(expected)), 1):
            if got_l != exp_l:
                raise ValueError(f"certificate mismatch at line {idx}")
        raise ValueError("certificate length mismatch")
    return summary_line.decode("ascii").strip()


def _lcg_next(state: int) -> int:
    """Deterministic 64-bit pure-integer LCG (zero floats)."""
    return (state * 6364136223846793005 + 1442695040888963407) & ((1 << 64) - 1)


def _lcg_range(state: int, low: int, high: int) -> tuple[int, int]:
    state = _lcg_next(state)
    span = high - low + 1
    return state, low + ((state >> 16) % span)


def build_default_suite(bits: int = DEFAULT_BITS) -> SuiteSpec:
    """Build deterministic 94-case + 12-root Venturi strict-isqrt benchmark suite."""
    air_rho = Q(1204, 1000)
    air_a_sq = Q(14, 10) * Q(28705, 100) * Q(29315, 100)  # 235616381/2000 (verify.py 20 C dry air)
    water_rho = Q(998, 1)
    water_a_sq = Q(2196324, 1)  # 1482^2 m^2/s^2
    mach_air = Q(3, 10)
    mach_water = Q(1, 10)

    roots = (
        RootSpec("folds_7_3", Q(7, 3)),
        RootSpec("folds_343_12", Q(343, 12)),
        RootSpec("venturi_exact_1_9", Q(1, 9)),
        RootSpec("venturi_exact_9_4", Q(9, 4)),
        RootSpec("venturi_exact_0", Q(0, 1)),
        RootSpec("venturi_exact_16_9", Q(16, 9)),
        RootSpec("venturi_exact_49_9", Q(49, 9)),
        RootSpec("venturi_env_single", Q(810, 727)),
        RootSpec("venturi_env_pair", Q(810, 1103)),
        RootSpec("venturi_env_opt", Q(10, 9)),
        RootSpec("air_sound_sq", air_a_sq),
        RootSpec("irrational_2", Q(2, 1)),
    )

    cases: list[VenturiCaseSpec] = []

    # Group A: Real IEEE-754 binary64 precision-cliff cases (4 cases).
    # 1. Near-cavitation false-SAFE (exact CAVITATING, float64 says SAFE on both v2 and P2).
    cases.append(
        VenturiCaseSpec(
            case_id="cliff_cav_false_safe",
            kind_tag="cliff_violation",
            beta=pt_iv(Q(2, 3)),
            rho=pt_iv(water_rho),
            p1=pt_iv(Q(101325, 1)),
            pv=pt_iv(Q(2339, 1)),
            dp_perm=pt_iv(Q(426530674000000000677, 6770000000000000)),
            zeta_c=pt_iv(Q(1, 30)),
            k_f=pt_iv(Q(19, 100)),
            alpha=pt_iv(Q(0, 1)),
            a_sound_sq=pt_iv(water_a_sq),
            mach_max=mach_water,
            v_ref=Q(4, 1),
            alpha_cap=ALPHA_BETZ_CAP,
        )
    )
    # 2. Near-cavitation false-ALARM (exact SAFE, float64 flags CAVITATING on both v2 and P2).
    cases.append(
        VenturiCaseSpec(
            case_id="cliff_cav_false_alarm",
            kind_tag="cliff_safe",
            beta=pt_iv(Q(3, 5)),
            rho=pt_iv(water_rho),
            p1=pt_iv(Q(101325, 1)),
            pv=pt_iv(Q(2339, 1)),
            dp_perm=pt_iv(Q(309083784999999999431, 5690000000000000)),
            zeta_c=pt_iv(Q(1, 25)),
            k_f=pt_iv(Q(1, 20)),
            alpha=pt_iv(Q(0, 1)),
            a_sound_sq=pt_iv(water_a_sq),
            mach_max=mach_water,
            v_ref=Q(4, 1),
            alpha_cap=ALPHA_BETZ_CAP,
        )
    )
    # 3. Near-Mach false-SAFE (exact Ma2 > 3/10 VIOLATION, float64 rounds to 0.30 SAFE).
    cases.append(
        VenturiCaseSpec(
            case_id="cliff_mach_false_safe",
            kind_tag="cliff_violation",
            beta=pt_iv(Q(3, 4)),
            rho=pt_iv(air_rho),
            p1=pt_iv(Q(101325, 1)),
            pv=pt_iv(Q(2339, 1)),
            dp_perm=pt_iv(Q(25195626657717141, 10000000000000)),
            zeta_c=pt_iv(Q(1, 50)),
            k_f=pt_iv(Q(1, 12)),
            alpha=pt_iv(Q(1, 10)),
            a_sound_sq=pt_iv(air_a_sq),
            mach_max=mach_air,
            v_ref=Q(4, 1),
            alpha_cap=ALPHA_BETZ_CAP,
        )
    )
    # 4. Near-discharge-choke false-SAFE (exact chi < 1 VIOLATION, float64 says 1.0000000000000002 SAFE).
    cases.append(
        VenturiCaseSpec(
            case_id="cliff_discharge_false_safe",
            kind_tag="cliff_violation",
            beta=pt_iv(Q(4, 5)),
            rho=pt_iv(air_rho),
            p1=pt_iv(Q(101325, 1)),
            pv=pt_iv(Q(2339, 1)),
            dp_perm=pt_iv(Q(615262812499999991, 90000000000000000)),
            zeta_c=pt_iv(Q(1, 50)),
            k_f=pt_iv(Q(3, 100)),
            alpha=pt_iv(Q(1, 9)),
            a_sound_sq=pt_iv(air_a_sq),
            mach_max=mach_air,
            v_ref=Q(4, 1),
            alpha_cap=ALPHA_BETZ_CAP,
        )
    )

    # Group B: Exact boundary & exact non-decimal square controls (4 cases).
    # 5. Exact cavitation inception P2 == Pv (M_cav = 0, eta_cav = 1 exact square -> VIOLATION).
    cases.append(
        VenturiCaseSpec(
            case_id="exact_cav_inception",
            kind_tag="boundary_violation",
            beta=pt_iv(Q(3, 5)),
            rho=pt_iv(water_rho),
            p1=pt_iv(Q(101325, 1)),
            pv=pt_iv(Q(2339, 1)),
            dp_perm=pt_iv(Q(34001691, 569)),
            zeta_c=pt_iv(Q(1, 25)),
            k_f=pt_iv(Q(1, 10)),
            alpha=pt_iv(Q(0, 1)),
            a_sound_sq=pt_iv(water_a_sq),
            mach_max=mach_water,
            v_ref=Q(4, 1),
            alpha_cap=ALPHA_BETZ_CAP,
        )
    )
    # 6. Exact non-dyadic Mach ceiling Ma2 == 3/10 (exact square 9/100 -> SAFE).
    kt_b6 = Q(1, 50) + qsq(Q(9, 25)) + Q(7, 100) + Q(1, 9)
    dp_b6 = qdiv(air_rho * kt_b6 * qsq(mach_air) * air_a_sq, Q(2, 1))
    cases.append(
        VenturiCaseSpec(
            case_id="exact_mach_ceiling",
            kind_tag="boundary_safe",
            beta=pt_iv(Q(4, 5)),
            rho=pt_iv(air_rho),
            p1=pt_iv(Q(101325, 1)),
            pv=pt_iv(Q(2339, 1)),
            dp_perm=pt_iv(dp_b6),
            zeta_c=pt_iv(Q(1, 50)),
            k_f=pt_iv(Q(7, 100)),
            alpha=pt_iv(Q(1, 9)),
            a_sound_sq=pt_iv(air_a_sq),
            mach_max=mach_air,
            v_ref=Q(4, 1),
            alpha_cap=ALPHA_BETZ_CAP,
        )
    )
    # 7. Exact discharge unity chi == 1 (exact square 1/1 -> SAFE).
    kt_b7 = Q(1, 50) + qsq(Q(9, 25)) + Q(3, 100) + Q(1, 9)
    dp_b7 = qdiv(air_rho * kt_b7 * qsq(Q(4, 1)), Q(2, 1) * qsq(Q(16, 25)))
    cases.append(
        VenturiCaseSpec(
            case_id="exact_discharge_unity",
            kind_tag="boundary_safe",
            beta=pt_iv(Q(4, 5)),
            rho=pt_iv(air_rho),
            p1=pt_iv(Q(101325, 1)),
            pv=pt_iv(Q(2339, 1)),
            dp_perm=pt_iv(dp_b7),
            zeta_c=pt_iv(Q(1, 50)),
            k_f=pt_iv(Q(3, 100)),
            alpha=pt_iv(Q(1, 9)),
            a_sound_sq=pt_iv(air_a_sq),
            mach_max=mach_air,
            v_ref=Q(4, 1),
            alpha_cap=ALPHA_BETZ_CAP,
        )
    )
    # 8. Exact non-decimal rational roots: beta=3/5 (r=9/25), v2 = 10/3, v1 = 6/5, chi = 4/3 (exact 16/9), Cd = 1.
    # Choose rho=2, zeta_c=0, K_f=4/25, alpha=1/5 -> K_tot = (16/25)^2 + 4/25 + 1/5 = 256/625 + 225/625 = 481/625.
    # Need v2^2 = 100/9 -> q2 = rho*v2^2/2 = 100/9 -> dp = K_tot * 100/9 = 48100/5625 = 1924/225.
    # v1 = r * v2 = (9/25)*(10/3) = 6/5. Set v_ref = 9/10 -> chi = (6/5)/(9/10) = 4/3 (chi^2 = 16/9!).
    cases.append(
        VenturiCaseSpec(
            case_id="exact_rational_roots_1_3",
            kind_tag="exact_square_safe",
            beta=pt_iv(Q(3, 5)),
            rho=pt_iv(Q(2, 1)),
            p1=pt_iv(Q(101325, 1)),
            pv=pt_iv(Q(2339, 1)),
            dp_perm=pt_iv(Q(1924, 225)),
            zeta_c=pt_iv(Q(0, 1)),
            k_f=pt_iv(Q(4, 25)),
            alpha=pt_iv(Q(1, 5)),
            a_sound_sq=pt_iv(Q(10000, 1)),  # a = 100 exact -> Ma2 = (10/3)/100 = 1/30 exact!
            mach_max=mach_air,
            v_ref=Q(9, 10),
            alpha_cap=ALPHA_BETZ_CAP,
        )
    )

    # Group C: Continuous geometry & operating tolerance boxes (6 cases).
    # 9. Nominal HVAC air collar tolerance hyperbox (SAFE everywhere).
    cases.append(
        VenturiCaseSpec(
            case_id="box_hvac_nominal_safe",
            kind_tag="box_safe",
            beta=make_iv(Q(79, 100), Q(81, 100)),
            rho=make_iv(Q(119, 100), Q(122, 100)),
            p1=make_iv(Q(101000, 1), Q(101600, 1)),
            pv=make_iv(Q(2300, 1), Q(2400, 1)),
            dp_perm=make_iv(Q(11, 1), Q(13, 1)),
            zeta_c=make_iv(Q(1, 50), Q(3, 100)),
            k_f=make_iv(Q(7, 100), Q(8, 100)),
            alpha=make_iv(Q(1, 10), Q(1, 8)),
            a_sound_sq=make_iv(Q(117000, 1), Q(118500, 1)),
            mach_max=mach_air,
            v_ref=Q(4, 1),
            alpha_cap=ALPHA_BETZ_CAP,
        )
    )
    # 10. Nominal water Venturi collar tolerance hyperbox (SAFE everywhere).
    cases.append(
        VenturiCaseSpec(
            case_id="box_water_nominal_safe",
            kind_tag="box_safe",
            beta=make_iv(Q(69, 100), Q(71, 100)),
            rho=make_iv(Q(996, 1), Q(1000, 1)),
            p1=make_iv(Q(120000, 1), Q(125000, 1)),
            pv=make_iv(Q(2300, 1), Q(2400, 1)),
            dp_perm=make_iv(Q(22000, 1), Q(24000, 1)),
            zeta_c=make_iv(Q(1, 50), Q(3, 100)),
            k_f=make_iv(Q(8, 100), Q(10, 100)),
            alpha=make_iv(Q(0, 1), Q(1, 50)),
            a_sound_sq=make_iv(Q(2190000, 1), Q(2200000, 1)),
            mach_max=mach_water,
            v_ref=Q(4, 1),
            alpha_cap=ALPHA_BETZ_CAP,
        )
    )
    # 11. Corner-SAFE, INTERIOR-CAVITATING unimodal tolerance box!
    # Both corners beta=63/100 (M_cav=+7289 Pa) and beta=87/100 (M_cav=+6684 Pa) are safe,
    # while interior beta_wit ~= 0.7808 cavitates deeply (M_cav=-5326 Pa)!
    cases.append(
        VenturiCaseSpec(
            case_id="box_corner_safe_interior_cav",
            kind_tag="box_interior_violation",
            beta=make_iv(Q(63, 100), Q(87, 100)),
            rho=pt_iv(water_rho),
            p1=pt_iv(Q(101325, 1)),
            pv=pt_iv(Q(2339, 1)),
            dp_perm=pt_iv(Q(66800, 1)),
            zeta_c=pt_iv(Q(0, 1)),
            k_f=pt_iv(Q(1, 12)),
            alpha=pt_iv(Q(1, 6)),
            a_sound_sq=pt_iv(water_a_sq),
            mach_max=mach_water,
            v_ref=Q(4, 1),
            alpha_cap=ALPHA_BETZ_CAP,
        )
    )
    # 12. Continuous water box where entire box strictly cavitates.
    cases.append(
        VenturiCaseSpec(
            case_id="box_all_cavitating",
            kind_tag="box_violation",
            beta=make_iv(Q(59, 100), Q(61, 100)),
            rho=make_iv(Q(996, 1), Q(1000, 1)),
            p1=make_iv(Q(100000, 1), Q(102000, 1)),
            pv=make_iv(Q(2300, 1), Q(2400, 1)),
            dp_perm=make_iv(Q(75000, 1), Q(78000, 1)),
            zeta_c=make_iv(Q(1, 30), Q(1, 25)),
            k_f=make_iv(Q(8, 100), Q(10, 100)),
            alpha=pt_iv(Q(0, 1)),
            a_sound_sq=pt_iv(water_a_sq),
            mach_max=mach_water,
            v_ref=Q(4, 1),
            alpha_cap=ALPHA_BETZ_CAP,
        )
    )
    # 13. Honest UNRESOLVED boundary-straddling tolerance box (fixed beta, dp_perm straddles dp_crit).
    cases.append(
        VenturiCaseSpec(
            case_id="box_boundary_straddle_unresolved",
            kind_tag="box_unresolved",
            beta=pt_iv(Q(3, 5)),
            rho=pt_iv(water_rho),
            p1=pt_iv(Q(101325, 1)),
            pv=pt_iv(Q(2339, 1)),
            dp_perm=make_iv(Q(59000, 1), Q(60500, 1)),
            zeta_c=pt_iv(Q(1, 25)),
            k_f=pt_iv(Q(1, 10)),
            alpha=pt_iv(Q(0, 1)),
            a_sound_sq=pt_iv(water_a_sq),
            mach_max=mach_water,
            v_ref=Q(4, 1),
            alpha_cap=ALPHA_BETZ_CAP,
        )
    )
    # 14. Continuous air box strictly choked (chi_hi < 1 across entire box).
    cases.append(
        VenturiCaseSpec(
            case_id="box_choked_high_loss",
            kind_tag="box_violation",
            beta=make_iv(Q(55, 100), Q(58, 100)),
            rho=make_iv(Q(119, 100), Q(122, 100)),
            p1=make_iv(Q(101000, 1), Q(101600, 1)),
            pv=make_iv(Q(2300, 1), Q(2400, 1)),
            dp_perm=make_iv(Q(4, 1), Q(5, 1)),
            zeta_c=make_iv(Q(1, 25), Q(1, 20)),
            k_f=make_iv(Q(1, 10), Q(15, 100)),
            alpha=make_iv(Q(1, 4), Q(1, 3)),
            a_sound_sq=pt_iv(air_a_sq),
            mach_max=mach_air,
            v_ref=Q(4, 1),
            alpha_cap=ALPHA_BETZ_CAP,
        )
    )

    # Group D: Coupled fan-curve operating-envelope transfer cases (4 cases).
    # Plant parameters matching studies/operating-envelope/venturi.py:
    # rho=6/5, u_ref=4, d_ref=48/5, H=36, G=F+B=78/5, K_f=2/27.
    # For single stage (r = beta^2, alpha), load = t_ref * ((1-r)^2 + K_f + alpha),
    # s = H / (G + load), dp_perm = load * s, giving chi = sqrt(s) identically!
    def coupled_case(cid: str, kind: str, beta_q: Q, alpha_q: Q, head_q: Q) -> VenturiCaseSpec:
        rho_p = Q(6, 5)
        u_p = Q(4, 1)
        g_p = Q(78, 5)
        kf_p = Q(2, 27)
        r_p = qsq(beta_q)
        w_p = qdiv(u_p, r_p)
        t_p = qdiv(rho_p * qsq(w_p), Q(2, 1))
        kt_p = qsq(Q(1, 1) - r_p) + kf_p + alpha_q
        load_p = t_p * kt_p
        s_p = qdiv(head_q, g_p + load_p)
        dp_p = load_p * s_p
        return VenturiCaseSpec(
            case_id=cid,
            kind_tag=kind,
            beta=pt_iv(beta_q),
            rho=pt_iv(rho_p),
            p1=pt_iv(Q(101325, 1)),
            pv=pt_iv(Q(2339, 1)),
            dp_perm=pt_iv(dp_p),
            zeta_c=pt_iv(Q(0, 1)),
            k_f=pt_iv(kf_p),
            alpha=pt_iv(alpha_q),
            a_sound_sq=pt_iv(air_a_sq),
            mach_max=mach_air,
            v_ref=u_p,
            alpha_cap=ALPHA_BETZ_CAP,
        )

    cases.append(coupled_case("venturi_coupled_safe_single", "venturi_safe", Q(4, 5), Q(1, 9), Q(36, 1)))
    cases.append(coupled_case("venturi_coupled_choked_high_load", "venturi_violation", Q(3, 5), Q(1, 2), Q(36, 1)))
    cases.append(coupled_case("venturi_coupled_betz_violation", "venturi_violation", Q(4, 5), Q(3, 5), Q(36, 1)))
    cases.append(coupled_case("venturi_coupled_mach_violation", "venturi_violation", Q(4, 5), Q(1, 9), Q(40000, 1)))

    # Group E1: 60 deterministic matched random SAFE cases (30 points + 30 continuous boxes).
    rng = 20261214
    for idx in range(1, 61):
        is_water = (idx % 2 == 0)
        is_box = idx > 30
        rng, b_num = _lcg_range(rng, 55, 86)
        rng, zc_num = _lcg_range(rng, 1, 5)
        rng, kf_num = _lcg_range(rng, 2, 14)
        rng, al_num = _lcg_range(rng, 0, 12)
        rng, f_frac = _lcg_range(rng, 25, 55)  # fraction (%) of safe cavitation/Mach headroom

        beta_c = Q(b_num, 100)
        zc_c = Q(zc_num, 100)
        kf_c = Q(kf_num, 100)
        al_c = Q(al_num, 30)  # <= 12/30 = 2/5 < 16/27

        if is_water:
            rho_c = water_rho
            a_sq_c = water_a_sq
            mach_c = mach_water
            rng, p1_int = _lcg_range(rng, 110000, 220000)
            p1_c = Q(p1_int, 1)
            pv_c = Q(2339, 1)
        else:
            rho_c = air_rho
            a_sq_c = air_a_sq
            mach_c = mach_air
            rng, p1_int = _lcg_range(rng, 98000, 105000)
            p1_c = Q(p1_int, 1)
            pv_c = Q(2339, 1)

        if is_box:
            beta_iv = make_iv(beta_c - Q(1, 200), beta_c + Q(1, 200))
            rho_iv = make_iv(rho_c * Q(99, 100), rho_c * Q(101, 100))
            p1_iv = make_iv(p1_c - Q(200, 1), p1_c + Q(200, 1))
            pv_iv = make_iv(pv_c - Q(20, 1), pv_c + Q(20, 1))
            zc_iv = make_iv(zc_c, zc_c + Q(1, 200))
            kf_iv = make_iv(kf_c, kf_c + Q(1, 100))
            al_iv = make_iv(al_c, al_c + Q(1, 50))
            a_sq_iv = make_iv(a_sq_c * Q(99, 100), a_sq_c * Q(101, 100))
        else:
            beta_iv = pt_iv(beta_c)
            rho_iv = pt_iv(rho_c)
            p1_iv = pt_iv(p1_c)
            pv_iv = pt_iv(pv_c)
            zc_iv = pt_iv(zc_c)
            kf_iv = pt_iv(kf_c)
            al_iv = pt_iv(al_c)
            a_sq_iv = pt_iv(a_sq_c)

        # Compute conservative upper dp bound for cavitation & Mach on this box, and pick interior dp safely below both.
        r_lo_b = qsq(beta_iv.lo)
        r_hi_b = qsq(beta_iv.hi)
        kt_lo_b = zc_iv.lo + qsq(Q(1, 1) - r_hi_b) + kf_iv.lo + al_iv.lo
        kt_hi_b = zc_iv.hi + qsq(Q(1, 1) - r_lo_b) + kf_iv.hi + al_iv.hi
        kc_hi_b = Q(1, 1) - qsq(r_lo_b) + zc_iv.hi
        sub_lo_b = p1_iv.lo - pv_iv.hi

        dp_cav_lim = qdiv(sub_lo_b * kt_lo_b, kc_hi_b)
        dp_mach_lim = qdiv(rho_iv.lo * kt_lo_b * qsq(mach_c) * a_sq_iv.lo, Q(2, 1))
        dp_upper = dp_cav_lim if dp_cav_lim < dp_mach_lim else dp_mach_lim
        dp_mid = dp_upper * Q(f_frac, 100)

        if is_box:
            dp_iv = make_iv(dp_mid * Q(98, 100), dp_mid * Q(102, 100))
        else:
            dp_iv = pt_iv(dp_mid)

        # Choose realistic v_ref strictly below minimum inlet velocity so chi >= 1.25 safely.
        v1_sq_min = qdiv(Q(2, 1) * qsq(r_lo_b) * dp_iv.lo, rho_iv.hi * kt_hi_b)
        v1_min_est = sqrt_bracket(v1_sq_min, 16).lo
        v_ref_c = v1_min_est * Q(7, 10)
        require(v_ref_c > 0, "random safe v_ref must be positive")

        cases.append(
            VenturiCaseSpec(
                case_id=f"rand_safe_{idx:02d}",
                kind_tag="rand_box_safe" if is_box else "rand_pt_safe",
                beta=beta_iv,
                rho=rho_iv,
                p1=p1_iv,
                pv=pv_iv,
                dp_perm=dp_iv,
                zeta_c=zc_iv,
                k_f=kf_iv,
                alpha=al_iv,
                a_sound_sq=a_sq_iv,
                mach_max=mach_c,
                v_ref=v_ref_c,
                alpha_cap=ALPHA_BETZ_CAP,
            )
        )

    # Group E2: 16 deterministic matched random VIOLATION negative controls (8 points + 8 boxes).
    for idx in range(1, 17):
        mode = (idx - 1) % 4  # 0=cavitation, 1=mach, 2=discharge, 3=extraction
        is_box = idx > 8
        rng, b_num = _lcg_range(rng, 55, 82)
        rng, zc_num = _lcg_range(rng, 1, 4)
        rng, kf_num = _lcg_range(rng, 3, 12)
        beta_c = Q(b_num, 100)
        zc_c = Q(zc_num, 100)
        kf_c = Q(kf_num, 100)
        al_c = Q(2, 3) if mode == 3 else Q(1, 10)  # 2/3 > 16/27 for Betz extraction violation

        is_water = mode == 0
        rho_c = water_rho if is_water else air_rho
        a_sq_c = water_a_sq if is_water else air_a_sq
        mach_c = mach_water if is_water else mach_air
        p1_c = Q(105000, 1)
        pv_c = Q(2339, 1)

        if is_box:
            beta_iv = make_iv(beta_c - Q(1, 200), beta_c + Q(1, 200))
            rho_iv = make_iv(rho_c * Q(99, 100), rho_c * Q(101, 100))
            p1_iv = make_iv(p1_c - Q(100, 1), p1_c + Q(100, 1))
            pv_iv = make_iv(pv_c - Q(10, 1), pv_c + Q(10, 1))
            zc_iv = make_iv(zc_c, zc_c + Q(1, 200))
            kf_iv = make_iv(kf_c, kf_c + Q(1, 100))
            al_iv = make_iv(al_c, al_c + Q(1, 50))
            a_sq_iv = make_iv(a_sq_c * Q(99, 100), a_sq_c * Q(101, 100))
        else:
            beta_iv = pt_iv(beta_c)
            rho_iv = pt_iv(rho_c)
            p1_iv = pt_iv(p1_c)
            pv_iv = pt_iv(pv_c)
            zc_iv = pt_iv(zc_c)
            kf_iv = pt_iv(kf_c)
            al_iv = pt_iv(al_c)
            a_sq_iv = pt_iv(a_sq_c)

        r_lo_b = qsq(beta_iv.lo)
        r_hi_b = qsq(beta_iv.hi)
        kt_hi_b = zc_iv.hi + qsq(Q(1, 1) - r_lo_b) + kf_iv.hi + al_iv.hi
        kt_lo_b = zc_iv.lo + qsq(Q(1, 1) - r_hi_b) + kf_iv.lo + al_iv.lo
        kc_lo_b = Q(1, 1) - qsq(r_hi_b) + zc_iv.lo
        sub_hi_b = p1_iv.hi - pv_iv.lo

        if mode == 0:  # Guaranteed cavitation over full box
            dp_mid = qdiv(sub_hi_b * kt_hi_b, kc_lo_b) * Q(13, 10)
            v_ref_c = Q(2, 1)
        elif mode == 1:  # Guaranteed Mach violation over full box
            dp_mid = qdiv(rho_iv.hi * kt_hi_b * qsq(mach_c) * a_sq_iv.hi, Q(2, 1)) * Q(13, 10)
            v_ref_c = Q(2, 1)
        elif mode == 2:  # Guaranteed discharge choke over full box
            dp_mid = Q(2, 1)
            v1_sq_max = qdiv(Q(2, 1) * qsq(r_hi_b) * dp_mid * Q(105, 100), rho_iv.lo * kt_lo_b)
            v_ref_c = sqrt_bracket(v1_sq_max, 16).hi * Q(15, 10)
        else:  # Guaranteed Betz extraction violation over full box
            dp_mid = Q(15, 1)
            v_ref_c = Q(1, 1)

        dp_iv = make_iv(dp_mid * Q(99, 100), dp_mid * Q(101, 100)) if is_box else pt_iv(dp_mid)
        cases.append(
            VenturiCaseSpec(
                case_id=f"rand_viol_{idx:02d}",
                kind_tag="rand_box_violation" if is_box else "rand_pt_violation",
                beta=beta_iv,
                rho=rho_iv,
                p1=p1_iv,
                pv=pv_iv,
                dp_perm=dp_iv,
                zeta_c=zc_iv,
                k_f=kf_iv,
                alpha=al_iv,
                a_sound_sq=a_sq_iv,
                mach_max=mach_c,
                v_ref=v_ref_c,
                alpha_cap=ALPHA_BETZ_CAP,
            )
        )

    return SuiteSpec(bits=bits, roots=roots, cases=tuple(cases))


def _read_path_or_stdin(path_str: str) -> bytes:
    if path_str == "-":
        return sys.stdin.buffer.read(MAX_BYTES + 1)
    with Path(path_str).open("rb") as fh:
        return fh.read(MAX_BYTES + 1)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--emit-input", action="store_true", help="write default suite_input.vsq to stdout")
    group.add_argument("--certify", metavar="INPUT_FILE", help="certify suite input file (or -) to stdout")
    group.add_argument("--verify", nargs=2, metavar=("INPUT_FILE", "CERT_FILE"), help="verify cert against input")
    args = parser.parse_args(argv)

    try:
        if args.emit_input:
            sys.stdout.buffer.write(format_suite_input(build_default_suite()))
        elif args.certify is not None:
            raw_in = _read_path_or_stdin(args.certify)
            suite = parse_suite_input(raw_in)
            sys.stdout.buffer.write(certify_suite(suite))
        else:
            raw_in = _read_path_or_stdin(args.verify[0])
            raw_cert = _read_path_or_stdin(args.verify[1])
            summary = verify_certificate(raw_in, raw_cert)
            digest = hashlib.sha256(raw_cert).hexdigest()
            print(f"verified {summary} sha256={digest}")
        return 0
    except (OSError, ValueError) as exc:
        print(f"rejected: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
