---
title: View → Visibility
group: View
summary: Show or hide model categories in this viewport.
see_also: view.colors, view.grid_line_view, view.panels
order: 1830
---

One checkbox per category: grids, nodes, frames, shells, restraints, footings,
constraints, frame assignments, releases, loads, node, element and section
labels, extruded sections, and the masonry walls and their names (Masonry Walls,
Wall Labels). A change is **per viewport** - the model keeps every entity, so the
tree, the analysis and the other views are unaffected.

**Node Labels** and **Element Labels** write each object's label: its name, or
N1, N2… for joints, B1, B2… for frame members and trusses and S1, S2…
for shells, with the object's id as the number (see the Model Explorer in View →
Panels). **Section Labels** writes the section of each frame member and shell
at its centre; with Element Labels on as well the two read together, `B12: W10X30`.

**Releases** draws a colored dot on each released member end: violet for
torsion, orange for M2, red for M3, and yellow for partial fixity. A release
with more than one action shows one staggered dot per action. It is separate
from **Frame Assignments**, which draws the rigid end-offset bars.

**Show Case Label** is the one line in the top left corner of every viewport:
`Case: <name>` while results are on screen, and the load pattern key, a small
**Patterns (n)** button, whenever loads are drawn (under the case name when there
is one). Click it for the list of the patterns drawn, each
with the colour of its arrows and a box that shows or hides its loads, and
**All** and **None** at the top; a click outside the list or Escape closes it.
While some are hidden the button reads **Patterns (shown/n)**. What is hidden is
kept for each project until the application closes, and it is not saved in the
file. The label keeps the size of the interface text at any zoom, a long name
ends in an ellipsis, and the choice of Show Case Label is remembered for every
project.

- **Hide Selected** (Ctrl+H) hides what is selected now, adding it to what is
  already hidden.
- **Isolate Selected** (Ctrl+Shift+I) shows only the selection: selected
  elements keep their joints visible, and every other object is hidden. It is
  also in the right-click menu.
- **Invert Visible** swaps the two sets: what is drawn disappears and what was
  hidden comes back.
- **Show All Objects** restores everything. A box selection never picks what is
  hidden in this viewport.

**Footings** draws the footings and pedestals of Design → Footings (isolated and
combined) as translucent concrete boxes under the supports, so the top view is
the foundation plan.

Hiding is how to look inside a dense model (the framing under a slab, the inside
of a wall of shells) without deleting or filtering anything.
