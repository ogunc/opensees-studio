---
title: Masonry → Simplified Check
group: Design
summary: Quick check of the masonry walls against the shear of each storey, with the simplified method of the NTC-Mampostería 2023 and the reduced coefficients of RNC-07.
see_also: define.masonry_walls, tools.draw_wall, define.seismic_loads
order: 827
---

The simplified method of the NTC-Mampostería 2023 (Mexico City), clause
12.3.2.4, checks a small masonry building without an analysis model: the shear
of each storey is shared among its walls in proportion to their **effective
area**, and each wall must resist its share. It is the method of the code for
Type II structures (clause 1.6.1: at most 250 m² and two storeys). The check
uses this method even when the project's masonry code is another one (MP-001,
for example), which still decides the confining columns and bond beams.

Press **F1** with the dialog open to read this page beside it: the help window
stays usable while the dialog is open.

# How it computes

- **Storeys.** The walls are grouped by their base level, one storey per base.
  The weight of each floor is its slab (dead load plus the live load with
  earthquake, the roof's on the top floor, times the floor area) plus half the
  walls under it and half the walls over it.
- **Earthquake.** By default the coefficient is the **reduced coefficient of
  the RNC-07 simplified method** (Art. 31, Tabla 3): c_R by zone (from a0),
  soil, height of the building and kind of piece (solid or hollow), times 1.5
  for Group A. It already holds the reductions for ductility and overstrength,
  so Q does not act on it. A building of exactly 4 m or 7 m takes the higher
  band, and the method stops at 12 m (Art. 30 a). Without rigid floors it is
  the last column of the table up to 3 m and a0 S above (Ec. 8). The forces
  follow Fi = c Wi hi ΣW / ΣWi hi (Ec. 11). The shear of a storey Vu is the
  load factor times the forces above it.
- **Walls.** A wall counts in X or Y by its direction (a skewed wall counts in
  both, by cos² and sin² of its angle). Its effective area is
  AE = FAE · AT with FAE = (1.33 L/H)² ≤ 1 (NTC-M 12.3.2.4.2 a, RNC-07 Ec. 7),
  so a wall taller than 1.33 times its length takes less shear. Its share is
  Vu · AE / ΣAE.
- **Strength.** VmR = FR (0.5 v'm AT + 0.3 P) ≤ 1.5 FR v'm AT (NTC-M
  12.4.3.2.1), with P the unfactored vertical load at mid-height, shared by
  length among the load-bearing walls of the storey. The horizontal
  reinforcement (VsR) counts only when you ask for it (below).
- **Ratio.** Share over strength for each wall; the ratio of a storey and
  direction is the largest of its walls.

# Horizontal reinforcement

Tick **Propose horizontal reinforcement where the masonry falls short** and
every wall whose VmR is less than its share gets bars in its mortar joints,
with the strength they add, VsR. MP-001 gives a confined wall no strength from
horizontal reinforcement (8.1, 8.5), so this follows the NTC-M 2023 too:

- **Strength.** VR = VmR + VsR, with VsR = 0.1 FR AT for solid pieces and
  0.05 FR AT for hollow ones (12.4.3.3.2 b and a, MPa times the area; the
  **Hollow pieces** box picks it). These are the general 6.5.3.4.1 with the
  low f'm of table 12.2.3.1.2, for which more steel than the minimum adds no
  strength: the proposal is the minimum.
- **Bars.** Corrugated bars or wires, continuous along the wall and anchored
  with 90° hooks inside the castillos (4.2.6.2); welded ladders
  ("escalerillas") are not accepted (6.5.3.1.2). Give their **yield stress
  fyh** (at most 600 MPa, 6.5.3.1.3) and **diameter** (3.5 mm to three
  quarters of the joint, 4.2.2.2), the **course height** (piece plus joint:
  200 mm for a 19 cm block) and the **joint thickness** hj.
- **Layout.** One or two bars per reinforced joint, every one to six courses
  and at most 450 mm (6.5.3.2.1), with ph fyh ≥ 0.3 MPa (6.5.3.3.1),
  ph = Ash / (sh t), and the steel of a joint at most 5 % of it,
  Ash ≤ 0.05 hj t (6.5.3.3.2). Of the layouts that meet it, the one with the
  least steel per metre of height, the widest spacing on a tie. Walls of
  another thickness get their own.

The **Walls** table shows VsR and the bars of each reinforced wall; its ratio
is with the bars. A wall still above 1 is named in the message at the bottom:
bars are not enough, and the wall must be thicker or longer, or the masonry
better. A bar the code does not accept is said there too, and no bars are
proposed.

# The data (left side)

- **v'm**: design shear strength of the masonry on the gross area, in MPa.
  0.2 MPa (about 2 kg/cm²) is the value of NTC-M table 12.2.3.2.2 for the
  usual pieces; use the value tested or given by your masonry code.
- **FR**: resistance factor for shear, 0.7 in NTC-M.
- **Masonry unit weight**: wall with its plaster, kN/m³ (a 15 cm concrete
  block wall of 231 kg/m² is about 15 kN/m³).
- **Floor dead load**: slab, finishes and ceiling, kPa, the same for every
  floor and the roof.
- **Floor live load with earthquake** and **Roof live load with earthquake**:
  the reduced live loads (RNC-07 Tabla 1: 80 kg/m² for housing, 40 kg/m² for a
  roof slab), kPa.
- **Floor areas**: one number per storey in m², lowest first, separated by
  `;`. Empty takes the plan rectangle of the walls.
- **Seismic load factor**: 1.0, as RNC-07 takes the earthquake (Art. 15,
  C4u); the NTC Criterios ask 1.1 for Type II structures.
- **Floors and roof are rigid slabs**: the method needs them (NTC-M
  12.3.2.4.2 a); unticking it uses the RNC-07 coefficients for a flexible
  diaphragm and marks the NTC method as not applicable.
- **Seismic code** and its parameters: a0 (the zone, 0.3 g in Managua), soil,
  group (A, B or C), and, for the static method only, Q or R and the period T.
- **Reduced coefficient of the simplified method**: on, c is the RNC-07
  Tabla 3 value; off, c comes from the static method of the code (as in
  Define → Seismic Loads).
- **Hollow pieces**: the column of Tabla 3 for hollow blocks (higher c).
- **Give the seismic coefficient c**: type c directly; the code is ignored.

# The result (right side)

- The line on top: the coefficient c and where it came from, the total weight
  W and the base shear c·W.
- **Storeys**: floor level, weight W, storey shear Vu, and the ratio in X and
  Y. A ratio above 1 means the walls of that storey and direction do not
  resist the shear.
- **Walls**: for each storey, direction and wall: length L, mean height H,
  FAE, effective area AE, vertical load P, its share of the shear Vu, its
  strength VmR, the strength of its horizontal reinforcement VsR, the ratio
  (red above 1) and the bars proposed.
- **Conditions**: those of clause 12.3.2.4.2 and of Type II: area, number of
  storeys, height, plan ratio, height over the smaller side, walls in each
  direction, perimeter walls on both sides, and the eccentricity of the
  effective areas. Those it can measure are **Met** or **Not met**; the rest
  (continuous walls, room sizes, stair or roof appendices, rigid slabs) say
  **Confirm**: check them on the drawings. When one is not met, the method
  does not apply and the structure needs the general method.

# The report

**Save Report…** writes the calculation memory in the language of the
interface, as **PDF**, **HTML** or **Markdown** (pick the type in the file
dialog). It holds the project's data (name, description, author, company,
date), the method, the data, the earthquake, the table per storey, the **plan
of every storey** with each wall coloured by its ratio (green up to 1, red
above, grey when it carries no load), the summary per storey and direction,
every wall, the proposed horizontal reinforcement (when asked for: each wall
with its bars, ph fyh, VmR, VsR and the ratio without and with them), the
conditions and the conclusion. The Markdown file saves each
plan as an SVG file beside it.

**OK** keeps the data in the project; no result depends on them, so saving
them never unlocks the model.
