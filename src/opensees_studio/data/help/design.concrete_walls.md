---
title: Design → Concrete Walls (ACI 318)
group: Design
summary: Special and ordinary structural walls, of shells with a pier label or modelled as wide columns, and their coupling beams: flexure with axial force, shear, distributed steel, boundary elements, end ties, sliding and diagonal coupling beams, per ACI 318-19 or 318-25, 18.10 and Chapter 11.
see_also: assign.wall_labels, design.concrete_check, design.concrete_design, define.load_combinations, design.storey_checks
order: 482
---

Checks the structural walls of the model against ACI 318: special walls
(§18.10) and ordinary walls (Chapter 11). A wall is either the shells that carry
one pier label, storey by storey, or a stack of frame members that model it as a
wide column, one or more per storey, with the wall's gross section. The check
reads the forces of every load combination with results. Lengths and stresses are
in the project's units.

**Edition** picks ACI 318-19 or ACI 318-25. It is one setting for all the concrete
design of the project. This page describes 318-19; what changes is under *What ACI
318-25 changes*.

# Defining a wall
**Walls of shells:** label the shells first (Assign → Area → Pier and Spandrel
Labels), open this dialog and press **Add Walls From Pier Labels**: it adds one
wall for each label that has none. The length and thickness of the wall are those
of its shells in each storey, so those fields are fixed. The forces are read at
every line of joints that crosses the pier, not only at the floors.

**Walls of frame members:** select the members of one wall in the model, open this
dialog and press **Add Wall From Selection**.

Then give, on the **Walls** tab:

- **Wall type** — special (18.10) or ordinary (Chapter 11).
- **Moment in the wall's plane** — M3 when the wall's length runs along the
  section's local y, M2 when it runs along local z.
- **f'c**, **fy** of the vertical bars and **fyt** of the horizontal bars and
  ties (0: fy).
- **Design displacement δu** — the top displacement `Cd δe / Ie`. Left at 0, it
  is the largest in-plane displacement of the earthquake cases times the drift
  amplification of the design settings.
- **Storeys ns** for ωv of 318-19 (0: the members of the wall).
- The section: length `lw`, thickness `tw`, cover to the bar centres, the end
  bars as lines across the thickness (`75x3; 300x2`: 3 bars at 75 from the end,
  2 bars at 300, the same at both ends), the web bars of one or two curtains,
  the horizontal bars, and the ties of the ends with their legs along the
  length and across the thickness.

A field that does not make a valid wall (a cover that does not fit, a line of
end bars past the middle) is not kept, and the dialog says why. **OK** saves
the walls in the design settings (undoable).

# Walls with flanges (T, L, C, I or box)
A pier label may cover shells that turn a corner. The walls along the pier's main
direction (the one with the most area) are its webs and the others its flanges:

- The section is the webs, to the outer faces of the flanges, and the **effective
  flanges** of 18.10.5.2: from the face of a web, a quarter of the height of the wall
  above the bottom of the storey, and at most half the distance to the next web of the
  same pier. A wall that only touches another flange is not counted.
- The webs have the bars given for the wall: the end bars at both ends of each web.
  The flanges have the web's vertical bars, and the end bars at their free ends when
  **Also at the free ends of the flanges** is ticked.
- **Flexure** compares M2 and M3 together with the strength in their direction at Pu
  (strain compatibility for 48 directions of the neutral axis). The moments are
  about the centroid of the effective section, so they differ from those of the
  results panel, which are about the centroid of the shells.
- **Shear** along the webs uses the area of the webs. The shear across them (V3)
  is checked on the flanges.
- The depth c and the boundary elements are those of the side in compression. In a
  special wall the hoops of a flange are not checked; a note says so.
- The simplified out-of-plane check of an ordinary wall (11.5.3) is for solid
  rectangular walls and is left out.

# What is checked in a special wall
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

# What ACI 318-25 changes
- **Amplified shear** (18.10.3.3) — only the part of the shear that the earthquake cases
  make is multiplied: `Ve = |Vu + (Ωv ωv − 1) VuEh|`. An earthquake case is a response
  spectrum or a case whose name says so (EQ X, SX…). The limit of `3 Vu` is gone.
- **Ωv** is 1.0 up to `hwcs/lw = 1`, 1.5 from 2, and linear between. The alternative
  `Mpr / Mu` is not used.
- **ωv** is 1.0 below `hwcs/lw = 2`, and `0.8 + 0.09 hn^(1/3) ≥ 1.0` above it. `hn` is the
  height of the model above the base of the wall, in feet whatever the units.
- **Limit of Vn** (18.10.4.4) — times `αsh = 0.7 (1 + (bw + bcf) tcf / Acv)²`, from 1.0
  to 1.2, with the flange the load set compresses. f'c is not taken above 82.7 MPa.
- **φ = 0.60** (21.2.4.1) does not apply where Ωv is 1.5.
- **Coupling beams** (Table 18.10.7.4) — hoops at 6, 5 or 4 db for bars of Grade 60, 80
  or 100, and not more than 150 mm, also in a beam without diagonals.

- **φ of flexure with axial force** (21.2.2.3) — between `0.1 f'c Ag` and the balanced
  point, at most the line from 0.90 to 0.65. It lowers above all the strength of a wall
  with a flange in compression. Ordinary walls have the same limit.

Taking `Ωv ωv = Ωo` (18.10.3.3.4) is not offered.

# What is checked in an ordinary wall
- **Flexure with axial force** (11.5.2.1, 22.4), as for a special wall.
- **Shear** (11.5.4) — `Vu / φVn`, `Vn = (αc λ √f'c + ρt fyt) Acv ≤ 0.66 √f'c Acv`
  (MPa) with φ = 0.75; αc falls in net axial tension (11.5.4.4).
- **Axial force, out of plane** (11.5.3) — `φ 0.55 f'c Ag (1 − (k lc / 32h)²)` with
  k = 1 between floors, and the thickness of 11.3.1.1, where the out-of-plane
  eccentricity is within h/6. Beyond h/6 a note says that the bending out of the
  plane is not checked.
- **Vertical and horizontal steel** (11.6) — Table 11.6.1 where
  `Vu ≤ 0.5 φ αc λ √f'c Acv`, 11.6.2 above it. The SI edition of ACI 318-19 prints
  0.04 instead of 0.5; the inch-pound edition and ACI 318-25 have 0.5, which is
  used.
- **Spacing** (11.7.2, 11.7.3), two curtains above 250 mm, and a note where the
  ends need ties (11.7.4.1).

# Coupling beams
**Beams of shells:** on the **Coupling Beams** tab press **Add Beams From Spandrel
Labels**. One entry stands for every beam with that label and each storey is
checked by itself; the depth, width and clear length are those of the shells.

**Beams of frame members:** on the **Coupling Beams** tab, select the frame members of one coupling beam
(those that span the clear length between the piers; stiff offsets or links
reach the piers' axes) and press **Add Coupling Beam From Selection**. Give its
depth `h`, width `bw`, clear length (0: the members' length), f'c, fy, the
diagonal bar and the bars of each group, the angle α (or the distance from the
faces to each group's centroid at the pier, `tan α = (h − 2 offset) / ln`) and
the ties: around the **whole section** (18.10.7.4(d): vertical legs and
horizontal legs across the section) or around **each diagonal group**
(18.10.7.4(c): the outside dimensions of the cage). Without a diagonal bar the
beam is checked as a beam with its stirrups and, when the longitudinal bars of each
face are given, its flexure. The beam type is special (18.10.7) or ordinary (22.5,
and 9.9 where `ln/h < 4`).

- **Diagonal bars required** (18.10.7.2) — `ln/h < 2` and `Vu ≥ 0.33λ√f'c Acw`.
- **Shear** — `Vn = 2 Avd fy sin α ≤ 0.83√f'c Acw` with φ = 0.85 (21.2.4.4);
  without diagonals `Vn = Av fyt d / s` (Vc = 0) with φ = 0.75, for a shear not less
  than `2 Mpr / ln` of the longitudinal bars (18.6.5.1). In an ordinary beam
  `Vn = 0.17 λ √f'c bw d + Av fyt d / s`.
- **Flexure** of a beam without diagonals — `Mu / φMn` with the bars of one face, and
  the least steel of 9.6.1.2.
- **Bars per group** (at least four), **confinement** `Ash` in both directions
  (`0.09` and `0.3 (Ag/Ach − 1)` times `s bc f'c / fyt`), the hoop spacing and
  the spacing of the legs (200 mm for the whole section, 350 mm for a group).

The shear of a coupling beam with diagonals is the largest in-plane shear of the
analysis, not amplified. Where `ln/h ≥ 4` the beam is a beam of a special moment frame
(18.6): check it with the Concrete Frame Check.

# Results
The **Check** tab lists each wall (hw/lw, Ωv, ωv, whether special boundary
elements are required, the largest ratio), its members with the governing
forces, every check with its clause, and each coupling beam (ln/h, Vu, whether
diagonals are required, α, φVn, ratio). **Select Failing Members** closes the
dialog and selects the members or shells of the walls and beams that fail.

The report has a chapter with the same results: the bars and what the boundary
needs in each storey, the governing flexure and shear, the largest ratio of each
check, and the coupling beams.

# Not computed
The hoops of a flange in compression, flanges of a wall modelled with frame members,
bending of a rectangular wall out of its plane (11.8), wall piers of 18.10.8, development and
splice lengths, bar cut-offs and walls modelled with MVLEM elements.
