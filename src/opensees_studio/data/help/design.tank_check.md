---
title: Design → Tank Members (AWWA D100-21)
group: Design
summary: AWWA D100-21 allowable stress check of the columns, struts and rods of an elevated tank.
see_also: define.elevated_tank, design.ground_tank, design.steel_check, define.load_combinations
order: 513
---

Checks the tower of an elevated tank built with **Define → Create Elevated
Tank**: the elements of the groups whose name starts with **Columns**,
**Struts** or **Rods** (in English or Spanish), over every load combination
whose cases have results (each case on its own when there are no
combinations). Run the cases first.

# The checks
All stresses are at service level (ASD), as AWWA D100-21 writes them.

- **Columns and struts** (pipes): `fa/Fa + fb/Fb ≤ 1` (Eq 3-6) in
  compression, with `Fa = FL Kj` (Eqs 3-7 and 3-10 to 3-13, `K = 1`, `L` the
  member's own length, a panel for a column) and `Fb = FL`. `FL` is the lesser
  of that of a structural column (Sec. 3.4.2: 15 ksi for steel of 30 to 34 ksi,
  18 ksi above) and that of the pipe's wall as a cylinder by Method 1
  (Sec. 3.4.3.1). In tension, `fa + fb` against the tension stress of Table 5.
  `fb` is the resultant moment over the section modulus, at each end; a strut
  pinned at both ends also takes the moment of its own weight at mid-span,
  `w L² / 8` (Sec. 3.3.4). `KL/r` may not pass 120 for a column (it carries the
  contents) or 175 for a strut (Sec. 3.4.2.2).
- **Rods**: the tension over the area of the rod against Table 5 (rods with
  upset or enlarged ends, as Sec. 13.3.3.5 asks for earthquake bracing).
- A combination with a case whose pattern is named **WIND …** or **EQ …**
  takes the one-third increase of Sec. 3.3.3.

`Fy` is that of the section's material (the design basis or 50 ksi when it
has none); the class of Table 4 follows from it.

The table lists each member's governing combination, red when the ratio
passes 1 or `KL/r` its limit; **Select Failing Members** selects them in the
model.

Not checked: the eccentricity of the dead-load deflection of a strut and its
check against the rods' yield (3.3.4), shapes other than pipes for columns
and struts, the eccentricity of the rods at the columns (4.4.3), the
connections at 4/3 of the rods' yield (13.3.3.3), splices, base plates and
anchors.
