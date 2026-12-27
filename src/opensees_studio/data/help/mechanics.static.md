---
title: Static analysis: what the parameters do
group: Mechanics
summary: Solving K·u = F, in steps, and what changes when it is not linear.
see_also: analyze.cases, analyze.run, mechanics.numberer_system
order: 50
---

A static case solves the equilibrium of the model under the loads of its
patterns. In one step, with a linear model, that is a single solve; in several
steps it is a load ramp, which is what a non-linear model needs.

# Parameters
- **Number of steps** — how many increments the pattern's total load is divided
  into. One step is right for a linear model; a model with material or geometric
  non-linearity needs enough steps for the solver to follow the path (10 to 100
  is typical).
- **Patterns** — which load patterns take part. Several patterns are applied
  together, which is how a gravity preload plus a lateral load is built.
- **Numberer / system** — how the equations are ordered and solved. The default
  is fine; a sparse direct system with an RCM or AMD numberer is faster on large
  models.
- **Tolerances and algorithm** — only used by the non-linear algorithms
  (Newton, ModifiedNewton, KrylovNewton) and the convergence test.
- **Preload cases** — a case imported from SAP2000 with an initial condition
  keeps it (the form lists it under *Kept as they are*). Those static cases run
  first, each with its own steps and algorithm, and each is locked with
  `loadConst -time 0.0` before the next one starts; then this case applies its
  patterns. A preload that has preloads of its own brings them along, oldest
  first (case 1 preloaded by 2, itself preloaded by 3, runs 3, 2 and then 1),
  and a case reached through two branches runs only once. The results are
  the whole state, **preload included**, and the run log says so: do not add
  the preload case again in a combination. A preload cannot carry temperature
  loads (put them in the case itself), and the PyNite engine refuses a
  preloaded case.
- **On the preloaded stiffness** — a case imported from ETABS with
  `INITCOND "PRESET"` starts from ETABS's preset P-Delta load and reports its
  own loads only (*Kept as they are*: "results of its own loads on the preloaded
  stiffness"): the state the preload leaves is taken off every step. Its
  results are the response of the structure under that gravity load, with its
  P-Delta stiffness, to the case's loads, so such cases add up in a combination
  as ETABS's linear cases do.

# Mechanics
The solver assembles the stiffness matrix **K** and the load vector **F** and
solves for the displacements **u**. Element forces follow from the displacements,
not from the loads directly — which is why a redundant structure redistributes
its internal forces as members yield.

A gravity preload followed by `loadConst -time 0.0` (the *chained* workflow) keeps
the gravity state and starts the next pattern from a zero time, so the following
transient or pushover does not re-apply gravity.
