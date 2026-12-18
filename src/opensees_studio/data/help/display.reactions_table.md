---
title: Display → Reactions Table
group: Display
summary: The reactions of the case being shown, one row per restrained node.
see_also: display.reactions
order: 1610
---

Brings the **Reactions** tab of the bottom dock to the front: node, Fx, Fy, Fz,
Mx, My and Mz in global components, in project units. It follows the case on
screen, so it updates when the displayed result changes.

# Reading it
- Only supports appear: a joint with a restraint, a support spring (its own or
  one of a line, edge or area spring), or an imposed displacement or support
  motion. A free joint is not listed as a row of zeros, and neither is a joint
  held only by a rigid diaphragm, an equalDOF or a rigid link: the force such a
  tie carries stays inside the structure, so the rows add up to the loads.
- A case with a time axis shows the **final step**, the same one the arrows draw.
- A 2D model stores three components (Ux, Uz, Ry), so it shows **Fz** and
  **Mz**, with Fy and Mx at zero.
- The arrows in *Display → Show Reactions* are built from exactly these numbers.

# A combination
A Linear Add combination shows its own reactions, one row per support. An
**envelope** shows two rows per support, its **Max** and its **Min**, component by
component. Hover a value to see the case or combination that gives it; an
envelope of envelopes names the combination underneath. The arrows draw the Max
row. The Reactions tab of the Results panel lists the same with a *from* column
per component.

The tab lives with Console and Results: click its header, or use this action to
raise it.
