# When does a second Venturi collar cost the room an air change?

At a fixed fan setting, a single half-area collar delivers more than six air changes per hour in the [first example](envelope.cert). A second identical collar brings the room below that requirement. Even unloading the second turbine completely leaves too much mixing and wall loss. This is a property of the coupled operating point, so doubling the first collar's power also gets the energy balance wrong.

Both examples are **model calculations**. The target of six air changes per hour (ACH), static allowance, reserve and velocity ceiling are inputs chosen to expose boundaries. Use a measured fan curve and the actual ventilation requirements for engineering work. A velocity ceiling is a noise proxy. Establishing NC-30 would require acoustic data. The power here is hydraulic power taken from fan-driven flow, before conversion losses. The [reed and coil model](../../verify.py) addresses a different quantity.

## Reproduce from the repository root

~~~sh
export CUDA_VISIBLE_DEVICES=""
python3 -I -B studies/operating-envelope/check.py
sha256sum -c SHA256SUMS
~~~

The runner uses Python 3.10+ and GCC with signed `__int128` on Linux. It runs the existing checks, compiles the independent [C verifier](../../c/venturi_cert_verify.c) at `-O3 -Wall -Wextra -Werror` with and without ASan/UBSan, and compares stdout byte for byte under `-I -B`, `-I -O -B` and `-I -B -W error`. Each combination replays generated catalogues and the same 55 certificate mutations. A crash, sanitizer diagnostic or failed positive control fails the suite.

For a single replay, both readers accept a path or `-` for standard input.

~~~sh
gcc -std=c11 -O3 -Wall -Wextra -Werror c/venturi_cert_verify.c -o /tmp/venturi_verify
cd studies/operating-envelope
python3 -I -B venturi.py --check envelope.cert
python3 -I -B venturi.py --emit speed | /tmp/venturi_verify -
~~~

**Successful replay means the claims check out.** A correctly diagnosed unsafe case is a valid witness. Use `flags 0` for an admissible case. A catalogue with `best 0` has no admissible case.

## Follow the pressure through the collar

Assume steady, horizontal, constant-density flow. Each stage returns to the same duct area $A$ with a fully mixed velocity profile before the next contraction. The reference flow $q=V\,\mathrm{ACH}_{\min}/3600$ in m³/s gives $u=q/A$ and $d=\rho u^2/2$ in Pa. Let $s=(Q/q)^2$. Actual velocities scale by $\sqrt{s}$ and pressure differences by $s$.

For each stage, $r=A_2/A\in(0,1]$, $w=u/r$ and $t=\rho w^2/2$. Inlet, throat and exit all carry $\rho A u=\rho(rA)w=\rho q$ at reference flow. The ideal contraction spends $t-d$ in static pressure. On expansion, use the [Borda–Carnot sudden enlargement model, eq. 5.44](https://drive.uqu.edu.sa/_/maselim/files/fluid%20mechanics/fluid%20mechanics%20book%201.pdf#page=84).

$$
M=\tfrac12\rho(w-u)^2,\qquad
R=t-d-M=\rho u(w-u),\qquad
L_i=M+Kt,\qquad E_i=\alpha_i t .
$$

Mixing dissipates $M$. The diffuser recovers $0\le R\le t-d$ before separate wall friction $Kt$, and the turbine takes $E_i$. Bernoulli accounting gives $(t-d)+Kt+E_i-R=L_i+E_i$ with $L_i\ge M$. This closure describes an abrupt expansion. A conical diffuser or interacting wakes would need a different loss law.

Sum $L=\sum L_i$, $E=\sum E_i$, $T=L+E$. The fan curve $H-Fs$ intersects duct demand $(B+T)s$ once. With $G=F+B>0$ and $D=G+T$,

$$
s=H/D,\qquad Q=q\sqrt{s},\qquad
P=Q\,\Delta p_{\rm turb}=q E s\sqrt{s},\qquad
Q(H-Fs)=Q(B+L)s+P .
$$

Here $H$ is shutoff head, while $F$ and $B$ are the fan decline and background duct loss at $q$. No free input power is attributed to the contraction. The strict reserve $H-D>J$ at required flow models a fan safety allowance. Actual stability needs the fan's stable operating range, as discussed in [ASHRAE, Fans](https://handbook.ashrae.org/Handbooks/S20/SI/s20_ch21/s20_ch21_si.aspx). The separate strict static budget $Ts<C$ limits the collars at delivered flow.

For an ideal open actuator disk with axial induction $0\le a\le1/2$, AM–GM on $a,(1-a)/2,(1-a)/2$ gives $4a(1-a)^2\le16/27$ with equality at $a=1/3$. We adopt $c=16/27$ as a **design cap** on each $\alpha_i=E_i/t$. The open-stream reference and local throat reference differ. [Duct augmentation can change the Betz comparison](https://doi.org/10.1016/j.renene.2024.122299). The pressure and fan inequalities above independently constrain duct extraction.

## The whole interval for the last turbine

Hold every geometry and earlier setting fixed. Write $T=T_0+t\alpha$ for the last turbine, $W=\max_i w_i$ and $v=\min(v_{\max},343\cdot3/10)$ in m/s. The latter enforces the same low-Mach ceiling as the root model. Above it, incompressible predictions are flagged outside scope. No compressible continuation is assumed.

| Boundary | Last coefficient | Admissible side |
| --- | --- | --- |
| Required ACH | $(H-G-T_0)/t$ | at or below |
| Fan reserve | $(H-J-G-T_0)/t$ | strictly below |
| Static budget | $(CG/(H-C)-T_0)/t$ | strictly below |
| Speed and Mach | $(H(W/v)^2-G-T_0)/t$ | at or above |

Intersect these half-lines with $[0,c]$. Any earlier extraction violation makes the set empty. In particular, a strict upper bound tied with the lower bound excludes the only candidate. Both readers verify that membership agrees with the independent pressure and speed checks. Choke here means $D>H$, equivalently $\mathrm{ACH}_{\min}\sqrt{s}<\mathrm{ACH}_{\min}$. It describes an under-ventilated room, without implying sonic choking or a measured fan stall.

### A minimal counterexample family

In `envelope.cert` take $r=1/2$. The admissible interval is $[1/96,125/864)$. Fan reserve reaches equality at $152/864$ and ACH reaches equality at $179/864$. Cases 3–11 straddle the three pressure boundaries in steps of $1/864$. At fixed geometry $P^2$ is proportional to $E^2/(G+L+E)^3$, which increases for $0<E<2(G+L)$. The excluded endpoint at $125/864$ therefore gives a supremum for this throat, with no maximum.

For **every** $\alpha\in[1/9,125/864)$ the single load lies in $[752/45,18)$ Pa. The pair has at least $1504/45$ Pa of load at required flow, exceeding both the static threshold $18$ and the ACH threshold $H-G=102/5$. Thus two is the first failing stage count. Ignoring mixing would subtract $2(48/5)$ Pa and put the pair below both thresholds. For identical stages with positive load $T_1$,

$$
\frac{P_2^2}{(2P_1)^2}=\left(\frac{G+T_1}{G+2T_1}\right)^3<1
\quad (E_1>0).
$$

At $\alpha=1/9$ the single and paired flow squares are $810/727$ and $810/1103$ relative to target. The second turbine would need $\alpha\le-197/864$ just to meet ACH with the first still loaded. The [tests](test_venturi.py) also replay 29 rational members of this family in both languages.

## Sharp power optima

| Certificate and case | Stages | Common $(r,\alpha)$ | $s$ | Maximum hydraulic power |
| --- | ---: | --- | --- | --- |
| [Envelope 14](envelope.cert) | 1 | $(2/3,16/27)$ | $10/9$ | $\sqrt{32768/10125}$ W |
| [Speed 4](speed.cert) | 2 | $(8/9,16/27)$ | $16/9$ | $512/125$ W |

Each maximum covers **all real designs of that stage count**, including unequal stages, under its own plant inputs. Both have strict pressure slack. The second has a 6 m/s throat speed and a singleton last-stage interval $[c,c]$.

For a feasible uniform candidate with $n$ stages, $b=1/r$ and $\alpha=c$, mark candidate quantities by a star. Both verifiers require

$$
Z=2(1+G/(nd))-b-(1+K+c)b^2\ge0
$$

and either $Z=0$ or the speed bound binds. To see sufficiency, let $y_i=1/r_i$ for an arbitrary competitor. Completing the square gives

$$
(y_i-1)^2+K y_i^2=(1+K-1/b)y_i^2+1-b+(y_i-b)^2/b .
$$

Since $1+K-1/b\ge0$ and $E\le cd\sum_i y_i^2$, it follows that $D\ge D_*+\lambda(E-E_*)$ where $\lambda=(1+K+c-1/b)/c$. Direct substitution gives $2D_*-3\lambda E_*=ndZ$. Put $x=E/E_*$. For $x\le1$, or for every $x$ when $Z=0$, we have $D/D_*\ge(1+2x)/3$. Hence $P^2/P_*^2=x^2(D_*/D)^3\le1$ by

$$
(1+2x)^3-27x^2=(x-1)^2(8x+1).
$$

For the remaining $x>1$ the candidate binds speed, so $Es\le n c\rho v^2/2=E_*s_*$. Therefore $P^2/P_*^2\le1/x<1$. This sufficient test can be silent for other plants, including ones with an unattained supremum at a strict pressure limit.

## Certificate format and reuse

Supply integers or `Fraction` values from the study directory. This example returns the interval for the first case and writes a two-case catalogue.

~~~python
from fractions import Fraction as Q
from pathlib import Path
from venturi import Plant, certify, operating_point

p = Plant(Q(6, 5), Q(3, 100), 72, 6, 36, 6, Q(48, 5), Q(6, 5), Q(135, 7), 9, Q(2, 27))
one = [(Q(1, 2), Q(1, 9))]
print(operating_point(p, one).window)
Path("pair.cert").write_bytes(certify(p, [one, one * 2]))
~~~

Version 1 uses ASCII with one space between fields, one LF after each line and no trailing data. Use reduced `p/q` with positive denominator, no leading zeroes, plus signs or negative zero. Version, counts, indices, kind and flags are unsigned decimal integers. The `case` block repeats `count` times and `stage` repeats `n` times within each block.

~~~text
VENTURI 1
plant rho A V ACH_min H F B J C vmax K
reference q u mass d
cases count
case n
stage r alpha w drop mix friction recovery extraction
balance L E s margin headroom static_margin alpha_ach alpha_static
window alpha_fan lower upper kind
bounds lo hi qlo qhi plo phi
flags mask
optimum index
best index
~~~

Use SI units and ACH in h⁻¹. Require positive density, area, room volume, ACH and speed limit, $0<C<H$, nonnegative $F,B,J,K$ and $G>0$. Require $\alpha\ge0$. The three margins are $H-D$, $H-D-J$ and $C-Ts$. Window kinds are `0` empty, `1` closed and `2` closed on the left only. An empty window still records the computed endpoints.

The mask sums `1` below required ACH, `2` inadequate fan reserve, `4` exhausted static budget, `8` excess throat speed, `16` excess Mach and `32` excess extraction. The first qualifying continuous witness supplies `optimum`. The first admissible maximiser of $E^2s^3$ across the supplied catalogue supplies `best`, even if power intervals overlap. Indices start at one and zero denotes absence.

Python computes $k=\lfloor\sqrt{\lfloor10^{12}s\rfloor}\rfloor$ by integer square root. The lower endpoint is $k/10^6$. If the lower endpoint squares to $s$, both endpoints coincide. Otherwise the upper endpoint is one grid step higher. Multiplying both endpoints by $q$ and then by $Es$ encloses flow and power. C checks grid alignment, squared inequalities and adjacency directly. No rounded endpoint decides feasibility or ranking.

Python regenerates the complete proof from the supplied plant and stage inputs. C independently checks the equations with reduced signed integers, checked arithmetic and continued-fraction comparisons. Files are limited to 4 MiB, 1–256 cases and 1–16 stages per case. Wire magnitudes must fit $2^{127}-1$. C also rejects intermediate overflow, so large exact Python results may exceed the replay range. The manifest pins the shipped examples. Replay alone checks consistency with the supplied inputs and cannot authenticate those inputs.
