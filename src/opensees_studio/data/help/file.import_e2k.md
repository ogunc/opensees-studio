---
title: File → Import → ETABS Text (.e2k)
group: File
summary: A building saved as ETABS text, with its storeys, frames, diaphragms, loads, cases and combinations, as a new project.
see_also: file.import_s2k, define.storeys, file.open
order: 295
---

Reads an ETABS text file (`.e2k`) and makes it the **current project**. It
replaces what is open, so unsaved changes are asked about first, and the new
project has no file until you save it. ETABS is a trademark of Computers and
Structures, Inc.; this reader was written from the text format alone, without
CSI software or files it saved, and is not endorsed by CSI.

# How the file is read
An `.e2k` file draws the building in plan and places it on storeys: a point is
an (X, Y) position, a line joins two points, and an assignment puts a copy of a
point or line on a named storey. The import makes:

- a **joint** for every point on every storey where something uses it, named
  `point@storey` (the base is the storey with `ELEV`);
- a **frame** for every line assigned to a storey, named `line@storey`. A column
  or brace runs from the storey below (as many storeys down as its last number
  says) to its storey; a beam has both ends on the storey.

Those joints and frames then go through the same translation as
File → Import → SAP2000 Text, so units, materials, section shapes, local-axis
angles, end releases, loads, cases and combinations behave exactly as there.

# What comes across
- **Units** (`UNITS "KIP" "IN" "F"`): the project gets the nearest unit system
  and every value is scaled to it.
- **Storeys** with their elevations, as the project's storeys, and the **grid
  lines**.
- **Materials** (E, Poisson's ratio, weight, thermal coefficient, Fy, Fu) and
  **frame sections** by shape (I/wide flange, channel, angle, tube, pipe,
  rectangle, circle) or by their property values.
- **Restraints** and **rigid diaphragms**: the points of a storey that share a
  `DIAPH` assignment become one rigid diaphragm.
- **Load patterns**, **point forces**, **uniform, trapezoidal and point frame
  loads** (gravity, global or local directions), **linear static load cases**
  and **linear-add combinations**.

# What does not
Floors and walls (`AREA` objects) and their loads, springs, links, modal and
spectrum cases and design settings are counted in the log as not imported. Add
the floor loads with Assign → Area → Floor Load to Frames, or model the slab with shells.
