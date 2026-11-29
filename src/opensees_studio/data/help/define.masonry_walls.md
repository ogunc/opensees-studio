---
title: Masonry → Masonry Walls
group: Define
summary: The masonry walls with their doors and windows, and where the code confines them, and why.
see_also: tools.draw_wall, masonry.select_walls, define.storeys
order: 945
---

The walls drawn with Masonry → Draw Wall, or added here, and their openings. Every
change plans the confinement again with the chosen masonry code, so the
elevation and the table under it show at once where the confining columns
(castillos) and bond beams (dalas) go and the rule behind each one.

# The wall
- **Masonry code** — the code whose rules place the columns and beams: MP-001
  (Nicaragua) so far. It changes what is shown, and the canvas follows MP-001.
- **Add Wall** / **Remove Wall** — a new 3 m wall that starts where the last one
  ends, or remove the selected one.
- **Start X, Y** and **End X, Y** — the ends of the wall's axis in plan.
- **Base elevation**, **Height**, **Thickness** — in the project's length unit.
- **Sloped top** — a gable, or a wall under a pitched roof: **Height** is then
  the height at the start of the wall and the box beside it the height at its
  end, and the top runs straight between them. The columns reach the top where
  they stand, the top beam follows the slope, the beams up the wall stop where
  the wall is too low for them, and an opening must fit under the top.
- **Kind** — confined masonry (columns and beams around every panel) or
  reinforced masonry (bars in the cells, no confining elements: nothing is
  planned for it yet).
- **Load-bearing** — off for a partition, which weighs but does not resist the
  earthquake.
- **Top braced** — off for a fence or a parapet with nothing holding its top: its
  effective height for slenderness is twice its height.
- **Extra columns** — columns the code does not ask for, by their distance from
  the start of the wall, separated by `;`. The maximum spacing rule counts them,
  so a column placed by hand can make one the code would add unnecessary.

# Doors and windows
- **Add Door** / **Add Window** — a 0.90 × 2.10 door, or a 1.20 × 1.00 window
  1.00 above the base, after the last opening. Edit the table:
  **Position** (from the start of the wall to the opening), **Width**,
  **Height**, **Sill** (a door's is 0). Openings that overlap or run past the
  wall are refused, with the reason under the table, and OK stays off.

# Confinement
- The **elevation** draws the wall from its start (left) to its end: panels in
  grey, openings blank, columns in red, beams in blue. Hover a column or a beam
  for the rule and the clause.
- The **table** lists every column and beam with its position, why it is there
  (free edge, another wall meets it, edge of an opening, maximum spacing, floor
  or roof, added by hand) and the clause of the code.
- **Warnings** of the code show under it: a wall too slender, too long without
  transverse walls, a load-bearing wall with no wall under it, a building beyond
  the code's scope.

OK applies every change as one undo step.
