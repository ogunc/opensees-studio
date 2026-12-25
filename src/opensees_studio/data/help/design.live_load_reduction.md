---
title: Design → Live Load Reduction
group: Design
summary: The live load factor of each beam and column from the floor area it supports (ASCE 7-22, NSCM, RNC-07, EN 1991-1-1).
see_also: design.steel_check, design.concrete_check, design.concrete_design, design.composite_beams, define.load_combinations
order: 355
---

The larger the floor a member supports, the less likely it is that all of it
carries its full live load at once. The codes let the member be designed for a
reduced one. Nothing is reduced until you open this page and press OK.

# What it changes
The analysis runs with the full live load. The design of each member then takes
the forces of the live cases ticked here times the member's own factor, in every
combination: Steel Frame Check, Auto Select, Concrete Frame Check, Concrete
Reinforcement Design and the strength of Composite Beams.

The full live load stays in the displacements and deflection checks, slabs, shell
walls, steel joists, reactions, base plates, footings and piles. RNC-07 Art. 10 and
NSCM 7.1 ask for the full live load in the foundations.

A case that analyses a whole combination at once (Direct Analysis Method, models
with tension-only braces) cannot be split, so its live load is not reduced: the page
names those cases.

# The live cases
Tick the static cases that are live load, one occupancy each. The page starts with
those whose names say so (LIVE, CV as you rename them, ROOF LIVE). A model with two
uses, offices and storage say, needs a case for each.

# The tributary area AT
It is followed down the structure as by hand, every beam simply supported:
- a floor panel gives each edge beam the area under its yield lines, or half the
  span when it is one-way,
- a loaded shell gives its area to the nearest beam, or to the nearest column in a
  flat slab,
- a beam hands its area to the columns, walls or girders it rests on,
- a column adds the floors above.

Loads typed straight on members or joints carry no area. A 2D model has none
either: type AT there.

# The factor
- **ASCE 7-22**: `0.25 + 4.57 / √(KLL AT)` (m²) when `KLL AT` reaches 37.16 m², at
  least 0.5, or 0.4 for a member of two or more floors. Above 4.79 kPa and in
  garages, only members of two or more floors and 20 % at most; assembly never.
  **Roof**: R1 of 4.8.2 for a flat roof, down to 0.58 kPa.
- **NSCM 7.1.6**: the same expression when AT passes 36 m², at least 0.5; not in
  roofs or garages. Above 500 kg/m², only columns, at least 0.8.
- **RNC-07**: residential `100 + 420/√A` and offices `180 + 420/√A` kg/m² when A
  passes 36 m² (Art. 10, Table 1). Other uses follow Art. 12: 0.86 % per m² of
  supported area when it passes 14 m², up to 60 % and up to `23.1 (1 + CM/CV)` %;
  type the dead load CM per area above, since zero gives the smallest reduction.
  Above 500 kg/m², only columns, 20 %. Assembly, garages and roofs are not reduced.
- **EN 1991-1-1**: `αA = 5/7 ψ0 + 10/A` for beams, at least 0.6 for assembly and
  shops. The storey factor αn of the columns may not act together with ψ0, so it is
  not applied: type a factor for the columns if your combinations allow it.

**KLL** is 4 for columns, 3 or 2 with one or two cantilevers leaving them, 2 for
beams, 1 for cantilevers and for edge beams between two cantilevers. A slab that
cantilevers without beams is not seen: type the KLL of its columns.

# Typing your own
AT, KLL and the factor of a row can be typed and show in bold. Empty the cell to go
back to the model's value. The report and the calculation memory print the table.
