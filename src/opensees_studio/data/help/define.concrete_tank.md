---
title: Define → Create Concrete Tank
group: Define
summary: A rectangular (one cell or several) or circular reinforced concrete tank on the ground, as shells on a spring bed with the liquid of each cell.
see_also: design.concrete_tank, define.elevated_tank, assign.area_springs, define.joint_patterns, define.load_combinations, options.ribbon
order: 954
---

Builds a rectangular reinforced concrete tank that rests on the ground (ACI 350
liquid-containing structures): its walls, interior partition walls, bottom slab
and roof slab as shells, the ground under it, the liquid of every cell, the
backfill and ground water of a buried tank, and the combinations of ACI 350-20. Needs a 3D model with six degrees of freedom per joint.

# Tank
- **Length (X)** and **Width (Y)** — the plan between the centre lines of the
  outer walls. The corner at the smallest X and Y is at the origin.
- **Wall height** — from the middle of the bottom slab to the middle of the
  roof slab, or to the top of the walls of an open tank.
- **Liquid depth** — the highest level of the liquid, from the middle of the
  bottom slab.
- **Cells along X** and **Cells along Y** — equal cells. Between two cells
  stands a partition wall, the same shells for both cells, so a full cell next
  to an empty one bends it.
- **Partitions at X** and **Partitions at Y** — for cells that are not equal:
  the position of each partition, from the centre line of the outer wall at
  the origin to the partition's centre line, ascending, separated by spaces or
  `;` (a comma is read as the decimal point, so `2,3; 6,3` and `2.3 6.3` are
  the same). Filled in, it sets the number of cells along that axis; empty,
  the cells are equal. Every partition runs the whole length or width of the
  tank.
- **Partial partitions** — partitions that stop short (baffles, walls that
  guide the flow): each written as its plane and its extent along it,
  `x=4: 0-5` for a wall on x = 4 from y = 0 to y = 5, entries separated by
  `;`, all from the centre lines of the outer walls at the origin (a comma is
  the decimal point). The full height of the walls, **Partition thickness**
  thick, sharing the joints of the walls, slabs and partitions they meet.
  The liquid passes round them, so they do not make cells: no liquid case of
  their own and no hydrostatic load (the same level on both faces cancels),
  and with the earthquake only their own inertia, not the hydrodynamic
  pressure of a cell's wall. One may not lie on a full-length partition or
  overlap another.
- **Wall**, **Partition**, **Bottom slab** and **Roof slab thickness** — one
  elastic plate section each. Untick **Roof slab** for an open tank.
- **Backfill height** — the soil against the outer walls, from the middle of
  the bottom slab (0 for a tank standing free on the ground).
- **Ground water level** — the highest ground water, from the middle of the
  bottom slab (0 for none); at or below the top of the backfill.
- **Slab projection** — how far the bottom slab reaches beyond the outer face
  of the walls on every side (a toe; 0 stops it there). It rests on the same
  springs, and the backfill on it (`γ` above the ground water, `γsat` below,
  from the top of the slab to the top of the backfill) is part of **DEAD**
  (ACI 350-20 counts the soil's weight in D) and of the weight that holds the
  empty tank down against flotation.
- **Buttresses** — vertical plates square to the outer walls, outside them,
  the full height of the walls: **Buttress thickness** thick, standing
  **Buttress projection** beyond the wall's outer face (the plate runs from
  the wall's centre line, sharing its joints). They stand where the partitions
  meet the outer walls and, with a **Buttress spacing**, at most that far
  apart along every wall (equally spaced between the partitions); never at
  the corners. With a 0 spacing a single cell has none, and the page says so.
  They rest on the slab's projection where it reaches them; without it only
  the wall holds them. Their own group (**Buttresses**) and section, so
  Design → Concrete Tank Reinforcement sizes their steel (faces ±X or ±Y).
  Rectangular tanks only.
- **Roof beams** — beams under the roof slab, **Parallel to X** or **Parallel
  to Y**, from one outer wall to the other (through the partitions they
  cross), equally spaced within each cell at no more than **Roof beam
  spacing** (a 6 m cell with 2.5 m takes two beams, every 2 m). Each is an
  elastic frame **Roof beam width** by **Roof beam depth** (the whole depth,
  from the top of the slab; it must stay above the liquid), on the roof's
  joints, its axis moved down to the beam's centroid by a rigid insertion
  offset, so slab and beam work as a T beam. The flange is in both the slab
  and the rectangle (as in the usual shell-and-frame model); the beam weighs
  only its stem below the slab, so DEAD and the flotation weight count it
  once, and with the earthquake its own inertia `Ci I / Ri` times that weight
  is in **EQ X IMPULSIVE** (and **EQ X INERTIA**). Their own group (**Roof
  beams**); Design → Concrete Tank Reinforcement designs shells only, so
  their forces are read from the frame diagrams. Rectangular tanks with a
  roof only.
- **Mesh size** — the longest side of a shell. The walls, the partitions, the
  liquid level, the top of the backfill and the ground water level always fall
  on element edges. The moments at the corners and
  where the walls meet the slabs depend on the mesh: compare two sizes before
  you trust them.

The model is on the centre lines: walls of different thickness meet without
offsets, and there are no haunches, tapered buttresses, openings or interior
columns.

# Circular tank
Choose **Circular** in **Shape**: one cell, a cylindrical wall of
**Diameter** (between the centre lines of the wall) with its centre at the
origin. The other fields are those of a rectangular tank (no cells, no
partitions). The wall is meshed in shells along the hoop, their number a
multiple of 8 with the arc of each at most the mesh size, so the axis 1 of a
wall shell is the hoop: its `F11` is the ring tension. The bottom and the roof
slab are an O-grid: a square in the middle and rings of shells out to the
wall. The joints of the wall are on the circle, so the modelled slab is the
polygon they make (about 0.6 % less than the circle with 32 shells around);
the volume and the weights on the last page are those of the circle.

The liquid, the soil, the ground water, the combinations and the flotation
check are the same as for a rectangular tank. Without the earthquake the
centre of the bottom slab is held in X and Y and the joint at `+R` on the X axis
in Y. Its earthquake is described below.

# Materials and loads
- **f'c** — gives the plate modulus `Ec = 4700 √f'c` MPa (ACI 318-19
  19.2.2.1, normalweight concrete); Poisson's ratio 0.2.
- **Concrete unit weight** — the self weight of the shells (`γc h` per area).
- **Liquid unit weight** — `γw`, 9.81 kN/m³ for water.
- **Subgrade modulus** — the bottom slab rests on vertical springs of this
  stiffness per area (Assign → Area → Area Springs). They work both ways, so the
  model stays linear and the combinations add up; the **Soil under the slab**
  tab of Design → Concrete Tank Reinforcement shows where they pull. Two joints of the slab are held horizontally, the least that keeps the
  tank from sliding and turning: the liquid and the weight give them no load.
  With the earthquake on, those two joints are free and the slab rests on
  horizontal springs too (X and Y), which take the base shear.
- **Allowable bearing qa** — when given, the subgrade modulus is Bowles'
  estimate `ks = 40 FS qa` (kN/m³ for `qa` in kPa: the ultimate pressure
  `FS qa` at 25 mm of settlement), with **Bearing safety factor** `FS` (3 by
  default), instead of the field above; the last page shows the value. An
  estimate for when the geotechnical report gives no modulus.
- **Compression-only springs** — the springs under the slab let go where it
  lifts (soil cannot pull). The model is then not linear: every combination
  becomes a Newton case of its own (**Comb: …**), and SOIL and GROUND WATER
  have no case alone (they push nothing down, so the slab would float off).
  A combination whose factored uplift exceeds its factored weight has no
  equilibrium on such springs and is left out, named in the notes (the tank
  floats under it). Not with the earthquake: its square-root combinations do
  not superpose.
- **Roof dead load** and **Roof live load** — per area of roof.

The cases, all at service level:

- **DEAD** — the self weight and the roof dead load.
- **WATER** (one cell) or **WATER C1**, **WATER C2**… (cells numbered along X
  first) — the hydrostatic pressure `γw (depth − z)` on the bottom slab and on
  every wall around the cell, pushing outwards. It is one joint pattern,
  **Water depth** (the depth below the liquid level at each joint), times
  `γw` (Define → Joint Patterns).
- **LIVE ROOF** — the roof live load.
- **SOIL** (with a backfill) — the earth pressure on the outer walls, pushing
  in: `K0 (σ'v + q)`, with `σ'v` from the soil unit weight above the ground
  water and the saturated one less 9.81 below it. A joint pattern, **Soil
  pressure**, holds the pressure at each joint.
- **GROUND WATER** (with a ground water level) — the water pressure
  `γw (hw − z)` on the outer walls (joint pattern **Ground water pressure**)
  and the uplift `γw (hw + t/2)` under the bottom slab.

SOIL and GROUND WATER are the load H of ACI 350-20 9.2.1. The fields of the
backfill are on the Materials and loads page: **Soil unit weight**,
**Saturated soil unit weight**, **Earth pressure coefficient K0** (at rest:
the walls of a tank do not yield) and **Surcharge** (on the ground around the
tank). The soil's weight on a buried roof is not modelled.

# Combinations
Those of ACI 350-20 9.2.1, with the tank full and empty (9.2.1(e)):
`1.4(D + F)` and `1.4D` (Eq. 9-1) and, when the roof has a live load,
`1.2(D + F) + 1.6Lr` and `1.2D + 1.6Lr` (Eq. 9-3 with no L and no W). Each has
its service combination, all factors 1 (`D + F (service)`, `D (service)`,
`D + F + Lr (service)`, `D + Lr (service)`): **Design → Concrete Tank
Reinforcement** sizes the bars for cracking with them (the durability factor
`Sd` of 9.2.6, through the equivalent procedure of R9.2.6) and for strength
with the factored ones.

With soil or ground water, also `1.2(D + F) + 1.6H`, `1.2D + 1.6H` (Eq. 9-2
with no L), `1.2(D + F) + 0.6H` (9.2.1(d): H reduces the effect of the
liquid), `0.9D + 1.2F + 1.6H` and `0.9D + 1.6H` (Eqs. 9-6 and 9-7 with no W
and no E), with `+ 0.5Lr` when the roof has a live load, and the service ones
`D + F + H (service)` and `D + H (service)`.

With several cells, the partial fillings too, since a full cell next to an
empty one bends the partition between them: each cell full alone, each cell
empty alone (the others full) and the two checkerboards (above 12 cells, the
checkerboards only). Each gets `D + F[C1] (service)` and `1.4(D + F[C1])`
(the cells full in brackets), with the `Lr` and `H` combinations of a full
tank when they apply.

# Flotation
With ground water, the last page gives the weight of the empty tank (the
concrete and the roof dead load) against the uplift on its outer plan, and
their ratio, against the **Flotation safety factor** of the Materials and
loads page (1.25 by default). ACI 350-20 asks only that a slab resist the
uplift or be relieved (21.6.1) and gives no factor against flotation: 1.25 is a
usual value in practice, not one of the code. When the ratio is lower, the page
says the empty tank floats: make the slabs heavier, extend the bottom slab
beyond the walls to carry soil, or relieve the uplift.

# Earthquake
Tick **Earthquake (ACI 350.3-20)** on the last page for the earthquake along
X and along Y of the tank; for a rectangular tank, each cell its own body of liquid (`L` and
`B` its inside length and width, half of each wall or partition around it
taken off, every cell full). Cells of different sizes each get their own
forces and pressures:

- **SDS**, **SD1** and **TL** — the design spectrum of the site (ASCE 7-16).
- **Risk category** — the importance factor `I` of Table 4.1.1a (I and II
  1.0, III 1.25, IV 1.5).
- **Structure** — the base of the walls, for `Ri` of Table 4.1.1b: anchored
  flexible base (3.25 on grade, 3.5 buried), fixed or hinged base (2.25,
  3.25) or unanchored (1.5, 2.25); `Rc = 1.0`. The tank is taken as buried
  when the liquid's surface is at or below the backfill; a partly buried tank
  takes the on-grade `Ri`, or with **Partially buried: interpolate Ri** the
  linear interpolation the footnote of Table 4.1.1b allows, by the part of the
  liquid depth below the ground (the code does not say by what; this one
  reaches the buried `Ri` exactly when the tank becomes buried).
- **Vertical acceleration ratio b** — at least 2/3 (4.1.4).
- **Horizontal subgrade modulus** — the springs under the slab along X and Y;
  0 takes the vertical one.
- **Flexible walls: period Ti of R9.2.4** — open rectangular tanks only: the
  period of a wall fixed at the base and free at the top, per metre of the
  wall across the earthquake, `mw = Hw tw γc / g`,
  `mi = (Wi/WL)(L/2) HL γL / g`, `h = (hw mw + hi mi)/(mw + mi)` with
  `hw = Hw/2`, `k = Ec/4 (tw/h)³` and `Ti = 2π √((mw + mi)/k)`; `Ci` comes
  from the spectrum at `Ti` (9.4.1). Without it, or with a roof (the wall is
  then not a cantilever), the walls are rigid: `Ci = SDS`, the conservative
  choice of R9.2.4.
- **Walls yield (active earth pressure)** — for the earth pressure of
  Chapter 8 below.

`Ct = Ci`. The cases:

- **EQ X IMPULSIVE** — on the walls across the earthquake of each cell, below
  the liquid's surface, half the impulsive force `Pi` (4.1.1, 9.2.1) with the
  linear distribution of R5.3.1 (joint pattern **EQ X impulsive pressure**);
  the inertia of every wall `Ci I ε / Ri` times its weight (ε of 9.6.1) and of
  the roof `Ci I / Ri` times its weight and roof dead load, all along +X. A
  partition between two full cells gets the push of both. Cells of different
  sizes have a pattern each (**EQ X impulsive pressure 2**…), and the walls'
  inertia takes the largest `Ci` and `ε` of the cells.
- **EQ X CONVECTIVE** — half the convective force `Pc` the same way (`Cc` of
  9.4.2 with the sloshing period `Tc` of 9.2.4).
- **EQ Y IMPULSIVE** and **EQ Y CONVECTIVE** — the same along Y.

The combinations: **EQ V**, the vertical acceleration `ü_v = Ct I b / Ri`, at
least `0.2 SDS` (4.1.4), times the liquid of every cell; **EQ X** and
**EQ Y**, the square root of the sum of the squares of the impulsive, the
convective and EQ V (5.3.2), a ± bound; and the strength combinations of
9.2.1 with E: `1.2(D + F) + 1.0EX` (Eq. 9-5 with no L and no S) and
`0.9D + 1.2F + 1.0EX` (Eq. 9-7), with `+ 1.6H` (and `+ 0.6H`) when there is
soil. 9.2.7 takes `Sd = 1` with E, so they have no service combination.

With backfill, the earthquake-induced earth pressure of Chapter 8 comes in
too (8.1 asks for it for a partially or fully buried tank). R8.1 gives, per
metre of wall, `Peq = (SDS/2.5) γ H² (I/Ri)` for a wall that does not yield
(R8.1b, the at-rest pressure 8.1 asks for unless the wall is shown to move)
and 3/8 of it for one that does (R8.1a); `H` is the backfill. Below the
ground water the soil takes its buoyant weight `γsat − γw` (weighted over
`H`) and the water adds `(SDS/2.5) γw hw² (I/Ri)`: with the water at grade
the two add up to R8.1c and d (`Khw γb = γsat`). The soil's resultant is at
0.6 `H` (a linear pressure, four times larger at the top than at the base) and
the water's at a third of `hw` (8.1). The cases, per direction:

- **EQ +X EARTH** — that pressure on the outer wall at the lower end of X,
  pushing in (+X), below the ground (joint pattern **EQ earth pressure**);
  **EQ -X EARTH** the same on the wall at the upper end (−X). One side at a
  time: the earthquake that pushes the soil against one wall pulls it away
  from the other.
- **EQ X INERTIA** — the walls' and the roof's own inertia alone, for the
  empty tank.

and the combinations **EQ +X** and **EQ -X** (the SRSS of the impulsive, the
convective, EQ V and the earth of that side, 4.1.2) take the place of EQ X,
with their 9.2.1 combinations; **EQ +X (empty)** and **EQ -X (empty)** (the
SRSS of the inertia and the earth) give `1.2D + 1.0E+X (empty) + 1.6H` and
`0.9D + 1.0E+X (empty) + 1.6H`, the empty tank of 9.2.1(e). The liquid and the
backfill never reduce each other (8.2). A circular tank takes the pressure
on the half of the wall facing the earthquake's push, `(4/π) p |cos θ|`, so it
adds up to `p` times the diameter.

The last page shows, per direction and for one cell (the longest along the
earthquake when the cells differ), `Ci`, `Tc`, `Cc`, `Pi`,
`Pc` and the base shear of the cell's liquid, walls and earth (4.1.2), `Ti`
when the walls are flexible, and `Peq` with the height of its resultant.

For a **circular tank** the forces are those of 9.3 with `D` the inside
diameter: `Wi`, `Wc`, the heights and `Tc` of 9.3.1 to 9.3.4, `ε` of 9.6.2 and
`Ct = SDS` (9.4.3). With a fixed or hinged base the period of the wall with
the liquid `Ti` comes from 9.3.4 (`Ec` from f'c, the wall thickness and
`Cw`), and `Ci` from the spectrum at `Ti` (9.4.1); the last page shows it. With
another base, or `D/HL` at most 0.667, `Ci = SDS` (rigid walls). The text of
9.3.4 prints `1.034 (HL/D)²` in `Cw`; the program takes `0.1034`, which gives
the curve of Fig. 9.3.4a on the same page. On the wall below the liquid's
surface the impulsive and the convective pressure are `(2 Piy / π r) cos θ`
(R5.3.3, `θ` from the earthquake's direction): out on the leading half, in on
the trailing one, so the wall takes all of `Pi` and of `Pc`, half on each half
(5.3.3; the commentary's `16 / 9π` for the convective pressure would give
only 89 % of `Pc`). The joint patterns hold the pressure at each joint, the
cosine included.

Not included: the sloshing wave height and freeboard (Chapter 7), the period
of covered rectangular walls (rigid) and a geotechnical report's own earth
pressures (8.3: enter them by hand, or edit the joint pattern).
