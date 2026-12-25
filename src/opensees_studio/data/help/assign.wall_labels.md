---
title: Assign → Area → Pier and Spandrel Labels
group: Assign — areas
summary: Which shells act together as a wall pier or as the spandrel over an opening, and the forces through them.
see_also: assign.shell_formulation, define.storeys, define.section_cuts, design.concrete_walls
order: 905
---

A wall modelled with shells has stresses, not the axial force, shear and moment
a design needs. The labels say which shells act together as one member, and
the results then give its forces. Select the shells and give them a label.

- **Pier label** — a vertical part of the wall. Every shell with the label
  **within one storey** is one pier, so the same label serves the whole height.
  The storeys are those of Define → Storeys; without any, the pier is the whole
  height. Shells of several legs (an L, a T, a core) may share one label: they
  are then one pier.
- **Spandrel label** — the beam between two piers, over an opening. Every
  **connected** set of shells with the label is one spandrel, so a label may
  repeat at each storey, and a beam that crosses the floor level is a single one.

Tick a label to set it; ticked and empty takes it off; unticked leaves it as it
is. A shell may carry both. Horizontal shells (slabs) with a label are ignored.

# Results
The Results panel shows **Piers and spandrels** for a static case (final step), a
response spectrum case and a load combination: P, V2, V3, T, M2 and M3 at the
bottom and top of each pier, at the left and right ends of each spandrel.

- Where a beam over an opening frames into a pier, the force at the floor line is
  the one that goes on to the storey above, whether or not the beam has a label.
- The forces are the sum of what the joints of the cut apply to the shells, so
  they are in equilibrium with the loads whatever the mesh. Moments are about the
  centroid of the wall on the cut.
- **P** is positive in compression. **V2** and **M3** act in the plane of the
  wall (along its longest leg when it has several), V3 and M2 out of it.
- A response spectrum case combines the forces of each mode with the rule of the
  case; the values are peaks, without sign.

# Notes
- Run the cases again after labelling: changing a label changes the model. When the
  walls are meshed before the run, the cells keep the label.
- View → Color By → By Pier and Spandrel paints the walls by label.
- The forces are read at the lowest and highest joints of the labelled shells.
  Two walls that share a label in a storey but start at different elevations are cut
  only where the lowest one starts: give them different labels.
- The ETABS import keeps the pier and spandrel labels of the walls.
- Pushover and time-history cases do not report them.
