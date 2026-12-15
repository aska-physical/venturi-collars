# Exact-Rational Square-Root Enclosures for Venturi Collars

Evaluating flow velocity, throat static pressure, cavitation margin, Mach number, and discharge ratio in a Venturi collar requires square roots of rational expressions. In IEEE-754 binary64 arithmetic, rounding those square roots or their non-dyadic inputs (such as $1/9$, $1/12$, or $3/10$) by half a unit in the last place can flip a safety verdict right at the boundary: a cavitating or choked collar can pass as safe, and a safe collar at an exact boundary can fail. A second failure mode appears when manufacturing or operating tolerances are checked only at interval endpoints. Because the contraction pressure-drop ratio is non-monotone in the diameter ratio $\beta$, both endpoints of a tolerance band can remain safely above vapour pressure while an interior diameter ratio cavitates.

This study provides a zero-float exact-rational enclosure certifier in Python and an independent pure ISO C11 implementation that emit byte-identical certificates over 12 standalone square-root checks and 94 Venturi operating points and continuous tolerance boxes.

## Physical Model and Scope

Every calculation uses the steady, one-dimensional, incompressible Venturi collar equations with exact rational arithmetic (`fractions.Fraction` in Python; stack-allocated 1536-bit unsigned limbs in C11):

- **Geometry:** throat-to-pipe diameter ratio $\beta = d / D \in (0, 1)$ and throat-to-pipe area ratio $r = \beta^2 \in (0, 1)$.
- **Pressure-loss coefficients:** total permanent loss coefficient $K_{\mathrm{tot}} = \zeta_c + (1 - r)^2 + K_f + \alpha$, combining contraction loss $\zeta_c$, Borda-Carnot sudden-expansion diffuser loss $(1 - r)^2$, duct friction $K_f$, and energy extraction $\alpha$; contraction pressure-drop coefficient $K_{\mathrm{contr}} = 1 - r^2 + \zeta_c$.
- **Throat head and velocities:** throat dynamic head $q_2 = \Delta P_{\mathrm{perm}} / K_{\mathrm{tot}}$, throat velocity $v_2 = \sqrt{2 q_2 / \rho}$, and inlet velocity $v_1 = r v_2 = \sqrt{2 r^2 \Delta P_{\mathrm{perm}} / (\rho K_{\mathrm{tot}})}$ by continuity.
- **Throat static pressure and cavitation:** static pressure $P_2 = P_1 - K_{\mathrm{contr}} q_2$, static cavitation margin $M_{\mathrm{cav}} = P_2 - P_v$, dimensionless Thoma cavitation margin $\sigma_{\mathrm{cav}} = (P_1 - P_v) / q_2 - K_{\mathrm{contr}}$, inception velocity $v_{2,\mathrm{cav}} = \sqrt{2 (P_1 - P_v) / (\rho K_{\mathrm{contr}})}$, velocity margin $\Delta v_{\mathrm{cav}} = v_{2,\mathrm{cav}} - v_2$, and cavitation velocity ratio $\eta_{\mathrm{cav}} = v_2 / v_{2,\mathrm{cav}}$.
- **Compressibility, discharge, and ISO 5167 factors:** throat Mach number $\mathrm{Ma}_2 = \sqrt{2 q_2 / (\rho a^2)}$, discharge ratio $\chi = Q / Q_{\mathrm{ref}} = v_1 / v_{\mathrm{ref}}$, discharge coefficient $C_d = \sqrt{(1 - r^2) / (1 - r^2 + \zeta_c)}$, and velocity-of-approach factor $\Phi = C_d / \sqrt{1 - \beta^4} = 1 / \sqrt{K_{\mathrm{contr}}}$.

**Scope boundary.** All certificates in this directory are exact mathematical and computational bounds for the algebraic model above. They do not represent physical wind-tunnel, liquid-loop, or bench cavitation measurements, and they do not model unsteady separation, compressible shock waves, dissolved-gas nucleation, or two-phase bubble collapse. The standalone C11 oracle uses fixed 48-limb (1536-bit) stack-allocated unsigned arithmetic and fails closed with a non-zero exit if an input's intermediate products would exceed that capacity; the bundled 94-case suite peaks well within this headroom.

## Strict Integer Square-Root Bracketing

For any nonnegative reduced rational $z = p / q$ with $\gcd(p, q) = 1$, the certifier applies a two-stage integer square-root check at dyadic scale $S = 2^{b}$ (default $b = 120$, so $S^2 = 2^{240}$):

1. **Exact rational-square detection first.** Compute integer roots $r_p = \lfloor \sqrt{p} \rfloor$ and $r_q = \lfloor \sqrt{q} \rfloor$. If $r_p^2 = p$ and $r_q^2 = q$, return the zero-width exact bracket $[r_p / r_q, r_p / r_q]$ with `exact_square = 1`. Checking reduced rationals before grid scaling catches exact non-decimal and non-dyadic squares such as $1/9 = (1/3)^2$, $16/9 = (4/3)^2$, and $9/100 = (3/10)^2$ with zero width, avoiding the rounding loss of fixed decimal or dyadic floor grids.
2. **Strict adjacent dyadic brackets for non-squares.** Otherwise compute $n = \lfloor \sqrt{\lfloor p S^2 / q \rfloor} \rfloor$, set $L = n / S$ and $U = (n + 1) / S$, and fail closed unless the strict inequalities $q n^2 < p S^2 < q (n + 1)^2$ and $L^2 < z < U^2$ both hold. No endpoint can square to the radicand unless `exact_square = 1` is reported.

Interval arithmetic propagates outward bounds monotonically across every geometry and operating tolerance box, yielding a three-valued gate verdict:

- `SAFE`: every point in the tolerance box strictly satisfies $P_2 > P_v$ (and $v_2 < v_{2,\mathrm{cav}}$, $\eta_{\mathrm{cav}} < 1$), $\mathrm{Ma}_2 \le \mathrm{Ma}_{\max}$, $\chi \ge 1$, and $\alpha \le \alpha_{\mathrm{cap}}$.
- `VIOLATION`: the box fails at least one gate everywhere, or carries a constructive interior cavitation witness (`flags` bitmask: `1` cavitation, `2` Mach, `4` discharge choke, `8` Betz extraction cap, `16` interior cavitation witness).
- `UNRESOLVED`: the certified enclosure genuinely straddles a safety boundary without a constructive violation witness, signalling that the box must be subdivided or tightened.

## Key Findings in the 94-Case Suite

The bundled suite (`suite_input.vsq`, 12 standalone roots and 94 Venturi cases: 67 `SAFE`, 26 `VIOLATION`, 1 `UNRESOLVED`, including 60 seeded random safe controls and 16 seeded random violation controls) verifies two distinct failure modes of conventional numerical checks:

1. **Five reproducible IEEE-754 binary64 sign flips.** Running `float64_cliff_comparator.py` on host binary64 hardware reproduces five verdict reversals across the 50 point cases:
   - `cliff_cav_false_safe`: exact cavitation (`VIOLATION`, `flags=1`), while binary64 reports both $P_2 - P_v \approx +2.91 \times 10^{-11}\,\mathrm{Pa} > 0$ and $v_{2,\mathrm{cav}} - v_2 \approx +1.78 \times 10^{-15}\,\mathrm{m/s} > 0$ (`SAFE`).
   - `cliff_cav_false_alarm`: exact safe (`SAFE`), while binary64 flags cavitation on both $P_2 - P_v \approx -1.46 \times 10^{-11}\,\mathrm{Pa} < 0$ and $v_{2,\mathrm{cav}} - v_2 \approx -1.78 \times 10^{-15}\,\mathrm{m/s} < 0$ (`VIOLATION`).
   - `cliff_mach_false_safe`: exact $\mathrm{Ma}_2 > 0.30$ (`VIOLATION`, `flags=2`), while binary64 rounds $\mathrm{Ma}_2$ to `0.3` (`SAFE`).
   - `cliff_discharge_false_safe`: exact choked discharge $\chi < 1$ (`VIOLATION`, `flags=4`), while binary64 computes $\chi \approx 1.0000000000000004 > 1$ (`SAFE`).
   - `exact_mach_ceiling`: exact boundary $\mathrm{Ma}_2 = 3/10$ (`SAFE`, exact rational square $9/100$), while binary64 rounds $\mathrm{Ma}_2$ upward to `0.30000000000000004` (`VIOLATION`).
2. **Corner-safe, interior-cavitating tolerance box.** Writing $u = 1 - r \in (0, 1)$ and $c = \zeta_c + K_f + \alpha > 0$, the contraction-to-total pressure-drop ratio $\Gamma(u) = (2 u - u^2 + \zeta_c) / (u^2 + c)$ attains a unique interior maximum at $u^* = (-(c + \zeta_c) + \sqrt{(c + \zeta_c)^2 + 4 c}) / 2$. In `box_corner_safe_interior_cav` ($\beta \in [63/100, 87/100]$, water, $\zeta_c = 0$, $K_f = 1/12$, $\alpha = 1/6$, $\Delta P_{\mathrm{perm}} = 66{,}800\,\mathrm{Pa}$), both endpoints remain safely above vapour pressure ($+7{,}289.2\,\mathrm{Pa}$ at $\beta = 0.63$ and $+6{,}683.6\,\mathrm{Pa}$ at $\beta = 0.87$), yet the constructive interior rational witness $\beta_{\mathrm{wit}} = 6{,}549{,}627 / 8{,}388{,}608 \approx 0.7808$ cavitates at $M_{\mathrm{cav}} \approx -5{,}325.7\,\mathrm{Pa}$.
3. **Zero-width non-decimal rational roots.** In `exact_rational_roots_1_3`, exact square detection resolves $v_2 = 10/3$, $v_1 = 6/5$, $\mathrm{Ma}_2 = 1/30$, $\chi = 4/3$, and $C_d = 1$ with zero interval width.

## Independent Verification and Files

| File | Role |
| --- | --- |
| `venturi_sqrt_enclosure.py` | Pure-stdlib exact-$\mathbb{Q}$ certifier and verifier (zero floats, zero `/`, zero bare `assert`). |
| `c/venturi_sqrt_enclosure.c` | Independent ISO C11 certifier and verifier (zero floats, zero `<math.h>`, zero heap allocation, zero `__int128`, stack-allocated 1536-bit arithmetic, streaming FIPS 180-4 SHA-256). |
| `float64_cliff_comparator.py` | Segregated IEEE-754 binary64 comparator reproducing the five rounding flips and naive corner-only failure. |
| `mutations.py` | 28 distinct semantic mutations covering strict `isqrt` brackets, wire grammar, physics identities, precision cliffs, interior witnesses, and three-valued verdicts. |
| `test_exact_sqrt_enclosure.py` | Unit tests verifying strict `isqrt` laws, monotonicity and containment across all 94 cases, interior cavitation, coupled fan-curve equilibrium, and parser rejection. |
| `check.py` | Single-command verification runner checking AST hygiene, root repo regressions, 5-way Python/C11 parity, 28/28 mutations, unit tests, receipt, and `SHA256SUMS`. |
| `suite_input.vsq`, `certified_enclosures.vsq` | Canonical ASCII input suite and certified enclosure output pinned by SHA-256. |
| `verification_receipt.json`, `SHA256SUMS` | Machine-readable verification receipt and file digests. |

### Reproducing Locally

Run the full verification suite from the repository root (requires Python 3.11+ and `gcc`):

```bash
python3 -I -B studies/exact-sqrt-enclosure/check.py
(cd studies/exact-sqrt-enclosure && sha256sum -c SHA256SUMS)
```

Five-way exact parity is checked automatically across:
1. `python3 -I -B venturi_sqrt_enclosure.py`
2. `python3 -I -O -B venturi_sqrt_enclosure.py`
3. `python3 -I -B -W error venturi_sqrt_enclosure.py`
4. `gcc -std=c11 -O3 -Wall -Wextra -Werror -pedantic c/venturi_sqrt_enclosure.c`
5. `gcc -std=c11 -O1 -g -Wall -Wextra -Werror -pedantic -fsanitize=address,undefined -fno-sanitize-recover=all c/venturi_sqrt_enclosure.c`

All five execution paths produce byte-identical certificate output (`sha256=138721bb44b39da0f642ac34d194365987c4017d3fb3a0ba1cf00fb36cd216ec`) with zero bytes on `stderr`, and all 28 semantic mutations are rejected under Python `-I -O -B` and both C11 builds.
