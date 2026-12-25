---
title: Define → Create Elevated Tank
group: Define
summary: A cross-braced, column-supported steel water tank with the water, wind and earthquake of AWWA D100-21.
see_also: design.tank_check, define.tower, define.load_combinations, options.ribbon
order: 948
---

Builds the structure of an elevated water tank on columns braced by
tension-only rods (AWWA D100-21 Sec. 4.4 and 13.3), its loads and its
combinations. Needs a 3D frame model.

# Tower and tank
- **Columns** — on a circle, the first one on +X; 4 to 24.
- **Radius at the base** and **Radius at the tank** — the circle of the column
  feet and of the column heads: equal for straight columns, smaller at the tank
  for battered ones.
- **Height of the tower** — from the top of the foundation to the column heads.
- **Panels** — equal panels. At every level in between, a strut joins each
  pair of neighbouring columns (pinned at the columns); in every face of every
  panel two rods cross from the foot of each column to the head of the other.
  The rods are not joined where they cross and work in tension only: the
  standard covers tension-only bracing (Sec. 13.1.3.1).
- **Tank diameter**, **Tank height** and **Water depth** — the container above
  the column heads and the water at the maximum operating level. The capacity
  is that of a cylinder; the heads of the tank are not counted.
- **Fixed column bases** — unticked, the feet are pinned.

The tank itself is not modelled as plates: a ring between the column heads,
spokes to the centre and a line up to the centroid of the water and of the
shell, all of one stiff, weightless section (**Tank Rigid**). The shell and the
bottom are designed by Sec. 4.5, outside the model.

# Sections
AISC pipes for the columns (Pipe12STD) and struts (Pipe5STD), and round bars
for the rods (1 in. by default; Sec. 3.10.4 asks for 3/4 in. at least), unless
you pick sections of the project.

# Loads
All at service level, as the standard writes them:

- **DEAD** — the members' weight and the **Empty tank weight** at the middle
  of the shell.
- **WATER** — the water, at its centroid.
- **Wind** (Sec. 3.1.6) from the two main axes of the tower and their
  opposites (0°, 180/N°, 180°, 180 + 180/N°, from +X):
  `qz = 0.6 × 0.613 Kz Kzt V²` (Kd = 1.0, Kz of Table 2 for exposure C or D),
  `pw = qz G Cf`, at least `1,436 Cf` N/m² (30 psf), with G = 0.85. The tank
  takes `pw` on its diameter times its height with the `Cf` of Table 3 for its
  surface; each column, strut and rod takes `pw` on its projected area at its
  mid height (round members as cylinders, other shapes 1.8), the struts on the
  leeward side shielded 50 % (Sec. 3.1.6.7.1).
- **Earthquake** (Sec. 13.2 and 13.3) from the same four directions:
  `SDS = 2/3 Fa Ss`, `SD1 = 2/3 Fv S1` (Tables 22 and 23), `IE` of the risk
  category (Table 21, IV by default) and `Ai = 0.7 Sai IE / 3`, at least
  `0.36 S1 IE / 3`, on the weight of every joint and of the water, all of it
  impulsive. With **Period Ti** 0 `Sai` is the plateau `SDS`; run a modal case
  and enter the period to read the spectrum at it (at most 4 s). **EQ V** is
  the vertical acceleration `Av = 0.48 SDS` on the same weights. Nothing is
  generated when `S1 ≤ 0.04` and `Ss ≤ 0.15` (Sec. 3.1.7.1).

# Combinations
`D + WATER`; each wind with the tank empty (`D + WIND …`, overturning and
uplift, Sec. 4.7) and full; each earthquake with the tank full and the
vertical acceleration added and taken away (`D + WATER + EQ … ± 0.4 EQ V`,
Sec. 13.3.3.6). Wind and earthquake are never combined (Sec. 3.3.3.1). Every
combination is a Newton case of its own (`Comb: …`), because which rod of a
crossing works depends on the whole load. The allowable stresses of wind and
earthquake combinations are one third higher (Sec. 3.3.3).

Not generated yet: the P-delta of three times the elastic drift (13.3.3.2),
the connections of the rods developing 4/3 of their yield (13.3.3.3), the
foundation under the rods' yield (13.3.3.4), a riser, the balcony and roof
loads, and the wind on the roof and bottom of the tank. **Design → Tank
Members** checks the columns, struts and rods against AWWA D100-21.
