---
title: Design → EBF Links
group: Design
summary: Links of eccentrically braced frames by AISC 341-22 F3: shear strength, length, rotation, stiffeners and the adjusted link shear.
see_also: design.steel_check, design.basis, design.brb_braces, design.built_up
order: 522
---

In an **eccentrically braced frame** (EBF) the earthquake is taken by the
**links**: short beam segments between the brace connections (or between a
brace and the column) that yield in shear or in bending while the braces,
the beams outside the links and the columns stay elastic. This dialog lists
the links and checks them by AISC 341-22 Section F3 with the results in
memory. OK saves the links with the project; Cancel leaves the project as it
was. The links are still checked by the Steel Frame Check as beams.

# Model
Each link is **one frame element** of the model, from one end of the link to
the other, with an I-shaped section: an AISC shape, a shape of
Design → Built-Up Shapes, or a section that carries its plate dimensions.
Box links are not covered.

# Links
Select the link elements in the model before opening the dialog and press
**Add Selected Elements**. For each link, 0 takes the value from the model:

- **Link length e**: the clear distance between the brace ends; 0 is the
  element's length (work point to work point).
- **Beam length L**: the beam from column to column, for the link rotation.
  0 follows the elements in line with the link to the first joint with a
  column.
- **Fy**: the link's specified minimum yield stress; 0 is the member's grade
  or the project's Fy.

# Rotation
**Cd** and **Ie** turn the elastic drift into the design drift (ASCE 7
12.8.6; Cd = 4 for an EBF). Tick the **design earthquake static cases**
(ρ = 1) the drift is read from; with none ticked, every static case named as
an earthquake (`EQ`, `EX`, `Sismo`…) is used. A response spectrum case gives
no relative displacements and is not used for the rotation.

# Check
For each link:

- **Shear strength** (F3.5b.2): `Alw = (d − 2tf) tw`, `Vp = 0.6 Fy Alw`,
  `Mp = Fy Z` (both reduced when `αs Pr/Py > 0.15`), `Vn = min(Vp, 2Mp/e)`,
  `φv = 0.90` or `Ωv = 1.67`, against the largest shear `Vu` of the steel
  check's load sets, with the axial force of the same load set.
- **Length** (F3.5b.3): with `αs Pr/Py > 0.15`, `e ≤ 1.6 Mp/Vp`, or
  `1.6 Mp/Vp (1.15 − 0.3ρ′)` when `ρ′ = (Pr/Py)/(Vr/Vy) > 0.5`.
- **Rotation** (F3.4a): the storey drift ratio `θe` is the horizontal
  movement, along the link, of each link end relative to the far end of each
  brace framing into it, over their difference in height. The inelastic part
  of the design drift is `θp = (Cd/Ie − 1) θe` and the link rotation
  `γp = (L/e) θp` (Commentary Figure C-F3.4). The limit is 0.08 rad for
  `e ≤ 1.6 Mp/Vp`, 0.02 rad for `e ≥ 2.6 Mp/Vp`, linear between.
- **Stiffeners** (F3.5b.4): the end stiffeners on both sides of the web and
  the intermediate ones the link needs: spaced at `30tw − d/5` (0.08 rad) to
  `52tw − d/5` (0.02 rad), interpolated at the link's rotation, and/or one at
  `1.5 bf` from each end; on one side of the web for `d < 25 in`.
- **Width-to-thickness** (F3.5b.1): highly ductile (D1.1 case 7 for the
  flanges, 13 for the web), the flanges moderately ductile when
  `e ≤ 1.6 Mp/Vp`.
- **Adjusted link shear** (F3.3): `1.25 Ry Vn`, and `α = 1.25 Ry Vn / VE`,
  the factor on the forces of the earthquake case that reaches it. The braces,
  the columns and the beams outside the link (0.88 of it, exception (a)) are
  designed for the earthquake forces times α: the Steel Frame Check does it
  with the `EBF capacity` load sets (a column takes `Σ 1.25 Ry Vn / Σ VE` of
  the links above it on its axial force).

The calculation memory of the Steel Frame Check includes the table. Not
checked here: the link
bracing (F3.4b), the link-to-column connections (F3.6e) and the stiffener
welds.
