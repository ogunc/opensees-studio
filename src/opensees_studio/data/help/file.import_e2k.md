---
title: File → Import → ETABS Text (.e2k)
group: File
summary: A building saved as ETABS text, with its storeys, frames, walls, floor loads, diaphragms, mass source, cases and combinations, as a new project.
see_also: file.import_s2k, define.storeys, assign.floor_load, define.mass_source, file.open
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
  **frame sections** by shape (I/wide flange, channel, angle, double angle,
  tee, tube, pipe, rod, rectangle, circle) or by their property values. A
  section taken from a database (`SHAPE "W14X48" FILE "AISC15"`, HSS, L…) is
  looked up by its shape name in the AISC v16 table and keeps the published
  area, inertias and torsion constant. Channels, angles and tees given by their
  dimensions are built from their plates, and a cold-formed lipped channel
  (`Cold Formed C`) from its bent plate (AISI's linear method).
- **Points below their storey**: a point's third coordinate puts it that far
  below the storey it is placed on, so a column can stop or start between
  storeys.
- **Restraints** and **rigid diaphragms**: the points of a storey that share a
  `DIAPH` assignment, and every joint of a storey inside a floor that has one,
  become one rigid diaphragm. A floor with a property but no `DIAPH` still
  ties the joints of its storey inside it (those no other diaphragm holds and
  that are not below the storey) into the diaphragm `Floor plane`, one per
  storey: ETABS stiffens a deck, membrane or slab in its plane whether or not a
  diaphragm is assigned, and without it the periods come out far too long.
- **Walls** (`PANEL` areas of four points): each storey of a wall becomes a
  shell with the thickness and material of its wall property, which Run meshes
  into shells of at most 1 m, so the beams and columns along it connect. Its
  uniform loads (global X, Y, Z, gravity or local 3) come along.
- **Floors** (`FLOOR` areas) are not modelled as shells. Each floor finds the
  bays it covers that beams close on four sides and becomes their **floor
  loads** (Assign → Area → Floor Load to Frames, two-way): its uniform gravity
  loads and its load sets go into their load patterns, and the slab's own
  weight (thickness times the material's weight; for a filled deck, the
  concrete over and in its ribs plus the sheet's weight per area) into the load
  pattern `Slab self weight`, which joins every static case whose patterns carry self
  weight, scaled the same way. A bay counts as closed where its beams cross or
  where one ends on another's span, since Run joins them there. A floor not
  covered whole by framed bays loses the load of the rest, and the log says how
  many.
- **Floors on soil springs** (a `FLOOR` with `SPRINGPROP`, an
  `AREASPRING ... U3 k` property): a footing or a mat becomes a shell of its
  slab property that Run meshes, on a spring bed of that stiffness per area
  under it (compression only when `NONLINEAROPT3 "Compression Only"`), so the
  columns that stand on it and its loads reach the soil through it.
- **Names**: every joint, frame and shell keeps its ETABS label and storey as
  its name (`B12@Story1`), as ETABS tables list them.
- **Frame auto-mesh**: a frame ETABS does not mesh where others cross it
  (no `MESHATINTERSECTIONS "YES"`, as bracing rods usually are) has Run's
  auto-mesh off, so two rods of an X are not joined where they cross and do not
  vibrate as loose pieces. It keeps auto-mesh when a joint lies on its span and
  ETABS meshes it at joints, so what ends there stays connected.
- **Preset P-Delta**: the loads of ETABS's preset P-Delta (`PDELTA LOAD "Dead"
  FACTOR 1.2`) become the static case `P-Delta (ETABS preset)`, with P-Delta,
  and every modal case with `INITCOND "PRESET"` starts from it, so its periods
  are those of the structure under that load, as in ETABS. The response spectrum
  cases on such a modal case take the same stiffness for their forces, and so
  does every linear static case with `INITCOND "PRESET"`: it reports its own
  loads only, so the combinations still add them up.
- **Direct analysis**: when the steel design preferences use the direct
  analysis method, ETABS may compute its periods with the steel stiffness times
  0.8, and the log says so. To compare periods, set the modal case's
  **Stiffness factor** to 0.8 (Analyze → Analysis Cases); leave it at 1 for the
  design periods.
- **Load patterns**, **point forces**, **uniform, trapezoidal and point frame
  loads** (gravity, global or local directions), **linear static load cases**
  and **linear-add combinations**.
- **The mass source**: its load patterns and factors, plus the slab weight
  (once if it counts the elements' mass, plus each pattern's factor times its
  self weight multiplier). Frames and walls carry their own mass from their
  material either way.
- **Modal cases** (eigen, with their number of modes) and **response
  spectrum cases** in one direction, CQC or SRSS, on a tabulated spectrum
  function (its periods and values times the case's scale factor).

# Joints nothing is stiff in
ETABS drops a degree of freedom that nothing is stiff in; OpenSees cannot. So a
joint that only pinned members (bracing rods, ties, a beam released at both
ends) or trusses reach has its rotations held (it carries no moment there
anyway; one tied by a rigid diaphragm keeps its rotation about Z), and a joint
no element reaches (a support under a wall or a footing that was not imported)
is removed with its loads. The log counts both.

When no joint is held vertically (a model that stands on soil springs under its
footings keeps only supports in X and Y once those springs are left out), the
log says the model has no vertical support: add joint restraints or springs
before Run, or the results mean nothing.

Joints within 5 mm of each other become one, as ETABS joins them (a post drawn
a few millimetres off its beam would otherwise hang loose), and a member shorter
than that is dropped. The log counts both.

Imported static cases solve with UmfPack: BandGeneral takes minutes per case
on a building of thousands of joints. A seismic, wind or notional pattern that
ETABS fills with its automatic lateral loads arrives empty, and the log counts
it: define those loads here (Define → Seismic Loads, Define → Wind Loads)
before Run.

# What does not
Ramps and null areas, an unfilled deck's weight, line springs, other
cold-formed shapes, Section Designer, nonprismatic and auto select sections, shapes
that are not in the AISC table (CISC, Eurocode…), floors and walls with other
than the shapes above, code spectra (ASCE 7, Eurocode…: define them in
Define → Response Spectra and add the case by hand), Ritz modal cases, point springs,
links and design settings are counted in the log as not imported.

A file of ETABS tables (File → Export → Tables to Text, `TABLE:` lines) is not
a model: the import says so. Export the model with File → Export → ETABS .e2k
Text File.
