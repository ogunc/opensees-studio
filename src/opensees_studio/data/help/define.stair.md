---
title: Define → Create Stair
group: Define
summary: A steel stair, straight or with a U or L landing: stringers, treads, live load, combinations.
see_also: define.section_library, define.sign, define.building, define.load_combinations, design.steel_check
order: 943
---

Builds a steel stair into the open 3D frame model as one undoable step: two
stringers per flight with a tread between them at every step, the landing and
what holds it, a group per kind of member and section, the finishes, the live
load of the design code and its combinations. Flight 1 starts at the origin
and climbs along +X. The preview on the left follows every field. The project
switches to the **Stair** workspace, whose tab gathers the wizard, the cases,
Run, the steel check and the report.

The wizard needs a 3D frame model (ndm = 3, ndf = 6).

# Layout and steps
- **Stair layout** — *Straight*: one flight from floor to floor. *U (half turn)*:
  the first flight climbs half the risers (the larger half) to a landing, the
  second comes back beside it with a **well** between them; the landing spans
  both flights and is **Landing depth** deep. *L (quarter turn)*: the second
  flight turns 90° and climbs along +Y from a square landing as wide as the
  flights.
- **Floor to floor height**, **risers** and **tread depth (going)** — every
  riser is the height over the number of risers. A flight of r risers has r - 1
  treads; its last riser lands on the landing or the floor. The page shows
  2 × riser + tread, the usual check of a comfortable step (about 0.60 to
  0.65 m).
- **Flight width** — the distance between the two stringers.
- **Foot of the stair** — *Pinned*, *Fixed*, or *Sliding along the flight*
  (a stair seated on a slotted plate, free to move along its run). A pinned or
  sliding foot keeps the stringer from twisting about its own axis. The top of
  the last flight is always pinned to the floor above, in the same way.
- **Landing support** — four *posts* from the corners of the landing to the
  ground, with pinned bases, or *pinned to the building* at the two outer
  corners of the landing.

The treads are rigidly connected (welded) to the stringers; the landing is
framed by beams along its two edges and along every stringer line.

# Sections
One section for stringers, treads, landing beams and landing posts. The first
entry of each list creates a default AISC shape with the stair (C10×15.3
stringers, C4×5.4 treads, C8×11.5 landing beams, HSS 4×4×1/4 posts); the
others are the project's sections. **Section Library…** adds shapes without
leaving the wizard. The defaults are a starting point: run the analysis and
the steel check, then change the sections.

# Loads and design code
- **Design code** — the combinations of the dead load and the live load
  (ASCE 7-16 LRFD or ASD, RNC-07, NSCM), and the live load it starts with:
  - ASCE 7-22 Table 4.3-1: stairs and exit ways 100 psf (4.79 kPa); 40 psf
    (1.92 kPa) in one- and two-family dwellings.
  - RNC-07 Arto. 10, Table 1, and NSCM Table 7.1.1: escaleras 500 kg/m².
- **Finish dead load** — grating or checker plate, fixings and finishes per
  area of plan, added to the dead load case. The members' self weight is
  already in that case.
- **Live load** — per area of plan, in its own case `STAIR LIVE`. Change it for
  a heavier use.
- **Damping for walking vibration** — β of AISC Design Guide 11 (2nd ed.)
  4.3: 0.01 for a stair with no nonstructural components; 0.03 to 0.04 for one
  with a drywall soffit and treads, risers and guardrails on frictional
  interfaces (Davis and Avci, 2015, measured 0.038).

Both loads go on the stringers, half the flight's width to each, as a vertical
load per length of plan, and on the landing beams along the flights, each
carrying the strip of landing half way to its neighbours. The treads carry no
load as members: they tie the stringers.

The code also asks for local checks that are not part of the frame, listed in
the log after the stair is created:

- ASCE 7-22: each tread for 1.33 kN on 50 × 50 mm (4.15), not with the uniform
  load; the handrails for 0.89 kN in any direction or 0.73 kN/m along the rail
  (4.5.1), not together.
- RNC-07 Arto. 10 b): the handrails for 60 kg/m horizontal and 60 kg/m vertical
  together at their top (30 and 30 in a single-family house).
- NSCM Table 7.1.2: the handrails for 100 kg/m horizontal and 60 kg/m vertical
  at their top (100 and 30 in a single-family house).

# Walking vibration
A straight stair is checked against AISC Design Guide 11 (2nd ed.) 4.3, the
method for stairs that are linear in plan, and the result is in the log and on
the last page:
- the vertical and lateral natural frequencies of the flight as a simply
  supported beam, fn = (π/2)√(g·E·I/(W·L³)) (Eq. 4-7), with the two stringers
  (strong axis vertical, weak axis lateral), L the inclined length and W the
  self weight of every member plus the finish (no live load); the limits are
  5 Hz vertical and 2.5 Hz lateral;
- the peak vertical acceleration of a person descending (Eq. 4-8, a walker of
  168 lb), normal (limit 1.7 %g) and rapid (limit 3 %g, 4.5 %g where the
  occupants expect a perceptible stair), and three times the rapid value for a
  group (4.5 %g).

A U or L stair is not linear in plan: the log says to check it with a modal
analysis (DG11 chapter 7). Handrails and the earthquake on the stair are not
generated yet.
