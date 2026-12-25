---
title: Define → Wind on Roof and Cladding
group: Define
summary: Roof uplift and wind on purlins, girts, sheets or shells of any 3D model, RNC-07 or ASCE 7-16.
see_also: define.wind_loads, define.warehouse, define.load_combinations, design.steel_check
order: 2176
---

Puts the wind on the members the roof and the walls hang from (purlins, girts,
rafters, columns), or on the shells that are the envelope themselves, in a 3D
model that may come from anywhere: drawn by hand, imported from ETABS or IFC,
or made by another wizard. It writes one load pattern with a linear static case
per line of the table, as one undo step; a pattern of that name already in the
model gets its loads replaced, so its cases and combinations keep working.

Define → Wind Loads gives the storey forces of a building and no uplift; this
command gives the uplift, and the pressure on each member of the envelope.

# Values
- **Elements** — the selection of the viewport, every element, or a group. Of
  those, only the ones on the roof or on a wall are loaded.
- **Wind for**
  - **Main system, with the uplift of the roof** — the pressures the frames are
    designed for, one case per direction: `WIND +X`, `WIND -X`, `WIND +Y`,
    `WIND -Y`. ASCE 7-16 gives two per direction, `A` and `B` (internal pressure
    pushing out and in; the least and the greatest roof coefficient).
  - **Components and cladding** — the peaks over a small area that purlins,
    girts, sheets and their fasteners feel: `WIND CC SUCTION` and
    `WIND CC PUSH`, each the worst of every wind direction at once. Use them to
    design those members, not the frames.
- **Load the roof** — untick it to load the walls only.
- **Walls** — on their members or shells, as the storey forces of Define →
  Wind Loads in the same case (a building whose facade is not modelled), or not
  loaded.
- **Code** and its values — the ones of Define → Wind Loads.
- **Openings** — closed, or the wall with the large openings, which sets the
  internal pressure.
- **Effective area** — components and cladding only: the area the coefficients
  are read for. 0 takes each element's own (its length times the strip it
  carries; for ASCE 7 the strip is not less than a third of the span). When a
  purlin is modelled in several pieces, type the area of the whole purlin: a
  piece alone would give a smaller area and a larger pressure.

# How it is computed
- **The envelope** is read from the model: the plan is the box around the
  joints, the height starts at the lowest joint, and the roof is fitted to the
  chosen members that are not on a wall. It may be flat, single-pitched or
  gable, with the ridge along X or Y; anything else is refused. The first line
  under the table says what was found: check it.
- **Who carries it**: on each surface the family of parallel members with the
  closest lines, so the purlins and not the rafters, the girts and not the
  columns. Each takes the strip half way to its neighbours, and up to the edge
  of the roof or wall when it has none. The rest is left out and counted under
  the table.
- **The load** is the mean pressure over the strip, normal to the surface,
  split along the member where the zone changes. A shell takes the pressure at
  its centre, normal to its face.
- **Main system**: RNC-07 Table 8 and Arto. 55; ASCE 7-16 Figure 27.3-1 with
  G and the (GCpi) of Table 26.13-1. They are the ones of the Warehouse Wizard,
  and give the same loads on the same building.
- **Components and cladding, RNC-07**: Arto. 58, Table 16 (under 20 m), by the
  tributary area: zone 1 the walls, zones 2 and 3 a roof up to 30° (3 is the
  strip b/10 along the edge), zones 4 and 5 a steeper one; internal pressure
  ±0.025 for a closed building. Table 16 prints zone 4 as `1.4 + A/50 < -1.2`,
  which no area meets: it is read as `-1.4 + A/50`.
- **Components and cladding, ASCE 7-16**: 30.3, Figures 30.3-1, 30.3-2A to 2D
  (flat and gable, up to 45°), 30.3-5A and 5B (single-pitched, up to 30°), for a
  mean roof height up to 18.3 m, and not less than 0.77 kN/m² (30.2.2).

# Signs and combinations
A positive pressure pushes on the surface; a negative one pulls it outwards.
Fx, Fy and Fz are the total force of the case: a positive Fz lifts the roof.

A suction has no opposite, so Define → Load Combinations takes each of these
cases with one sign. A combination such as 0.9D + 1.0W is the one that
checks the uplift. Do not combine these cases with the `WIND X` and `WIND Y` of
Define → Wind Loads: both carry the wind on the walls. And generate the
combinations of the frames without the `WIND CC` cases.

# Not included
Hip, multispan, stepped and curved roofs, overhangs, parapets, open buildings,
buildings of 20 m and over (RNC-07) or over 18.3 m (ASCE 7) for components and
cladding, and the 0.77 kN/m² minimum of ASCE 7 27.1.5 for the main system.
