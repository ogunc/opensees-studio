---
title: Masonry → Select, Move, Replicate and Delete Walls
group: Edit and tools
summary: Pick masonry walls in the viewport, then move, copy or delete them with their openings.
see_also: tools.draw_wall, define.masonry_walls, edit.move
order: 826
---

A masonry wall is a design object, not an element, so the usual selection of
joints and members does not pick it. These commands work on a selection of
walls of their own, drawn in the selection colour (View → Colors).

- **Select Walls** arms a tool: a **click on a wall** adds it to the selection,
  a second click takes it out, and a click where there is no wall clears the
  selection (**Esc** too). A wall seen edge on, in a plan view, is picked
  within a few pixels of its line. The selection stays when another tool is
  armed.
- **Select All Walls** selects every wall; **Clear Wall Selection** none.
- **Move Walls…** moves the selected walls by **dX, dY, dZ**, in the project's
  length unit. A wall moves with its doors, windows and the columns added by
  hand, which are measured along the wall; the confinement is planned again.
- **Replicate Walls…** adds copies at **dX, dY, dZ**, each copy that far from
  the one before (so dZ = the storey height and 3 copies stack three storeys).
  A copy takes the next free id; a wall named after its id ("Wall 3") is named
  after the copy's.
- **Delete Walls** removes the selected walls. **Edit → Delete** (the Del key)
  removes them too, with any joints and members selected, in one undo step.

Each command is one undo step. The Masonry tab of the ribbon also holds Draw
Wall, Masonry Walls and the two display switches: **Masonry Walls** (the walls,
their columns and beams) and **Wall Labels** (each wall's name, at its middle),
which are in View → Visibility as well.
