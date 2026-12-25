---
title: Design → Bar Bending Schedule
group: Design
summary: Every bar of the designed beams, columns and footings with its mark, shape, cut length and mass, and the bars to buy.
see_also: design.concrete_design, design.footings, file.export_drawings, display.material_quantities
order: 486
---

Lists the bars to cut and bend. It needs the bars that **Design → Concrete
Reinforcement Design** saved for the beams and columns (3D models), or the
footings of **Design → Footings** and **Combined Footings**; it runs no
analysis and changes no design.

# The two tables
- **Bending schedule**: one row per mark. `V1-2` is the second bar of beam
  `V-1`, `C3-1` the first of column `C-3`, `Z2-1` of footing `Z-2`; the beam,
  column and footing sheets of File → Export → Drawings carry the same marks.
  **Members** is how many beams, columns or footings of the type have the bar,
  **Per member** how many go in each (*varies* when they differ).
- **Steel by bar size**: pieces, length and mass per size, and the commercial
  bars to buy. The cutting plan takes the longest pieces first and puts each in
  the first bar with room for it; **Left over** is what remains of those bars.

# Dimensions and cut length
`A`, `B` and `C` are measured **out to out**, in millimetres, as the sketch
shows. The cut length follows the centre line of the bar, so it is less than
the sum of the dimensions. Bends and hooks are those of ACI 318:

- main bars (Table 25.3.1): inside bend 6 db up to φ25 (#8), 8 db up to φ36
  (#11), 10 db over it; a 90° hook has a straight extension of 12 db;
- stirrups, ties and crossties (Table 25.3.2): inside bend 4 db up to φ16 (#5)
  and 6 db over it; a 135° hook has 6 db, at least 75 mm.

Hooked dimensions that must fit in the concrete are rounded down to 10 mm, bars
with a free end up to 50 mm, and cut lengths up to 10 mm.

# Laps
**Commercial bar length** is 12 m (40 ft in a US project) until you change it;
OK saves it with the project, and the drawings and the report use it. Every lap
is class B.

- **Beams**: a run longer than the commercial bar is lapped at the middle of a
  span (top bars) or over a support (bottom bars). In a special moment frame the
  bottom laps go outside the joints and 2 h from the column faces, with stirrups
  at the smaller of d/4 and 100 mm along every lap (18.6.3.3); those stirrups
  are counted.
- **Columns**: one piece per storey, lapped over the floor, or in the middle of
  the clear height in a special moment frame (18.7.4.4). The first piece starts
  on the bottom mat of the footing with a 90° hook, and the last ends with one
  under the roof. Where the bar size changes, the larger bars cross the joint.
- The added bars over an inner support are one piece, from L/4 + max(d, 12 db)
  of one span to the same point of the other.
- Column ties go on through the beam-column joint, at 200 mm at most.

# What it leaves out
Walls, slabs, mats, pile caps and tanks; the cage of a pedestal that is not a
column of the model; the ties inside a footing; offset bends where a column
gets narrower; and the waste of the site. A column without a designed footing
starts at the base level, without the part inside the foundation. The notes
under the table say which of these apply.

**Export Spreadsheet…** writes both tables to an XLSX or ODS file. They are also
in File → Export → Results Workbook and in the report. Check the schedule against
the site conditions before ordering.
