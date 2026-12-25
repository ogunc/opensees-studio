---
title: Design → Mat Foundations (ACI 318)
group: Design
summary: A mat of shells on soil springs: pressures, settlement, bars of each strip, shear and punching.
see_also: assign.area_springs, design.footings, design.slabs, design.pile_caps
order: 434
---

A mat is the **flat shells on area springs** at one elevation. Draw it with
four-node shells, give it its soil with **Assign → Area Springs** (the subgrade
modulus, force per volume; **compression only** lets the mat lift off), run the
cases, and open this window. Each elevation is one mat of the list.

The load sets are those of **Design → Footings**: the **service** ones check the
soil and the **strength** ones the concrete.

# Mat and soil
Thickness, materials, clear covers, one bar diameter for each face, the gross
**allowable pressure qa**, and an allowable settlement if you have one. Give the
thickness of the shells: the window says so when they differ.

**Keep the size effect λs**: ACI 318-19 13.2.6.2 lets a mat leave λs out of the
shear strengths. ACI 318-25 keeps that only for members rigid enough to spread
the load. Ticked is the safe choice.

# Strips and columns
**Generate from Column Grid** takes the joints of the mat with a column or a load
of their own. It lays a column strip on each line, a quarter of the shorter span
to each side and out to the edge past the outer lines, and a middle strip
between two of them. Edit either table: a strip runs from its start to its end,
left and right being seen from the start. Type the footprint of each column or
pedestal.

# What is checked
- **Soil**: `q = k u` at every joint against `qa`, the share of the mat **in
  contact**, the largest **settlement** and the total reaction. Linear springs that
  pull are pointed out: make them compression only.
- **Strip reinforcement** (13.3.4.1, Chapter 8): the shell moments across the
  strip, up to the faces of the columns that stand on it (13.2.7.1). **Bottom**
  bars take the sagging moment under the columns, **top** bars the hogging one
  between them. Each face has at least 8.6.1.1, at 2h or 450 mm at most.
- **One-way shear** at `d` from the columns (13.2.7.2), across each column line
  with half of the middle strips beside it, against 22.5.5.1 (c) with the lighter
  face's bars.
- **Two-way shear** at `d/2` from each column (22.6). The force is the column's
  less the soil pressure inside the section, which itself loses 1.2 times the
  weight of the concrete. Near an edge or a corner the section may open to three
  or two sides, whichever is shorter, and the moment is taken about its centroid
  (8.4.4.2).

**Needed Thickness** finds the thinnest mat whose concrete passes with the forces
in memory, in steps of 50 mm. The forces change with the stiffness, so give the
shells that thickness and run again.

# Compression-only soil
Adding up cases is exact only while the mat stays in contact. When part of it
lifts off, a note asks to run the combination as one nonlinear static case (one
case with every pattern and its factor).

# Not computed
Walls standing on the mat for punching (their effect on the strips is counted),
shear reinforcement, crack widths, strips over a mat of three-node shells, the
settlement of the ground beyond its springs, and sliding.
