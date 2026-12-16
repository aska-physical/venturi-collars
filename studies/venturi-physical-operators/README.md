# Exact-$\mathbb{Q}$ Physical-Mechanism Collar Operators (`MODEL` / `CHECKER`)

Venturi collars face five coupled failure modes — stall-reattach porpoising, tonal blade/stator coincidence, multi-stage diffuser loss and throat curvature discontinuities, over-extraction choking, and local peak cavitation — whose algebraic boundaries can be checked exactly over $\mathbb{Q}$ before building or testing hardware.

This study is strictly add-only under `studies/venturi-physical-operators/` (zero edits to root `verify.py` or `results/certificate.json`). Per `aska-physical/dock#8`, every result here is **`MODEL` / `CHECKER`** exact arithmetic (`int`, `fractions.Fraction`, `math.gcd`; zero floats, zero `/` true-division, zero bare `assert`s) — no wind-tunnel, acoustic SPL, or bench hardware measurements are claimed.

## Certified Exact-$\mathbb{Q}$ Checks

1. **Venturi Stall-Reattach Porpoising vs. Floor Clamp:** Discrete 2-cycle stall-reattach sustains exact oscillation amplitude `15/1` (`4` stalls over `8` steps). A floor clamp above stall, started from the same `h = 20`, actually passes through the clamp and settles at `0/1` amplitude (`0` stalls); a floor at or below stall (`8`) still porpoises at amplitude `15/1` (`4` stalls), so the separation is not an artefact of the start state.
2. **Coprime Rotor–Stator / Staggered-Reed Anti-Resonance (`Refs #1, #2`):** Exact synchronous coincidence count $\gcd(B, V)$ separates coprime pairs `(5, 7)`, `(7, 11)`, `(11, 13)` (`gcd = 1`) from resonant `(6, 6)`, `(8, 8)`, `(12, 12)`, giving an exact `8/1` peak-amplitude drop (`64/1` tonal power cut) for `(7, 11)` against `(8, 8)`.
3. **Multi-Stage Loss Optimality & Whitcomb Throat Waist Matching (`Refs #4`):** With a fixed total pressure drop split into $N$ stages $p_i$ (sum $p_i = 1$) and per-stage loss $\sum_i p_i^3$, the equal split is optimal for every $N \in \{1, 2, 4, 8, 16\}$: a two-stage perturbation $(\pm \delta)$ has the exact penalty $6\delta^2/N > 0$, checked for $\delta \in \{10^{-1}, 10^{-2}, 10^{-3}\}$. The unequal `(3/4, 1/4)` split incurs an exact `7/4` loss penalty (`7/16` vs. `1/4`), and fixed per-stage overhead $c_0 = 1/100$ proves the optimal-stage knee ($C(16) = 1049/6400 > C(6) = 79/900$). For Whitcomb area-rule waisting, a waist profile $w = \lambda \cdot \text{bump}$ is subtracted from the unwaisted area: the discrete second-difference curvature energy is exactly $46(1-\lambda)^2$, so it reaches zero only at $\lambda = 1$ ($w = \text{bump}$); the planted control $\lambda = 3/4$ leaves `23/8`.
4. **Betz `16/27` Extraction Limit & Choking Boundary:** Exact cubic factor identity $16 - 108 a (1 - a)^2 = 4(3a - 1)^2(4 - 3a)$ across `97` rational induction points $a = k/96$, uniquely attaining $16/27$ at $a = 1/3$, evaluating $C_p = 8/27$ at $a = 2/3$ (outside the momentum-theory validity range $a \le 1/2$, where turbulent-wake / vortex-ring states apply, so this is not a physical choking result), and demonstrating domain necessity at $a = 2$ ($C_p = 8/1 > 16/27$).
5. **Hadamard-4 Peak Equalization Cavitation Shroud:** Exact energy conservation $\|H_4 x\|^2 = 4 \|x\|^2$ cures cavitation margin from `-2` (cavitating raw spike) to `+10` (attached equalized stream).
6. **`dock#8` Receiving-Side Collar Gate:** Passes nominal balanced collar parameters (fed from the computed results above) and rejects `6/6` planted gate faults fail-closed; a separate exact division-by-zero guard also fails closed.

## Reproduction

```bash
cd studies/venturi-physical-operators
for flags in "-I -B" "-I -O -B" "-I -B -W error"; do
  PYTHONDONTWRITEBYTECODE=1 python3 $flags verify_venturi_operators.py --check | sha256sum
  PYTHONDONTWRITEBYTECODE=1 python3 $flags test_venturi_operators.py
done
```
