---
title: Design → Steel Connections → Moment Connections (End Plate, WUF-W)
group: Design
summary: AISC 358-22 bolted extended end plates (4E, 4ES, 8ES) and WUF-W connections.
see_also: design.connections, design.steel_check, design.joint_connections
order: 371
---
Checks the moment connections of a special or intermediate steel moment frame
that are not reduced beam sections: the **bolted extended end plates** of AISC
358-22 Chapter 6 (four bolts unstiffened 4E, four bolts stiffened 4ES, eight
bolts stiffened 8ES) and the **welded unreinforced flange-welded web**
connection (WUF-W) of Chapter 8.

# The list
Each connection joins one beam element to the column it frames into (they must
share a joint). Pick the type, the beam and the column, fill the form and press
**Add**; select a row and press **Update selected** to change it. A field left
at 0 takes its default. OK keeps the list in the project; **Check** runs the
checks without closing the dialog.

Beam and column must be AISC I-shapes (W, M, S, HP, or a built-up I of
Design → Built-Up Shapes); the member's shape override of the steel frame check
wins over the section's name. Fy, Fu and Ry are those of Design → Steel Frame
Check (the member's grade, else the project's).

# Forces (AISC 358-22 2.4)
- **Mpr** `= Cpr Ry Fy Zb` (Eq. 2.4-1); `Cpr = (Fy + Fu) / 2Fy ≤ 1.2` for an end
  plate, 1.4 for WUF-W.
- **Sh** — `min(d/2, 3bf)` for 4E (Eq. 6.7-1), `Lst + tp` for 4ES and 8ES with
  `Lst = hst / tan 30°` (Eq. 6.7-2, 6.6-1); 0 for WUF-W.
- **Vh** `= 2 Mpr / Lh + Vgravity` (Eq. 2.4-3), with `Lh` the beam less half
  the column depth at each end and `2 Sh`, and Vgravity the shear at the hinge
  under 1.2 DEAD + 0.5 LIVE + 0.2 SNOW of the static cases with results (the
  cases are found by name, as in the SMF joint check). Without them Vgravity is
  zero and the check says so. The connection's required shear Vu is Vh.
- **Mf** `= Mpr + Vh Sh` (Eq. 2.4-4).

# End plate (Section 6.7)
- Bolts: `db,req = √(2 Mf / (π φn Fnt Σh))` (Eq. 6.7-3, 6.7-4); A325 (Group 120)
  Fnt = 90 ksi, A490 (Group 150) 113 ksi; Fnv 54 / 68 ksi (68 / 84 with the
  threads excluded).
- End plate: `tp,req = √(1.11 Mf / (φd Fyp Yp))` (Eq. 6.7-5) with the yield line
  parameter Yp of Tables 6.2 to 6.4; for 4E the shear yielding and rupture of the
  extension (Eq. 6.7-7, 6.7-8) with bp not more than bf + 1 in.; for 4ES and 8ES
  the stiffener thickness and slenderness (Eq. 6.7-9, 6.7-10).
- Shear: the compression bolts in shear (Eq. 6.7-11) and the bearing and tearout
  of the end plate and the column flange (Eq. 6.7-12).
- Column side: the flange in flexure, `tcf ≥ √(1.11 Mf / (φd Fyc Yc))` (Eq.
  6.7-13, Tables 6.5 and 6.6), the web local yielding (Eq. 6.7-17, `Ct = 0.5` at
  the top of a column) and crippling (Eq. 6.7-19 to 6.7-21). When one fails,
  continuity plates are required: give their thickness **tcp** and the flange is
  checked as stiffened (continuity plates centred on the beam flange).
- Table 6.1: every dimension inside its tested range, the gage not wider than
  the beam flange and the plate not narrower; the clear span-to-depth ratio of
  6.3.1 (5) (7 for SMF, 5 for IMF, from the seismic system of Design → Design
  Basis).

φd = 1.00 and φn = 0.90 (2.4.1); the column crippling takes φ = 0.75. The
default end plate is A572 Gr. 50 (Fy 50, Fu 65 ksi). The column's kdes is not
in the shape table: it is taken as `tf + 1.2 tw`.

# WUF-W (Section 8.6)
- The beam's shear strength (AISC 360 G2) against Vu.
- The single shear plate at least as thick as the beam web (8.5 (1)) and, when
  its height and fillet leg are given, its weld for `0.6 Ry Fyp hp tp` (8.5 (2)).
- Continuity plates (Step 6): the flange force `Mf / (d − tbf)` against the
  column flange in local bending, web local yielding and crippling (AISC 360
  J10.1 to J10.3).
- The limits of 8.3: beam and column up to W36, beam up to 150 lb/ft, flange up
  to 1 in., clear span-to-depth ratio.

Panel zone and column-beam moment ratio are the SMF joint checks of Design →
Steel Frame Check. The design examples of AISC Design Guide 4 reproduce the yield
line parameters (148.2, 277.6 in.) and the column flange parameters (170.1,
224.6, 377.7 in.); DG4's 4ES example writes 1/(2s) where Table 6.3 Case 1 has
1/(2de), so its 194.6 in. differs.
