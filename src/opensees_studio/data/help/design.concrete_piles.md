---
title: Design → Concrete Piles (ACI 318-19 18.13.5)
group: Design
summary: Uncased cast-in-place drilled piles: flexure with axial force and shear along the pile, minimum longitudinal steel, reinforced length and confinement of ACI 318-19 Table 18.13.5.7.1.
see_also: design.pile_caps, assign.pile_springs, design.concrete_walls, design.concrete_check, define.load_combinations
order: 483
---

Checks uncased cast-in-place (drilled or augered) concrete piles against ACI
318-19 §18.13.5.7. A pile is a chain of frame members hanging from the bottom of
its cap, usually on the soil springs of **Assign → Frame → Pile Soil Springs**;
the check reads the forces of every load combination with results at every
station of every member. Depths are measured down from the pile's highest
joint. Lengths and stresses are in the project's units.

# Defining a pile
Select the frame members of one pile, open this dialog and press **Add Pile
From Selection**. Then give its diameter, the clear cover to the spiral or
hoops, the longitudinal bar and how many (evenly around the circle), the spiral
or hoop bar and its pitch in the confinement zone (and below it), the length of
the bars from the top (0: the whole pile), f'c, fy, fyt, the seismic design
category and whether the site is Site Class E or F. **OK** saves the piles in
the design settings (undoable).

# What is checked
- **Flexure with axial force** (22.4) — `Mu / φMn` at `Pu` at every station
  within the reinforced length, with the resultant moment on the circular
  fibre section; the soil braces the pile. The spiral factors (φ = 0.75,
  φPn,max = 0.85 φ P0) apply only to a spiral of 25.7.3 (clear pitch 25 to
  75 mm and ρs of Eq. 25.7.3.3); otherwise those of tied members (0.65, 0.80).
- **Shear** (22.5) — `b = D`, `d = 0.8 D`, `Vc = (0.17λ√f'c + Nu / 6Ag) b d`,
  `Vs = 2 Ab fyt d / s ≤ 0.66√f'c b d`, φ = 0.75.
- **Table 18.13.5.7.1** — longitudinal ratio 0.0025 (SDC C) or 0.005 (SDC D,
  E, F), at least four bars (six in a spiral); the minimum reinforced length,
  the largest of L/3 (C) or L/2 (D-F), 3.5 m, 3D and the flexural length (from
  the cap to where 0.4 Mcr exceeds Mu, `Mcr = 0.62λ√f'c Sm`), the whole pile
  in Site Class E or F; the confinement over 3D (7D in E or F) from the cap:
  bar size, spacing (SDC C: 150 mm and 8 db; D-F: 18.7.5.3) and ρs (half of
  0.12 f'c/fyt, all of it in E or F); the spacing below it (16 db, or 12 db,
  D/2 and 300 mm). A pile in tension needs bars over its whole length
  (18.13.5.2), and a moment above 0.4 Mcr below the bars fails.

The **Check** tab lists each pile with its governing point, the flexural and
the required reinforced lengths, and every check with its clause. **Select
Failing Piles** closes the dialog and selects their members.

# Not computed
Development of the bars beyond the flexural length (18.13.5.7.3), the
transverse steel at interfaces of soft and stiff strata (18.13.5.5), metal-cased,
pipe and precast piles, and grade beams. The cap is Design → Pile Caps.
