---
title: Modal analysis: periods, mode shapes and the solver choice
group: Mechanics
summary: Eigenvalues of K·φ = ω²·M·φ, and why the solver is chosen for you.
see_also: mechanics.response_spectrum, analyze.cases
order: 60
---

A modal case solves the generalised eigenvalue problem **K φ = ω² M φ**. What
comes out is, per mode, an eigenvalue ω² (and its period T = 2π/ω), a mode shape
and a participation factor.

# Parameters
- **Number of modes** — how many. One rule of thumb is enough modes to cover
  90 % of the mass in each direction; the results panel reports the
  participation, so it is visible rather than assumed.
- **Stiffness factor** — 1 (the default) gives the periods of the elastic
  model. A smaller factor scales E and G of the elastic frame sections and truss
  materials in this case only, as a static case's does: 0.8 reproduces a program
  that keeps the AISC 360 C2.3 reduction of the direct analysis method in its
  modal analysis (ETABS with direct analysis design preferences), so the periods
  are 1/√0.8 ≈ 1.12 times longer. Shells, solids and nonlinear materials keep
  their stiffness. Use 1 for the periods of the seismic design.
- **Preload static cases** — static cases run first and held (as a transient
  case's preloads are). With **P-Delta** on the preload (a gravity case such as
  1.2D + L), the modes are those of the structure under that load: its
  compression takes stiffness away and the sway periods grow, as in ETABS's
  modal case with P-Delta stiffness. A first-order preload changes nothing in a
  linear model. A response spectrum case on this modal case takes both the
  preloads and the stiffness factor: its modes, and the forces of each mode,
  are those of the loaded structure, and the forces of the preload itself are
  not part of the spectrum's results. So a steel frame's earthquake forces
  carry the P-Delta of its gravity load.
- **Mass** — comes from the nodal masses (Assign → Joint → Masses) and from any
  element mass (a section's density, `rho`). A model with no mass has no modes.

# Mechanics
- The **period** is what a response spectrum needs: the pseudo-acceleration
  Sa(T) read at the mode's period is what scales the mode.
- Mode shapes are normalised to unit modal mass and their sign is arbitrary;
  the application normalises it deterministically (largest component positive)
  so two runs of the same model look the same.
- A **repeated eigenvalue** (a symmetric structure has pairs) returns any two
  orthogonal shapes of that subspace; because "any" depends on the starting
  vector, the application orthogonalises them before display or combination.
- The solver is chosen rather than guessed: a dense solver for small models
  (exact, no start vector, deterministic), ARPACK above a size threshold
  (faster). ARPACK keeps its random start vector, so only its first call in a
  process is reproducible — the application re-runs such a case in a fresh child
  process instead of risking a different answer.
