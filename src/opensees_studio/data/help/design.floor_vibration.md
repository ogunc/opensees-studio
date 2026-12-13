---
title: Design → Floor Vibration
group: Design
summary: Walking vibration of a floor bay of beams or joists and girders, by AISC Design Guide 11 Chapter 4.
see_also: design.composite_beams, define.steel_deck, design.steel_check
order: 519
---

The check predicts whether people walking on a floor will make it vibrate
enough to annoy the occupants, by the method of AISC Design Guide 11 (2nd
edition), Chapter 4. It works from the framing and the expected day-to-day
loads, not from an analysis: no case needs to have run. OK saves the bays with
the project, Cancel leaves the project as it was.

# Bays
The list on the left holds the bays; **Add Bay** starts one with the framing of
the Design Guide's Example 4.1 in the project's units. Each bay has:

- **Slab**: a slab of Design → Composite Beams (Define → Steel Deck Slab adds
  one). The concrete above the deck counts fully composite and uncracked with
  the dynamic modulus 1.35 Ec; the deck's own concrete counts at half the width
  on the members its ribs run along (**Deck ribs run along the beams**, or else
  along the girders, as in Examples 4.1 and 4.2). The slab weighs
  `wc (tc + hr wr/pitch)` plus 2 psf of deck.
- **Beams**: a rolled AISC shape, or an **open-web joist** given by its chord
  area, **Ichords**, nominal depth **D**, the chord centroid to the top **yc**,
  its weight and its web (angles, Eq. 3-9a; round rod, Eq. 3-9b). A joist's
  inertia is reduced for shear and eccentricity (Eqs. 3-7, 3-8).
- **Girder**: an AISC shape, or blank when the beams sit on walls (only the
  beam panel mode then). **Joists on seats** use Cg = 1.6 and Eq. 3-11 for the
  girder (always for joists), with the **seat height** between steel and deck.
- **Occupancy**: the live load of Table 3-1 (paper office 11 psf, electronic
  office 7, residence 6, assembly and malls 0) and the limit of Table 4-1
  (0.5 %g, malls 1.5 %g). **Ceiling and mechanical** starts at 4 psf.
- **Damping ratio β**: the sum of Table 4-2 (structure 0.01, ceiling and
  ductwork 0.01, paper office 0.01, electronic office 0.005, full-height
  partitions 0.02 to 0.05).
- **Floor width** and **length**: how far the same framing repeats across the
  beams and across the girders; the panel widths are at most two thirds of them.
- **Free edge** (Cj = 1.0), **edge girder** (Bg = ⅔ Lj), **continuity** (×1.5
  for shear-connected or continuous beams, ×1.3 for joist bottom chord
  extensions, ×1.5 for a girder continuous over the column) and a girder that
  carries **one beam at mid-span** (Δg × 4/π).

# Check
For each bay: the beam (or joist) panel mode, the girder panel mode and the
combined mode, `fn = 0.18 √(g/(Δj + Δg))`, the effective weight W (Eq. 4-5,
with Δg reduced by Lg/Bj when the girder span is shorter than Bj), and
`ap/g = Po e^(-0.35 fn) / (β W)` with Po = 65 lb. A bay is **NG** when ap/g
exceeds the limit or fn is below 3 Hz (the Design Guide asks to avoid those, or
to check rhythmic excitation, Chapter 5). Above 9 Hz the floor is a
high-frequency floor (Chapter 6); the result carries a note.

The method reproduces the Design Guide's Examples 4.1 (hot-rolled framing,
ap/g 0.49 %g) and 4.2 (joists on a girder with seats, 0.50 %g) within 1 %. The
calculation memory prints every step of each bay, in English and Spanish.
