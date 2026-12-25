---
title: Design → Tower Members
group: Design
summary: TIA-222-H chapter 4 (or ASCE 10-15 chapter 3) check of a lattice tower's legs and bracing and of a monopole's shaft.
see_also: define.tower, define.monopole, define.guyed, design.steel_check, define.load_combinations
order: 512
---

Checks the members of a lattice tower built with **Define → Create Telecom
Tower** (the elements of the groups whose name starts with **Legs**,
**Diagonals** or **Horizontals**, in English or Spanish), the shaft of a
monopole built with **Define → Create Monopole** (the **Pole** group) and the
guys of a mast built with **Define → Create Guyed Mast** (the **Guys** groups,
one per strand). Run the analysis cases first: the check reads
the results in memory and runs nothing.

**Demands.** For every member, the largest compression and the largest tension
over every load combination the results can evaluate (both bounds of an
envelope), at either end. A project without combinations takes each static
case on its own. The table names the combination that governs.

**Strengths (TIA-222-H chapter 4).**

- **KL/r.** A leg takes `K = 1`, so `KL/r = L/r`. A diagonal or a horizontal
  takes the effective slenderness of table 4-4 (angles) or 4-5 (pipes and solid
  bars): below `L/r = 120`, `60 + 0.5 L/r`, or `30 + 0.75 L/r` for the half of an
  X (a diagonal that ends at a joint where four diagonals cross); from 120,
  `L/r` with one bolt, or `46.2 + 0.615 L/r` (`28.6 + 0.762 L/r` in an X) when
  **Brace ends with two or more bolts** is ticked. `L` is the member's own length,
  joint to joint, and `r` the least radius of gyration (`rz` of a single angle,
  computed with sharp corners: about 1.5 % above the tabulated one, which counts
  the fillet).
- **Compression** `φPn`: `F'y` of 4.5.4.1 from `w/t` of an angle or `D/t` of a
  pipe; an angle takes `Fcr = (1 - 0.25 F'y/Fe) F'y` up to `KL/r = 4.44 √(E/F'y)`
  and `Fe` beyond, with `φ = 1.0`; pipes and bars the AISC curve with `φ = 0.9`.
- **Tension** `φTn = 0.9 Fy Ag` (gross section).
- **Slenderness limit** of 4.4.2: legs 150, other members 200 in compression,
  300 in tension only.

**ASCE 10-15 (transmission towers).** Pick it in **Legs and braces checked
to** and the legs and braces are checked to ASCE 10-15 chapter 3 instead, with
no resistance factor (its design stresses go with the design-factored loads of
the combinations). Only single angles and solid bars: a pipe is skipped with a
note.

- **KL/r** (3.7.4). A leg takes `L/r` (Eq. 3.7-4). Up to `L/r = 120` a brace
  is eccentric at both ends, `60 + 0.5 L/r` (3.7-7), or at its leg end only when
  it is half of an X, `30 + 0.75 L/r` (3.7-6). From 120 its ends are
  unrestrained with one bolt (`L/r`, 3.7-8) and partially restrained when
  **Brace ends with two or more bolts** is ticked: `46.2 + 0.615 L/r` (3.7-10),
  `28.6 + 0.762 L/r` for half an X (3.7-9).
- **Compression** `Fa A` of 3.6: `(1 - ½ (KL/r / Cc)²) Fy` up to
  `Cc = π √(2E/Fy)`, `π²E/(KL/r)²` beyond. When an angle's `w/t` passes
  `80/√Fy` (ksi) the leg's `Fcr` of 3.7.3 replaces `Fy`, in `Cc` too. `w` is
  taken as `b - t`: the section table has no fillet radius, so `w/t` comes out a
  little larger than the standard's `b - t - r`, which is safe.
- **Tension** `Fy Ag` for a leg (bolted in both legs) and `0.9 Fy Ag` for a
  brace bolted by one leg (3.10.2). The holes are not deducted: check the net
  section of the connections yourself.
- **Slenderness limit** of 3.4: legs 150, other members 200, tension-only 500.

**Monopole shaft (4.8.2).** At both ends of every member and in every
combination, `Pu/φPn + Mu/φMn + (Vu/φVn + Tu/φTn)²`, with `Pu` the compression
(tension adds nothing), `Mu` and `Vu` the resultants about and along both local
axes and `Tu` the torque; the pole table shows the end and combination that
give the largest value. The strengths, ported from openXtorre and pinned to its
results:

- **Round shaft** (or more than 18 sides): `φPn = 0.9 F'y A` with `F'y` of
  4.5.4.1 by `D/t`; `φMn = 0.9 Mn` of 4.7.2; shear and torsion from the local
  buckling stresses of a tube of the pole's height, at most `0.6 Fy`
  (`φVn = 0.9 · 0.5 Fnv A`, `φTn = 0.95 Fnt C` with `C = 1.57 t (D - t)²`).
- **Polygon** (8 to 18 sides): `F'y` of table 4-8 from
  `λ = √(Fy/E) w/t`, `w = tan(π/n) (D - 5t)` (inside bend radius `1.5 t`);
  `φPn = 0.9 min(F'y, Fy) A`, `φMn = 0.9 F'y S` with the extreme fibre at a
  corner, `φVn = 0.9 · 0.6 Fy A/2`, `φTn = 0.95 · 0.6 Fy C` with
  `C = m t (D - t)²` (`m` 1.66 to 1.58 from 8 to 18 sides). `D` is the width
  across the flats.

**Guys (4.9.7).** The largest tension of each guy over the combinations
against `φ = 0.6` times the breaking strength of its strand.

`Fy` is the section's material's, or the project's (Design Basis) when the
material has none. A member is red when its ratio passes 1 or its `KL/r` passes
the limit. **Select Failing Members** closes the window and selects them.

**Not checked here:** the net section and bolts of the end connections (4.6,
4.9), bending of the legs (4.8), flanges, slip joints and base plates of a
pole, the out-of-plane length of an X whose crossing
does not brace it (table 4-6), the bracing strength a panel point must give the
leg (4.4.1), and unequal-leg angles. The strengths are ported from openXtorre;
check them against your copy of TIA-222-H for a design that matters.
