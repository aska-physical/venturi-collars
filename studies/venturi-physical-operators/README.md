# Exact-$\mathbb{Q}$ Physical-Mechanism Collar Operators (`MODEL` / `CHECKER`)

Venturi collars face five coupled failure modes — stall-reattach porpoising, tonal blade/stator coincidence, multi-stage diffuser loss and throat curvature discontinuities, over-extraction choking, and local peak cavitation — whose algebraic boundaries can be checked exactly over $\mathbb{Q}$ before building or testing hardware.

This study is strictly add-only under `studies/venturi-physical-operators/` (zero edits to root `verify.py` or `results/certificate.json`). Per `aska-physical/dock#8`, every result here is **`MODEL` / `CHECKER`** exact arithmetic (`int`, `fractions.Fraction`, `math.gcd`; zero floats, zero `/` true-division, zero bare `assert`s) — no wind-tunnel, acoustic SPL, or bench hardware measurements are claimed.

## Certified Exact-$\mathbb{Q}$ Checks

1. **Venturi Stall-Reattach Porpoising vs. Floor Clamp:** Discrete 2-cycle stall-reattach sustains exact oscillation amplitude `15/1` (`4` stalls over `8` steps), while a physical floor clamp above stall holds amplitude at `0/1` (`0` stalls).
2. **Coprime Rotor–Stator / Staggered-Reed Anti-Resonance (`Refs #1, #2`):** Exact synchronous coincidence count $\gcd(B, V)$ separates coprime pairs `(5, 7)`, `(7, 11)`, `(11, 13)` (`gcd = 1`) from resonant `(6, 6)`, `(8, 8)`, `(12, 12)`, giving an exact `8/1` peak-amplitude drop (`64/1` tonal power cut) for `(7, 11)` against `(8, 8)`.
3. **Oswatitsch $1/N^2$ Multi-Stage Recovery & Whitcomb Throat Smoothness (`Refs #4`):** Equal-stage compression/diffuser splits achieve exact cubic $1/N^2$ and quadratic $1/N$ loss across $N \in \{1, 2, 4, 8, 16\}$; unequal `(3/4, 1/4)` splitting incurs an exact `7/4` loss penalty (`7/16` vs. `1/4`), fixed per-stage overhead $c_0 = 1/100$ proves the optimal-stage knee ($C(16) = 1049/6400 > C(6) = 79/900$), and Whitcomb area-rule waisting cuts discrete second-difference throat curvature energy from `46/1` to `0/1`.
4. **Betz `16/27` Extraction Limit & Choking Boundary:** Exact cubic factor identity $16 - 108 a (1 - a)^2 = 4(3a - 1)^2(4 - 3a)$ across `97` rational induction points $a = k/96$, uniquely attaining $16/27$ at $a = 1/3$, choking to $8/27$ at $a = 2/3$, and demonstrating domain necessity at $a = 2$ ($C_p = 8/1 > 16/27$).
5. **Hadamard-4 Peak Equalization Cavitation Shroud:** Exact energy conservation $\|H_4 x\|^2 = 4 \|x\|^2$ cures cavitation margin from `-2` (cavitating raw spike) to `+10` (attached equalized stream).
6. **`dock#8` Receiving-Side Collar Gate:** Passes nominal balanced collar parameters and rejects `6/6` planted fault controls fail-closed.

## Reproduction

```bash
cd studies/venturi-physical-operators
for flags in "-I -B" "-I -O -B" "-I -B -W error"; do
  PYTHONDONTWRITEBYTECODE=1 python3 $flags verify_venturi_operators.py --check | sha256sum
  PYTHONDONTWRITEBYTECODE=1 python3 $flags test_venturi_operators.py
done
```
