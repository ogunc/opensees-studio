---
title: Design → Double Angles
group: Design
summary: Two AISC angles back to back, in contact or with a gap, checked by AISC 360.
see_also: design.steel_check, design.built_up, design.auto_select
order: 415
---

A **double angle** (2L) is two equal AISC angles standing back to back. Each
row gives its **name**, the **angle** of each side, which **legs** stand back
to back when they are unequal (long legs, LLBB, or short legs, SLBB), the gap
**s** between the backs of the angles (0 = in contact; with a gusset plate
between them, its thickness), the **connectors** that stitch the two angles
(welded or pretensioned bolts, or snug-tight bolts) and their spacing **a**
(0 = not given). The table shows A, Ix, Iy, rx and ry of the pair and ri, the
least radius of gyration of one angle, as you type. The proposed name
(`2L4X4X3/8 s=0.375`) follows the angle and the gap until you type your own.

# Using it
A section whose name is a double angle's name — or a member's shape override
in the Steel Frame Check — is checked as that double angle. With
**Add an analysis section…** ticked, OK also adds an elastic section with the
pair's properties, made of the project's default steel when it has it, for
every double angle no section is named after yet; assign it to the members.
The web legs stand along the section's depth, as a tee's stem.

# Properties
From the angle's row of the AISC table: `A = 2 A1`, `Ix = 2 Ix1`, `Zx = 2 Zx1`,
`J = 2 J1`, `Iy = 2 (Iy1 + A1 (x + s/2)²)` and `Zy = 2 A1 (x + s/2)`, with x the
centroid of one angle from the back of its web leg. Cw is left out and the
shear centre is at the outstanding legs (User Note of E4).

# What is checked
- **Tension** D2.
- **Compression** E3 about x; about y and E4 flexural-torsional buckling with
  the slenderness about y modified for the connectors (E6-1 for snug-tight
  bolts, E6-2a/E6-2b with Ki = 0.50 for welded or pretensioned ones). Without
  a, the slenderness is not modified and a note says so; when a/ri passes 3/4
  of the member's slenderness (E6.2) another note says so. Slender legs take
  the E7 effective area: 0.45 √(E/Fy), or 0.56 √(E/Fy) for the outstanding
  legs of a pair in contact.
- **Flexure in the plane of symmetry** F9: the smaller of the web legs in
  tension (F9-2, lateral-torsional buckling F9-6 to F9-11, leg local buckling
  F9.3(b)) and in compression (F9-4, F9.2(b) through F10-2/F10-3, web leg local
  buckling F9.4(b)), since the sign of the moment is not tracked.
- **Flexure about the axis of symmetry**: AISC 360 has no section for it;
  yielding `min(Fy Zy, 1.6 Fy Sy)` and leg local buckling are checked, lateral-
  torsional buckling is not.
- **Shear** G3 on the two web legs (vertical) or the two outstanding legs.

Fy and Fu are those of the L family's grade, else of the section's steel
material, as for a single angle.
