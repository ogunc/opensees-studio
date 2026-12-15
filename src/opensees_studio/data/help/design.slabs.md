---
title: Design → Slabs (ACI 318-19)
group: Design
summary: Two-way slabs modelled with shells: design strips with moments integrated from the shells, strip reinforcement, two-way shear at the columns and cracked long-term deflection, per ACI 318-19 Chapters 8, 22 and 24.
see_also: analyze.auto_mesh, assign.diaphragm, design.footings, design.concrete_design, define.load_combinations
order: 484
---

Designs a slab modelled with four-node shells (ShellMITC4, ShellDKGQ) on
columns, after a run. Mesh the slab with Assign → Frame → Auto Mesh… so that
the columns and beams meet it at joints. Lengths and stresses are in the
project's units.

# Slab
- **Elevation**, **thickness**, **cover to bar centre** (of the outer layer)
  and **bar diameter**: `d = h - cover - db/2`, the mean of the two layers.
- **f'c**, **fy**.
- **Service load (D + L)** and **sustained load**: a case or combination each,
  for the deflection. The strength loads are the steel check's load sets.
- **Deflection limit**: Table 24.2.2. The live deflection is checked against
  L/360 (L/180 for a flat roof), the live plus long-term part against L/480 or
  L/240.

# Strips
A strip runs from a start to an end point in plan, with a width to its left
and to its right. **Generate from Column Grid** finds the columns that end at
the slab's elevation and lays out a column strip on each column line,
`min(l1, l2)/4` to each side (8.4.1.5), and a middle strip between two lines.
A name starting with MS marks a middle strip.

At each station along a strip the moment is the shells' moment along the
strip, integrated across its width (`∫ m_nn dl` over the elements the cut
crosses). The largest sagging moment of the strength loads sets the bottom
bars and the largest hogging moment the top bars: `As` for `φ Mn = Mu`
(φ = 0.9), at least `0.0018 Ag` (8.6.1.1) and bars at most `min(2h, 450 mm)`
apart (8.7.2.2). The ratio is `Mu / φ Mn` with the bars chosen.

# Columns
Each column is checked for two-way shear (22.6) on the section at `d/2`:
`vu = Vu / (b0 d) + γvx |Msc,x| c / Jcx + γvy |Msc,y| c / Jcy` (8.4.4.2), with
`Vu` and the unbalanced moments that the columns at the joint take from the
slab, read from their end forces. `vc` is the least of `0.33`,
`0.17 (1 + 2/β)` and `0.083 (2 + αs d / b0)` times `λs λ √f'c`, with `αs`
40, 30 or 20 for an interior, edge or corner column; footings use the same
functions. The **position** says which sides the section loses at a free
edge.

# Deflection
The deflection of the joints on the strip's axis relative to the chord
between its ends is scaled by `Ig / Ie` (the model is elastic with the gross
section). `Ie` is the average of Table 24.2.3.5 at the largest sagging and
hogging service moments with the bars chosen (24.2.3.7); the long-term part
multiplies the sustained deflection by `λΔ = 2 / (1 + 50 ρ')` (24.2.4.1).

The punching stresses and strip steel reproduce StructurePoint's flat plate
example (18 × 14 ft panels) to the published digits.
