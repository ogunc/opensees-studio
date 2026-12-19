---
title: View → Panels and Reset Window Layout
group: View
summary: Show a closed panel again, or put every panel back where it started.
see_also: view.new_window, view.visibility
order: 1870
---

The window remembers its layout: its size and position, where each panel is
docked (Model Explorer, Properties, Console, Results, Reactions), which ones are
floating or closed, and where the toolbars are. Close the application and the
next launch opens the same way. A layout with every panel closed is not kept:
the next launch opens with the panels where the first launch put them.

# View → Panels
One entry per panel, checked while it is shown. Uncheck to close a panel,
check to bring back one closed with its **×** button.

# View → Reset Window Layout
Every panel and toolbar back where the first launch put them, all shown, none
floating. Use it when a panel ended up off-screen or the window is a puzzle.

The panels a result view opens (force diagram, steel ratios, mode shape
animator, …) belong to that view and are not part of the saved layout.

# The Model Explorer
The tree lists what the project holds, one branch per kind. Joints and elements
are listed by their **label**: the name you gave them, or else a letter for
their kind followed by their id: **N** joints (N1, N2…), **B** frame members
and trusses (B1, B2…), **S** shells and plane quads (S1, S2…), **W**
walls, **L** links, zero-length elements and bearings. The id is the OpenSees
tag, so a label does not change when something else is deleted. The same label
is shown in the viewport (View → Visibility → Element Labels), the hover text,
Object Information and the calculation memory. A named object shows its id
after the name (`A1  #3`).

Clicking joint and element rows selects them in the viewport (Ctrl+click and
Shift+click for several). **Right-click** a row:

- On joints and elements (or on the Nodes or Elements branch, meaning all of
  them): **Select** adds them to the selection, **Deselect** takes them out,
  **Isolate** shows only them (with the joints of the elements), **Hide** hides
  them and **Show** brings them back. Several selected rows act together.
  Hiding and isolating are per viewport, like View → Hide Selected; View → Show
  All Objects shows everything again.
- On a material, a section or an analysis case: **Edit…** opens the Material
  Library, the Section Library or Analyze → Cases on that row; on the branch,
  **Define…** opens the same dialog to add one. A double-click does the same.
- On a time series or a load pattern: the Add commands of the Define menu; a
  pattern also has **Show Loads**, which draws only that pattern's loads.
