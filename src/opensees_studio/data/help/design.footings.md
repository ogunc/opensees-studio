---
title: Design → Footings (ACI 318, Soil)
group: Design
summary: An isolated spread footing under every support: the soil and the concrete.
see_also: design.footing_pressures, design.pile_caps, design.mats, design.base_plates, design.concrete_check
order: 430
---

One row per **support restrained in Uz**. Tick the first column to give the
support a footing (every support starts ticked the first time). AISC stops at
the base plate (Design → Steel Connections → Base Plates); the footing under it
is reinforced concrete and is checked after **ACI 318-19**, or ACI 318-25 when it is the
**Edition** of Design → Concrete Frame Check.

# Geometry and materials
- **L** along global X, **B** along global Y, thickness **h**. The support sits
  at the given **offset** from the footing centre (a property-line footing).
- **Pedestal / column / plate** is what stands on the footing. With a
  **pedestal height** above 0 it is the pedestal: its weight and the lever arm
  of the horizontal force are added, and a steel base plate on it gets **A2**
  from the pedestal top. Under a steel column with no pedestal it starts as the
  base plate, and the moment is taken halfway between the column face and the
  plate edge (13.2.7.1); one-way shear and punching are measured from that same
  line (13.2.7.2), not from the plate edge.
- **Fill above the footing** adds soil weight. **X bars** are the bottom layer;
  **Y bars** sit on them.
- **qa** is the gross allowable soil pressure of the soil report: the footing,
  the pedestal and the fill weigh on it.
- **Depth Df to the underside** (0 = free): from the support down to the bottom
  of the footing. Sizing then keeps it, so the pedestal and the fill become
  Df − h for whatever thickness it tries (the column going down to the footing
  is the pedestal).
- **Joined by tie beams**: the footing is tied to the others by tie beams, so
  they slide together. It is not checked for sliding alone; *Sliding of the
  tied footings* sums, under each service load, the friction μ N of every tied
  footing (each with its weight) against the sum of their horizontal forces.

- **Top bars (both ways)** (0 = none): needed where a column pulls up (see
  below). Sizing picks them when a strength load needs them.
- **Support at the underside**: the support node is the bottom of the footing
  and the model has the pedestal (a member from the column base down to it),
  so the reaction is not moved down by the pedestal and the thickness. Df is
  still from the column base to the underside.

A footing on soil springs (the footing node joined to a fixed ground node by a
zero-length element, as the RNC-07 Example III example on footings does) is the support at
the ground node: its reaction is the springs' force, and the column bars are
those of the member standing on the other node of the zero-length element.

# Checks
Soil, with every alternative of the **service** load sets: largest pressure
against qa (compression only, one- or two-way eccentricity, partial contact
solved), at least 50 % of the footing in contact, overturning
FS = N (L/2) / M, sliding FS = μ N / H, and no net uplift.

Concrete, with the **strength** load sets and the column's factored reaction
only: d ≥ 150 mm (13.3.1.2); one-way shear at d from the face with the size
effect λs and ρw (22.5.5.1); punching at d/2 with αs 40, 30 or 20 by the sides
that fit (22.6.5.2) plus γv of the column moment on an interior perimeter
(8.4.4.2); flexure at the critical section, each direction and side;
0.0018 Ag minimum steel, spacing ≤ min(3h, 450 mm) and the short-direction
band of a rectangular footing (13.3.3); bearing of the footprint (22.8); and
the development length of straight bars (25.4.2.3).

When the column's reaction alone falls outside the footing (a large base
moment, as a fixed-base frame under earthquake), the factored pressure is that
of the reaction plus 0.9 × the weight of the footing, pedestal and fill, and
that weight loads the slab back for shear and flexure; a note says so.

With the column bars saved by Design → Concrete Reinforcement Design, the
**column bars into the footing** are checked: their development fits in the
depth over the bottom mat, in compression (16.3.5, ldc of 25.4.9.2) or, when
the concrete design is a special moment frame, in tension with a 90° hook
(18.13.2.2, ldh of 25.4.3.1 with ψr = 1.6). A thin footing raises the
thickness when it sizes.

**One set of formulas.** ACI limits are evaluated with the code's SI formulas in
every unit system, so a result never depends on the unit system: the inch-pound
formulas of the code give values that differ by a percent or two (a Grade 60 bar is
413.7 MPa, below 420, so it gets ρmin 0.0020 instead of 0.0018; spacing 450 mm
against 18 in). The footing's notes and the report say so.

A strength load that pulls the column up is checked as **Uplift under strength
loads**: the pull against 0.9 × the weight of the footing, pedestal and fill,
which holds it down (above 1 the footing lifts). The column bars are then
developed in tension with a 90° hook (25.4.3.1). The soil carries only the
balance 0.9 W − T while 0.9 × the weight of the slab and the fill presses on
the slab, so the slab hangs from the column: **Flexure (top bars)** checks the
hogging moment at the column face, each direction, against the top bars
(13.2.7.1; NG without them), with their spacing (7.7.2.3). Strip footings are not covered. A mat is
Design → Mat Foundations; a support on piles goes to Design → Pile Caps and gets
no footing here.

**ACI 318-25** changes three things here. One-way shear is `Vc = 0.17 λ √f'c b d` and
punching has `λs = 1`, both allowed to a footing on soil designed as rigid, as these are
(13.2.6.2). The 90° hook of a column bar (25.4.3.1) is `fy ψs db / (4.15 λ √f'c)`, with ψs
from 1.0 (No. 9 or smaller) to 1.5 (No. 18), and no reduction for cover or ties. The SI
edition prints 21 in the place of 4.15; it is a misprint, and the inch-pound value is used.

# Combined footings
Select two or more supports and press **Combine the selected supports**: one
rectangular footing under all of them, centred on them, its long side along the
line through the two farthest apart, 600 mm past the outer footprints and 1.5 m
wide. The **Combined** tab edits its centre, plan, slab, bottom bars both ways and
**top bars** along the long axis, and each column's footprint and pedestal.
Checks: the soil under the resultant of every column (same as an isolated
footing); the long direction as a beam — the pressure summed across the width,
each column's factored force and moment, sagging moment for the bottom bars and
hogging moment between the columns for the top bars (NG with no top bars), and
one-way shear at d from every column face; a transverse beam under each column,
c + d wide, as a cantilever from the face; punching and bearing of each column;
development of the long bottom bars past the outer faces with ld reduced by
As,req / As,prov (25.4.10.1). **Size the combined footing** keeps the length and
finds the width, thickness and bars. A support on a combined footing gets no
isolated one.

# Load sets
The service list starts with every combination whose name says ASD, service or
SLS; the strength list with the steel check's load sets without those. With no
service combination the soil is checked with the strength loads (conservative)
and a note says so. Changing the ticks saves them with the project.

# Editing
Select rows, change the form and press **Apply to the selected supports**.
**Size the selected footings** keeps the footprint and the materials and finds
the smallest plan (50 mm steps, same proportion), thickness and bars (12 to
32 mm, spacing in 25 mm steps) that pass everything. **OK** keeps the footings in
the project (`design.footings`), one undoable step. Editing them never asks to
unlock the model: they do not change the analysis.
