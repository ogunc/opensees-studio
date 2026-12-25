---
title: Design → Target Displacement (ASCE 41-23)
group: Design
summary: The target displacement of the Nonlinear Static Procedure on a pushover case, and the IO, LS and CP levels of the steel and concrete hinges there.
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

# Concrete hinges
The **Concrete hinges** tab assesses both ends of every concrete beam and
column at the pushover step that reaches δt, as ASCE 41-23 Chapter 10 asks
through ACI 369.1-22. The members, their bars and their stirrups are those of
Design → Concrete Frame Check.

- **θp** — the end's rotation relative to the chord, less its elastic part
  `θy |M| / My`. `θy = My L / 6EI` with the effective stiffness of Table
  3.1.2.2.4: 0.2 EcIg for a beam; for a column 0.2 EcIg up to a gravity load of
  0.1 Ag f'c and 0.7 EcIg from 0.5 Ag f'c on. `My` is the flexural strength
  without φ. This stiffness is not put in your model: give it to the elastic
  members with Assign → Frame → Property Modifiers.
- **IO, LS, CP** — `0.15a` (up to 0.005), `0.5b` and `0.7b`, with a and b of Table
  4.2.2.2.2a (beams), 4.2.2.2.2b (columns) or 4.2.2.2.2c (circular columns with a
  spiral).
- **NUD** — the largest compression from the start of the push to δt. The first
  step has to be the gravity load.
- **VMCy/VO** — the shear when both ends yield over the shear strength (Eq.
  4.2.3.1 for a column, ACI 318 22.5 with the stirrups reduced by 3.4.2 for a
  beam). Above 1 the member fails in shear before it yields.
- **ρt** — `Av / (b s)` of the end zone. Under 0.0005 the tables do not apply, and
  the member is asked to stay elastic.

What the model does not say is asked in the tab:

- **Beams** — whether the bars are developed and embedded, or a splice in the span
  or the embedment into the joint controls. It applies to every beam.
- **Columns with inadequate development or splices** — every column takes the
  second half of its table, where any plastic rotation is already past IO. The
  splice has to be crossed by at least two groups of ties; if it is not, take a = 0.
- **Ties anchored in the core** — off, ρt counts up to 0.0075 (0.0175 with hooks).
- **Strengths are nominal** — multiplies f'c by 1.50 and the steel by 1.25 (Table
  2.2.1.2). Leave it off when the model already has the expected strengths, which
  is what the analysis should use.

A 3D column is assessed about both axes and the row shows the more demanded one;
the two are not combined. Model each beam and column as one element from joint to
joint: a member cut in pieces is read piece by piece. Joints, walls, coupling
beams (also any beam with a span under four depths) and slab-column connections
have their own tables and are not assessed.

# Steel hinges
The **Steel hinges** tab assesses every end of every beam and column whose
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
the weak axis. The report repeats both tables.
