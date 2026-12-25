---
title: File → New Model (Ctrl+N)
group: File
summary: Pick the units and a template: blank, grid, beam, truss, frame, warehouse or building.
see_also: file.new, file.new_2d_frame, define.grid_wizard, define.warehouse, define.building
order: 180
---

The way SAP2000 starts a model: the **units** first (the last ones you chose are
offered again), then a **template**. Double-click a template or press OK.

- **Blank** — an empty 3D model (ndm 3, ndf 6) with the Dead load case, the
  same as File → New Blank 3D Model.
- **Grid Only** — an empty 3D model, then the Grid Wizard to lay out the lines
  you will draw on.
- **Beam** — a continuous beam in a 2D frame model: the number of spans and
  their length; a pin at the left end and rollers on the other supports, with a
  grid line on each support.
- **2D Truss** — a 2D truss model (Ux, Uz per joint), then the Truss Wizard.
- **2D Frame** — a 2D frame model, then the Portal Frame Wizard and its grid
  (File → New 2D Frame).
- **3D Frame** — bays along X and Y, storeys, the two bay widths and the storey
  height: columns fixed at the base and beams both ways on every floor, on a
  grid with a line at every column and floor.
- **Warehouse** — a 3D model, then the Warehouse Wizard: portal frames,
  purlins, girts, bracing, roof loads and the combinations of a design code
  (Define → Create Warehouse).
- **Building** — a 3D model, then the Building Wizard: a multi-storey frame
  with its storeys, rigid diaphragms, floor loads, the earthquake and the
  combinations of a design code (Define → Create Building).
- **Soil Block** — a block of soil of brick elements (ndm 3, ndf 3): its
  lengths along X and Y, its depth (the top at Z = 0) and the elements each
  way. The base is fixed and the sides are on **rollers** (held normal to
  themselves, a soil column under its own weight) or **free**. The bricks are
  `stdBrick`, `bbarBrick` (nearly incompressible materials) or `SSPbrick`
  (one integration point, cheap). The soil is elastic (E 50 MPa, ν 0.3,
  ρ 1800 kg/m³, in the model's units); its weight is a body force on every
  brick, so it acts in every load case. Replace the material with a
  multi-yield soil of the material catalog (PressureIndependMultiYield,
  PressureDependMultiYield) when the soil must yield; the program runs those
  in their elastic stage. With **0 elements along Y** the block is a 2D
  plane-strain mesh of quads in the X-Z plane (ndm 2, ndf 2). The viewport
  draws a block of solids by its outer faces; a click on a face selects its
  brick, labelled `V`.

The Beam and 3D Frame members take a default elastic section, created with
them; assign the real ones with Assign → Frame → Section. Everything the
template creates is one undo step. A model with unsaved changes asks before it
is replaced.
