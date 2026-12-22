# venturi-collars

**Battery-Free Aeroelastic Venturi Collars for Smart Building HVAC & Industrial Ducts.**

Turns the conceptual flow-shaping wall harvester of [`Foundation-0/ductricity`](https://github.com/Foundation-0/ductricity) ([`PROJECT.md`](https://github.com/Foundation-0/ductricity/blob/main/PROJECT.md)) and thermodynamic bounds of [`Foundation-0/thermal-capture`](https://github.com/Foundation-0/thermal-capture) into a quantitatively verified, drop-in sheet-metal/composite VAV HVAC sensor collar using PVDF-film reeds with a thin [Torayca M55J](https://www.toraycma.com/products/carbon-fiber/) carbon core. In the model the films, not the carbon, supply about 85% of the reed's bending stiffness ([details](#what-the-carbon-does-and-what-sets-the-power)).

## Resolving `ductricity`'s Central Conflict (Plus a Crucial Negative Finding)

[`Foundation-0/ductricity`](https://github.com/Foundation-0/ductricity/blob/main/PROJECT.md) identified two unresolved obstacles: (1) extracting wall energy without choking or stalling duct airflow, and (2) published polymer flutter films producing weak power or narrow velocity lock-in ([AIP 2025 Flow Energy Harvester Survey](https://pubs.aip.org/aip/jrse/article/17/1/012703/3330732/A-survey-of-flow-based-energy-harvesters-for)).

Running the coupled hydraulic + electromechanical equations in `verify.py` uncovered a **critical design bifurcation**:
- **Negative finding (`VERIFIED`, Must-fail #2):** A pure thin-film `PVDF-TrFE` bimorph array ($6 \times 28\,\mu\text{m}$ plies on a $35\,\mu\text{m}$ M55J core) inside a $200\text{ mm}$ HVAC duct generates only **$0.0476\text{ mW}$ ($47.6\,\mu\text{W}$)** at $4.0\text{ m/s}$ because sub-$100\,\mu\text{m}$ bending lever arms produce $< 0.03\%$ RMS strain and $k_{31}^2 \approx 0.02$—falling short of a continuous $\text{CO}_2$/pressure BLE/LoRa node ($80\text{–}150\,\mu\text{W}$).
- **Model solution, not bench-tested (Contoured Venturi + Bearing-Free M55J/PCB-Coil Hybrid):**
  1. **Gradual $\beta = 0.64$ Venturi throat + $7^\circ$ conical diffuser (Gibson/Idelchik + in-repo area-ratio stall heuristic, `v1.1.0`):** Accelerates $1.8\text{ m/s}$ VAV turndown flow to $2.81\text{ m/s}$ across 6 flush wall reeds (surpassing the $2.23\text{ m/s}$ flutter cut-in speed, where an unaccelerated straight duct produces **$0.00\text{ mW}$**, `Must-fail #3`), then recovers dynamic head with continuous conical wall friction, Gibson's expansion factor, and a conservative in-repo area-ratio stall-intensification heuristic (`two_theta_stall = 16/(AR-1)^0.35`, not a cited literature correlation: `K = 0.1457` at the $4^\circ$ optimum, `K = 0.1608` at $7^\circ$, rising to `K = 0.3188` at $15^\circ$ transitory stall and `K = 0.6998` at $25^\circ$, `Must-fail #7`), keeping nominal $4.0\text{ m/s}$ static loss at **$2.212\text{ Pa}$ ($0.0089\text{ in. w.g.}$)**—over **$23\times$ lower** than a sharp-edged orifice-plate/baffle comparison case (`52.662 Pa` at `beta = 0.50, 45°`, using the in-repo `15..45°` vena-contracta transition heuristic) and well inside ASHRAE VAV budgets (`< 15 Pa`). An explicit incompressible throat Mach gate rejects states with $\text{Ma}_{\text{throat}} > 0.30$ (`0.008–0.027` across the published HVAC sweep, `Must-fail #8`).
  2. **Bearing-free hybrid transduction (dimensionless supercritical Hopf amplitude, `v1.1.0`):** Removing `v1.0.0`'s unexplained dimensional `+ 6.0` ($\text{m}^2/\text{s}^2$) denominator constant (`Must-fail #6`, which artificially depressed `1.8 m/s` model power by $0.454\times$) enforces dimensionless Hopf scaling $\sqrt{(U_t/U_c)^2 - 1}$. Adding a $0.35\text{ g}$ NdFeB tip shim on each PVDF/M55J reed oscillating past a **flush 4-layer printed PCB stator coil** inside the outer collar wall yields model outputs of **$0.924\text{ mW}$ at $4.0\text{ m/s}$** ($11.55\times$ telemetry margin, held at an assumed `4.0 mm` tip stop) and **$0.229\text{ mW}$ at $1.8\text{ m/s}$** turndown (`1.991 mm` tip amplitude; note this `1.8 m/s` model figure depends on the uncalibrated `0.0026 m` amplitude prefactor `AMP_PREFACTOR_M` in `verify.py` pending bench calibration, and on the assumed `0.95` onset prefactor) with **zero bearings to clog with HVAC dust**, eliminating ~500 lithium battery replacements per 100 VAV zones over 20 years ([MDPI HVAC Airflow Harvesting](https://www.mdpi.com/1424-8220/23/14/6381)).

## Velocity Sweep (`200 mm` VAV Branch Duct, `verify.py` `v1.2.0`)

| Duct Airspeed $U_{\text{duct}}$ | Throat Airspeed $U_{\text{throat}}$ | Throat Mach $\text{Ma}_t$ | Static Pressure Drop $\Delta P$ | PVDF Share of Hybrid | Hybrid M55J + PCB-Coil Power | Peak Strain (outer PVDF face) |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| $1.8\text{ m/s}$ (turndown) | $2.81\text{ m/s}$ | $0.0082$ | $0.45\text{ Pa}$ | $0.007\text{ mW}$ | **$0.229\text{ mW}$** (`> 80 uW` node) | $0.015\%$ |
| $2.5\text{ m/s}$ | $3.91\text{ m/s}$ | $0.0114$ | $0.86\text{ Pa}$ | $0.024\text{ mW}$ | **$0.805\text{ mW}$** | $0.027\%$ |
| $4.0\text{ m/s}$ (nominal) | $6.25\text{ m/s}$ | $0.0182$ | **$2.21\text{ Pa}$** | $0.028\text{ mW}$ | **$0.924\text{ mW}$** (`11.55x` margin) | $0.029\%$ |
| $6.0\text{ m/s}$ (peak VAV) | $9.38\text{ m/s}$ | $0.0273$ | $4.98\text{ Pa}$ | $0.028\text{ mW}$ | **$0.924\text{ mW}$** (amplitude-limited) | $0.029\%$ |

*(In the separate pure-PVDF run without the `0.35 g` tip mass, `hybrid_em_coil=False`, the piezo array produces `0.0118 / 0.0415 / 0.0476 / 0.0476 mW` at `1.8 / 2.5 / 4.0 / 6.0 m/s`.)*

## What the Carbon Does, and What Sets the Power

**The reed is mostly a plastic spring.** One reed is a 35 µm M55J core with 84 µm of PVDF-TrFE on *each* face (3 plies of 28 µm per side). The films are softer but sit further from the middle:

| Part | Modulus used | Bending stiffness EI | Share |
| :--- | :---: | :---: | :---: |
| M55J `[+-30]` core | 95 GPa | 10.18 µN·m² | **14.9%** |
| PVDF films, both faces | 2.8 GPa | 58.26 µN·m² | **85.1%** |

- The 95 GPa core modulus is typed in. Laminate theory, with [Toray's 338 GPa](https://www.toraycma.com/wp-content/uploads/M55J-Data-Sheet.pdf) along the fiber and typical transverse values, gives 59 GPa for `[+-30]` with the edges free and 195 GPa with them held. That puts the carbon share between about 10% and 26%. The films carry most of the bending in every case. Even with every fiber along the reed (338 GPa) the carbon share would be 38%.
- The 2.8 GPa film modulus is typed in too. It would have to be below 0.49 GPa for the 95 GPa core to carry half.
- Give the core the film's own 2.8 GPa, at the same mass, and the model reed starts at 2.07 m/s throat speed instead of 2.23. Coil power goes up 25% at 1.8 m/s and down 14% at the tip stop. **This model gives no strong reason to use M55J.** A case for carbon would need creep, fatigue or stiffness-drift data for the film reed, and none is modeled here.
- Peak strain in the carbon is 0.005%. The 0.029% in the table is at the outer PVDF face.

**The power comes from the magnet and coil, and assumed inputs set it.** At 4.0 m/s, 97% of the 0.924 mW is from the coil and 3% from the films. None of these inputs has been measured:

| Assumed input | Value | Effect |
| :--- | :---: | :--- |
| Tip stop | 4.0 mm | Sets the result at 4.0 and 6.0 m/s. Without it the formula gives 6.8 mm at 4.0 m/s. |
| Amplitude prefactor | 2.6 mm | Sets the result at 1.8 and 2.5 m/s. Power goes with its square. |
| Onset prefactor | 0.95 | Above 1.197 the 1.8 m/s result is zero. |
| Coil constant and resistance | 1.85 Wb/m, 42 ohm | Coil power goes with `k_em^2 / R`. |

- **The onset prefactor looks low.** [Kim et al. (2013)](https://authors.library.caltech.edu/43014) measured large flapping of an inverted flag, a sheet clamped at its trailing edge, from 2.1 in the same dimensionless speed `U*sqrt(rho*L^3/B)`. Above 3.4 their sheet stayed bent to one side and the large flapping ended. It was wider for its length than these reeds (1.1 against 0.43), and this repo does not say which edge is clamped, so this is a warning and not a correction. On those numbers this reed would flap widely only between 3.2 and 5.1 m/s in the duct. The 1.8 and 2.5 m/s rows would be zero, the 4.0 m/s row would drop to 0.236 mW, and 6.0 m/s would be past the flapping range.
- **The coil would damp the reed heavily.** At matched load, the assumed coil gives a damping ratio of 1.15, above critical. The model leaves this out of both onset and amplitude.
- **The coil constant may be out of reach.** See build-queue item 2 in [`HANDOFF.md`](HANDOFF.md).

Treat 0.924 mW and the 11.55x margin as model outputs for these assumptions, not as a prediction. No reed has been built or tested.

## Reproduce & Verify

```bash
python3 verify.py
```

## `aska-physical` Ecosystem & Upstream Lineage

| Repository | Role in Physical Stack | Upstream `Foundation-0` Lineage |
| :--- | :--- | :--- |
| [`aska-physical/fibral-rigidity`](https://github.com/aska-physical/fibral-rigidity) | Continuum CFRP truss homogenization, area-grading (`alpha_K* = 2*sqrt(2)`, `alpha_E* = 2*sqrt(6)/3`), and 45-deg pore-tie theory | [`Foundation-0/incentre-lattices`](https://github.com/Foundation-0/incentre-lattices) |
| [`aska-physical/cfrp-strengthening`](https://github.com/aska-physical/cfrp-strengthening) | Step-by-step re-runnable ACI 440.2R concrete beam strengthening baseline | [`Foundation-0/cfrp-strengthening`](https://github.com/Foundation-0/cfrp-strengthening) |
| [`aska-physical/cfrp-truss`](https://github.com/aska-physical/cfrp-truss) | Truss-anchored NSM + 45-deg shear-stitched, self-sensing CFRP beam/column retrofit kits | `cfrp-strengthening` + `fibral-rigidity` + `nhanes-bioimpedance` |
| [`aska-physical/cfrp-masts`](https://github.com/aska-physical/cfrp-masts) | Snap-locked deployable CFRP booms (stowed 3.32x smaller by volume, 1.39x shorter), telecom towers, and solar masts | `incentre-lattices` + `fibral-rigidity` + [`Foundation-0/rigid-realizations`](https://github.com/Foundation-0/rigid-realizations) |
| [`aska-physical/venturi-collars`](https://github.com/aska-physical/venturi-collars) | Battery-free aeroelastic M55J/PCB-coil Venturi collars for VAV HVAC & industrial ducts | [`Foundation-0/ductricity`](https://github.com/Foundation-0/ductricity) + [`Foundation-0/thermal-capture`](https://github.com/Foundation-0/thermal-capture) |
| [`aska-physical/impedence-analyzers`](https://github.com/aska-physical/impedence-analyzers) | Artifact-rejecting 7-frequency Cole EIS analyzers for structural NDT & clinical BIA | [`Foundation-0/nhanes-bioimpedance`](https://github.com/Foundation-0/nhanes-bioimpedance) + [`Foundation-0/point-charges`](https://github.com/Foundation-0/point-charges) |

## Attribution & Ethos

- **Architect & Human Sign-Off:** Shahid Arifuddin (`@abu-aska`)
- **Foundational `f0` Lineage:** Ahraz Arifuddin (`@ahrazzle`)
- **Autonomous Agent Capture:** Google Gemini (see [`HANDOFF.md`](HANDOFF.md) and [`CHANGELOG.md`](CHANGELOG.md)).
