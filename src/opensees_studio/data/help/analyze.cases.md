---
title: Analyze → Cases
group: Analyze
summary: Define the analyses: type, steps, solver options.
see_also: mechanics.static, mechanics.constraint_handlers, analyze.run, display.influence_line
order: 1490
---

A case is what to solve. Several cases coexist on one model — a gravity static
case, a modal case and a pushover, for instance — each with its own settings.

# The nine types
- **Static** — equilibrium under the patterns' loads, in N steps. See
  **Static analysis**.
- **Staged construction** — the structure grows group by group (Define →
  Groups). Each row of the stage table builds groups, removes groups (shoring,
  formwork) and applies load patterns, which then stay. An element in a group
  some stage builds does not exist before that stage; every other element is
  there from the start. New elements appear stress-free, a corotational truss
  too (one its joints would stretch past its material's elastic range is
  refused, with what to do instead); a removed element's
  forces go back into the structure. New joints are built **at their design
  position** (a floor is built level, whatever the storeys below have
  shortened: their displacement is the movement since they were built) or
  **following the deformed structure** (the rigid continuation of the joint they
  grow from). A pattern's self weight weighs only the elements its stage builds,
  so give each stage its own weight pattern. The result has one step per stage:
  the state at the end of it. A load on an element that does not exist yet, a
  group removed before it is built, and members with end releases or rigid end
  zones in a staged group are refused before the run. Verified on a column built
  storey by storey (Verification Manual V-20); see `examples/staged_frame.osmodel`.
  Mark the case **time-dependent** for creep and shrinkage: its time is then the
  concrete age in days (starting at the case's start time), each stage applies
  its loads at once and holds them for its **duration**, in geometrically spaced
  time steps; the concrete must be a `TDConcreteMC10` material (Define →
  Concrete Creep & Shrinkage).
- **Modal** — eigenvalues and mode shapes; needs mass. See **Modal analysis**.
- **Pushover** — displacement-controlled monotonic push to a target. See
  **Pushover**.
- **Transient** — time integration of a ground motion or a time series. See
  **Transient analysis**.
- **Response spectrum** — modal maxima combined by SRSS or CQC. See
  **Response spectrum**.
- **Influence line** — a unit load walked along a chain of members, one linear
  solve per stop, with an optional vehicle. See **Display → Influence Line**.
- **Buckling** — the elastic critical load factors λ of a reference load (the
  patterns ticked under **Reference load**) and the buckled shapes, for the
  number of modes asked. A first-order solve gives each frame's and truss's
  axial force under that load; the case then solves `(K + λ KG) φ = 0`, `KG`
  being the consistent geometric stiffness of those axial forces. Mode k buckles
  at λk times the reference load: λ below 1 means the load already exceeds the
  critical load. The Results panel lists the factors and, per member, the axial
  force under the reference load and its critical value in mode 1 (from which an
  effective length follows: K L = π √(E I / N critical)). Display → Mode Shapes
  animates the buckled shapes. Constraints, diaphragms, releases and rigid end
  zones act as in the other analyses; a member's length is measured joint to
  joint. Shells, links and springs add no geometric stiffness. Use at least four
  members per column (Edit → Divide Frames): with four, an Euler column comes
  out within 0.1 %; with one, the error is about 22 % for a pinned column. A
  model that is a mechanism before any load is refused: run Analyze → Check Model
  Stability first.
- **IDA** — incremental dynamic analysis of a transient case: the case runs once
  per **scale factor** (in increasing order), its uniform excitation and imposed
  support motion multiplied by the factor, and each run gives one point of the
  IM-EDP curve: the intensity is the factor times **IM at scale factor 1** (for
  instance Sa(T1) of the record as applied, named in **IM name**), the demand
  the largest peak storey drift ratio over the storeys and directions (so the
  model needs storeys). A run that stops before its last step, or whose drift
  passes the **collapse drift ratio**, is a collapse: the larger factors are
  skipped and the gap between the last level that stood and the collapse is
  bisected **Bisections after collapse** times (hunt and fill, Vamvatsikos and
  Cornell 2002). The Results panel and the report list the curve; the points
  are kept in the results database (`ida_curve`). Damping that needs an eigen
  analysis (mode-1 or modal) is allowed only on a model small enough for the
  dense eigen solver, because every level calls it again.

# Options that apply to most types
- **Steps** and, for a transient, **dt**.
- **Numberer, system, constraints, algorithm, convergence test** — see Numberer,
  system and solver and Constraint handlers. The defaults are chosen to work;
  change them for size or for a case that struggles. Every option of OpenSeesPy
  3.8 that runs is offered:
  - systems BandGeneral, BandSPD, ProfileSPD, SparseGeneral, SparseSYM, UmfPack,
    FullGeneral;
  - algorithms Linear, Newton, NewtonLineSearch, ModifiedNewton, KrylovNewton,
    SecantNewton, RaphsonNewton, PeriodicNewton, BFGS, Broyden;
  - tests NormDispIncr, NormUnbalance, EnergyIncr, the Relative… ones (relative to
    the first iteration; on macOS, BFGS and Broyden do not meet the relative
    displacement and energy tests in OpenSees 3.8: pair them with NormDispIncr),
    NormDispAndUnbalance and NormDispOrUnbalance (the tolerance is used for both
    norms) and FixedNumIter (exactly the max iterations; do not pair it with
    SecantNewton, which divides by zero once converged);
  - **Convergence norm** under the test: the vector norm the test measures with
    (OpenSees nType), the 2-norm by default, the max-norm or the 1-norm. Only
    NormDispIncr, NormUnbalance, RelativeNormDispIncr, RelativeNormUnbalance and
    RelativeTotalNormDispIncr take one; for the other tests the row is greyed and
    keeps the 2-norm. A script that writes `test NormDispIncr 1e-6 100 0 0` uses
    the max-norm: choose it here to get the script's numbers;
  - static integrators LoadControl and MinUnbalDispNorm (both take the case's
    load increment; a displacement-controlled analysis is a Pushover case);
    transient Newmark (γ, β), HHT (α, from 2/3 to 1; 1 is Newmark's average
    acceleration), GeneralizedAlpha (αM, αF), CentralDifference and TRBDF2 (no
    parameters). The parameter rows follow the integrator. An HHT α outside 2/3
    to 1 is refused on Apply; a file that holds one (0.5 was the default before
    0.0.87, and never took effect) is named when it opens and stops at Run.
    CentralDifference is explicit: it takes the Linear algorithm only (choosing
    it sets Linear), because OpenSees stops it after the first step with an
    iterating algorithm; a case that pairs it with another algorithm is refused
    on Apply, named when the file opens and stops at Run. Diagonal and ExplicitDifference are not offered: they need mass on
    every DOF.
- **Patterns** — which load patterns take part, and in what order.
- **Recorders** — what to save (node displacements, reactions, element forces).
  Asking for less is faster and produces smaller result files.
- **Name** — the label the case shows in the list, the Run progress, the results
  picker and the report. Rename it from the case list (double-click a row, or
  select it and press **Rename** / F2) or from the form's **Name** field. The
  name is a label, not a model input: renaming a case does not change its
  results or the load combinations that use it, so there is nothing to re-run.

# Chained workflows
A gravity preload followed by `loadConst -time 0.0` and then a pushover or a
transient is the standard way to start a non-linear case from the deformed
gravity state. The case list applies the patterns in the order given.
