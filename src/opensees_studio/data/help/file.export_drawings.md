---
title: File → Export → Drawings (DXF / PDF)
group: File
summary: The structural drawing sheets as DXF (AutoCAD 2013) and PDF, with the title block of File → Project Information.
see_also: design.bar_schedule, file.project_info, file.export_report, file.calc_memory
order: 315
---

Writes each chosen sheet as `<sheet>.dxf` and `<sheet>.pdf` in the folder you
pick (by default `<project>_drawings` next to the project file). The sheets
follow the U.S. National CAD Standard numbering and layers (`S-GRID`,
`S-BEAM`, `S-ANNO-TEXT`…), ISO A sizes landscape with the frame 20 mm from the
left edge and 10 mm from the others, and the title block on the right. The text
on the sheets is in the language you pick here, English or Spanish.

# Sheets
- **S-001, general notes and symbols**: project data, design codes, loads,
  materials, welding, foundations, paint and erection, and the symbols used on
  the sheets. The code editions are those of the program's checks (AISC 360-22,
  AISC 341-22 when a seismic system is set, AISI S100-16 for cold-formed
  members, ACI 318-19 for concrete and footings, AASHTO LRFD 9th ed. for a
  bridge, AWWA D100-21 for a tank). Materials are those the members use, with
  their `Fy` or `f'c`; anchors, soil bearing and cover come from the base
  plates and footings you designed.

- **S-101, S-102…, framing plans**: one per storey (Define → Storeys) or,
  without storeys, one per Z grid line above the base. The members at that
  level, the roof members sloping less than about 27° between the level below
  and this one (rafters, roof braces) and the purlins on them, as single lines
  with their designation (the section's name); a square at each column that
  reaches the level; the X and Y grid lines with their bubbles and dimension
  chains. Wall braces and girts are in the elevations. The grid and the axes
  are those of the first Cartesian coordinate system with X and Y lines.
- **S-201, S-202…, grid line elevations**: one per X or Y grid line that has members
  on it (those whose joints are within 50 mm of the line, as View → Grid Line
  View shows them); a 2D model has one, its X-Z plane. Levels (the storeys, or
  the Z grid lines) with their elevation in metres, supports (hatched fixed,
  triangle pinned), the grid lines across and the dimension chains.
- **S-601, member schedule**: per designation and grade (the material's
  name), the number of elements, the total length and the weight from the
  section's unit weight (without connections or paint). A member without a
  material reads TO BE DEFINED in the grade.

Each plan and elevation is one view at the largest ISO scale (1:20 … 1:2000)
that fits the sheet; dimensions are in millimetres and levels in metres.
Collinear pieces of one member are drawn and labelled once, and three or more
parallel members of one designation and span get one label marked typical
A label that has no room is left out and counted under the view
title; the export lists those sheets too, and the schedule names every
designation.

When footings were designed (Design → Footings, Design → Combined Footings):

- **S-100, foundation plan**: every footing's outline and pedestals with
  its mark, on the grid of the plans. Equal isolated footings (same size,
  pedestal, reinforcement, concrete, steel and level) share a mark `Z-1`,
  `Z-2`…; each combined footing is `ZC-1`, `ZC-2`…. Concrete beams with
  designed bars that lie level with the footings, between two of them, are
  the tie beams: drawn from footing edge to edge with their names (their bars
  are on the beam sheets).
- **S-501, S-502…, footing details**: two footing types per sheet, each as
  its plan (both layers of bars and the cut A-A) and its section A-A (bars,
  pedestal, ground line, the anchor rods of a base plate designed at that
  support) at 1:10, 1:20, 1:50 or 1:100, with the bar call-outs (`Ø16 @ 200 ALONG
  X BOT.`, `#5` in a US project), the cover and the levels of the top and the
  bottom of the footing. The anchor rods' projection above the concrete is not
  in the model and reads TO BE DEFINED.
- **S-602, footing schedule**: mark, count, L x B x h, pedestal, bottom and top
  bars, f'c, fy, bottom level and the allowable soil pressure of the design.

When base plates (Design → Base Plates) or shear tabs (Design → Connections)
were designed, detail sheets follow the footing details, four details each:

- **Base plate PB-k**: plan (plate `N` along the column depth by `B`, the
  column's outline when it is an AISC I-shape or HSS, the rods in the rows the
  check uses) and section (plate, column, rods with their embedment), with
  `PL tp x B x N` and the rods' count, diameter, grade and embedment. The
  plate-to-column weld, the grout, the plate holes and the rods' projection are
  not designed in the program and read TO BE DEFINED.
- **Shear connection PC-k**: elevation of the tab on the support face with
  its bolts (standard holes, as the check assumes), the dimensions `Lev`, `s`,
  `a`, `Leh` and the AWS A2.4 fillet weld symbol on both sides with its size
  and electrode. The joint type (snug-tight or pretensioned) reads TO BE DEFINED.

Equal designs share a mark; the details list where each one goes (joints `N`,
beam ends `B (i)` / `B (j)`).

When Design → Concrete Reinforcement Design saved bars (rectangular RC beams
and columns of a 3D model):

- **S-301, S-302…, concrete beams**: four beam types per sheet (A1 or A2; Automatic picks the one that fits). A
  beam type is a run of designed beams along one grid line at one level whose
  spans share their joints; equal runs (same spans, section, bars and stirrups)
  share a mark `V-1`, `V-2`… and the sheet lists every line and level where
  each goes. Each type is an elevation at 1:50 (1:100, 1:200 if it does not
  fit): the column stubs and grid bubbles, the continuous bars of each face
  (the fewest of its three zones) hooked at 90° into the end columns and lapped
  where they are longer than a commercial bar, the added bars of each zone (over
  a support, one piece to L/4 + max(d, 12 db) of each span; in the middle from
  L/4 − that to 3L/4 + that, ACI 318-19 9.7.3.3), each with its count, size,
  mark and cut length, every stirrup (the first at 50 mm from the face, closer over
  2 h from each face) with the counts, the axis-to-axis spans, and the sections
  A-A (end zone) and B-B (middle) of the first span at twice the scale.
- **S-401, S-402…, column schedule**: eight column types per sheet, each as
  its section with bars, hoop and crossties (a leg on every bar the design's
  legs need, and on enough bars that every corner and alternate bar is
  supported and none is more than 150 mm clear from a supported one, 25.7.2.3),
  with the bars, the ties (the confined ends lo of a special moment frame), the
  grid intersections, the levels and the clear height. Equal designs (section,
  bars and ties) share a mark `C-1`, `C-2`…

Both carry a notes column: f'c and fy, the special frame's hook and splice
rules, and a table of development and splice lengths per bar size: ld of the
simplified expressions of 25.4.2.3 (clear spacing and cover at least db,
minimum stirrups; top bars ψt = 1.3), ldh of a standard 90° hook by 25.4.3.1
(ψr = 1.6; with ACI 318-25 its own expression, ψcc = ψr = 1.0) or 18.8.5.1 in a special frame, and class B lap splices of 1.3 ld,
rounded up to 50 mm. Check the conditions on site; the slab and the joints'
details are not drawn.

When there are designed beams, columns or footings:

- **S-603, S-604… Bar bending schedule**: the bar bending schedule of
  Design → Bar Bending Schedule, 27 marks per sheet (each fits on an A3): member, mark,
  size, sketch of the shape with its out-to-out dimensions, number of bars, cut
  length, mass and place. The marks are those of the beam, column and footing
  sheets.
- **Reinforcing steel summary**, the last one: length and mass per bar size
  and the commercial bars to order.

# TO BE DEFINED
A value the model or a calculation does not give is never invented: it reads
**TO BE DEFINED** on the sheet (the seismic and wind codes and parameters, the
live load, bolts, electrodes, paint…) and the export lists them all at the end.
Fill them in your CAD program, or give the data in the program where it can
hold it.

# Title block
From **File → Project Information**: company, project, client, location, the
last three revisions, designed and drawn (the author), checked, date. A field
without data shows `-`. The sheets carry no seal or signature: they are working
documents that the responsible engineer reviews.

# Options
- **Language**: that of the texts of the sheets, English or Spanish. It opens in the
  language of the interface. What you typed (names, codes, descriptions) stays as it is.
- **Sheets**: the list has S-001 and every plan, elevation and schedule the
  model gives; untick those you do not want.
- **Sheet size**: Automatic (the default), A1, A2 or A3. Automatic puts each
  sheet on the smallest size it fits on, trying A3, then A2, then A1, so the
  notes and the plans can be A3 while the concrete beam sheets go to A2 or A1.
  With a fixed size, a sheet that does not fit stops the export: choose a
  larger size or Automatic.
- **Also PDF**: needs PyMuPDF (installed with the desktop application). The PDF
  is full size, black and white, with the pen widths of each layer.
