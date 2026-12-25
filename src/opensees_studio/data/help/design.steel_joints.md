---
title: Design → Steel Connections → Flange Plates, Gussets and HSS Joints
group: Design
summary: Flange-plated moment connections, non-seismic gussets and welded HSS truss joints.
see_also: design.joint_connections, design.moment_connections, design.gussets, design.steel_check
order: 372
---
Checks three common connections of ordinary steel structures (no AISC 341
requirements) with AISC 360-22 Chapters J and K, for LRFD or ASD as Design →
Design Basis says.

# The dialog
Pick the **type** and its members and press **Suggest sizes**: the form fills
with a common detail that fits them (it is a starting point, not a design).
Adjust it and press **Add**; select a row and press **Update selected** to
change it. **Check** runs every joint of the table over the design load sets
(the ones of Design → Steel Frame Check) and shows each limit state with the
load set that governs it. OK keeps the joints in the project, and they go to the
report and to the calculation memory. Members selected in the model are already
picked when the dialog opens. Lengths and stresses are in the project's units.

The members must have AISC shapes; Fy and Fu are those of the steel frame check
(the member's grade, else the project's). The forces of a load set act together,
with their signs, and are read at the joint, not at the face of the support.
The ratio of a joint is its largest strength ratio; a dimension out of its
range (minimum fillet, applicability limits) makes it **NG** by itself.

# Flange plates
Two plates, bolted or welded to the beam flanges and welded to the **column
flange**, take the moment and the axial force; a single web plate takes the
shear, without eccentricity:

`Puf = |M| / dm + |N| / 2`

with `dm = d` for the bolts or welds on the beam and `d + tp` for the plates and
the column. Each plate is checked in tension and in compression.

- **Beam**: rupture of the flange at the holes (F13.1), block shear of the flange.
- **Plates**: bolts with bearing and tearout bolt by bolt (J3.7, J3.11),
  yielding, rupture and block shear (J4), buckling with K = 0.65 (J4.4), fillets
  (J2.4, 1.5 for the transverse ones), or full penetration to the column with
  the fillet at 0. A plate narrower than the flange also has a weld across its end.
- **Web plate**: bolts, shear, block shear, weld and column flange rupture.
- **Column**: flange bending J10.1, web yielding J10.2, crippling J10.3, web
  buckling J10.5 with a beam on the other side, panel zone J10.6 with the moment
  both beams leave in the column. A **continuity plate** thickness adds its
  yielding to the first four.

Beams that frame into the column web are not checked.

# Gussets
The brace may be bolted (angle, double angle, tee, channel) or welded (those, or
a HSS slotted onto the plate, parallel to its depth). Checks: bolts or welds,
block shear, the **net section of the brace** with the shear lag factor U of
Table D3.1, and the gusset at the **Whitmore section** in tension and in
compression (K = 0.65 over the free length you give).

- **Beam and column**: the forces of the two edges come from the **uniform force
  method** (AISC Manual Part 13, Design Guide 29). β is the middle of the weld on
  the column; if the middle of the weld on the beam is not at the α that
  balances it, the difference becomes a moment on the beam.
- **One member**: a chevron or a truss node, with one or two braces. The weld
  takes the sum of their components and the moment of the shear about it.

Each edge is checked in shear, in normal force with the moment, in their
interaction, and its weld for the larger of the peak and 1.25 times the average
force. Behind it, the web of an I-shape is checked for yielding and crippling
(J10.2, J10.3). The bending of a column **web** under a gusset welded to it and
the connection of the beam to the column (which also carries Hc and Vb) are not
checked: a note says so. For special concentrically braced frames use
**Gussets (AISC 341-22)**.

# HSS joints
The welded joint of a truss: the branches are found at the joint, and must be
HSS of the chord's kind (round, or square and rectangular) in one plane. For
each load set the force of every branch is split as Section K3 says: the part
that balances with the other branches of its side is a **K**-connection (all of
it within 20 %), what goes through the chord to the other side is a **cross**-
connection, and the rest is **T or Y**. The ratios of the three add up.

- **Round**: chord plastification and punching (Table K3.1).
- **Rectangular**: Table K3.2 for gapped and overlapped K; for T, Y and cross,
  the Chapter J limit states of the Commentary to Chapter K: wall plastification,
  punching, side walls, and the uneven load of the branch.
- **Qf** for the chord stress (K1.3) and half the strength near an open end of
  the chord (K1.4); tick the cap plate if it has one.
- The **limits of applicability** of Tables K3.1A and K3.2A.
- **Welds** by their effective length (K5) when you give a fillet leg; 0 means
  welds that develop the branch walls.

**e** is the eccentricity of the branch centrelines from the chord's, positive
away from the branches: it sets the gap or the overlap. The analysis model keeps
the lines crossing at the joint; within the limits of the tables the
specification lets the connection ignore the moment `e` makes, but the chord as
a member must take it.

Branch moments (K4, Vierendeel trusses), branches out of one plane and round
branches on a rectangular chord are not covered.

# Checked against
AISC Design Examples v16 II.B-1, II.B-2, D.4 and D.5; Design Guide 29 Example
5.1; Design Guide 24 Examples 8.1 to 8.5. They are in Help → Verify Calculations.
