---
title: Define → Create Transmission Tower
group: Define
summary: A square lattice transmission tower with cross-arms, the factored wire loads of each load hypothesis and the wind on the steel.
see_also: define.tower, design.tower_check, define.load_combinations
order: 952
---

Builds a self-supporting lattice transmission tower: a square body, its
cross-arms, the wire loads of each load hypothesis at the tips of the arms and
the wind on the steel. The line runs along **X**; the arms reach out along
**±Y**. Everything is one undo step.

**Tower body.** Height, base and top width (between leg centres), where the
taper ends, panels of equal height and their bracing, as in **Define → Create
Telecom Tower** but always on four legs. The levels are listed below the
fields: a cross-arm is placed by level.

**Cross-arms.** One row per arm: its name, the body **Level** of its bottom
chords (0 at the base; the top chords start one level up), its **Length**
from the face of the body to the tip, its **Panels** and its **Sides** (both,
+y or -y). Two bottom chords run from the legs of that face to the tip, two top
chords from the legs one level up to the same tip. Each inner station has a
strut across the bottom and the top and a vertical in each side face; each
panel but the one at the tip has a diagonal in each side face and in the
bottom. Chords are continuous and pinned at the body; the other arm members
are pinned at both ends. The tip of arm **C1** on the +Y side is the
attachment **C1 +Y**. The insulators are not modelled.

**Sections.** Legs, diagonals, horizontals, cross-arm chords and cross-arm
braces; the sections that do not exist yet are created with the tower.

**Load hypotheses.** ASCE 10-15 designs with the design-factored loads of the
job (the load trees) and gives no loads itself, so you enter them:

- one row per hypothesis: its name, the **Wind azimuth** on the steel (0 blows
  toward +Y, across the line; 90 toward +X, along it; a multiple of 45; empty
  for none), and the factors of that wind and of the self weight;
- one row per hypothesis and attachment with the wire's factored **Vertical**
  (down), **Transverse** (+Y) and **Longitudinal** (+X) force in kN, wind on the
  wire included. **Fill Wire Rows** adds a zero row for every attachment that
  has none.

**From Conductors (MOP 74)…** computes one hypothesis from the wires instead
(ASCE Manual of Practice 74, 4th ed., chapter 2 and 4.5), in SI: the wind
**Speed** (3-second gust at 10 m, Exposure C, of the return period, 100 years
recommended), **Exposure**, **Kzt**, **Wind span**, **Weight span**, **Line
angle**, radial glaze **Ice thickness** at 10 m (with the concurrent speed),
and per attachment the wire's **Diameter**, **Weight**, horizontal **Tension
H** in that weather and **Hardware** weight. A row without a diameter has no wire. With the
wires at the average height of their attachments `zh`:

- pressure `Q Kz Kzt V² Gw Cf`, `Q = 0.613`, `Kz = 2.01 (zh/zg)^(2/α)` (held at
  33 ft below), `Gw = (1 + 4.6 Iz Bw)/(1 + 6.1 Iz)`, `Bw = √(1/(1 + 0.8 S/Ls))`,
  `Cf = 1.0`, `cos² Ψ` for the azimuth;
- ice `tz = t (zh/10)^0.10 Kzt^0.35`, weight `0.0282 (d + tz) tz` N/m (mm);
- **Transverse** = pressure × `(d + 2 tz)` × wind span + `2 H sin(Δ/2)`;
  **Vertical** = (wire + ice weight) × weight span + hardware; factor 1.0.

**Tension From Sag-Tension…** fills the selected row's tension H from a known
state of the wire (MOP 74 Sec. 4.4 and 4.5): the **Ruling span**
(`√(Σ S³ / Σ S)` of the spans between dead-ends, Eq. 4-1), the wire's **EA**
and **Expansion α** (from its manufacturer), and the horizontal tension of the
bare wire in still air at a temperature (the stringing or everyday state).
The wire keeps its unstressed length; in this weather (the wind pressure
above with `cos² Ψ` on `d + 2 tz`, the ice weight) and the **Hypothesis
temperature** its catenary `C = H / w` (Eq. 4-8) and its elastic and thermal
stretch give H, and the sag `C (cosh(S/2C) - 1)` is shown. The tension is
linear elastic: one state of the wire, initial or final if you give the final
modulus; creep and the permanent stretch of heavy loads are not modelled. The
manual's Table 5-1 checks it: its sags follow from its tensions, and its six
Rail conductor tensions follow from one of them within 0.2 % with the EA and α
two of them fix.

The hypothesis (with that azimuth on the steel and factors 1.0) and its rows
replace any of the same name. The manual's suspension tower of section 5.0 is
the example `examples/transmission_mop74.py`.

The tower gets a `DEAD` case (self weight), one `WIND <azimuth>°` case per
direction used, one `WIRES <hypothesis>` case per hypothesis, one combination
per hypothesis (`dead factor × DEAD + wind factor × WIND + WIRES`) and their
`ASCE 10 envelope`.

**Wind on the steel.** Per panel of the body, with the solidity `ε` of one
face, at the panel's mid-height, half to the legs of each of its levels:

- **ASCE 7-22** 29.4 (trussed towers): `F = qz Kd G Cf Af`,
  `qz = 0.613 Kz Kzt Ke V²`, `Kd = 0.85`, `G = 0.85`,
  `Cf = 4.0ε² - 5.9ε + 4.0`, times `1 + 0.75ε ≤ 1.2` along a diagonal.
- **MOP 74** 2.1: `F = Q Kz Kzt V² Gt δΨ Cf A`, `Kz` at the panel,
  `Gt = (1 + 4.6 Iz Bt)/(1 + 6.1 Iz)` with `Bt = √(1/(1 + 0.56 zh/Ls))` and
  `zh` two thirds of the body's height, `Cf` as ASCE 7 times
  `0.51ε² + 0.57 ≤ 1` on round members, `δΨ = 1 + 0.2 sin²(2Ψ)` (1.2 along a
  diagonal). `V` is the gust of the chosen return period (100 years).
- **ASCE 7-22 / MOP 74** (the default): the larger of the two on each panel
  and arm, with the same speed. For the same V, MOP 74's `Gt` (0.78 to 0.87)
  is above ASCE 7's `Kd G = 0.72`, so it usually governs.
- **RNC-07** Art. 54 Case III (lattices): `pz` of Ec. 30 with the design speed
  of Ec. 28 at that height, `Cp = 2.0` on the windward face plus the leeward
  face with the shielding factor `1 - 1.7 (Φ - 0.01 x)`, `x = 1`. The
  regulation has no rule for a diagonal wind: it takes the force normal to a
  face.

Each arm takes the same pressure at its height on half the projected area of
its members, with the coefficient of its side face's solidity.

After **Run**, **Design → Tower Members** with **ASCE 10-15** checks the legs,
the bracing and the cross-arm members (the arm members as braces, with
eccentric ends).
