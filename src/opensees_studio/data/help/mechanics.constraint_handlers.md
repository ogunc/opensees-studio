---
title: Constraint handlers: Plain, Lagrange and Transformation
group: Mechanics
summary: How OpenSees enforces equalDOF, rigid links and diaphragms.
see_also: analyze.cases, mechanics.constraints, assign.diaphragm, assign.rigid_link
order: 170
---

These are per-case settings in Analyze → Cases (and in the transient and
pushover forms): the handler turns the model's multi-point constraints into
equations.

# The three handlers
- **Plain** — the default. It enforces only an `equalDOF` whose constraint
  matrix is the identity; it drops a rigid diaphragm or a `rigidLink` with a
  warning and can then solve a singular system without reporting failure.
- **Transformation** — the safe general choice. It transforms the constrained
  DOFs away and handles chains, rigid links and diaphragms. The application
  switches a case to Transformation when the model needs it, even if the case
  says Plain.
- **Lagrange** — adds the constraints as extra unknowns with Lagrange
  multipliers. The result is exact, but the system grows and can be indefinite;
  use it when Transformation cannot represent a constraint or when you need the
  constraint forces.
- **Penalty** is not offered. OpenSees needs its two penalty factors
  (`constraints Penalty alphaS alphaMP`) and refuses the handler without them;
  a case saved with Penalty by an earlier version stops at Run with that message.
  Use Lagrange or Transformation, or a custom Python block.

# What the application does
- A case left at **Plain** runs with **Transformation** when the model has a
  diaphragm, a `rigidLink` (including a frame end offset hung off its joint), or
  an imposed support displacement. The modal static solve follows the same rule.
- **Lagrange** is passed to OpenSees unchanged; it remains available for
  models whose constraints are better handled that way.
- The model check refuses the chaining and repeated-constraint cases that
  Transformation cannot number correctly; see the diaphragm and rigid-link
  pages for the exact rules.
