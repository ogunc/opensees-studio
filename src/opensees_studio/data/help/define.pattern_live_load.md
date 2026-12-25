---
title: Define → Pattern Live Load
group: Define
summary: The live load on alternate bays and on pairs of adjacent bays, enveloped in the combinations (ACI 318 6.4).
see_also: define.load_combinations, design.live_load_reduction, design.concrete_check, design.steel_check, design.slabs
order: 2178
---

The live load on every bay at once does not give the largest moments of a
continuous beam or slab. The positive moment of a span is largest with the live load
on it and on the alternate ones; the negative moment over a support, with the two
spans next to it loaded.

# What it makes
For each live case you tick:
- one load pattern and one static case per arrangement, named `PLL …`,
- an **Envelope** combination of the full live case and the arrangements,
- in the combinations, that envelope in the live case's place, with the same factor.

The design checks then try every arrangement and keep the worst. The full live load
stays in the envelope, so no demand is smaller than before. Run the analysis again
afterwards: the new cases have no results yet.

# The bays
At each level, the bays lie between the lines of columns, walls and supports, in the
two directions of the beams. Lines closer than a tenth of the widest bay count as
one. A cantilever past the last line is a bay too. The page shows how many it found.

- **Alternate**: the odd bays, then the even ones, in each direction.
- **Every two adjacent bays**: with three bays or more, pairs of loaded bays with
  one unloaded between them, so that each interior support has both sides loaded in
  one case.
- **Checkerboard**: with bays in both directions.

Each load goes with the bay of its middle. A load on a line between two bays, such
as a wall on a girder, takes the mean of both. A panel or a frame that reaches over
several bays is placed whole and the page says so: divide it at the supports.

# Options
- **Part of the live load on the loaded bays**: 1 for beams and one-way slabs.
  ACI 318 6.4.3.3 allows 0.75 for two-way slabs, and 6.4.3.2 needs no arrangement
  when the live load is at most 0.75 of the dead load.
- **Also in the combinations with wind or earthquake**: off by default. Those
  combinations keep the full live load on every bay.

# When something changes
The arrangements are copies. If you edit the live load, the geometry or the
combinations, open this page again and press OK: they are made anew. The steel,
concrete and slab checks say when they are out of date. With nothing ticked, OK takes
them all away.

# Limits
- Plans whose columns do not follow lines are divided by the lines of all the columns
  of the level.
- Every loaded level has the same arrangement at once; alternating the levels for the
  moments of the columns is not done.
- Direct Analysis cases, and models with tension-only braces, analyse each combination
  as a whole and keep the full live load.
- Deflections of slabs use the full live load.
- With several live cases ticked, every arrangement of one is combined with every
  arrangement of the other: the checks take longer.
