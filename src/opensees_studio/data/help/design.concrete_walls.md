---
title: Design → Concrete Walls (ACI 318-19 18.10)
group: Design
summary: Special structural walls modelled as wide columns and their coupling beams: flexure with axial force, amplified shear, distributed steel, special boundary elements, end ties, sliding and diagonal coupling beams, per ACI 318-19 18.10.
see_also: design.concrete_check, design.concrete_design, define.load_combinations, design.storey_checks
order: 482
---

Checks the special structural walls of the model against ACI 318-19 §18.10.
A wall is a stack of frame members that model it as a wide column, one or more
per storey, with the wall's gross section; the check reads the forces of every
load combination with results. Lengths and stresses are in the project's units.

# Defining a wall
Select the frame members of one wall in the model, open this dialog and press
**Add Wall From Selection**. Then give, on the **Walls** tab:

- **Moment in the wall's plane** — M3 when the wall's length runs along the
  section's local y, M2 when it runs along local z.
- **f'c**, **fy** of the vertical bars and **fyt** of the horizontal bars and
  ties (0: fy).
- **Design displacement δu** — the top displacement `Cd δe / Ie`. Left at 0, it
  is the largest in-plane displacement of the earthquake cases times the drift
  amplification of the design settings.
- **Storeys ns** for ωv (0: the members of the wall).
- The section: length `lw`, thickness `tw`, cover to the bar centres, the end
  bars as lines across the thickness (`75x3; 300x2`: 3 bars at 75 from the end,
  2 bars at 300, the same at both ends), the web bars of one or two curtains,
  the horizontal bars, and the ties of the ends with their legs along the
  length and across the thickness.

A field that does not make a valid wall (a cover that does not fit, a line of
end bars past the middle) is not kept, and the dialog says why. **OK** saves
the walls in the design settings (undoable).

# What is checked
- **Flexure with axial force** (18.10.5, 22.4) — `Mu / φMn` at `Pu` of each
  member, from the fibre interaction curve of the section with its bars.
- **Shear** (18.10.3, 18.10.4) — the earthquake shear amplified to
  `Ve = Ωv ωv Vu ≤ 3 Vu`, with `Ωv = Mpr / Mu ≥ 1.5` at the base (Table
  18.10.3.1.2) and ωv of 18.10.3.1.3, against `φ (αc λ √f'c + ρt fyt) Acv`
  capped at `0.66 √f'c Acv` (MPa). φ is 0.60 where the wall is governed by
  shear (21.2.4.1).
- **Distributed reinforcement** (18.10.2) — ρl and ρt ≥ 0.0025, spacing,
  two curtains, and ρl ≥ ρt when `hw/lw ≤ 2`.
- **Special boundary elements** (18.10.6.2) — required when
  `1.5 δu / hwcs ≥ lw / (600 c)`; then their length, height, width
  (`b ≥ √(0.025 c lw)` and the drift capacity of 18.10.6.2(b)(iii)), the
  confinement `Ash` of Table 18.10.6.4(g) and the hoop spacing.
- **Ends without special elements** (18.10.6.5) — ties of Table 18.10.6.5(b)
  where the end steel ratio passes `2.8 / fy` (MPa).
- **Sliding** at the base — shear friction of 22.9 with μ = 1.0.

# Coupling beams
On the **Coupling Beams** tab, select the frame members of one coupling beam
(those that span the clear length between the piers; stiff offsets or links
reach the piers' axes) and press **Add Coupling Beam From Selection**. Give its
depth `h`, width `bw`, clear length (0: the members' length), f'c, fy, the
diagonal bar and the bars of each group, the angle α (or the distance from the
faces to each group's centroid at the pier, `tan α = (h − 2 offset) / ln`) and
the ties: around the **whole section** (18.10.7.4(d): vertical legs and
horizontal legs across the section) or around **each diagonal group**
(18.10.7.4(c): the outside dimensions of the cage). Without a diagonal bar the
beam is checked as a beam with its stirrups.

- **Diagonal bars required** (18.10.7.2) — `ln/h < 2` and `Vu ≥ 0.33λ√f'c Acw`.
- **Shear** — `Vn = 2 Avd fy sin α ≤ 0.83√f'c Acw` with φ = 0.85 (21.2.4.4);
  without diagonals `Vn = Av fyt d / s` (Vc = 0) with φ = 0.75.
- **Bars per group** (at least four), **confinement** `Ash` in both directions
  (`0.09` and `0.3 (Ag/Ach − 1)` times `s bc f'c / fyt`), the hoop spacing and
  the spacing of the legs (200 mm for the whole section, 350 mm for a group).

The shear of a coupling beam is the largest in-plane shear of its members, not
amplified. Where `ln/h ≥ 4` the beam is a beam of a special moment frame
(18.6): check it with the Concrete Frame Check.

# Results
The **Check** tab lists each wall (hw/lw, Ωv, ωv, whether special boundary
elements are required, the largest ratio), its members with the governing
forces, every check with its clause, and each coupling beam (ln/h, Vu, whether
diagonals are required, α, φVn, ratio). **Select Failing Members** closes the
dialog and selects the members of the walls and beams that fail.

# Not computed
Flanged (T, L) walls, development and splice lengths, bar
cut-offs and walls modelled with shells or MVLEM elements.
