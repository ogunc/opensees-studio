---
title: Masonry → Draw Wall
group: Edit and tools
summary: Click the corners of masonry walls in plan, one wall after the other.
see_also: define.masonry_walls, masonry.select_walls, define.storeys, tools.draw_frame
order: 825
---

Draws **masonry walls**: confined (or reinforced) masonry walls that the masonry
code then confines with columns (castillos) and bond beams (dalas). A wall is a
design object, not an element: drawing one creates no joint.

- **Level** — the box the Tools bar shows while the tool is armed: level 0 or a
  storey of Define → Storeys. The walls stand on it (their **base**), and the
  working plane moves there, so the grid intersections of that level are the
  ones a click snaps to. The camera does not move; picking another level ends
  the chain of walls being drawn.
- The **first click**, on a joint or a grid intersection as with Draw Frame,
  starts the wall, in plan: the base is the level, whatever the elevation of
  the joint clicked.
- The **snap marker** shows where the click would land, in the colour of what
  it snaps to: yellow a joint, magenta a grid intersection, orange the midpoint
  of a member, blue the foot of the perpendicular, green a point on a member.
- The **next click** ends the wall there and starts the next one from the same
  point, so a room is drawn as one chain of clicks. A dashed line previews the
  wall. **Esc** ends the chain; the tool stays armed. Each wall is one undo step.
- **Height** — up to the next storey above the base (Define → Storeys), or
  2.70 m when there is none. **Thickness** — the last wall's, or 15 cm for the
  first one. Change them, slope the top, and add the doors and windows, in
  Masonry → Masonry Walls.
- The walls show on the canvas as translucent panels, with the columns in red
  and the beams in blue where the masonry code puts them (MP-001 of Nicaragua so
  far), and each wall's name. View → Visibility (or the Masonry tab) switches
  off the walls (**Masonry Walls**) or only their names (**Wall Labels**).

Walls are drawn in plan, so the tool needs a 3D model. Masonry → Select Walls
picks them again to move, replicate or delete them.
