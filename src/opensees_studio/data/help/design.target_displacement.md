---
title: Design → Target Displacement (ASCE 41-23)
group: Design
summary: The target displacement of the Nonlinear Static Procedure on a pushover case, with the bilinear idealization of Figure 7-3.
see_also: analyze.cases, display.pushover, mechanics.pushover, mechanics.spectra, design.record_suite
order: 526
---

Reads a **pushover case** of this session (base shear against the control
node's displacement) and computes the **target displacement** δt of the
Nonlinear Static Procedure, ASCE/SEI 41-23 7.4.3.3.2:

`δt = C0 C1 C2 Sa Te² g / (4π²)` (Eq. 7-29).

Run the pushover case first (and a modal case, if Ti should come from it).
The control node should be the roof's centre of mass (7.4.3.2.3) and the lateral
load proportional to the first mode (7.4.3.2.4): that is how the pushover case
is defined, not something this dialog changes.

# The idealized curve (7.4.3.2.5, Figure 7-3)
- The first segment has the effective stiffness **Ke**, the secant of the curve
  at 60 % of the effective yield strength **Vy**.
- The second ends at **(Δd, Vd)**, the point of the curve at δt or at the largest
  base shear, whichever is less; Vy makes the areas under the two curves equal
  up to Δd, and is never above the largest base shear.
- Where the curve later falls to 0.6 Vy, a third segment gives the negative
  slope **α2**, used by the strength limit μmax (Eq. 7-33 and 7-34, with αP-Δ =
  0). Above μmax the NSP is not permitted and the dialog says so.

Because Δd depends on δt and δt on Ke, the two are repeated until δt settles.

# The terms
- **Ti** — the first period of the modal results, or the value typed.
  **Ki** is the curve's secant at 10 % of its largest base shear, and
  `Te = Ti √(Ki / Ke)` (Eq. 7-28).
- **Sa(Te)** — the chosen target spectrum (Ground Motions → Target spectrum), in g, at
  the building's damping.
- **W** — g times the translational mass along the push (the mass source), or
  the value typed.
- **Cm** — Table 7-4 by the system and the number of stories (1.0 for one or two
  stories and for Ti above 1.0 s). **μstrength** `= Sa / (Vy / W) · Cm` (Eq. 7-32).
- **C0** — Table 7-5 by the number of stories (the project's storeys, or the
  value typed) and the kind of building, interpolated.
- **C1** `= 1 + (μ − 1) / (a Te²)` (Eq. 7-30) with `a` = 130 (site class A, B),
  90 (C) or 60 (D, E, F), Te not below 0.2 s, 1.0 above 1.0 s; **C2** `= 1 +
  ((μ − 1) / Te)² / 800` (Eq. 7-31), 1.0 above 0.7 s. An elastic building
  (μ below 1) takes C1 = C2 = 1.

The plot shows the pushover curve, the idealized curve (dashed) and δt
(vertical line). When δt lies beyond the end of the pushover the dialog says
so: push further to read the members at the target displacement.

OK keeps the choices in the project; the report repeats the calculation when
the pushover case has results.

# Hinges of steel beams and columns
Under the plot, a table assesses every end of every beam and column whose
section is an AISC I-shape (W, M, S, HP or a built-up I) at the pushover step
that reaches δt, as ASCE 41-23 Chapter 9 asks through AISC 342-22:

- **θp** — the end's rotation about the strong axis relative to the chord,
  less its elastic part `θy |M| / MCE` (a member in double curvature).
- **θy** — `MCE L / 6EI` (Eq. C2-2 for beams, C3-15 for columns), with
  `MCE = Mpe = Zx Fye` for a beam and Eq. C3-5/C3-6 for a column at `PG / Pye`,
  `Fye = Ry Fy` (the steel of Design → Steel Frame Check) and E = 29,000 ksi.
- **IO, LS, CP** — Table C2.2 (beams: `0.25a`, `a`, `b` for a highly ductile
  section, `0.25a`, `0.75a`, `a` for one that is not moderately ductile) or
  Table C3.6 (columns: `0.5a`, `0.75b`, `b`), interpolated between the two
  lines by the width-to-thickness ratios of AISC 341-22 Table D1.1 with `Ry Fy`
  replaced by `Fye`; the element that gives the least rotation governs. A
  column with `PG / Pye` above 0.6 must stay elastic.
- **PG** — the axial force of the first pushover step (the gravity load the
  push starts from).
- **Level met** — the best performance level the rotation satisfies, or
  ">CP".

Braces, HSS, channels and other shapes are not assessed, nor is bending about
the weak axis. The report repeats the table.
