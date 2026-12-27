---
title: Design → Auto Select Sections
group: Design
summary: Replace the steel members that fail with the lightest shape of a list that passes.
see_also: design.steel_check, design.steel_ratios, design.member_classification, define.section_library
order: 505
---

Proposes, for the members that fail the steel frame check, the **lightest shape
of an auto select list** that passes it, as SAP2000's auto select lists do, and
applies the ones you tick as one undo step. It uses the results of the cases run
in this session, like Design → Steel Frame Check, and the same settings.

# Lists
An auto select list is a named set of AISC shapes. **New List…** creates one;
choose a family, select shapes on the left (Shift and Ctrl select several) and
**Add →**. The list shows them lightest first, which is the order they are
tried in. **← Remove** takes the selected ones out.

# Sections
Each section named after an AISC shape lists how many members use it and the
list they are chosen from. **Members that share a section and a list change
together**: the group takes the lightest shape every one of them passes with, so
the model keeps as few sections as it had. A section with *(none)* keeps its
shape. A member whose overrides in the Steel Frame Check name another shape is
left out, and so are cold-formed and fibre sections.

A section named after a **double angle** (Design → Double Angles) is listed
too. Its group tries the **angles (L)** of its list, each as a pair with the
same gap, legs and connectors (`2L4X4X3/8 s=0.375`), lightest first by the
weight of the two angles. Apply adds the pairs it uses to Design → Double
Angles, with their analysis sections.

# Deflection
A shape must also keep each member's deflection within the limits of this tab.
**Code** fills them:

- **RNC-07 Arto. 7**: span / 240 + 0.5 cm; with non-structural elements that
  vertical displacements can damage, span / 480 + 0.3 cm (for the loads applied
  after placing them).
- **NSCM**: span / 240 (the NSCM sets no beam deflection limit of its own).
- **IBC Table 1604.3**: floor members L/360 under live load and L/240 under dead
  plus live; roof members L/360 to L/180 and L/240 to L/120 depending on the
  ceiling; exterior walls L/240 or L/120 under wind.

Choose the **load set** of each row (a service combination or a case); add or
remove rows freely. The deflection is the departure from the chord between the
member's two ends, along the elastic curve, over the whole physical member (see
Member Classification). A **cantilever** (one end without support and without
another element) is measured from its support and takes **twice** the allowable,
as RNC-07 says. With no row, deflections are not checked.

# Proposal
**Propose Sections** tries the shapes with the forces of the current results;
the progress bar shows how many shapes it has tried, and **Cancel** stops it.
Only the groups over the **ratio limit** or a deflection limit are looked at;
tick *Also offer a lighter shape to members that pass* to lighten the rest too.
The table shows each group's current ratio and deflection (deflection over its
allowable), the proposed shape with the ratio and deflection it would have, and
the change in weight. A row with no shape that passes says which came closest.
Untick a row to keep that section.

The deflection of another shape is estimated from its moment of inertia with the
same loads, and its ratio uses the same forces: a new section changes the
stiffness, the self weight and the forces. **Run all cases after applying**
(on by default) solves again, so opening this window once more proposes with the
new forces; repeat until nothing changes.

**Apply** stores the lists, the sections' lists and the limits in the project,
adds the new sections (with the material, moduli and shear areas of the ones they
replace) and assigns them, in one undo step. The old sections stay in the
project.
