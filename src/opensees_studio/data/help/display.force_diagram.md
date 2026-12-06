---
title: Display → Force Diagram
group: Display
summary: Axial, shear, moment or torsion diagrams along the frame members.
see_also: display.deformed, assign.distributed_load, display.shell_contours
order: 1630
---

Draws the element force component you pick (N, V2, V3, T, M2, M3) as a diagram
along each member, at the analysis step you pick.

# Which results
- A **static** case (each load step), a **staged** case (the end of each
  stage), a **pushover** (each step; step 1 is the state before the push) and a
  **transient** (each recorded time step), and a load combination.
- The diagram opens at the last step. The step arrows of the View toolbar
  (◀ ▶, with "Step k/n") move it, and the diagram follows them.
- A modal, response spectrum or influence-line result has no member forces to
  draw at a step, so the command stays greyed out; its tool tip says why.

# Reading it
- **The axial force N is positive in tension** (a bar in compression draws
  negative), as in SAP2000 and ETABS, and so is every axial force the program
  shows or exports: the diagram, its colour bar ("N [unit], tension +": red is
  tension, blue compression), its labels and hover text, the member diagram
  window, the Results table (N i and N j are both tension positive), its copy and
  CSV export, the influence lines, the report and the calculation memory. V2, V3,
  T, M2 and M3 are positive along and about the local axes at end i; the Results
  table lists those as OpenSees' own end forces. The design checks read the same
  diagrams, so their ratios do not depend on the convention. The results
  database (Analyze → Results Database) keeps OpenSees' raw end forces (localForce,
  N i negative in tension), as the stored result files do; results saved before
  this convention open unchanged and are shown tension positive like new ones.
- The end-j sign is flipped internally so a diagram is continuous across an
  element: a jump at a joint means a real discontinuity (a hinge, a point load,
  or two members with different sections).
- A member under span loads (uniform, point, trapezoidal, self weight) is drawn
  with **intermediate stations**: the internal forces follow from the end forces
  and the loads by statics, so the moment is parabolic under a uniform load and
  piecewise linear under point loads, with the shear jumping at each point, and
  the largest value between the ends is labelled. The loads are those of the step
  drawn: each pattern times its time series and its factor in the case (1.2D +
  1.6L), plus the patterns of the preload cases, which stay on the member while
  the case runs. A member without a span load
  stays a straight line between its ends. Stations are drawn for the results of a
  static, staged, pushover or transient case; a combination or envelope (whose
  cases are not at hand) draws straight lines between the ends.
- A **tendon** (Assign → Tendon (Post-Tensioning)) adds its pressure and friction along the
  member. In a **staged** case a stage carries the loads of every stage up to
  it, and its self weight weighs only what that stage builds. A **pushover**'s
  reference patterns act with the load factor of the step; a pushover result
  saved before version 0.0.84 has no load factor, so its members are drawn
  straight between their ends.
- Diagrams are drawn **between the two ends of a line element**. Shells, quads
  and other face elements have no two-end station, so they are skipped rather
  than drawn wrongly; if no line element returned forces the log says so.
- The values come from the analysis results, not from a hand calculation: what
  you see is what the solver computed.

# A member in detail
- With a force diagram or a deformed shape on screen, **right-click a frame
  member**: a window opens with nine panels in a **3 x 3 grid** (three rows,
  three columns): axial force; shear V2; shear V3; torsion T; moment M2; moment
  M3; absolute and relative deformations; distributed loads wx/wy/wz; and point
  loads. The force panels draw both bounds of an envelope.
- Each panel **labels its extreme values**, the **Results** picker switches
  between the stored static cases and the load combinations without leaving the
  window, and the **Units** picker changes the display system.
- The **Distance** box places a vertical cursor on every panel and reports the
  value of every curve at that section.
- Without one of those views the right-click keeps its usual menu, as it does
  on empty space or on a shell.
- The **relative** deformation is the departure from the straight chord. For a
  linear-elastic section it integrates the member's moment diagram with its EI;
  otherwise it interpolates the end rotations.
- Applied loads are the span loads of the active static case (distributed,
  point and self weight), preload cases included. A combination bound has no single load pattern and
  says so.
