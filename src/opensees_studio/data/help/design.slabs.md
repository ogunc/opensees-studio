---
title: Design → Slabs (ACI 318-19)
group: Design
summary: Two-way slabs modelled with shells: design strips with moments integrated from the shells, strip reinforcement, two-way shear at the columns and cracked long-term deflection, per ACI 318-19 Chapters 8, 22 and 24.
see_also: analyze.auto_mesh, assign.diaphragm, define.slab_outline, define.ribbed_slab, design.footings, design.concrete_design, define.load_combinations
order: 484
---

Designs a slab modelled with shells on columns, after a run. Mesh the slab
with Assign → Frame → Auto Mesh… or Define → Slab with Openings… so that the
columns and beams meet it at joints. Lengths and stresses are in the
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

The station that governs is the one that needs the most steel with the width
the slab has there. **Net width** is less than the strip's where the station
crosses an opening. Shells of another section inside a strip, such as a drop
panel, are a row of their own with their own thickness.

# Ribbed, waffle and joist-and-block slabs
A section made with Define → Ribbed Slab Wizard is designed by its ribs:

- **Along the ribs**, each rib is a T section with the topping of its spacing (at
  most `bw + 16 hf`, 6.3.2.1); where the strip hogs, the bottom of the rib is in
  compression. **Per rib** is the number of bars in each one, at least one at the
  bottom (8.8.1.6, 9.8.1.6). The minimum is 9.6.1.2 for one-way ribs and
  `0.0018 Ag` for a waffle slab (8.6.1.1).
- **Across the ribs** of a one-way slab only the topping works: the row
  *· topping* is a slab of that thickness with its steel at mid-depth, at least
  the `0.0018 Ag` of 24.4.
- **Shear of the Ribs** compares `Vu` in one rib with `φ Vc` without stirrups
  (22.5.5.1), 10 % larger within the limits of joist construction. The worst
  station of the ribbed part governs, including those over a support, which is
  on the safe side of 9.4.3.2. It needs ShellMITC4 quadrilaterals.
- **Solid heads** are the row of their own section. Two-way shear at a column
  takes the whole depth, so the column needs one; the notes say where the ribs
  reach the column.
- The **deflection** uses `Ig`, `Mcr` and `Icr` of the T section.

# Openings
The openings are read from the mesh, so there is nothing to enter. ACI 318-19
8.5.4.1 allows any opening that the analysis supports, and the strips above are
that analysis: they carry the moments on the net width. The **Openings** tab of
the results says, for each strip an opening cuts:

- **Interrupted**: the part of the strip's width the opening takes, and the
  **8.5.4.2 limit** up to which the code asks for no analysis: 1/8 where two
  column strips cross, 1/4 where a column strip and a middle strip cross, any
  size (—) where two middle strips cross.
- **Bars cut**, bottom and top, and what to **add at each side** of the
  opening: half of them, bottom + top.

An opening closer than `4h` to a column also takes part of its critical section
for two-way shear: the part between the two lines from the column's centre
that touch the opening (22.6.4.3). **b0 lost** is that length. What is left has
its own centroid and `Jc`, and `Vu` times the distance the centroid moved is
added to the unbalanced moment.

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
