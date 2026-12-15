---
title: Design → Steel Joists
group: Design
summary: Open-web steel joists (K, LH) and joist girders of the model checked against your SJI 100-2020 load tables.
see_also: design.floor_vibration, design.composite_beams, design.steel_check
order: 527
---

The members of the model that are **open-web steel joists** or **joist
girders** are checked against the Steel Joist Institute's tables (SJI
100-2020). The program ships no load table: they are SJI's. You import the
tables of your own copy once per project, and they are saved with it. OK saves
the catalog and the assignments, Cancel leaves the project as it was. The Steel
Frame Check leaves these members to this check.

# Catalog
**Import PDF…** reads the K and LH tables of *SJI 100-2020 Load Tables* (or a
manufacturer's catalog with the same grid: designations across the top, depth
and weight below, two lines per span, the total load and, in red, the load for
span/360). Give the pages of the tables, for example `2-5, 11-14, 36-44, 55-63`
in the 2020 edition (LRFD and ASD); a page that is not such a grid is named
and skipped. **Import CSV…** reads a table written by **Export CSV…** or by
hand: `designation,method,depth,weight,span,total,red`, one row per span, in
SJI units (in., lb/ft, ft, plf, plf). A designation imported again replaces the
old one of the same method. DLH tables and joist girder weight tables are not
read.

The same reader runs from a terminal:
`python -m opensees_studio.services.joist_catalog TABLES.pdf --pages 2-5 -o joists.csv`.

# Joists
**Add Selected Members** lists the members selected in the model; give each a
designation of the catalog (it is checked with the table of the project's
design method, LRFD or ASD, set in the Steel Frame Check), or a joist girder
designation `dGNnP` with `K` for a service load or `F` for a factored one,
such as `44G8N15.5K`.

# Check
A joist is simply supported: its demand is the uniform load that gives the
member's largest sagging moment, `w = 8 M / L²`, from the design load sets
(factored for LRFD), against the table's total load at its span, interpolated
between the tabulated spans (spans shorter than the table are capped at 825
plf LRFD, 550 plf ASD). The live load, `8 M / L²` of the live load cases, is
compared with the red load prorated to the limit (`× 360 / n`, SJI 100 5.10:
floors L/360; roofs L/360 under plaster, L/240 otherwise). The approximate
moment of inertia is `I = 26.767 W360 (L - 0.33)³ 10⁻⁶` in⁴; it leaves shear
out (add about 15 % to a deflection computed with it).

A joist girder carries `N - 1` equal loads at its panel points: its panel
load is `P = 8 M / (N L)` (`8 M N / ((N² - 1) L)` for an odd `N`), compared
with the `P` of its designation, and its live load deflection from the
analysis with span/n. Its moment of inertia is `0.027 N P L d` (`0.018` with a
factored P).

The calculation memory prints the joists after the composite beams.
