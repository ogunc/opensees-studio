---
title: Define → Slab with Openings
group: Define
summary: A horizontal slab of any outline, with openings and zones of another thickness, meshed around its columns, beams and walls.
see_also: define.create_shell, analyze.auto_mesh, assign.surface_load, design.slabs, define.ribbed_slab, define.section_library
order: 892
---

Builds a horizontal slab of shells from its outline in plan. The outline may be
L-shaped, skew or curved, and it may have openings (stairs, shafts, ducts) and
zones with another shell section (a drop panel, a thicker band).

# Three ways to start
- **Joints selected** (one level): the outline goes around them. The joints of a
  selection have no order, so a slab with an inner corner needs that corner
  added in the table.
- **Shells selected**: the outline, the openings and the zones are read back from
  the mesh. Change them and the new mesh **replaces** the selected shells; this
  is how an opening is cut in a slab that is already there.
- **Nothing selected**: a 6 × 6 m square to edit.

# Slab
- **Elevation**, **shell section** and **maximum cell size**.
- **Formulation**: ShellMITC4, ShellDKGQ (thin slabs) or ShellNLDKGQ. The few
  triangles a skew or curved edge needs are the triangle of the same family.
- **Support new joints between two supported joints of an edge**: a new joint on
  a straight edge between two supported joints takes the restraints both have.
  Leave it off when the slab rests on separate supports.
- **Ribs (local axis 1) from X**: the direction the shells' local axis 1 follows.
  It matters for a section stiffer one way (a ribbed slab, a steel deck), whose
  ribs run along it; each shell starts at its corner that comes closest.
- **Group**: a new slab gets a group with this name, so its loads are assigned
  with Select → By Group.

# Outline
The corners in order, either way round. **Insert Corner** adds one in the middle
of the edge after the current row; then type where it goes.

# Openings and zones
**Add Opening** adds one in the middle of the slab. For each row:

- **Part**: an opening, or the shell section the zone has.
- **Shape**: a rectangle parallel to X and Y, a circle, or a polygon.
- **X, Y** is the centre; **side X or diameter** and **side Y** the size. A
  polygon takes its corners in the last column instead: `0, 0; 2, 0; 1, 2`.

An opening that reaches the edge is a notch of the outline, and two openings that
touch are one. Where two zones overlap, the lower row wins.

**Add Heads** puts a square zone of the section beside it at every column that ends
at the slab: the solid heads of a waffle slab, or drop panels. A head at the edge
stops there. Pressing it again with another side replaces them.

# The mesh
The drawing shows it as you type; the red points are the joints of the model it
uses.

- Every **joint** at the slab's elevation that something uses (a column, the end
  of a beam, a support, a load) is a joint of the mesh.
- The cells follow the **beams** in the plane of the slab, and Run divides those
  beams at the new joints (Analyze → Auto-mesh Frames Before Run).
- The edges of **walls** and of other slabs keep their joints, so mesh a wall
  first, or give it a cell size with Assign → Frame → Auto Mesh…
- A slab with straight corners is made of rectangles only.

When the slab replaces shells, their surface loads, groups and area springs go to
the new shells above them, joints that nothing uses any more are deleted, and a
diaphragm that listed them lists the new ones. Edge springs of the replaced
shells should be checked. It is one undo step.

# Openings in the design
Design → Slabs integrates the moments of the shells, so a strip that crosses an
opening only counts the slab there is (ACI 318-19 8.5.4.1 allows openings of any
size when the analysis shows the strength and the deflections).
