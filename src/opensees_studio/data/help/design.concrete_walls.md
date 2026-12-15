---
title: Design → Concrete Walls (ACI 318-19 18.10)
group: Design
summary: Special structural walls modelled as wide columns: flexure with axial force, amplified shear, distributed steel, special boundary elements, end ties and sliding, per ACI 318-19 18.10.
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

The **Check** tab lists each wall (hw/lw, Ωv, ωv, whether special boundary
elements are required, the largest ratio), its members with the governing
forces, and every check with its clause. **Select Failing Walls** closes the
dialog and selects their members.

# Not computed
Coupling beams, flanged (T, L) walls, development and splice lengths, bar
cut-offs and walls modelled with shells or MVLEM elements.
