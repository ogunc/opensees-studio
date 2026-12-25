# Roadmap

OpenSees Studio is built in eight phases. Phases 0–7 ship the core GUI
plus all the post-processing tooling we need for verification work.
Phase 8 layers in the earthquake-engineering primitives that turn the
GUI from "OpenSees frontend" into a usable research tool.

The work in progress is the "Fork intake" section below: read it first.

Status legend: ✅ done · 🟡 partial · ⬜ planned · ✂️ deferred / out-of-scope.

## Phase 0 — Scaffolding ✅
- ✅ Repo, license, `.gitignore`, `pyproject.toml`
- ✅ Pre-commit + ruff + mypy
- ✅ GitHub Actions CI (Linux/Mac/Win × Py 3.12): all jobs green on main at run
  46879094804 (9ee5f381, PR 45). Slice 7 fixed the last two red jobs, `test (macos-latest)`
  (warehouse truss restraint) and `gui (macos-latest)` (ribbon tab alignment); slice 6
  the Windows ribbon probe, slice 4 the Linux GUI segfault.
- ✅ `python -m opensees_studio` opens a `MainWindow` with PyVista 3D
  viewport, model-tree dock, property dock, console dock, working-plane
  toolbar, and a full menu bar (File / Edit / Define / Assign /
  Analyze / Display / View / Options / Help)
- ✅ Application icon and About dialog, with the native OS icons (`.ico` / `.icns`)

## Phase 1 — Core Data Model ✅
- ✅ `core.geometry`: `Node`, `Element`, `TrussElement`, `CorotTrussElement`,
  `ElasticBeamColumn`, `ForceBeamColumn`, `DispBeamColumn`,
  `ZeroLengthElement`, `ZeroLengthSectionElement`, `BeamWithHingesElement`,
  `QuadElement`, plus `GridSystem` / `CoordinateSystem`
- ✅ `core.materials`: `ElasticIsotropic`, `ElasticUniaxial`, `ElasticPP`,
  `Steel01`, `Steel02`, `Concrete01`, `Concrete02`, `HystereticMaterial`
- ✅ `core.sections`: `ElasticSection`, `FiberSection` with rectangular
  / circular patches and straight rebar layers, `SectionAggregator`
- ✅ `core.loads`: `NodalLoad`, `UniformElementLoad`, `LinearTimeSeries`,
  `ConstantTimeSeries`, `PathTimeSeries`, `TrigTimeSeries`, `PlainLoadPattern`,
  `UniformExcitationPattern`, `ResponseSpectrum`
- ✅ `core.analysis`: `StaticCase`, `ModalCase`, `TransientCase`,
  `PushoverCase`, `ResponseSpectrumCase` — including chained preload
  via `preload_case_ids` and pattern removal for free-vibration runs
- ✅ `core.constraints`: `EqualDOFConstraint` (multi-point constraints)
- ✅ `core.project.Project` aggregator with id allocation, validation,
  `validate_references()`
- ✅ `services.persistence`: `.osmodel` (Pydantic JSON) load/save with
  round-trip-clean assertion in every example script

## Phase 2 — OpenSees Service ✅
- ✅ `services.opensees_runner.OpenSeesRunner` emits commands in the
  canonical order documented in [`architecture.md`](architecture.md)
- ✅ Verified examples (matched analytically or against the OpenSees
  Wiki Tcl reference): cantilever (point + UDL), portal frame, basic
  truss, SDOF pushover, RC frame gravity / pushover / earthquake,
  Examples 1–4 family, two-storey shear / one-bay frames, simply
  supported beam with quad elements
- ✅ `AnalysisWorker(QObject)` runnable inside a `QThread` with
  `progress(int)` / `log(str)` / `finished(ResultsHandle)` signals

## Phase 3 — 3D Viewport ✅
- ✅ `views.canvas3d.ModelCanvas` (subclass of `QtInteractor` from pyvistaqt)
- ✅ Grid plane, world axes triad, view-cube-style preset buttons
  (Isometric / Top XY / Front XZ / Right YZ), parallel projection toggle
- ✅ Node rendering as glyphs; element rendering as tubes (frames /
  trusses) and shells (quads); supports rendered as gizmos
- ✅ Mouse picking → `nodePicked` / `elementPicked` signals; pixel-space
  grid snap (rejects clicks more than 15 px from an intersection)
- ✅ Selection highlighting with in-place colour updates

## Phase 4 — Modeling Tools ✅
- ✅ Grid system dialog (X / Y / Z spacing, generates nodes); SAP2000-style
  table editor; off-grid clicks rejected
- ✅ Working-plane filter — grid + snap restricted to the active level
- ✅ Draw Node / Draw Frame / Draw Truss tools with hover snap highlight
- ✅ Inline element editing from the Properties dock (truss area,
  any scalar field)
- ✅ Assign Support tool (Free / Pin / Roller / Fix + custom 6-DOF dialog)
- ✅ Assign Load: nodal loads, distributed beam loads, ground motions
- ✅ Assign EqualDOF (multi-point constraints) from the UI
- ✅ Show Extruded Sections toolbar shortcut
- ✅ Undo / Redo via `QUndoStack` for every model mutation
- 🟡 Replicate / Mirror / Move / Extrude — basic copy works; story-extrude
  and mirror still pending

## Phase 5 — Properties ✅
- ✅ Material library dialog (CRUD)
- ✅ Section library dialog (incl. `FiberSection` rows that previously
  crashed are now handled)
- ✅ Property editor dock — context-aware, multi-selection assignment,
  inline mass editor
- 🟡 Fiber-section visual editor — exists; some UI polish still needed

## Phase 6 — Analysis Pipeline ✅
- ✅ Analysis case manager dialog with case-type factories
- ✅ Run dialog with progress + log + cancel
- ✅ Per-run Rayleigh damping override (no project mutation)
- ✅ Results stored to `<project>.osresults.h5`
- 🟡 Convergence diagnostics view (residuals per step) — partial info
  in run log; dedicated diagnostics dock pending

## Phase 7 — Post-processing ✅
- ✅ Deformed shape with scale-factor slider
- ✅ Mode-shape animator (1-indexed; play / scrub / scale)
- ✅ Element force diagrams (axial, shear, moment) with auto-pick of
  the largest-magnitude component on dock open, numerical labels at
  global min/max ends
- ✅ Time-history plotter (pyqtgraph) with displacement / velocity /
  acceleration switching
- ✅ Hysteresis plotter — node DOF orbits and element local-force loops
- ✅ Pushover curve view in display units
- ✅ Response-spectrum view (Sa-T curve with modal-period markers and a
  mass-participation table)
- ✅ Snapshot / video export (mode shapes + time histories) via
  `imageio[ffmpeg]`
- ✅ **Selection box and accumulating clicks** — a left drag draws the box
  (downwards: what is inside; upwards: also what it touches), a click adds and
  Ctrl+click removes, and the camera orbits with the middle button
- ✅ **Node reactions** — a Reactions tab and a `Reactions…` dialog with the six
  components per restrained node, plus force arrows and moment circles in the
  viewport, all read from one function
- ✅ **Case selector** — the toolbar lists the cases of the last run and points
  the whole window at the chosen one; the step arrows await a step-aware layer
- ✅ **Move / Replicate / Mirror on a frame selection** — a selected member brings
  its joints
- 🟡 **Render performance pass** — target: 10k nodes / 20k frames @ 30 fps.
  Measured with `tools/render_bench.py` (geometry build + draw calls) and
  guarded by the ratchet in `tools/render-budget.txt`; at 4.8k nodes / 13.6k
  frames the baseline was 269 ms without supports and 1.17 s with them
  (490 actors), with `_build_frame_assignments` alone at 241 ms.
  - ✅ Measured first: benchmark plus budget test, no GPU needed.
  - ✅ `_Options.is_default()` against a cached field dict — 606 → 446 ms on
    1.5k nodes / 4.3k frames.
  - ✅ Supports batched by kind and extrusions merged — 202 → 7 actors,
    492 → 71 ms on the same model.
  - ✅ Joint marker cached, 6×6 — 76 → 51 ms. Net: 606 ms / 202 actors →
    51 ms / 7 actors.
  - ✅ Loads batch into three glyph actors (nodal, element, point) instead of
    one per arrow — a pattern loading every joint and member went from 1.374
    actors and 2.1 s to 8 actors and 54 ms on 108 nodes / 252 frames. The
    geometry is pinned by `tests/tools/test_load_arrows.py`.
  - ✅ Selection recolours the node glyph in place instead of rebuilding it:
    the state array is written onto the glyph output repeated by its stride —
    a selection on 4.840 nodes went from 39 ms to 0.2 ms. Ordering is pinned by
    `tests/tools/test_node_selection.py`.
  - ⬜ Incremental rebuild: an edit still tears down and rebuilds every category,
    not just the one that changed.
  - ✅ Target-size model in the benchmark (10 164 nodes / 29 084 frames):
    geometry 120 ms in 6 actors; `--gl` times a drawn frame. FXAA instead of
    SSAA above 5 000 elements: 85 → about 40 ms a frame on software rendering
    (about 25 fps without a GPU). Preparing the run of a 4 000-node model went
    from 4.4 to 1.3 s (joint coordinates read once per member layout, a
    plain cross product instead of `np.cross`).
  - ⬜ 30 fps on a real GPU at the target size is still to be confirmed on a
    desktop machine.

## Phase 8 — Earthquake Engineering 🟡
- ✅ `HystereticMaterial`, `BeamWithHinges`, `FiberSection` → all
  flowing into the runner, end-to-end pushover example
- ✅ Response spectrum generator + SRSS / CQC modal combination
- ✅ Ground-motion import via `PathTimeSeries` + `UniformExcitationPattern`,
  with an example wired up against the OpenSees A10000 record
- ✅ `ZeroLengthSectionElement` for moment-curvature workflows; closed-form
  verification example shipped
- ✅ `Concrete04` (Popovics) end-to-end: model → runner → UI form → tests →
  fiber-section cantilever example
- ✅ **Material Tester service** (`services/material_tester.py`) — headless,
  Qt-free; runs any uniaxial material through a monotonic or cyclic strain
  protocol in an isolated single-element model and returns the full
  stress–strain history.  Verified: Elastic linearity, ElasticPP plateau,
  Steel01 hysteresis energy (EPP formula, <1%), Concrete04 Popovics C1
  continuity; state-cleanup and interleave proofs.
- ✅ Python 3.12 venv migration, OpenSeesPy 3.8.0.0 live (2026-09-18).
  First run against the pin: unit 299/299, integration 53/55.
- ✅ Integration triage (2026-09-18): the 2 failures were a test-model error in
  `tests/integration/test_concrete04_runner.py`, not a solver regression. The
  base restraint `(True, True, True, False, False, False)` left rz free in 2D,
  so the "cantilever" was a mechanism that OpenSees 3.5.1 factorized by
  round-off luck and 3.8.0 rejects as singular. Fixed to the 2D fixed-base form
  `(True, True, False, False, False, True)` in the test and in
  `examples/concrete04_cantilever.py` (model regenerated). Integration 55/55.
  CI, ruff and mypy now target 3.12 only.
- ✅ Dependency lock file (2026-09-18): `requirements-lock.txt` recorded from
  `pip freeze --exclude-editable` on Python 3.12.10 + OpenSeesPy 3.8.0.0 after
  unit 299, integration 55 and GUI 181/181 (three per-file sweeps). Ruling: the
  interpreter-exit crash `0xC0000374` (2 of 117 GUI test processes, after all
  their tests had passed) is deterministic on the old py311 venv, so it predates
  the migration and does not block the lock. It is tracked under Maintenance
  below. The rollback venv `.venv-old-py311` and the stale `venv/` were deleted.
- ✅ **Material Tester dialog**: Qt front-end for the service above; live
  stress–strain plot with strain-amplitude and step controls. Define menu,
  Ctrl+Shift+T; three strain protocols, derived values and CSV export
  (2026-09-22).
- ⬜ Material Tester: tension-first and tension-only monotonic protocols; the
  service requires a negative `max_compressive`, so every protocol starts in
  compression today
- ⬜ Material Tester: `HystereticSM` support in the service (`_emit_uniaxial`
  branch and `SUPPORTED_MATERIALS` entry); the dialog leaves it off the list
  until then
- ⬜ Material Tester: user-defined strain histories (file import or asymmetric
  peak tables) and an option for equal strain increments on quarter and half
  branches
- ✅ Material Tester: `0xC000041D` seen once in 26 runs of
  `tests/gui/test_material_tester_dialog.py` (2026-09-22), when `testUniaxialMaterial`
  still ran in the GUI process; the status is an exception escaping a window callback,
  which is where that call ran. 1ec02c81 (2026-11-13) moved the test into the analysis
  child (`--material-test`). Slice 27 ran the box's loop on Windows with `-X
  faulthandler`: 0 crashes in 100 runs, and the child gives the in-process curves of
  Steel02, Concrete02 and an elastic material, monotonic and cyclic, with no difference
  at all (1e-12 asked).
- ✅ ISO-1 Seismic isolators, elastomeric bearings (2026-09-24, cloud-built
  on branch `cc/iso-1`, see the Windows verification box). Core elements
  `ElastomericBearingPlasticityElement` and `ElastomericBearingBoucWenElement`
  (2D and 3D): Kinit, Qd, alpha1, alpha2, mu, plus eta, beta, gamma for
  Bouc-Wen; P and Mz materials, T and My for 3D; optional orient, shearDist,
  doRayleigh, mass; validation of stiffness, strength, 0 <= alpha < 1,
  orient vectors and material references (additive, schema stays 2). The
  runner emits the live OpenSeesPy 3.8.0 signature and always writes the
  six -orient values (OpenSees 3.8 terminates the process on a zero-length
  bearing without them; there is no catalog stub for either element).
  Verified against the bilinear closed form: yield force Qd/(1 - alpha1),
  post-yield slope alpha1 Kinit, energy per cycle 4 Qd (u_max - u_y) within
  0.5 percent, Bouc-Wen with eta = 50 within 0.5 percent and closed, secant
  stiffness decreasing with amplitude; an isolated SDOF under a GM-3 sine
  stays bounded with periodic loops. Dialog Assign > Joint > Elastomeric
  Bearing with derived u_y, F_y and K_eff, line rendering, hover tooltip,
  property editor rows. Example `isolated_portal2d` (Example 1b frame on
  two isolators under BM68elc, peak isolator displacement about 1.35 in,
  superstructure drift 0.23 in against 0.68 in fixed-base).
  Ruling applied in the same phase: the TBDY vertical spectrum is defined
  only up to TLD (NaN beyond, plot stops, scaling refuses ranges past TLD).
- ✅ ISO-2 Seismic isolators, `flatSliderBearing` and `singleFPBearing` with
  friction models (2026-09-24, cloud-built on branch `cc/iso-2`, see the
  Windows verification box). Core `Project.friction_models` with
  `CoulombFriction`, `VelDependentFriction` and `VelNormalFrcDepFriction`
  (additive, schema stays 2), referenced by id from
  `FlatSliderBearingElement` (Kinit) and `SingleFPBearingElement` (Reff,
  Kinit), which share the bearing base of ISO-1 (P, Mz, T, My materials,
  orient, shearDist, doRayleigh, mass) plus `-iter`. Live OpenSeesPy 3.8.0
  signatures confirmed in separate processes; every hard exit found became a
  validator rule: OpenSees terminates the process (exit 255) on Coulomb
  mu <= 0, VelDependent muSlow or muFast <= 0 or transRate < 0,
  VelNormalFrcDep aSlow or aFast <= 0, a coincident-node bearing without
  -orient, and zero or parallel orient vectors; a bad friction model
  reference, a missing T or My in 3D and a three-value 2D orient raise a
  Python exception; Reff = 0 or Kinit = 0 make the analysis fail (NaN) and
  negative values give wrong-signed forces, so all three are positive
  fields; `-iter 0` fails the integrator. The runner emits `frictionModel`
  after the materials. Measured laws of the live build: VelDependent
  mu = muFast - (muFast - muSlow) exp(-transRate |v|); VelNormalFrcDep
  friction force a N^n with the rate alpha0 + alpha1 N + alpha2 N^2 and the
  cap maxMuFact muFast (OpenSees source). Verified against the Coulomb
  closed form at 10 and 25 slip displacements: flat slider rectangular loop
  at mu W (1e-6), pendulum loop with stiffness W / Reff (2 percent; the
  element takes the normal force on the curved surface, N = W + F u / Reff,
  reproduced to 1e-4) and intercept mu W, energy 4 mu W (u_max - u_y) per
  cycle within 0.5 percent; VelDependent reaches muSlow W and muFast W
  within 1 percent under imposed slow and fast velocities; a rigid mass on
  one pendulum free-vibrates at 2 pi sqrt(Reff / g) within 0.1 percent and
  stays bounded with periodic loops under a 1 Hz sine after a static gravity
  preload (peak 0.034 m literal, 5 percent). UI: Define > Friction Models
  (Material Library pattern, deleting a model in use is refused), the
  bearing dialog (Assign > Joint > Bearing) gains both sliding types with
  read-only slip displacement, restoring stiffness and isolated period in
  the project units, rendering, tooltip and property rows as ISO-1. Example
  `isolated_portal2d_fp` (the ISO-1 frame on two single FP bearings, mu 0.05,
  Reff 61 in, same record and scale): peak isolator displacement about
  1.42 in against 1.35 in with the elastomeric bearings, superstructure
  drift 0.22 in against 0.68 in fixed-base, residual offset 0.57 in.
- ✅ Process isolation: analyses run in a child process (2026-09-24,
  cloud-built on branch `cc/proc-iso`, see the Windows verification box).
  Found in ISO-2 Step 0: Analyze > Run went `MainWindow._on_run_analysis`
  to `RunAnalysisDialog` to `AnalysisRunner.run`, which moved an
  `AnalysisWorker` onto a `QThread` in the GUI process, so a hard exit
  inside OpenSees (measured with the ISO-1 coincident-node bearing and the
  -orient emission bypassed) terminated the application with exit code
  255 and no signal, traceback or atexit handler. Now: `AnalysisRunner`
  writes the pre-run snapshot `<stem>.run-snapshot.osmodel` atomically
  (temp file then rename) next to the project file, or
  `untitled.run-snapshot.osmodel` in the app data directory for a
  never-saved project, then starts `python -m opensees_studio.run` with
  `QProcess`. The CLI prints one JSON object per stdout line (log,
  progress, case_started, case_finished, error), sends fd 1 to stderr so
  OpenSees native output cannot corrupt the protocol, and exits 0 when
  every case ran (an early stop is a result), 2 on a Python-side analysis
  error, 3 on an invalid project or reference; anything else means the
  child died. Results travel through `services/result_store.py` (float64
  HDF5 plus manifest.json): thirteen example cases covering static, modal,
  pushover, transient and response-spectrum results match the direct
  OpenSeesRunner results with a tolerance of zero. The Run dialog shows
  step progress and has a Cancel button (terminate, kill after 1.5 s)
  that leaves the project unchanged; a non-zero exit or a dead child opens
  a non-blocking error dialog with the exit code, the last error line and
  the last 40 stderr lines while the window stays alive and the snapshot
  is kept. On open, a snapshot newer than the project file prompts
  "Restore unsaved changes from the last analysis run?" (restore loads it
  as unsaved changes, discard deletes it); a normal save or close removes
  it. `OPENSEES_STUDIO_IN_PROCESS=1` keeps the threaded in-process runner
  for debugging (no cancel). Overhead on the Linux container: about 0.37 s
  per run for process start, imports and result loading (cantilever static
  0.002 s in-process against 0.37 s in the child; ex1a_canti2d 1000-step
  transient 0.03 s against 0.39 s). Side finding: ARPACK keeps its start
  vector across eigen calls, so only the first eigen call of a process is
  reproducible; a second in-process call flipped mode signs, rotated the
  repeated eigenvalue pair of space_frame_3d and moved its SRSS result by
  0.27, which the child process avoids by construction. The unit suite
  now runs without any QT_QPA_PLATFORM setting (the five qtbot tests of
  test_grid_system.py moved to tests/gui).
- ✅ Modal determinism and CQC (2026-09-24, cloud-built on branch
  `cc/modal-det`, see the Windows verification box). Step 0 measured the
  eigen solvers in fresh processes (three calls each with wipeAnalysis
  between): ARPACK repeats differ by up to 2.0 in normalized mode shape on
  the examples (sign flips, the rotated repeated pair of space_frame_3d,
  the mirror tie of elastic_frame), fullGenLapack repeats are bit-identical
  everywhere, the two solvers agree on the eigenvalues to about 1e-13
  relative (shear frame 6.3e-7), and fullGenLapack costs 0.0013 s at 48
  free DOF, 4.8 s at 900, 57.6 s at 1764 and 657 s at 3402, against 0.42 s
  for ARPACK at 3402. symmBandLapack fails on every example (lumped mass
  leaves DOF massless). Ruling (c): `ModalCase.solver` defaults to `auto`,
  dense at or below `core.modal.DENSE_EIGEN_MAX_FREE_DOF` (500, override
  `OPENSEES_STUDIO_DENSE_EIGEN_MAX_DOF`), ARPACK above, where the analysis
  CLI runs every ARPACK case that follows an earlier eigen call in a fresh
  child process and relays its protocol; `genBandArpack` and
  `fullGenLapack` are honoured when chosen, `symmBandLapack` loads but is
  refused at run time, other names load with a notice and run with the
  routing; the solver used and the free DOF count travel in the results
  and the manifest and show in the results panel, the spectrum dock and
  the run log. Mode shapes are sign-normalized (largest absolute component
  positive, ties within 1e-9 to the lowest DOF index) and the modes of a
  repeated eigenvalue are made mass-orthogonal, because the dense solver
  returns a mass-oblique pair there (mass cosine 0.084 on space_frame_3d).
  Found on the way: `mass_participation` normalized with the excitation
  direction components only, so the two sway modes of space_frame_3d each
  carried 84 percent of the X mass (200 percent cumulative); it now uses
  the full modal mass (100 percent). `core.modal_combination` holds SRSS
  and CQC (Der Kiureghian, equal and unequal damping); CQC of a degenerate
  pair is invariant under rotation of the pair (below 1e-12 in the unit
  test, below 1e-10 relative on the real space_frame_3d output, 3e-10
  between the dense and the ARPACK basis) while SRSS moved by more than
  1 percent (12 percent between the two bases) until 0.0.57, which turns
  each repeated group so one mode carries the participation of the
  spectrum's direction (`core.modal.align_degenerate_modes`); SRSS is now
  basis-independent too. New response spectrum
  cases default to CQC with the case's modal damping (0 or empty stored as
  none, meaning the spectrum's damping; a CQC run never uses zero damping),
  saved cases keep their rule, and SRSS with a mode pair at frequency
  ratio 0.9 or above (case field `closely_spaced_ratio`) warns with the
  modes and ratios in the results, the panel, the dock and the log. Multi
  case CLI runs of space_frame_3d, cantilever, elastic_frame and a 900 free
  DOF synthetic grid routed to ARPACK match fresh-process references with
  a tolerance of zero. The eight modal examples store `solver: auto`
  (changed in place; a full regeneration would also move 28 files from
  schema 1 to 2, see Maintenance).
- ⬜ TBDY modal combination rule: engineer to confirm. TBDY 2018 asks for
  CQC across modes (and SRSS or the 100/30 rule across directions, which
  is out of scope here); confirm the rule, the damping (5 percent) and
  whether the closely spaced warning threshold of 0.9 matches the intended
  practice before response spectrum cases are used for TBDY checks.
- ✅ Material Tester runs OpenSees in a child process (0.0.58): the analysis
  CLI gained `--material-test ID --material-protocol JSON`, and the view model
  calls it through `test_uniaxial_material_in_child`, so an input that makes
  OpenSees hard-exit ends the child and shows its exit code and solver output
  in the dialog. `OPENSEES_STUDIO_IN_PROCESS=1` keeps the in-process call.
- ✅ ISO-3 Seismic isolators, `TripleFrictionPendulum` (0.0.13): the
  `TripleFrictionPendulumElement` link, Assign → Joint → Link (twoNodeLink / TFP).
- ✅ GM-1 Ground motions: import, metadata, catalog (2026-09-24). Core
  readers for PEER AT2 (NGA and old SMD headers), two-column
  time/acceleration with dt uniformity validation, and bare value lists
  with a user-given dt; format auto-detection with explicit override.
  Metadata: PGA with its time, PGV and PGD (trapezoidal integration,
  linear detrend of velocity as the stated baseline correction), Arias
  intensity, D5-95, total duration. Project catalog stores relative path
  plus sha256 content hash (CRLF-normalised), never sample values
  (schema_version 2); legacy embedded series migrate on load only when
  the source file is identified with certainty, otherwise the values go
  to a `<stem>.records/` sidecar at the next save (never overwriting
  different content). Missing or changed files flag the entry and the
  runner refuses that case with a clear message. Define > Ground Motions
  dialog: import, table with PGA and D5-95, pyqtgraph trace, remove,
  relink with the hash re-checked. No record data is bundled in the
  repo: PEER NGA terms do not allow redistribution, so tests generate
  synthetic records on the fly.
  Single-process GUI note: on a Linux container with the offscreen Qt
  platform, the whole GUI suite in ONE pytest process passed (192 tests,
  exit 0, faulthandler on, under 3 s), so the per-file recipe is a
  Windows/VTK-render-window constraint, not a universal one. The
  per-file recipe stays for the Windows dev machine.
- ✅ GM-2 Ground motions: response spectra, TBDY 2018 target, scaling
  (2026-09-24, cloud-built on branch `cc/gm-2`, see the Windows
  verification box). Core: elastic Sd, pseudo-Sv and pseudo-Sa by the
  Nigam-Jennings piecewise-exact recurrence (exact for the linearly
  interpolated record, no solver step, verified against Newmark average
  acceleration, PGA and PGD limits and the closed-form resonance
  magnification); TBDY 2018 horizontal design spectrum from SDS and SD1
  (TA = 0.2 SD1/SDS, TB = SD1/SDS, TL = 6 s) plus user period/Sa tables
  with log-log interpolation, stored as `target_spectra` on the project
  (additive, schema stays 2); scaling methods PGA, Sa(T1) and period
  range [a T1, b T1] with a uniform or individual factor and SRSS pairs,
  all comparisons in g via the record's `accel_units` and the project
  unit system (unknown units are refused with a message). Factors are
  written to `PathTimeSeries.factor` only, the one place a scale lives;
  records are never modified. Dialog: spectrum plot with target overlay,
  target editor, Scale panel with preview and one undoable Apply, units
  combo per record; absolute record paths from never-saved projects are
  re-anchored to relative on the first save. The preset "TBDY 2018
  (engineer to confirm)" (a = 0.2, b = 1.5, alpha = 1.3 for SRSS pairs)
  still needs an engineer's confirmation against the text of the
  standard before it is relied on; single-component alpha is the
  user's choice. `services/peer_record.py` now delegates AT2 parsing
  to the core readers (one AT2 parser). The 8 BM68elc examples were left
  at `accel_units="unknown"` and factor 1.0 here; the BM68elc box below
  records the later fix (record in g, factor from the project unit system).
- ⬜ Spectral matching (future): adjust a record in the time or
  frequency domain so its spectrum follows the target over a period
  range, writing a new record file into the catalog (records stay
  immutable, the matched record is a new entry with its own hash).
- ✅ GM-3 Ground motions: sine and sine-beat generator (2026-09-24,
  cloud-built on branch `cc/gm-3`, see the Windows verification box).
  Core `generators`: continuous sine with optional linear ramp-in and
  ramp-out (in cycles) and a sine-beat train (cycles per beat, number of
  beats, pause; each beat a sine under a half-sine envelope scaled to the
  requested peak), both returning `(dt, accel)` plus a descriptor that
  `from_descriptor` rebuilds. Core `TrigTimeSeries` (`timeSeries Trig`)
  with runner emission, verified against the same sine sampled as a Path
  series on an SDOF. Generated inputs are never catalog records: a plain
  sine is stored as a Trig series, a ramped sine or a sine-beat as an
  embedded Path series with `file_path="generated:<kind>"` and the
  descriptor in the new additive `generator` field (schema stays 2).
  Dialog: Generate… with live trace and spectrum preview over the current
  target, one undoable add; Edit… reopens the generator from the stored
  descriptor and swaps the series in place (undoable). The preset
  "IEEE 693 style (engineer to confirm)" (5 beats, 10 cycles per beat,
  2 s pause) still needs an engineer's confirmation against the text of
  the standard; all its values stay editable.
- ✅ GM-2b Ground motions: TBDY 2018 site coefficients, vertical spectrum,
  record-count warning (2026-09-24, cloud-built on branch `cc/gm-2b`, see
  the Windows verification box). Core `tbdy_site`: Tablo 2.1 (Fs) and
  Tablo 2.2 (F1) with clamped linear interpolation, site classes ZA to ZE
  (ZF refused with a message), DD-1 to DD-4 as labels only, and
  SDS = Ss Fs, SD1 = S1 F1; ported from the owner's cfs-egitim-app
  `core/seismic/tbdy_spectrum.py` (behaviour, not its 4 or 6 decimal
  rounding: corner periods stay exact). `TargetSpectrum` kind `tbdy2018`
  now takes either SDS and SD1 or Ss, S1, site class and DD label, storing
  inputs and derived Fs, F1, SDS, SD1 (additive fields, schema stays 2);
  new kind `tbdy2018_vertical` is the owner's SaeD (TAD = TA/3,
  TBD = TB/3, TLD = TL/2, 0.8 SDS plateau; since ISO-1 the spectrum is NaN
  beyond TLD, the plot stops there and scaling refuses ranges past TLD),
  validated on the owner's SAP2000 TSC-2018 DD-2 points. Period-range
  scaling carries a warning below 11 records (11 pairs in SRSS mode),
  shown in the Scale panel; the scaling still runs. Dialog: Ss, S1, site
  class and level form beside the SDS, SD1 form, vertical option, derived
  SDS, SD1, TA, TB read-only. The 8 BM68elc examples were fixed in the
  same phase (box below). Out of scope by ruling: AFAD grid lookup,
  reduced spectrum Ra and SaR, equivalent lateral force, load
  combinations, Chapter 10 checks.
- ⬜ AFAD grid lookup (optional extra, future): Ss, S1, PGA and PGV at a
  latitude and longitude by interpolation of the AFAD TDTH grid, as in the
  owner's cfs-egitim-app `core/seismic/afad_grid.py`. Needs the 2.2 MB
  grid JSON and scipy, neither in the base tier, so it would be an optional
  extra or a downloaded data file, feeding the Ss, S1 form of the target
  editor.
- ⬜ Reduced spectrum Ra and SaR (future, only if response spectrum
  analysis is added): TBDY 2018 Denk. 4.1 Ra(T) = D + (R/I - D) T/TB below
  TB and R/I above, SaR = Sae/Ra, with R, D and I typed by the user (the
  owner's structural-system table covers only the two CFS systems).
- ✅ BM68elc scale factor in the 8 Ex1a/Ex1b/Ex2/Ex3 earthquake examples
  (investigated 2026-09-24, fixed 2026-09-24 on `cc/gm-2b`). Ruling: physical
  consistency wins over fidelity to the original OpenSees scripts. The
  bundled originals apply the record with `-factor 1`
  (`examples/data/Ex1a.Canti2D.EQ.tcl.txt:68`,
  `examples/data/Ex1b.Portal2D.EQ.tcl.txt:77`) or with `-factor $GMfatt`
  where `GMfatt` is 1.0 and the comment says "data in input file is in g"
  (`Ex2a.Canti2D.ElasticElement.EQ.tcl.txt:190-191`,
  `Ex2b.Canti2D.InelasticSection.EQ.tcl.txt:214-215`,
  `Ex3.Canti2D.analyze.Dynamic.EQ.Uniform.tcl.txt:105-106`); `GMfact` (1.0,
  1.0 and 1.5) is set but never used and stays unused (1.0). The file peak
  is 0.0567 (`examples/data/BM68elc.acc`), so the record is in g. All 8
  projects use the in-kip unit system, so each script now sets the series
  factor to `gravity(UnitSystem.US_IN_KIP)` = 386.0886 in/s^2 (the g of the
  project unit system, not the hard-coded 386.4 the scripts use for mass)
  and marks the catalog entry `accel_units="g"`. The 8 `.osmodel` files were
  regenerated (diff: factor and unit, plus the additive `generator: null`
  and `target_spectra: []` fields the files had not carried since GM-2/GM-3).
  Measured peak |ux| (in) at the top node over the 10 s transient, every run
  converged (1000 of 1000 steps); the corrected values are asserted in the
  integration tests at 5 percent relative tolerance:
  | example | factor 1.0 (before) | factor 386.0886 (after) |
  |---|---|---|
  | ex1a_canti2d | 0.00339 | 1.310440 |
  | ex1b_portal2d (node 3) | 0.00176 | 0.680483 |
  | ex2a_canti2d_elastic_element | 0.00123 | 0.476742 |
  | ex2b_canti2d_inelastic_section | 0.00182 | 0.701343 |
  | ex2c_canti2d_inelastic_fiber_section | 0.00155 | 0.594721 |
  | ex3_canti2d_elastic_element | 0.00123 | 0.476742 |
  | ex3_canti2d_inelastic_section | 0.00182 | 0.701343 |
  | ex3_canti2d_inelastic_fiber_section | 0.00105 | 0.402587 |
  No example needed an xfail.
- ✅ Windows verification of GM-1, GM-2, GM-3, GM-2b, ISO-1, ISO-2,
  process isolation and modal determinism (cloud-built).
  All eight phases were built and tested in a Linux cloud container
  (offscreen Qt), so the Windows dev machine has to confirm them before
  `cc/modal-det` (which contains `cc/proc-iso`, `cc/iso-2`, `cc/iso-1`,
  `cc/gm-2b`, `cc/gm-3` and `cc/gm-2`) reaches `develop`:
  1. `git pull` on the Windows checkout, then `git checkout cc/modal-det`.
  2. Unit, integration and tools (all 45, gidopensees checkout present)
     on the Windows `.venv`. The integration run now asserts the corrected
     BM68elc peak displacements (8 examples, 5 percent tolerance) on the
     Windows OpenSeesPy wheel.
  3. GUI per-file sweep (41 files, `test_ground_motions_site_target.py`,
     `test_assign_bearing.py`, `test_friction_bearings.py`,
     `test_run_snapshot_recovery.py`, `test_child_process_runner.py` and
     `test_grid_system_gui.py` are new), recording the exit code of every
     process.
  4. Single-process GUI run (Check B) repeated on Windows with a
     10-minute timeout and `-X faulthandler`; note whether the VTK
     render-window crash near test 73 still occurs.
  5. `tests/integration/test_runner_trig_series.py` on the Windows
     OpenSeesPy wheel (Trig series emission against the sampled sine).
  6. Define > Ground Motions… on Windows, then the Generate… button in the
     top row of the Ground Motions window (not a submenu): the live preview must
     repaint while parameters are spun (pyqtgraph inside a modal dialog)
     and Edit… must reopen a stored sine-beat with its parameters.
  7. Define > Ground Motions target editor on Windows: the Ss, S1, site
     class form must show SDS 0.5850, SD1 0.1755 for Ss 0.45, S1 0.117, ZC
     and refuse ZF with a message; the vertical option must overlay SaeD;
     the Scale panel must show the record-count warning with 3 records.
  8. Open one regenerated BM68elc example (`examples/ex1a_canti2d.osmodel`)
     on Windows, run its transient case and confirm the top-node peak
     |ux| of about 1.31 in, read from Display > Time-History Plot… (node 2,
     DOF 1, Displacement); the GUI has no numeric peak readout.
  9. `tests/integration/test_elastomeric_bearing.py` and
     `test_isolated_portal2d.py` on the Windows OpenSeesPy wheel: the
     bilinear loop checks (0.5 percent) and the isolator peak of about
     1.35 in must hold on the Windows build of the bearing elements.
  10. Assign > Joint > Bearing (the ISO-1 label Elastomeric Bearing was
     renamed in ISO-2) on Windows: select two joints,
     create a Plasticity and a Bouc-Wen bearing, confirm the derived u_y
     and F_y, the hover tooltip over the bearing line, the property editor
     rows, undo, and that alpha1 = 1 is refused with the dialog kept open.
  11. Open `examples/isolated_portal2d.osmodel` on Windows, run Gravity
     then Earthquake, and confirm the base-node peak |ux| of about 1.35 in,
     read from Display > Time-History Plot… (node 5 Base-L, DOF 1).
  12. Ground Motions dialog with a vertical target: the overlay must stop at
     TLD and a period range beyond TLD must be refused with the message.
  13. `tests/integration/test_friction_bearing.py` and
     `test_isolated_portal2d_fp.py` on the Windows OpenSeesPy wheel: the
     flat slider plateau (1e-6), the pendulum slope (2 percent), the loop
     energies (0.5 percent), the VelDependent slow and fast forces (1
     percent), the pendulum period (1 percent) and the FP isolator peak of
     about 1.42 in must hold on the Windows build of the friction bearings.
  14. Define > Friction Models on Windows: add a Coulomb and a VelDependent
     model, edit mu with Apply, undo from the main window, and confirm that
     deleting a model referenced by a bearing is refused with the message.
  15. Assign > Joint > Bearing on Windows with the sliding types: create a
     flatSliderBearing and a singleFPBearing referencing the friction model,
     confirm the slip displacement, W / Reff and the period in the project
     units, the tooltip and property rows, undo, and that Reff = 0 is refused
     with the dialog kept open.
  16. Open `examples/isolated_portal2d_fp.osmodel` on Windows, run Gravity
     then Earthquake, and confirm the base-node peak |ux| of about 1.42 in,
     read from Display > Time-History Plot… (node 5 Base-L, DOF 1).
  17. Unit suite on Windows without any `QT_QPA_PLATFORM` setting
     (`pytest tests/unit`): 503 tests, no abort. The integration suite
     includes `test_analysis_cli.py` (subprocess exit codes 0, 2, 3 and the
     hard-exit hook 255) and `test_cli_result_parity.py` (thirteen cases,
     tolerance zero) on the Windows OpenSeesPy wheel.
  18. Normal run through the child process on Windows: open
     `examples/cantilever.osmodel`, Analyze > Run > Tip-Load; the console
     must show "Starting analysis process: ...python.exe -m
     opensees_studio.run", the progress bar must fill and the deformed
     shape must be available afterwards. Check that `sys.executable` is
     the `.venv` python.exe (with pythonw.exe the child is pythonw and the
     pipes still work, but confirm).
  19. Cancel a long transient on Windows: open `examples/ex1a_canti2d.osmodel`,
     raise the Earthquake steps to 2 000 000 in Analyze > Cases, run, press
     Cancel after the first progress update; the dialog must log
     "--- Cancelled ---" within about two seconds (terminate is WM_CLOSE on
     Windows and does nothing to a console process, so the kill after 1.5 s
     is the path that ends it), the window must stay responsive and the
     model unchanged.
  20. Hard-exit hook on Windows: in the shell set
     `OPENSEES_STUDIO_CLI_HARD_EXIT_AFTER=2` before `python -m
     opensees_studio`, run the ex1a_canti2d Earthquake case; the error
     dialog must show "exited with code 255", the stderr tail and the
     window must stay alive with the snapshot kept next to the project.
  21. Recovery prompt on Windows: with a long transient running, end the
     OpenSees Studio process from Task Manager, restart, File > Open the
     same project; the prompt "Restore unsaved changes from the last
     analysis run?" must appear, Yes must load the snapshot as unsaved
     changes (title marked dirty), No must delete the snapshot file.
  22. Overhead on Windows spawn: time Run to "--- Done" for the cantilever
     Tip-Load case in the child (default) and with
     `OPENSEES_STUDIO_IN_PROCESS=1`; Linux measured 0.37 s against 0.002 s,
     Windows process creation and the OpenSeesPy DLL load will be larger
     (expect one to three seconds); record the numbers here.
  23. Modal determinism suites on the Windows OpenSeesPy wheel: unit
     532 tests without `QT_QPA_PLATFORM` (`test_modal_core.py` and
     `test_modal_combination.py` are new), integration 128 passed and 1 xfailed
     (`test_response_spectrum_combination.py` is new, `test_runner_modal.py`
     gained the two-calls and elastic_frame tie tests,
     `test_cli_result_parity.py` the multi-case runs including the 900
     free DOF grid with `OPENSEES_STUDIO_DENSE_EIGEN_MAX_DOF=100`), GUI
     per-file sweep 230 tests in 42 files
     (`test_response_spectrum_warning.py` is new) with every exit code
     recorded. The dense solver on the Windows LAPACK: time the 900 free
     DOF grid (Linux 4.8 s per call) and record it here.
  24. Open `examples/space_frame_3d.osmodel` on Windows, run Modal-6: the
     results panel title must show "eigen solver fullGenLapack, 48 free
     DOF" and the console "Eigen solver: fullGenLapack (48 free DOF, dense
     at or below 500)."; the OpenSees banner "the 'fullGenLapack' eigen
     solver is VERY SLOW" may appear on stderr and must not reach the
     protocol. Eigenvalues 759.131 (twice), 909.129, 5363.81, 13863.9
     (twice).
  25. Run RS-X-SRSS on Windows: the results panel must show the warning
     "SRSS with closely spaced modes ... modes 1 and 2 (ratio 1.000)" and
     the console the same line; switch the case to CQC in Analyze > Cases
     (the damping field enables, 0 means the spectrum's damping), run
     again: no warning, roof node 12 U1 about 0.01404 m and U2 0.
  26. Analyze > Cases…, Add…, Type ResponseSpectrum on Windows: the new case
     must show CQC with the damping field enabled; choosing SRSS must
     disable it. Modal case dialog: the solver list must read Auto
     (fullGenLapack at or below 500 free DOF), genBandArpack,
     fullGenLapack, and a case saved with symmBandLapack must show
     "(not offered, refused at run time)" and fail its run with the
     positive definite mass message.
  27. Fresh-process re-exec on Windows: in the shell set
     `OPENSEES_STUDIO_DENSE_EIGEN_MAX_DOF=10`, then
     `python -m opensees_studio.run --project examples\space_frame_3d.osmodel
     --cases 2 4 --out out` must log "uses ARPACK after an earlier eigen
     call: running it in a fresh process" before case 4, exit 0, and
     `out\manifest.json` must list both cases with solver genBandArpack.
  28. Merge `cc/modal-det` into `develop` after everything is green.
  Closed 2026-09-28 on branch `verify/windows`, merged into `develop`:
  manual checks passed by the owner (R1 to R7 at 125 percent scale).
  Windows numbers: unit 558 passed, integration 136 passed and 1 xfailed,
  tools 31 passed and 14 skipped (no gidopensees checkout), GUI per-file
  254 tests in 44 files in 199.6 s with every exit code 0, GUI single
  process 254 tests in 49.6 s with exit code 0 (no VTK crash). The real
  OpenSees crash (bearing without `-orient`) reports exit code -1 with
  OpenSees' own message in the failure details, and the failure dialog
  opens in front of the run dialog. Six dialogs (bearing, Transient, Modal
  and ResponseSpectrum case forms, Ground Motions, Fiber Section Editor)
  now fit the screen and scroll, with warnings and refusals in a line
  outside the scrolling part. Plot axes show real values without SI prefix
  multipliers, and the solver-speed banner stays out of the GUI run log.
- ✅ Adopt the single-process GUI run as the default (49.6 s vs 199.6 s
  per-file on Windows); keep per-file as fallback. Closed 2026-09-28
  (`064f743`): CLAUDE.md and a new CI `gui` job run `pytest tests/gui` in one
  process, 255 tests in about 50 s against about 185 s per-file on Windows.
- ✅ File > Save As does not rebase relative record paths (resolve against
  the old project directory, store relative to the new one or absolute on
  another drive; test a record-backed project saved to a sibling folder).
  Closed 2026-09-28 (`1180164`): `save_project(previous_path=...)` rebases
  every catalog path, a missing record stays missing, 10 new tests.
- ✅ Campaign fix package (2026-09-29): the seven gaps that blocked the
  OpenSeesPy structural example campaign (`E:\osv-campaign\01-structural`).
  Every option offered was proven to take effect in OpenSeesPy 3.8.0 in a
  separate process; defaults and example files are unchanged.
  - ✅ Numeric input: one full-precision float field with scientific
    notation (examples 01 and 03, BUGS-001 and BUGS-003).
  - ✅ Results: significant-digits setting and full-precision CSV export
    with units (example 01, BUGS-001).
  - ✅ Geometric transformation assignment, Frame menu and Properties dock
    (examples 05, 06 and 07, BUGS-006 and BUGS-007).
  - ✅ Beam integration rule and points (example 07); CompositeSimpson not
    offered, the build gets its weights wrong for every count but 3.
  - ✅ Numberer and system in analysis cases (example 04, BUGS-005);
    `SparseGeneral -piv` not offered, the build always pivots.
  - ✅ Hardening uniaxial material (example 02, BUGS-002).
  - ✅ W-shape template in the fiber editor, equal to WFSection2d within
    3e-15 relative (example 07, BUGS-008).
- ⬜ IDA (Incremental Dynamic Analysis) batch runner
- 🟡 Fiber-section editor — exists for rectangular / circular sections;
  W-shape (wide flange) template done (2026-09-29); confined / unconfined
  visual presets pending

## Backlog (post Phase 8)
- ✅ Pre-analysis model validation: detect under-restrained or mechanism 2D/3D
  models before `ops.analyze` — Analyze → Check Model Stability (0.0.11): the
  singular values of the assembled stiffness, each zero reported as a mechanism
  with the joints and DOFs that move; the runner's DOF-coverage check lists the
  free DOFs nothing stiffens.
- ✅ Z as the elevation axis of every model (0.0.11): 2D models in the X-Z plane,
  file schema 3 converts older 2D projects on open (`core.plane`).
- ✅ Multi-selection editing in the Properties panel (0.0.11).
- ✅ Seismic loads by the equivalent lateral force method, ASCE 7-16 / TBDY 2018
  (0.0.12).
- ✅ Area loads: surface loads on shells, floor loads to frames, imposed
  displacements (0.0.12).
- ✅ IFC4 export, physical and analytical model (0.0.12).
- ✅ Groups, section cuts, interactive table editing, calculation report (PDF /
  HTML), support springs, modal damping (0.0.12).
- ✅ OpenSees command coverage (0.0.13): 24 more uniaxial materials and plate nD
  materials, twoNodeLink and Triple Friction Pendulum, LayeredShell / PlateFiber
  sections and RC fibre templates, formula time series and multi-support
  excitation, every solver option of OpenSeesPy 3.8, Custom OpenSees Commands, and
  a help glossary of every OpenSeesPy command.
- ⬜ ElastomericX / LeadRubberX / HDR isolators (vertical response not validated in
  OpenSees 3.8).
- ✅ Grid tools (0.0.14): radial grids, Grid Wizard, grid labels, Add Row that
  continues the grid, Show/Hide grids, Grid Line View (objects on one grid line
  within a window), selection-aware right-click menu.
- ✅ View toolkit and results archive (0.0.15): a second (third, …) viewport on
  the same model in its own window, sharing the selection; per-viewport
  visibility switches (grids, nodes, frames, shells, restraints, constraints,
  assignments, loads, labels, extrusions), hide selected and invert, zoom in/out
  and editable colours; only File and Help enabled until a project exists; every
  finished run appended to a queryable SQLite database (`<project>_results.sqlite`)
  with all node and element results; Analyze → Run All Cases and Run Selected
  Cases. Also fixes MP4 export failing on an odd viewport height.
- ✅ Results feedback (0.0.16): a caption in each viewport naming the case or
  combination on screen, Analyze → Delete All Results, and one run per case in
  the results database (re-running replaces instead of appending).
- ✅ Wait cursor (0.0.17) while the application starts, opens a project, runs an
  analysis or the stability check, or exports an animation, with a status-bar
  message and a counted nesting so it is restored exactly once. Also fixes the
  batch run actions staying disabled after a run.
- ✅ RC space frame example and span force fixes (2026-12-01):
  - ✅ Span forces apply the case's load factors (beam midspan 42.95 kNm, was 65.01 kNm).
  - ✅ Span forces keep the member loads of preload cases (midspan 42.95 kNm, was -60.26 kNm).
- ✅ Results of every case stay selectable after Run All.
- ✅ Transient video export uses one fixed scale for all frames.
- ✅ Load pattern label on the canvas is too large and looks static; redesign as a small unobtrusive overlay.
- ⬜ Modal case with a gravity preload (period under P-Delta; the tutorial gives 0.3162 s against 0.3153 s unloaded).
- ⬜ README screenshots retaken on a good-looking model.
- ✅ Application icon from docs/branding/.
- ✅ Ribbon alone on the first row at every display scale; stale saved layouts are ignored.
- ✅ English-only interface by default; translations live in data files, with guard tests.
- ⬜ Survey of external projects for ideas to adopt: sumonrh/OpenSeesStudio, jpreyes/portico-core, candidoalfilho/hyperframe, structureclaw/structureclaw (licence checked first for each).
- ✅ Span forces for every case type (slice 9). Proven against the same 3D frame with each loaded beam split in ten (`tests/integration/_span_reference.py`): both bending planes, both shears and torsion within 1e-6.
  - ✅ Tendon loads (9b22f693): the tendon's pressure and friction join the span loads; midspan M3 -23.88 before, 32.57 now, reference 32.57.
  - ✅ Staged cases (3741ae5f): each stage carries the loads of every stage up to it, its self weight weighs what it builds; midspan M2 of the beam built in stage 2 -11.10 before, 9.48 now, reference 9.48.
  - ✅ Pushover with its reference load on a span (cbe3225f): the load factor is stored per step (`PushoverResults.load_factor`, an older file opens without it); midspan M2 at the last step -89.19 before, 77.96 now, reference 77.96.
  - ✅ Diagrams for pushover, staged and transient steps in the GUI (356df55c), following the View toolbar's step arrows; modal and spectrum results keep the command greyed out with the reason. Transient recorders keep 17 digits (6 put a member 1e-4 off the reference).
- ✅ A member built in a construction stage on joints that have already moved is not exactly stress-free in OpenSees (slice 9; `staged_frame` missed its loads by 1.9e-7 in slice 21). Cause (slice 22): OpenSees subtracts the joints' displacement when an element is added, but its geometric transformation (and a truss) also builds the chord from the coordinates plus that displacement, so the member took the moved length and direction: its loads turned with it and its end forces balanced about the moved chord. Fixed (fc621dcc, after the staged run moved to `services/staged_run.py`, 6ef1dc62): while a stage adds a frame or truss, each moved joint stands at its coordinates minus its displacement. `staged_frame` balances to 1e-8, a beam built on a moved corner matches its ten pieces (`test_a_member_built_on_moved_joints_starts_stress_free_on_its_design_chord`).
- ✅ IFC import picks units from length alone (slice 8, ec9a2227). A kN-m model came back as N-m, and 7 of the 11 systems changed on an export and import. The import reads the length, force, mass, time and temperature units (`services/ifc_units.py`) and picks the system with the file's length and force; a mass unit without a force unit gives the force of that mass; undeclared units (newtons, metres) are named in the dialog and the import summary. Every system now round-trips with its coordinates, section properties, material values and loads.
- ✅ SAP2000 `.s2k` import picks units from length alone (slice 9, 9b279688). `KN, m` opened as SI (m, N), and 4 of the 11 systems changed on an export and import. The import takes the system with the file's force and length units (`core.units.system_of`, shared with the IFC import), keeps the temperature unit, and names what it assumed in the summary; every system now round-trips.
- ✅ Example scripts and the analysis child stop on the console encoding (slice 8, bd6955fd). building_office and warehouse_seismic raised `UnicodeEncodeError` on a Greek beta under cp1254, and 12 more under ASCII; the child wrote stderr in the console code page while its parents decode UTF-8. `opensees_studio.console.use_utf8_streams` is called first by every example, the child CLI, the batch CLI, `__main__` and the tools; `test_console_encoding.py` runs them under cp1254, cp1252 and ascii.
- ✅ `rc_frame_earthquake` proof (slice 8, 7ff18c16). The stop at step 193 was already fixed by c264814b (committed-stiffness damping; with `rayleigh_beta_k` it still stops at 98 of 400); the test now pins the peak roof displacement (1.644 in) and reruns the record nudged by 1e-9, which runs to the end with the same peak.
- ✅ GUI mouse-position tests at 125 percent display scaling (slice 15). Six tests (three object snaps, the working-plane centre, two draw-over-a-model clicks) passed VTK's device pixels where the canvas takes Qt's logical pixels, or the reverse; they now project with `ModelCanvas.to_logical_pixels` and pass at the native scale without `QT_ENABLE_HIGHDPI_SCALING=0`. The application picked the right joint and member at 125 percent; it was off by at most half a device pixel (the Y flip used `height() * dpr`, the projection was rounded), now exact. `test_canvas_pointer_scale.py` runs pick, snap and Zoom Window at 1.0, 1.25 and 1.5. The mouse wheel zoomed towards the view centre at every scale (VTK's trackball style); it zooms towards the pointer since slice 17 (7533f836).
- ✅ macOS warehouse truss drift (slice 7, 22f2218c). The verticals of the stiffening truss were pinned at both ends, so the bottom chord at z = 4.8 and its webs could swing about the top chord: the stiffness matrix had a zero eigenvalue (-5e-4 against 4.4e13, in X and the rotation about Y of the truss nodes on the ridge line), and the drift was round-off (LIVE 0.129 on Windows, 0.454 on macOS, up to 4.9 after a 1e-9 change of the data). The vertical at each frame is now a post framed into the rafter and the chord. `frame_vecxz` also broke the tie of a member along global Y by round-off (a purlin turned a quarter turn); the column vector now needs a margin of 1e-6. LIVE drift is 0.0065 on every platform, and `test_the_stiffening_truss_does_not_hang_on_round_off` holds it within 1 percent of a 1e-9 nudge. `test (macos-latest)` passed on the branch (run 46869860473).
- ✅ Linux GUI suite segfault (slice 4): a closed window left its render window to Qt's deferred delete, which ran inside the next test and crashed the next canvas's first render. `ModelCanvas.release` finalizes it when the window closes.
- ✅ Load pattern key is a small dropdown in the top-left corner, with a show/hide box per pattern, All and None, remembered per project for the session (slice 4).
- ✅ Project panel Edit button opens the editor of its category (slice 4).
- ✅ English guard builds 201 of 204 widget classes; the three left need analysis results (slice 4).
- ✅ Windows visual check of the pattern dropdown at 125 percent (slice 6): collapsed, expanded, two patterns hidden and with a result case on screen (the case label takes the corner); nothing clipped, misplaced or blurred, one line when collapsed, no change.
- ✅ Windows GUI ribbon Home width (slice 6). The Home page is 1250 px wide on Windows as on Linux; the Windows runner's screen is 1024 px wide and Windows caps the first resize past it, so the 1270 px shot measured a 1028 px window (1250 - 1024 = 226). The probe sets a minimum width, which Windows honours, and the test checks that every shot is as wide as it claims.
- ✅ macOS GUI ribbon tab offset (slice 7, a252ef08). QTabBar places its tabs by the style's `SH_TabBar_Alignment`, which the macOS style sets to centre, and the ribbon's tab bar took the whole row. The bar is now as wide as its tabs, with a stretch after it, on every platform (a proxy style would go stale when the dark theme swaps the style). `test_the_tabs_start_at_the_left_where_the_style_centres_tab_bars` forces the centred hint and fails without the fix (first tab at 184 px). `gui (macos-latest)` passed on the branch (run 46869860473).
- ✅ No links to personal websites in the project's pages: the README (English, Spanish) and the issue chooser lost the "Step-by-step guide" link to a contributor's site (slice 5).
- ✅ README screenshot: the current ribbon with the RC three-storey space frame solved and its moment diagram on screen, instead of the old load pattern text (slice 5).
- ✅ Tests never write into `examples/`: an autouse guard in `tests/conftest.py` fails the test that adds, changes or removes a file there; the report export tests work on a copy (slice 5).
- ✅ Duplicate "Properties | Project" tab bar over the Console (slice 6). Not in the application: Qt 6.12 makes a spare copy of a dock tab bar when a second tab group is built and on every restoreState, and removes it with deleteLater, which only an event loop carries out. The screenshot scripts pumped processEvents and kept painting it. `tools/main_window_screenshot.py` retakes the README image through a real event loop, and a GUI test fails when its settle step only pumps events.
- ✅ A canvas created right after another window closes can lose its gradient, text and overlays. Slice 22: reproduced under xvfb (a canvas left unfinalized in a closed window, once collected, leaves the canvas on screen drawing only its clear colour: gradient 59 to 0, corner label 2249 pixels to 0). The guard that releases a canvas when its window closes (`canvas3d/release_guard.py`, `tests/gui/test_canvas_release.py`) was taken out in pull request 66 for a macOS failure of `test_case_label.py` that was the test's own (fixed in pull requests 68 and 69). Slice 23 put it back unchanged (aa649872); the macOS GUI job passed with it in branch runs 47529106675 and 47529116667.
- ✅ A corotational truss that a construction stage adds on joints that have already moved is not stress-free (slice 22: 4.98e4 N). OpenSees' `corotTruss` takes its length from the coordinates and its strain from the whole displacement; slice 23 (41f03e72) wraps its material in an `InitStrainMaterial` that takes the strain of that displacement off (the exported script computes it when it runs), so the prop of `test_staged_construction.py` starts at 0.0 N where it had 49,789.9 N, and its staged reactions balance to 1e-8. A material the strain would take past its elastic range is refused, since `InitStrainMaterial` commits it at the opposite strain.
- ⬜ Remaining canvas text not yet in the new overlay style: force and contour colour bars, diagram extreme values, design ratio labels, node, element, grid, load value and triad labels.
- ✅ The icon source moved from branding/ in the repo root to docs/branding/.
- ✅ Release 0.0.83 (2026-12-02): PR 39 to 43 and slice 6.
- ✅ Old pushover result files (slice 10): a pushover result stored before 0.0.84 has no load factor per step; opening it puts a warning in the Results panel and once in the console, and the force diagram and the member diagram window say the case must be run again for correct span forces (`services.element_forces.stale_pushover_note`, fixture `tests/data/old_pushover`).
- ✅ Example batch 1 from AmirHosseinNamadchi/OpenSeesPy-Examples (slice 10; MIT License, notice in `examples/data/namadchi/LICENSE`). Each original script was run in OpenSeesPy 3.8.0.0 and its results kept at 17 digits (`tests/data/namadchi`), each example is built again through the interface's commands (`tests/gui/test_examples_command_layer.py`, byte-identical) and solved through the analysis CLI against the reference:
  - ✅ `elastoplastic_sdof` (transient, ElasticPP and elastic): identical.
  - ✅ `bathe_model_problem` (transient, imposed motion, Newmark and TRBDF2): identical.
  - ✅ `steel_mrf_2storey` (gravity, modal, pushover, time history; fibre columns, Bilin hinges): static, modal and pushover below 1e-14; time history 2.6e-7, from the convergence norm (max-norm in the script, 2-norm here; with the 2-norm the script gives 1e-14).
  - ✅ `curved_arch` (corotational snap-through, TRBDF2, 150 000 steps): 1.3e-8, round-off of the element's section form amplified by the snap-through; the script with the section form is matched exactly.
  - ✅ `steel_mrf_leaning_column` (NLSMRF: dispBeamColumn fibres, leaning column, Northridge): 2.2e-13, from WFSection2d against the same fibres as patches.
- ⬜ Example batch 2 from OpenSeesPy-Examples (slice 13), validated as batch 1; one left:
  - ✅ `double_layer_dome` (c1ed4d92; 3D corotational truss with consistent mass, eigen and transient): identical on Linux (eigenvalues, apex at all 800 steps, every free joint every 20th step), below 1e-12 on Windows, 1.4e-7 on macOS (its build's round-off at the 1e-7 unbalance; the application equals the script's calls on the same build). The script gives `timeSeries Path` both `-dt` and `-time`; OpenSees takes `-dt`.
  - ✅ `rc_frame_3d` (770093a7; FGU: gravity, modal, pushovers X and Y, time histories X and Y): gravity below 1e-17, modal 3.5e-15, time histories 4.7e-14, pushovers 9.7e-12. The members' vecxz are the original's through local-axis angles of 180, -90 and 90 degrees.
  - ⬜ OPEN: Elastic Response Spectra (300 SDOF time histories of El Centro, three damping ratios): not one model; needs a spectrum of a record computed by Newmark integration of SDOFs (or a parametric batch of SDOF cases), to be compared with the Ground Motions window.
- ✅ Quadrilateral fibre patch (slice 13, 69f05227): `QuadPatch` in the model, the file, the Fiber Section Editor with its preview, the runner, the script export and the Tcl import; clockwise, crossing, zero-area and re-entrant corners refused. A rectangle given as a quad gives the rectangular patch's fibres and moment-curvature with a difference of 0.0; a trapezoid gives OpenSeesPy's own fibres (0.0 through the runner, 5.6e-16 from `core.sections.quad`).
- ✅ Consistent mass on truss and corotTruss (slice 13, f361264c): `consistent_mass` (`-cMass`), left out of the file while off; the periods of a small space truss equal a direct script's (0.0) and are 22 % or more away from the lumped ones.
- ✅ Corotational truss forces (slice 13, 2f1ec7b7): `corotTruss` answers no `localForce`; static results held the global `eleForce` (the N diagram read the global X component) and a time history recorded nothing. Both now hold its `axialForce` in the truss layout (`services/truss_forces.py`).
- ✅ Force diagram colour bar (slice 13, 64b912e8): its range came from the polygons' averages, so a member in double curvature read +-7.59 beside labels of 251; it now reaches the largest end or station value.
- ✅ Tcl import of `patch circ` keeps its start and end angles (slice 13, 4170fb13).
- ✅ A time history records its supports' reactions (slice 21, a549a2bf): every joint that can carry one, with its hidden nodes, as OpenSees' `reactionIncInertia` (static reaction plus member damping and inertia at the support), in `nodes/<id>/reaction`; the Reactions panel shows the last step. They balance the loads, the inertia and the mass-proportional damping at every step of every example (`tests/integration/test_equilibrium.py`).
- ✅ Compare the double layer dome's and the RC frame's stored reactions with their scripts' reference reactions (slice 13 kept them): the references now also record OpenSees' `reactionIncInertia`, what the application stores, and match to 1e-12 (slice 25, d9d0c76d).
- ✅ A force diagram is coloured by the value at each vertex (slice 21, 813d6c41): a member in double curvature shows both signs.
- ✅ The SAP2000 export names what it does not carry (slice 21, 23860b8b): a truss is not written at all and the summary names it ("N Truss element"), a frame's consistent mass is named ("consistent mass flag"); `tests/integration/test_round_trips.py` fails on any difference after an export and an import that neither summary names.
- ⬜ The SAP2000 export writes only elastic frames and elastic shells: trusses (frames with both ends released), floor loads (area loads to frames) and the mass source have counterparts in S2K and are named but not written (slice 21, round trips; a feature).
- ⬜ IFC carries no mass, no analysis other than the static load cases, no ground motion, no diaphragm or joint constraint, and writes inelastic members as elastic: the summary names them (944fe51a); the application's own property sets could carry them back (slice 21; a feature).
- ⬜ The application writes no Tcl file (File → Export has the OpenSeesPy script only) and this container has no Tcl interpreter, so the Tcl export of the slice 21 audit has nothing to run; a Tcl writer is a feature.
- ⬜ Example source to solve next: the official OpenSees examples not yet in `examples/`.
- ✅ Convergence test norm type (slice 12, 7493d982): the stepped cases carry `test_norm` (2-norm default, max-norm, 1-norm), left out of the file at the default; only the five tests whose nType takes effect in OpenSeesPy 3.8.0 take one (NormDispIncr, NormUnbalance, RelativeNormDispIncr, RelativeNormUnbalance, RelativeTotalNormDispIncr). `steel_mrf_2storey`'s time history uses the max-norm of its script: 2.6e-7 before, 1.4e-14 now.
- ✅ `Bilin` is deprecated in OpenSeesPy 3.8.0; IMKBilin is offered (slice 13, 884e8c09): its 21 parameters in the model, the file, the Material Library, the runner, the script export and the Material Tester. Bilin still loads and runs; its form marks it deprecated and points to IMKBilin; nothing is converted. A cyclic test through the Material Tester matches a direct script with a difference of 0.0.
- ✅ An inline Path series keeps its kind on load (slice 12, e563a077): the migration of embedded record series ran on every file; it now runs only for schema 1 files, and every kind of series round-trips (`tests/unit/test_time_series_round_trip.py`).
- ✅ Elastic members are written with inline properties (slice 12, 52b41a6c): measured first on every validated example (official examples 1a to 4, the five from OpenSeesPy-Examples, the RC space frame); the forms differ by at most 7.6e-15 except `curved_arch`, which goes from 1.3e-8 to 4.5e-9 of its script (the rest is its three-point load).
- ✅ Zoom to extents on a model whose joints are all at one point (slice 10): the view fitted a box of 1e-10 and showed the inside of the axis triad; it now fits one unit of length.
- ✅ Pushover step count (slice 10): `int(target / step)` ran 2 steps for 0.3 / 0.1 and stopped at 0.2; a quotient within 1e-9 of a whole number is now that number.
- ✅ Run All in the window (slice 12, 57f4b3a1): the ten minutes did not reproduce. Run All of `steel_mrf_2storey` takes 13 to 15 s in the window against 10.5 s in the CLI; the ten minutes were `tools/main_window_screenshot.py` waiting on a run that failed for want of the record file it had not copied. The tool now copies record files and stops on a failure; the runner coalesces progress (one update per 50 ms) and splits the child's output once per chunk.
- ⬜ The results database is written on the GUI thread when a run ends: 3.0 to 3.6 s of the 13 to 15 s Run All of `steel_mrf_2storey` (mostly `results_db._padded`, 705 050 calls). Move it off the GUI thread or vectorise the rows (slice 12).
- ⬜ The 3D view redraws about five times a second while the window is idle (pyvistaqt's `auto_update`), 36 ms per redraw under software OpenGL: 81 redraws during the steel frame's Run All. Check whether the canvas still needs the timer now that it renders on demand (slice 12).
- ✅ NormDispAndUnbalance and NormDispOrUnbalance in OpenSeesPy 3.8.0 (slice 17, 64ae3e6b): the slice 12 note had it the wrong way round. Probed on Linux with a yielding two-bar truss, tolerance 1e-30 and 5 iterations: with only the tolerances and the iterations (what the cases sent) And prints "failed to get max iter and print flag" and Or "insufficient arguments", the test is not created and every step "converges" with OpenSees' default test whatever the tolerance; with a print flag, and with a print flag and a norm (0 or 2, also with maxIncr), both are created, print nothing and stop at the 5 iterations as they should (a reachable 1e-8 converges every step). The cases now send the print flag (`core.analysis.test_args`); `test_the_combined_tests_are_created_with_their_print_flag` fails without it.
- ✅ NormDispAndUnbalance and NormDispOrUnbalance accept a norm after their print flag in OpenSeesPy 3.8.0 but ignore it (slice 19, dc22d32b): one yielding step gives the same `testNorm` with nType 0, 1 and 2, so they are not offered a norm (`test_the_combined_tests_measure_the_2_norm_whatever_norm_they_get`).
- ✅ Menu order: Masonry before Help (slice 11): the menu bar and the ribbon tabs end with Masonry, Help, from `_build_menu_bar` and `RIBBON_LAYOUT`; nothing saves the order, so existing users get it too (`tests/gui/test_menu_order.py`).
- ✅ Release 0.0.84 (2026-12-02): slices 7 to 10.
- ✅ Fork sync 0.0.83 to 0.0.85 (pull request 53, merged at e61cf5a6; reviewed in slice 14): Design > Auto Select Sections, the steel check's design cache, strength memo and numpy station screen, the Report tab and Report Settings, the single member design sheet, one label per joint and element (`core.labels`), numbers shown with at most three decimals (`core.number_format`), envelopes that name what governs, empty cases and their twin combinations left out of a run (`core.combination_pruning`), Lx and Ly overrides, roof stiffeners and stiffer members framed in as bracing points. Checked after the merge:
  - ✅ Steel check speed: warehouse_eurocode 371 s to 10.6 s, warehouse_seismic 37.7 s to 1.9 s, warehouse_truss 42.9 s to 4.4 s; every member's ratio, status and unbraced lengths of the seven steel examples equal to main's to the last bit (0.0).
  - ✅ Every example regenerates byte-identical and every `.osmodel` in `examples/` round-trips byte-identical: labels and number display change no stored file.
  - ✅ Pruning keeps the load: with both EQ X patterns of `building_office` emptied, 48 of 68 combinations are twins, each with the same factored cases as the one it reads; none of the examples has a case or combination left out.
  - ✅ Fixed in review: an envelope kept no zero bound for a case without loads; Ctrl+C in the Results panel copied the rounded text; Auto Select offered a heavier shape to a passing member; the English guard now builds the member design sheet.
- ✅ Every table copies full precision (slice 17, 5a3906cd): `views/table_copy.py` is the one Copy; 24 tables in 20 windows were fixed (the Reactions panel, the design dialogs, Seismic Loads, Masonry, Ground Motions, the modal table, the Project panel, Duplicates, the AISC library, Batch Run, Performance) and each has a test that copies a value with a non-zero fourth decimal. Six editable tables that are read back on OK (footing columns, built-up plates, pile layers, influence line axles, stage durations, joint pattern values) showed rounded text that went back into the model; they now show every digit.
- ✅ Mouse wheel zooms towards the pointer (slice 17, 7533f836): `views/canvas3d/camera_zoom.py`; a joint or a working-plane point under the pointer moves at most 0.18 device pixels per notch at 1.0, 1.25 and 1.5 in both projections (10 to 36 before).
- ✅ Every child output reader splits once per read (slice 17, 6c0e8fb1): the batch runner and the stability check share `child_cli.LineSplitter` with Run All; 200 000 lines in one read take 0.5 to 0.9 s each, 113 s before.
- ✅ Copy takes every digit where the text is built in `core` (slice 19, ed7b72de and 2ffa6c51): `core.number_format.with_copy_text` builds the text twice and `fill`/`shown_number` carry the full text; Object Info, Typical Materials, the applied loads, the masonry conditions and joint reinforcement, the Check Model messages and the three lists copy every digit (`tests/gui/test_core_text_copy.py`).
- ✅ The Influence Line case form keeps the axles' digits (slice 19, 2b127718); `tests/gui/test_input_precision.py` types 15 significant digits into every numeric input of 205 windows and fails on any loss (a1b3bdeb).
- ✅ The performance monitor keeps three decimals of each time (`MetricSnapshot.as_dict`), so its table cannot copy more than that (slice 17). Fixed in slice 22 (387ef943): every time, event, memory figure and the uptime are kept as measured.
- ✅ Every OpenSees command form the application sends is created and acts (slice 19, dc22d32b): `tests/integration/test_every_command_form.py`. Refused forms fixed: `constraints Penalty` (45a76bd5), `integrator HHT alpha gamma`, static `DisplacementControl` and `ArcLength` with the increment alone (3476a24c), `constraints` after a pushover preload (45a76bd5) and for a second preload case (0a6b3313), `analysis Static` before the material tester's integrator (31ca5e0f). The runner, the stability check and the material tester stop on a refused command and name it (`services.ops_guard`, c7609d82).
- ✅ Every element, section and pattern class is built and run by `tests/integration/test_every_command_form.py` (slice 20, 539595fd), with a test that fails when a class of `core` is left out: the sections ElasticMembranePlateSection, LayeredShellSection, NonprismaticSection (in the form `materialize_nonprismatic` sends) and PlateFiberSection; the elements ElastomericBearingBoucWen, FlatSliderBearing, MVLEM, ShellDKGQ, ShellDKGT, ShellMITC4, ShellNLDKGQ, ShellNLDKGT, TripleFrictionPendulum and TwoNodeLink; every load kind of a plain pattern, the floor load and every dynamic pattern. OpenSees refused none of them; three were accepted and wrong, fixed below. No example uses them yet, so the every-example sweep still does not.
- ✅ CentralDifference runs with Linear (slice 20, 1c1d2bbc): the form switches the algorithm to Linear, and a case naming another stops at Run with that message (`core.analysis.transient_case_problem`). Linear runs 1000 steps and matches Newmark's peak within 1 %; Newton is refused.
- ✅ The runner's fallbacks send `algorithm NewtonLineSearch 0.8`, `algorithm Broyden 8` and `system BandGen`; they are created but not shown to act by a test (slice 19). Slice 22 (b8c93ab3): `tests/integration/test_runner_fallbacks.py` has a case for each of `Newton -initial`, `Broyden 8` and `NewtonLineSearch 0.8` on which the earlier ones fail and it converges, and one none saves; the results and the CLI log name the steps each saved and where a pushover stopped. `system BandGen` is not a fallback: it is the one step that clears the truss scratch (`_clear_truss_scratch`).
- ✅ An HHT alpha outside 2/3 to 1 is refused (slice 20, 65ec1e59): by the case form, by a notice when a file opens, and at Run (exit 2 in the CLI with the message).
- ✅ An Imposed Support Motion case under the Plain handler left the support still (slice 20, 8ddc75b6): it now runs with Transformation, as imposed joint displacements did. Results change for such cases; no example has one.
- ✅ A zero-length TwoNodeLink without an orientation gave NaN (slice 20, bd428fa0): it takes the global axes. A 2D link's orientation was sent unmapped and the dialog's own proposal for coincident joints ended the process ("invalid orientation vectors"); its local x is sent in OpenSees' plane (slice 20, 4a6a2fca).
- ✅ `ex4_portal2d_inelastic_section` flake closed, not reproduced (slice 20): its pushover and sine tests and its snapshot check passed 30 times out of 30 alone and 10 out of 10 with four CPU-bound processes beside them, on Linux with OpenSeesPy 3.8.0. Reopen with the failing log if it returns.
- ✅ Release 0.0.85 (2026-12-04, tag from the local Windows session): the fork sync 0.0.83 to 0.0.85, pull requests 54 to 56 and the fixes since 0.0.84.
- ✅ Release 0.0.86 (2026-12-04, patch, tag from the local Windows session): pull request 58, which fixes the six editable tables that saved rounded values and the NormDispAndUnbalance and NormDispOrUnbalance tests that were sent without the print flag since 0.0.13.

- ✅ Slice 21, results audit (what comes out): every example's exported script for every case reproduces the stored results to 0.0 (158 cases), the reactions balance the loads in every case type, every frame and bar class balances its own loads, and every example comes back from S2K and IFC or the summaries name what was lost (tests 3ef55e92, 6425ad7c, 23860b8b). Fixed: the transient script's preload, damping eigen call and removals (e0fe0dbf); the pushover and transient step fallback in the script (b3abeb97); a P-Delta case's script model (7f5ca64a); a response spectrum script's empty mode solves (cc7f35c2); transient reactions (a549a2bf); the force diagram's colours (813d6c41) and stated signs (6f9c9156); S2K frames turned by any angle (2d2cc21f); what IFC cannot carry, named, and weightless bars (944fe51a).
- ✅ `portal_pushover` step 100 was accepted by its `NormDispIncr 1e-6` test after one iteration (increment 1.1e-8 m) with 157 kN out of balance at joint 4 (slice 21). Slice 22 (e3dc58b1): a hinge changed branch in that update, which a displacement test never sees; the example tests its unbalance (NormUnbalance 1e-6 N), every stored step balances to 2.5e-13, and the equilibrium test lists no pushover step.
- ⬜ A pushover stores its base shear but no reactions, so its supports cannot be shown or balanced joint by joint (slice 21; the base shear balances the reference load at every step).
- ✅ The force diagram drew the axial force positive in compression. The owner's ruling (slice 26): tension positive, as in SAP2000 and ETABS, in every diagram, table, copy, export, report and legend (`element_forces.AXIAL_SIGN`); every design ratio of every example is bit-identical (6309f2dc).
- 🟡 The support reactions of an inelastic time history damped on the committed stiffness (`rayleigh_beta_k_comm`, or mode-1 damping, which uses it) carry Rayleigh forces on the stiffness committed at the end of the step: OpenSees' `Domain::commit` commits the elements, which sets the committed stiffness, before it runs the recorders, while the step was solved on the stiffness committed at its start. Evidence (slice 22): the residual is the same when the step is solved to NormUnbalance 1e-6, it is gone without damping (2e-11) or with initial-stiffness damping (7e-6), and an elastic model with the same damping balances to 5e-11. Five examples miss up to 3.2e-2 (`COMMITTED_STIFFNESS_DAMPING` in `tests/integration/test_equilibrium.py`, a strict expected failure). Open because the fix needs the start-of-step stiffness after the commit, which OpenSeesPy does not give: take the reactions before the commit, or keep the damping forces of each step. The owner's ruling (slice 26, 3cc8cca5): the result says so in a note, in the Results panel, on the case and in the report; the expected failure stays.
- ✅ An inelastic time history balanced only to 3.2 % (slice 21). Causes (slice 22, 5eaddb0a): damped on the current tangent (`rc_frame_3d`, `steel_mrf_2storey`), OpenSees accepts steps its NormDispIncr test passes while a joint is out of balance (8.5877 kN at step 2824 of `rc_frame_3d`'s X history, the same in the notebook run directly in OpenSeesPy); the test now requires such a step to be off by exactly OpenSees' own unbalance. Damped on the committed stiffness: see the open box below.
- ⬜ A time history with modal damping is not checked for balance: its damping forces are not Rayleigh forces at the joints (slice 21; no example has one).
- ⬜ The results database (`--record-db`) does not store a time history's reactions (slice 21).

## Defect phase

From slice 19 the work finds and fixes defects before any new feature. The audits
that are now permanent tests, each over every example so a new example is covered
by being in `examples/`:

- Inputs: every numeric input keeps 15 significant digits
  (`tests/gui/test_input_precision.py`, slice 19).
- Command forms: every OpenSees command form the application sends is created and
  acts, every element, section and pattern class is built and run
  (`tests/integration/test_every_command_form.py`, slices 19 and 20).
- Exported script: every case's script reproduces the stored results to 1e-9
  (`tests/integration/test_exported_scripts.py`, slice 21).
- Equilibrium: the reactions balance the loads (and the inertia and damping of a
  time history) at every step of every case type, and every frame and bar class
  balances its own loads with diagrams that follow its end forces
  (`tests/integration/test_equilibrium.py`, `test_element_equilibrium.py`, slice 21).
- Round trips: every example comes back from S2K and IFC, or the summaries name
  what was lost (`tests/integration/test_round_trips.py`, slice 21).
- Undo and redo: every command of the command layer (82, found from the
  `ProjectCommand` subclasses, so a new one fails until it has a case) undoes to
  the same bytes and redoes to the edited ones on a populated model, leaves nothing
  to redo after a different command, and keeps the dirty flag, the Model Explorer
  and the selection in step (`tests/gui/test_command_undo_audit.py`, slice 23).
- Dialogs: every widget the English guard builds (207 classes), on an empty model
  and on `building_office`, cancels and accepts unedited without changing the
  model, adding an undo entry, logging an error or raising
  (`tests/gui/test_dialog_audit.py`, slice 23).
- Save and load: every example and a model with one object of each of the 172
  storable classes save, load and save the same bytes; every older layout
  (`tests/data/schemas`) migrates once; a file that holds no project is refused
  with a clear message and leaves the open model as it was
  (`tests/unit/test_save_load_audit.py`, `tests/gui/test_open_damaged_file.py`,
  slice 23).
- Menu commands: every leaf of the menu bar and every ribbon button (found from
  the window, so a new command is covered by being declared) is triggered on an
  empty model, on `building_office` and on `space_frame_3d` solved, cancelled and
  accepted unedited: the model keeps its bytes and the undo stack stays empty
  (a command that makes something by design pushes one entry that undo takes
  back), nothing raises or logs an error, and a command with nothing to act on
  says so (`tests/gui/test_menu_command_audit.py`, slice 24).
- Unit systems: three structures (frames, a truss, a fibre section, masses,
  span and temperature loads, springs; static, modal, pushover and time history
  cases) written in each of the eleven unit systems give the SI results to 1e-9
  (the nonlinear pushover and the mode shapes to 1e-7, each with why); the unit
  factors match the units'
  definitions; the steel, footing and masonry checks give the same ratios; the
  tables, exports, report and docks follow the display units and leave the model
  as it was (`tests/integration/test_unit_systems.py`,
  `test_design_unit_systems.py`, `tests/gui/test_display_units_every_system.py`,
  slice 24).
- Invalid models: seventeen models with one defect each are named by Check
  Model, stopped by Run at the case with the cause and no result kept, and
  refused by the script export in the same words (or exported as the run's
  commands when only the solution shows the defect); six files holding values no
  model can are refused on opening with the field named
  (`tests/integration/test_invalid_models.py`, `tests/gui/test_invalid_model_run.py`,
  slice 24).

- Design checks: every check of the Design and Masonry menus against independent
  calculations written out from the clauses (and AISC Design Example F.3A), every
  limit state it implements governing once, each regime boundary on both sides,
  in US, SI and metric technical units (`tests/unit/test_audit_aisc360_ishapes.py`,
  `test_audit_aisc360_shapes.py`, `test_audit_aisi_s100.py`,
  `test_audit_aci318_concrete.py`, `test_audit_footings.py`, `test_audit_masonry.py`,
  `test_audit_connections.py`, `tests/integration/test_audit_steel_service.py`,
  slice 25).
- Steps out of balance: every accepted step of a static case solved by iteration, a
  pushover and a time history is measured, and a result off by more than 0.1 % of the
  step's largest support reaction says so (`tests/integration/test_step_balance.py`,
  slice 26).
- Canvas: what the canvas draws is read from the scene and compared with the model and
  the stored results for every example (joints, members, shells, supports, masses,
  loads, local axes, hidden objects, visibility switches, display units) and for seven
  solved ones (deformed shapes, mode shapes, force diagrams, contours, reactions)
  (`tests/gui/test_canvas_audit.py`, `test_canvas_results_audit.py`, slice 26).
- Files from outside: the importers read the OpenSees repository's 158 Tcl examples and
  buildingSMART's 30 IFC samples, or stop naming the file and the construct; damaged
  copies of a file of each kind (empty, truncated, cp1254, UTF-16, CRLF, CR, decimal
  commas, tabs, long lines) import or stop with a message
  (`tests/integration/test_outside_files.py`, slice 26).
- Report numbers: every number of the report page (English and Spanish), the Word
  report, the calculation memory in its four formats and the CSV table exports of a
  steel frame with design checks, an RC frame with pushover and time history and a
  building with footings is traced to the stored result or model value it shows
  (value, unit, sign, case, member), or allowed with a reason; envelopes, peaks and
  governing values against a brute-force scan (`tests/integration/test_report_numbers.py`,
  slice 25).

Slice 22 closed: the member built on moved joints in a staged case (fc621dcc, with
the staged run in its own module, 6ef1dc62), the runner's fallbacks, now shown to act and
reported (b8c93ab3), the performance monitor's three decimals (387ef943),
`portal_pushover`'s step 100 (e3dc58b1), the balance of inelastic time histories
damped on the current tangent (5eaddb0a), and the tolerance 1e-12 of four examples'
cases (dba72bc3).

Slice 23 closed: the canvas that lost its overlays after another window closed
(aa649872), the corotational truss added on moved joints (41f03e72), and what its
three audits found: the script export of a model with a corotational truss
(91ddb9f9), the selection that kept joints and elements an undo had taken away
(de6700fb), Assign Rigid Link with no joints (991ae885), the message for a file
that holds no project (4fcc1495) and the schema a migrated project carries
(cd6ca7aa).

Slice 24 closed: a dialog's OK that a menu controller turns into a command (the
menu command audit drives every controller), with what that audit found: Define
(62c7fa32), Edit (480c0da7, f44d2675), Assign (d868deea), File (3d888a4e) and
Design (12a6618e) commands that changed or pushed something when nothing was
edited. The unit system audit found the rounded g of the kip systems (e998a6d8)
and the footing limits that round-off moved (ff53fb55). The invalid model audit
found the script export of a heated member (51ddc4a1), the uniform load left on
a deleted member (3dec3d8d), what Check Model did not name (7d5c840e, 1f964f16,
52453e0d) and what Run stored although it only looked valid (d2030645,
ac3c448a, b8298fc2, 0c0970dd), and the run's errors now name their case
(88d5abb8).

- ⬜ Convert a model to another unit system. The application changes the
  *display* units, never the model's own, so the unit system audit writes each
  structure in each system from its SI definition instead of converting it
  through the application. Converting a model is a new feature (every field's
  dimension, the catalog sections, the records), not a defect.
- ✅ The exported script of a model only its solution shows to be singular (a
  mechanism's static case) stops after each step on an unbounded solution with the
  run's own message (`run_checks.UNBOUNDED_MESSAGE`), written into it as source
  (slice 25, 46fccd77); the invalid model audit runs those scripts.
- ✅ The exported script of a case with a temperature load adds the heated members'
  fixed-end forces to OpenSees' end forces after each step and reports them in
  `heated_end_forces` (slice 25, b563b675); the exported-script audit compares them
  with the stored end forces on `frame_2d`, since no example heats a member.
- ✅ A layout with every panel hidden (slice 24's macOS crash in `MainWindow.show()`).
  Reproduced on Linux under xvfb: hiding every panel, closing the window and
  building a new one from the saved layout does not crash there, but opens the
  window with no panel at all. `window_layout.restore` now takes such a layout as it
  takes an unreadable one and keeps the layout as built, so no platform shows a
  window without a panel (slice 25, e5f176f3, `test_ribbon_layout.py`). Slice 27 checked it on
  Windows through the real application with its own settings: every panel the View
  menu lists hidden (five; the Project panel is not in the list and stays), quit through
  File > Quit and started again, also maximised and after Reset Window Layout on a second
  run: each start opened a usable window, the maximised one maximised.
- ✅ The menu command audit drives Show Pushover Curve, Influence Line and Show Shell
  Contours: a fourth configuration, `portal_pushover` with a shell infill, an
  influence line case and a static case, solved (slice 25, 89ad5c34). It found
  Assign → Section and Material opening on the library's first entry instead of the
  selection's own (1a427c13).
- ✅ The dome's and the RC frame's time-history reactions are compared with their
  references (slice 25, d9d0c76d): the reference scripts also record
  `reactionIncInertia`, what the application stores (every other reference value
  came back identical), and the stored reactions match to 1e-12.

Slice 25 closed: what the design check audit found, against the clauses: the AISC 360
I-shapes (144df31b, a7d78723, d8a7e72e, f8b20928, 69b8152e), the other shape
families (3a591e85 to a36f539b), AISI S100 (0653df0e, 1e7f0453, ed0d3c2c), AISC 341
and the steel check pipeline (dfaca829, 3198122c, 4f7fcf7e, 40d51747), ACI 318
concrete (4337f604 to 4b9f52a5), footings (3ee0c647, aedc400e, 9b99aca1, 76a1e0b7),
connections (964ec402 to 6a38de13, and 5097a827), the masonry memory (0ab5b8c5,
26f0ff01); what the report numbers audit found (d545a58b to 5a104543, and
033f35cf); and the five boxes above.

### Limit states the design checks do not cover (slice 25 inventory)

Each check names in its notes what it leaves out where the user would otherwise
read a pass; the list is the audit's, by clause.

- **Steel frame check, AISC 360-16, I-shapes** (D2, E3, E4, E7, F2 to F6, G2.1,
  G6, H1-1, F1-1, C2.1b B1): G2.2 tension field action and G2.3 stiffeners
  (conservative), F13.1 holes in the tension flange, F13.2 proportions (a note with
  stiffeners only), H1.3 (conservative), H3 torsion (noted), H4, J10 concentrated
  forces, block shear, Cm of A-8-4 (Cm = 1, conservative). Assumptions: `h = d - 2 tf`;
  the torsional length Lcz is Ly whatever Ky (no Kz input); K1 of B1 is the K given.
- **Channels, tees, angles, HSS** (E3, E4, E7, F2, F6 to F10, G2 to G6): H3 for
  all (noted); single angles: F10-4 principal-axis bending, H2, F10-5b, E5
  (noted), unequal legs (refused); tees: minor axis by F6 analogy (noted), Cw kept
  in Fez; HSS: F7-7/F7-8 slender webs (noted, none in the catalog).
- **Cold-formed, AISI S100-16 DSM** (D2, D3, E2 to E4, F2 to F4, G2.1, H1, H2,
  I6.2.1, B4.1): G5 and H3 web crippling and H4 torsional loading (noted), F2.4.2
  and F3.2.3 inelastic reserve (conservative, noted), J6, shear lag of D3 (given by
  the user), kφ of sheeting (conservative), I6.2.2, I6.2.3, the lateral-torsional
  buckling of a zee about its weaker geometric axis; a plain channel's flange shear
  takes the web's kv (noted).
- **AISC 341-22 D1.1** (Tables D1.1a and b, Ca): the brace coefficients of cases 2
  and 3 and case 15 could not be checked against the 341-22 text (box below).
- **Storey drift** (ASCE 7 12.8.6): torsional amplification Ax (12.8.4.3) and the
  drift at the plan's corners (12.12.1.1).
- **Concrete Frame Check, ACI 318-19** (22.2, 22.4, Table 21.2.2, Table 22.5.5.1,
  22.5.1.2, 22.5.3, 9.6.3.4, 22.7.4.1, 9.6.1.2, 9.3.3.1, 10.6.1.1): slenderness 6.6.4
  (noted), torsion design 22.7.5 to 22.7.7 (flagged above the threshold), stirrup
  spacing 9.7.6.2.2 and 10.7.6.5.2, where Av,min is required (9.6.3.1), column ties
  and spirals (10.6.2, 25.7), the fy limits of 20.2.2.4 for longitudinal bars,
  crack control, development, splices and seismic detailing (in the help). The SI
  coefficients of 318M are used in every unit system.
- **Footings, ACI 318-19 and the soil**: moment transfer on an edge or corner
  perimeter (noted), top steel under net uplift ("requires verification"), the
  pedestal's own bearing, hooks and ψt/ψe of development, shear reinforcement;
  combined footings: overlapping perimeters, strap footings, net uplift. The
  SI-edition limits are used in every unit system (box below).
- **Base plates, DG1 and ACI 318-19 Chapter 17**: pullout, side-face blowout,
  ψec,N, anchor reinforcement, breakout in shear and pryout, the 0.80 grout factor,
  17.9 distances (noted), biaxial moment (reported), the weld and the grout.
- **Chapter J calculators**: J2.4 directional increase (conservative), J2.2b weld
  sizes, J3.7 combined bolt tension and shear, J4.1, J4.4, J4.5; bolt groups by the
  elastic method only (no instantaneous centre).
- **Shear tabs** (Manual Part 10): J3.3/J3.4 distances, the beam web at a cope, the
  support, the extended configuration (noted).
- **Gussets, SCBF joints, brace connections** (AISC 341-22): J4.4 for short gussets
  (conservative), Whitmore rupture, gusset block shear, the brace's bolts and welds,
  the uniform force method; SCBF joints and brace connections report demands, the
  gusset-to-flange weld is the one capacity checked.
- **RBS, AISC 358-22**: web plate bearing, block shear and slip (noted), lateral
  bracing at the RBS (noted); the column-beam ratio and panel zone live in the SMF
  table.
- **Masonry Simplified Check, NTC-M 2023**: the method's own scope (no torsion,
  overturning or flexible diaphragm); conditions a, g and h of 12.3.2.4.2 are listed
  to confirm.

### Boxes from slice 25

- ✅ The fibres of a Concrete Section Wizard section stopped at their centroids (φMn up to
  1.2 % high). The owner's ruling, precision over speed (slice 26, 0e7abd0c): the check
  integrates the patches' own shapes and solves for the neutral axis; φMn is within
  0.1 % of the closed forms for rectangles, T sections and circles in three unit
  families, and the check of `rc_frame_3d` takes 0.58 s instead of 0.31 s.
- ✅ The inch-pound edition of ACI 318 for US projects. The owner's ruling (slice
  26): ACI limits are evaluated with the SI formulas in every unit system, so a
  result never depends on the unit system. The concrete and footing checks say so in
  their notes, the report's footing chapter and the help, naming that the
  inch-pound formulas give values that differ by a percent or two (Grade 60 bars are
  413.7 MPa, below 420, so they get ρmin 0.0020 instead of 0.0018; Grade 80 gets
  ψg 1.3; spacing 450 mm against 18 in). No code change beyond the text.
- ⬜ AISC 341-22 Table D1.1a cases 2 and 3 (walls of HSS braces, 0.55/0.64 √(E/RyFy)
  and 0.038/0.044 E/RyFy) and case 15 (0.064, 1.67): the coefficients of the 2016
  edition are 0.65/0.76 and 0.053/0.062; the 2022 text was not at hand to confirm.
- ⬜ Steel frame check: Kz for the torsional buckling length (Lcz = Ly today,
  conservative for K < 1, short for a cantilever), and Cb with a user Lb override
  (taken from the automatic segment).
- ⬜ Single-angle members: principal-axis bending (F10-4) and H2, E5, unequal legs;
  HSS torsion (H3.1); AISI S100 H4. New features (the checks say they leave them out).
- ⬜ Base plate and connection limit states: breakout in shear and pryout (17.7.2,
  17.7.3), the grout pad factor (a grout flag), the instantaneous centre method,
  J3.7, gusset block shear and Whitmore rupture. New features.
- ⬜ Storey drift: torsional amplification Ax and the drift at the plan's corners.
- ⬜ The report shows no time-history peaks and no run warnings, the calculation
  memory's limit-state table has no unit column, and its footing chapter has no
  Spanish text. Features and translation, not wrong numbers.
- ⬜ Masonry Simplified Check: the eccentricity of 12.3.2.4.2 b is measured from the
  plan's centre (the code may mean the centre of shear); a parapet on the roof
  becomes a storey of its own (the check then fails, with wrong numbers); the 450 mm
  joint bar spacing of 6.5.3.2.1 was not confirmed against the 2023 text.

### Boxes from slice 26

Slice 26 closed four rulings of the owner: steps accepted out of balance are reported
(3cc8cca5), the axial force is shown tension positive everywhere (6309f2dc), the
concrete section capacity is within 0.1 % of the exact value (0e7abd0c), and ACI limits
use the SI formulas in every unit system (255bf48d). The canvas audit found overlays of
hidden objects (31022843), reaction rows read by the number of values (ce1dae64) and the
diagram's rounded labels and one-ended axial band (67c550bc); the outside files audit
found the Tcl reader's default `-ndf`, list commands, `fixX/Y/Z`, unnamed stops, encodings
and a quadratic line count (775db087), UTF-16 and tabbed S2K (13db0192) and an IFC
traceback (7cd61e07).

- ⬜ One-dimensional Tcl models (`model basic -ndm 1`): 9 of the 158 OpenSees examples
  (SDOF verifications). The project is 2D or 3D; a 1D model is a new feature. They stop
  with the file, the line and "Unsupported model: -ndm 1 -ndf 1".
- ⬜ Tcl arrays, `global` and `string` in the Tcl reader: `PortalFrame2d.tcl` builds its
  members from an array of W sections and imports its 24 joints with no member, the
  summary naming `array` (36), `global` (70) and `string` (70) as not imported. A new
  feature of the reader (1 of the 158 files depends on it for its members).
- ⬜ `sp` single-point constraints and imposed displacements in a Tcl pattern: 3 of the
  158 files (163 commands), named as not imported. A new feature of the reader.
- ⬜ IFC members carried only as meshes (`IfcTriangulatedFaceSet`, `IfcFacetedBrep`): the
  three `Building-Structural.ifc` of buildingSMART's samples (6 beams, 4 walls each) stop,
  naming the first entity and its shape; deriving an axis from a mesh is a new feature.
  None of the 30 samples has an analytical model.
- ⬜ IFC export of a large model is slow: 50 000 members did not finish within an hour;
  the import audit measured smaller files instead (see the slice 26 report). Not a wrong
  result; a performance defect to profile.
- ⬜ A joint's moment load is not drawn on the canvas (only its force arrow): the load
  audit compares force arrows; drawing moment arcs for loads, as the reactions have,
  is a new feature.
- ⬜ The Tcl reader skips `while` loops on purpose (they drive analyses) and says so; a
  model built in a `while` loop imports without those objects, named in the summary.

### Boxes from slice 27

Slice 27 ran on the owner's Windows machine. The Material Tester box is closed and the
layout box updated (both above). The S2K import was checked against files SAP2000 26.3.0
wrote itself: 17 models built through the OAPI in one SAP2000 instance (the two frame
and two truss templates, turned members, releases and offsets, joint supports, springs
and masses, ten section kinds with a taper, every frame load kind with temperature and
five combination types, modal, spectrum and nonlinear cases, diaphragms with a group and
a shell, and one frame in each of kN-m, N-mm, kip-in, kip-ft, kgf-cm and tonf-m). No
model file left the machine. Every file imports, none stops and none crashes; joints,
frames, restraints, releases, sections, patterns, loads and combinations equal the OAPI
record or the summary names the difference; coordinates, local axes and section
properties equal it to 1e-9; the sum of the reactions of each load pattern, run in the
application, equals SAP2000's to 4e-13 or better, except the tapered member (below).
Fixes: a partial fixity without `PartialFix` (fb27f8d0), projected gravity as SAP2000
writes it (8c24da6a), variable segment lengths (8340a462), areas without `NumJoints`
(4134b68b), unused materials named (5320bc81) and the taper's law named (3a418cde). A
visual pass at 125 % fixed a window that grew past the screen once a case was on show
(c08e56ad, d13b7b65), the colour bar's overlapping title and "357." labels (6cbae8f6),
and text cut in the concrete check, the Reactions panel and the Project tree (fea7335d,
0b36606a, f6f169be, 40f17a4e, abfbf9fd, f40be2c2).

- ⬜ S2K tables the import does not read, with how many of the 17 SAP2000-written models
  carry each (every one is listed under "Tables not read" in the import summary):
  frame insertion points and cardinal points (1), end length offsets along the member
  (1), frame auto mesh (17), groups (17, assignments 1), nonlinear static load
  application and parameters (1), the concrete column reinforcement of a frame section
  (1), material data beyond the basic mechanical properties: steel, concrete, rebar,
  tendon, von Mises, damping and acceptance criteria (17; rebar and tendon 1), time
  dependent frame and area properties (17; area 1), area design parameters and
  procedures (1), frame design procedures, load transfer options and output stations
  (17), coordinate systems other than the global one (17), functions of time history,
  power spectral density and steady state (17), analysis options (17), and preferences,
  display colours, project information, rebar sizes and the database tables (17, no
  model content). Constructs read but approximated or left out, each named: shear
  deformation of a frame with releases (3), a combination term on a case not imported
  (2), a nonlinear static case, a Range Add combination, a zero spectrum period, an
  out-of-plane release of a 2D frame, the drawn shape of angle, channel, tee and circle
  sections (properties kept; 1 each). An EI22 variation of its own is read since slice 28. Reading
  the offsets and insertion points first is what would change results.
- ✅ The nonprismatic variation law was not SAP2000's. By the owner's ruling (slice 28,
  517a5de1) EI33 and EI22 each vary linearly, by their square root (parabolic) or their
  cube root (cubic) along a segment and every other property, mass and weight linearly.
  The dead load reactions of the SAP2000-written taper differ by 2e-15 (5.9e-3 before) and
  the other 16 models are unchanged. The application's own tapers changed with it
  (`docs/results-changes.md`); no example has one. Still named by the import: absolute
  segment lengths alone that do not fill a member, for which the documentation gives no
  rule.
- ✅ A start crashed (`0xC0000005` inside the first `show`) with a layout saved by a
  maximised window that had grown past the screen: 17 starts in 20. Qt keeps a second copy
  of the state restored into a hidden maximised window and applies it in the first layout
  pass; the ribbon was placed after the restore, which freed the toolbar items the copy
  points to. The layout is now settled first and restored last (slice 28, 27949999): 0 in
  50 starts, and 0 in 8 each at 100 % and 150 %.
- ✅ The Reactions panel, the Results table and the report listed a joint held by a rigid
  diaphragm, an equalDOF or a rigid link as a support; they list the joints with a
  restraint or a support spring (slice 28, 8c08c64e).

These three fixes are released as 0.0.94 (2026-12-22).

Defect boxes still open, each with why:

- the support reactions of inelastic time histories damped on the committed
  stiffness (a strict expected failure): the fix needs the start-of-step stiffness
  after OpenSees has committed, which OpenSeesPy does not give; by the owner's ruling
  the result now carries a note;
- converting a model to another unit system: a new feature (box above);
- AISC 341-22 D1.1 cases 2, 3 and 15: the 2022 text is needed to confirm them (box
  above);
- Kz and Cb with an Lb override in the steel check: inputs the check does not have
  (box above);
- the masonry eccentricity reference, the parapet storey and the joint bar spacing:
  the code text is needed (box above);
- the limit states listed in the slice 25 inventory as not covered (single angles
  on principal axes, H4, anchor breakout in shear and pryout, drift Ax, time-history
  peaks in the report, and the rest): new features, each said in the check's notes
  where it would otherwise read as a pass;
- a pushover's reactions, a time history with modal damping, the results database's
  time-history reactions (slice 21 boxes): features the balance checks would need;
- slice 26's boxes above: 1D Tcl models, Tcl arrays, `sp` in Tcl, IFC meshes and moment
  load arcs are new features; the IFC export of large models is a performance defect
  still to profile;
- slice 27's box above: the S2K tables not read are new features; the end length offsets
  and insertion points are the first to add, because they change results.

## Fork intake

The source of truth for taking in the work of marcel1983's fork
(`marcel1983/opensees-studio`): 17 feature groups, 965 files, +350,004 and -2,290
lines against the common base `b90110e8` (his 0.0.85), measured on 2026-12-22 with
his `main` at `8a7cbc68` and ours at `18ccdcf5`. Every session on it reads this
section first and updates its boxes. Owner's rulings of 2026-12-22: all 17 groups
are wanted, and they enter whole, in one merge, not by cutting the history.

### Method

1. One integration branch, `intake/fork`, on origin; all intake work happens there.
2. `main` is frozen except for urgent fixes, and stays clean and releasable.
3. At the start of every session `main` is merged into `intake/fork`.
4. Every session ends pushed, with the CI workflow run on the branch (Actions → CI →
   Run workflow, branch `intake/fork`): the Linux suites, about 5 minutes. Windows is
   left for the end (owner's ruling, 2026-12-25): it runs once, on GitHub's machines,
   in slice I8 (the `full` box). No slice asks for a test run on the owner's computer.
5. One pull request to `main` at the end (slice I8), when every check and audit is green.

### Notes to the contributor

- 2026-12-22, [issue 85](https://github.com/ogunc/opensees-studio/issues/85): no
  rebase or force-push of his `main`, no merge into ours by himself. Its plan of small
  batches in commit order is replaced by the method above.
- 2026-12-22, [second note](https://github.com/ogunc/opensees-studio/issues/85#issuecomment-7953031872):
  the integration branch, the request to finish his own merge of `main`, and new work as
  small pull requests here meanwhile. If his merged branch is not ready by **5 January
  2027**, slice I1 starts from his `main` as it stands then.

His merge branch is `claude/project-thread-zxrq3s`. On 2026-12-22 its head is `963abd47`
(2026-12-19); it holds all of his `main` and ours up to pull request 78 (`737057f5`), so
it is 24 commits behind (17 without merge commits) and lacks the 0.0.94 fixes. Merging
today's `main` into it conflicts in 4 files (`CHANGELOG.md`, `docs/results-changes.md`,
`services/report.py`, `tools/mypy-budget.txt`) instead of the 57 of his `main`. It has no
CI run. It tracks no `.e2k` or `.s2k` file, its links, bundle id and CODEOWNERS follow
`main`, and it turns the axial sign in the five checks of slice I3; each of these is
still to be proven on `intake/fork`.

### What must hold in the merged tree

Owner rulings (slices I2 to I4):

- ✅ No link to a contributor's personal website.
- ✅ Repository links and Discussions point to `ogunc/opensees-studio`.
- ✅ The macOS bundle id is `io.github.ogunc.opensees-studio`.
- ✅ CODEOWNERS lists the owner only.
- ✅ The interface is English unless the user chooses a language; Spanish text only in
  data files.
- ✅ The Masonry menu stands before Help.
- ✅ Axial force is tension positive in everything shown, exported and fed to design
  checks.
- ✅ Tables copy and store full precision.
- ✅ ACI limits by the SI formulas in every unit system.
- ✅ No SAP2000 or ETABS model file is tracked (`.s2k`, `.$2k`, `.sdb`, `.e2k`); tests
  build such input at run time.
- ✅ `main`'s version numbers and CHANGELOG convention. His 0.0.86 to 0.0.93 are other
  releases than ours of the same numbers.
- ⬜ No attribution lines in commits and pull request descriptions.

Defect phase (slices I1, I5 and I6):

- ✅ Every defect-phase fix of December keeps its behaviour and its test. A test of
  `main` is never deleted or loosened to make the merge pass.
- ✅ Every permanent audit listed under "Defect phase" passes and covers the fork's new
  dialogs, commands, inputs, command forms and tables.

### Slices

In order, one box each, each small enough for one session (I6 may take more).

- ✅ **I1. Build `intake/fork`** (2026-12-25): `main` plus the contributor's merged branch, or his
  `main` head if his merge is not ready by the date above. Conflicts are resolved file by
  file with the table below: `main`'s rulings and defect fixes kept, his features fitted
  to them, and his own fixes kept where both sides fixed. Look also for what merges
  without a conflict: a trial merge taking `main`'s side of each conflict dropped 29
  imports. Done when the package imports, `ruff check` and `ruff format --check` pass,
  the type check is within its budget, import-linter and the file-size budget pass, and
  the test collection has no error.
  - Built from `main` at `f8d5dfaf` and the contributor's merge branch pinned at
    `64c02e14`, which holds his `main` up to pull request 524 and ours up to 86. Not in
    it: his pull requests 526 and 527 and whatever follows; they come in later as a
    second merge or as his own pull requests.
  - Resolutions: `CHANGELOG.md` was the only conflict; both sides' entries stay under
    Unreleased, ours first. The other files he resolved himself on his branch.
  - No test of `main` was lost without a replacement: 12 are gone by name (unequal angles
    are designed now, catalog materials run, spectra take several directions and preloads,
    two AISC examples follow the v15.1 numbers, footing uplift fails instead of asking for
    a verification) and 53 changed.
  - Changes of `main`'s tests to judge in the later slices: a chain of preloads freezes
    each one before the next (`test_span_forces_preload`, results changed); new projects
    default to AISC 360-22 and ACI 318-25; AISC 341-22 values of Table D1.1 (cases 2, 3
    and 6); the stiffening truss's verticals release M3 where `main` keeps them framed;
    `gravity()` of the kip systems is compared to 1e-7 where `main` asked for equality,
    and the ft-kip check is gone; an old file's fingerprint is matched by
    `fingerprint_matches`, no longer by equality; code spectra run on to 4 TL.
- ✅ **I2. Owner rulings restored**: the first group of the checklist, each with a test
  that fails without it (the axial sign is I3; model files and Spanish strings are I4).
  - Held already on his merge branch: links, bundle id, CODEOWNERS, menu order, version,
    SI formulas of ACI 318. `tests/unit/test_owner_rulings.py` reads each from the files.
  - Broken: about 25 of the fork's dialogs copied the rounded numbers their tables show,
    none had the full-precision Copy, and the Double Angles and Storey Checks dialogs gave
    a value back rounded to six digits. The Copy is attached by `FittedDialog` and
    `ParametricWizard` now, and `tests/unit/test_table_cells_keep_every_digit.py` reads
    every table of the views.
  - ACI 350 and 369 are written in inch-pound units in the code itself; the fork
    evaluates them so in every unit system, which keeps the ruling's purpose.
- ✅ **I3. Axial sign**: every design check and report of the fork reads tension positive.
  A check that reads it as compression positive merges without a conflict and gives wrong
  results. Known on his `main`: concrete piles (`services/concrete_piles.py`), column
  reinforcement (`concrete_reinforcement.py`), special frames (`concrete_special.py`),
  concrete walls (`concrete_walls.py`) and SMF joints (`smf_joints.py`). Search for the
  rest: every read of the `"N"` diagram and of `localForce`, among them `brbf_check`,
  `brbf_capacity`, `scbf_capacity` and `spsw_check`. Each is proven by a test with a
  member in tension and one in compression.
  - `tests/integration/test_axial_sign_design.py` gives every check a pulled and a pushed
    member, against hand calculations. Turning the sign of any of the 34 reads makes a
    test fail; the sign of his five corrected checks is right.
  - Wrong and fixed: the pier and spandrel table (P was compression positive), the ties
    of a pulled concrete column (Vc did not drop), the strips of a plate shear wall
    modelled both ways (pull and push cancelled out), and an error when a column is pulled
    past its bars with both moments. `main` has this last one too, until I8.
  - The concrete checks keep `Pu` compression positive, the convention of ACI 318, as the
    base plates of `main` do.
- ✅ **I4. Model files and the English guard**: the fixtures
  `tests/fixtures/e2k/two_storey.e2k`, `tests/fixtures/s2k/frame_3d.s2k` and
  `portal_2d.s2k` removed and built at run time under `tmp_path`, and kept out of the
  tip and of every bundle; the English guard green (about 350 source strings and 31 help
  lines on his `main`): Spanish strings moved to data files, code citations (RNC-07) kept
  as citations.
  - No model file is tracked, by name or by content. The history keeps five hand-written
    ones, without licence data; two of them are in `main`'s history already. The guard now
    knows the ETABS extensions `.$et` and `.edb` and a text ETABS signed.
  - The guard's list of Spanish words was short and missed about 60 texts, nearly all of the
    drawing sheets, which came out in Spanish whatever the interface. The sheets have an
    English text for every Spanish one and a Language list; the Spanish ones did not change
    (534 sheets of 102 models compared, texts and lines). The guard now takes its words from
    the Spanish texts themselves.
- ✅ **I5. Suites**: unit, integration and GUI green on Linux, on the branch's CI. Taken
  before I2 (owner's choice, 2026-12-25).
  - The first run had 30 failures. One was a defect of the application (the Live Load
    Reduction table copied rounded numbers); the others were tests and audit lists that did
    not know the other side's change.
  - The exact section capacity of `main` made the fork's concrete design six times slower
    (14 s to 90 s on `rnc07_ejemplo_iii_fundacion`); it is back at 21 s with the same
    results to the last bit.
- ✅ **I6. Core audits** (2026-12-25) green and extended to the new items, before the merge:
  - ✅ Inputs
  - ✅ Command forms
  - ✅ Exported scripts
  - ✅ Equilibrium, with the steps out of balance
  - ✅ Round trips
  - ✅ Undo and redo
  - ✅ Dialogs
  - ✅ Save and load
  - ✅ Menu commands
  - ✅ Unit systems
  - ✅ Invalid models
  - ✅ Existing design checks
  - ✅ Report numbers
  - ✅ Canvas
  - ✅ Outside files
  - Inputs, command forms, exported scripts, round trips, undo, save and load find new
    classes, commands and examples by themselves, so they cover the fork's.
  - New: `test_design_menu_audit.py` (every Design window on 13 solved models),
    `test_design_settings_kept.py` (accepting a window unedited keeps the project's bytes),
    `test_fork_design_units.py` (the checks of 22 structures in four unit systems),
    `test_fork_report_chapters.py` (8 design chapters in two unit systems, two languages and
    Word; the numbers are not traced to the check object, as `test_report_numbers.py` does
    for its three models), and every element class in the canvas audit.
  - Found and fixed: about 13 windows changed stored values; an angle's minor axis strength
    and the slenderness of a column depended on round-off; the shear of a girder at an axle;
    mirrored or clockwise plane and solid elements solved with the wrong sign; three kinds of
    link and bearing were not drawn; UTF-16 and decimal commas in ETABS files. No pinned
    result changed. `main` has the angle's defect too, until I8.
  - `main`'s own text of the 88 test files the fork changed was run on this tree and every
    difference read (`test_menu_command_audit.py` did not finish in that form; its version
    here passes). They are new code editions and defaults, moved functions, new menu items and
    examples. One hid a defect: a skewed member with released ends between two fixed joints no
    longer ran. It does again, and so does a beam between fixed joints, which `main` refuses.
  - Defaults of the fork that differ from `main`'s, for the owner to know: AISC 360-22 and
    ACI 318-25 in new projects, and the Warehouse Wizard's direct analysis ticked.
  - Equilibrium: six examples of the fork whose resultant cancels are measured against their
    forces instead, and the guyed mast is out of balance by up to 2e-3 of its load.
- ✅ **I7. "Not yet verified" mark** (2026-12-25): a registry of the fork's new design modules; the
  mark shown in each module's dialog, results and report section; a test that every
  design module is either in the verified list or carries the mark. A new edition or
  option inside a check that is already verified (AISC 360-22, ACI 318-25, EN 1993-1-1)
  is registered like a module.
  - The list is `core/unverified.py`: one entry per calculation, with its V box, files,
    windows, report chapters, tables of the calculation memory and, for an edition or an
    option, when a project uses it. Taking the mark away is deleting the entry and naming
    its files in `VERIFIED` there.
  - Shown at the top of each window (first and last page of a wizard), under the report
    chapter's heading, in the calculation memory and the member sheet, in the caption of the
    ratios and of a buckling or IDA case, in the title block of every drawing sheet, in the
    masonry memory and in the log after an ETABS import. In Spanish too.
  - `tests/unit/test_unverified.py` fails on a design file, a Design command, a window or a
    memory table that is in no list. New projects use AISC 360-22 and ACI 318-25, so their
    steel and concrete checks carry the mark until V4.
- ⬜ **I8. Windows, then the pull request to `main`**: the CI workflow with its `full` box
  on the branch, what fails on Windows fixed, and all of it green; then merged with a merge
  commit; a release with `main`'s next version number; the fork's CHANGELOG entries
  placed under that version.
  - 2026-12-25: the full run is green on `dd8cf5e0` (Linux on Python 3.12, 3.13 and 3.14,
    Windows in shards and in one process, headless). Windows had one failure, in four
    tests: with the fork's tabs a 900 px window needs the arrow Windows puts left of them.
  - A pull request took 11 minutes with the fork's tests. Its coverage counts lines with
    the interpreter's own monitoring (the full runs count branches too), a GUI job runs
    three shards and the report no longer repeats the concrete check.
  - Left: the owner's merge, then the release.

After the merge, each new module is verified against independent calculations, one
feature group per box, and its mark is removed when its verification is merged. The
groups that touch the existing building workflow come first, then the special
structures; the owner may change the order.

- ⬜ **V1. Group 12**: concrete design, composite beams, floor vibration, storey checks,
  wind loads.
- ⬜ **V2. Group 15**: BRBF, EBF, concrete walls, coupling beams, piles, buckling, energy
  balance, IDA, isolation.
- ⬜ **V3. Group 17**: ASCE 41, moment connections, area mesh, joists, slabs, SPSW,
  masonry walls, deck diaphragms, solids, Eurocode 3.
- ⬜ **V4. Group 16**: ETABS import, newer code editions, dampers.
- ⬜ **V5. Group 3**: double angles.
- ⬜ **V6. Group 5**: unequal angles, signs, stairs.
- ⬜ **V7. Group 6**: telecom towers, monopoles, guyed masts.
- ⬜ **V8. Group 7**: steel water tanks.
- ⬜ **V9. Group 10**: concrete tanks.
- ⬜ **V10. Group 11**: soil support, partitions and roof beams of concrete tanks.
- ⬜ **V11. Group 8**: bridges and transmission towers.
- ⬜ **V12. Group 9**: drawings, U-frames, wire sag.

Groups 1, 2, 4, 13 and 14 have no box: they bring no design module of their own, and the
audits of I6 cover them. The SEAOC examples of group 14 are the contributor's own
validation, so they do not replace an independent calculation.

### The 17 feature groups

In the order of his commits, up to `8a7cbc68`: 144 commits and 76 merge commits.
"Format" is the `.osmodel` file format, "pinned" a change of the pinned results
of an example, "Up to" the group's last commit on his `main`.

| # | What the user gets | Commits | Files | Touches | Up to |
|---|---|---|---|---|---|
| 1 | Member lengths back to automatic | 2 | 6 | none of these areas | `37e78b04` |
| 2 | Audit fixes, more catalog materials, gravity, recovery copies | 10 | 114 | format, runner, design | `3bb5aa09` |
| 3 | Double angles, Windows signing and version info | 4 | 44 | format, design, CI, packaging | `53439cc4` |
| 4 | Chained preloads, exported script fixes | 3 | 11 | runner, results | `f5fddc0f` |
| 5 | Workspaces, signs, stairs, unequal angles | 12 | 86 | format, design | `164e2e34` |
| 6 | Telecom towers, monopoles, guyed masts | 9 | 77 | format, design, pinned | `7687307d` |
| 7 | Steel water tanks | 4 | 43 | design | `84d98b66` |
| 8 | Bridges and transmission towers | 14 | 106 | format, design | `707f9e2f` |
| 9 | Drawings (DXF, PDF), U-frames, wire sag | 10 | 71 | format, design, pinned, adds `pymupdf` (AGPL) | `9e7c1cb7` |
| 10 | Concrete tanks | 10 | 51 | design | `7ad112ae` |
| 11 | More concrete tank work, a ribbon the user arranges | 11 | 77 | design | `369ee871` |
| 12 | Concrete design, quantities workbook, composite beams, storey checks, wind loads | 14 | 152 | format, design, pinned | `2e6a9f44` |
| 13 | His release 0.0.93 | 1 | 2 | version only | `2e6a9f44` |
| 14 | SEAOC validation examples | 3 | 77 | examples | `58850ed5` |
| 15 | BRBF, EBF, walls, piles, buckling, energy, IDA, isolation | 17 | 160 | format, stored results, runner, design, pinned | `04d49f30` |
| 16 | ETABS import, newer code editions, dampers | 5 | 55 | format, design | `d1d63c53` |
| 17 | ASCE 41, moment connections, area mesh, joists, slabs, SPSW, masonry walls, decks, solids, Eurocode 3 | 15 | 155 | format, runner, design | `8a7cbc68` |

### The 57 conflicting files

Our `main` against his `main`. "Ruling" and "fix" name what must survive the resolution;
"both" means each side fixed something and neither side can be taken whole. Paths without
a folder prefix of the repository are under `src/opensees_studio/`.

| File | Holds a ruling or fix | On our `main` | On his `main` |
|---|---|---|---|
| `.github/workflows/desktop.yml` | main | ruling: bundle scan for SAP2000 files; release flow | Windows signing |
| `CHANGELOG.md` | main | ruling: version numbers and convention | entries to place under the I8 version |
| `docs/architecture.md` | neither | text | text |
| `docs/results-changes.md` | both | record of results changed | record of results changed |
| `packaging/build.py` | main | fix: console encoding; icon | signing, version resource |
| `packaging/opensees-studio.spec` | main | ruling: bundle id, English by default; icon | version resource, his bundle id |
| `__init__.py` | main | ruling: version | version |
| `core/__init__.py` | neither | exports | exports |
| `core/analysis/__init__.py` | both | fix: integrator, constraint and HHT forms | fix: NaN refused; buckling, IDA, energy |
| `core/auto_select.py` | main | fix: inertias in project units | double angles |
| `core/design/aci318.py` | main | ruling: SI formulas; fix: section capacity, Vs, beam rules | reinforcement design |
| `core/design/aisc341.py` | both | fix: round HSS limits, Ca | fix: D1.1 limits, SCBF |
| `core/design/aisc360.py` | both | fix: tau_b, F5 rt, G2 clauses, number format | fix: zero-capacity ratios; more shapes, 360-22 |
| `core/design/combined_footing.py` | both | fix: shear section, punching at an edge | fix: NaN refused |
| `core/design/footing.py` | both | fix: contact share, limits within round-off, shear section | fix: NaN refused; top bars, pedestals |
| `core/frame_members.py` | neither | quadrilateral patches | large-model speed |
| `core/section_outline.py` | neither | quadrilateral patches | new shapes |
| `core/units.py` | both | fix: g of the kip systems, S2K force unit | the same g fixed another way; mass label |
| `core/warehouse_stiffeners.py` | both | fix: truss held out of plane | the same truss fixed another way |
| `data/help/design.footings.md` | main | ruling: SI formulas | new options |
| `data/help/design.steel_check.md` | both | text of the check fixes | text of the check fixes |
| `data/i18n/es.json` | main | ruling: Spanish only in data files | new entries |
| `services/calc_memory.py` | main | ruling: Spanish text moved to data files | new sections with Spanish in source |
| `services/concrete_design.py` | main | ruling: tension positive, SI formulas; fix: capacity | reinforcement design |
| `services/deformation.py` | both | fix: one scale across video frames | fix: animation scale |
| `services/design_i18n.py` | main | ruling: Spanish text moved to data files | new Spanish in source |
| `services/influence.py` | main | ruling: tension positive | bridge vehicles |
| `services/opensees_runner.py` | both | fix: steps out of balance, singular models, zero-length members | fix: chained preloads, case's own model; new cases |
| `services/opensees_script.py` | both | fix: heated members, mechanisms | fix: case's own model and preloads |
| `services/persistence.py` | both | fix: refusals with a message, schema in memory | fix: NaN and broken references, recovery copies |
| `services/report.py` | both | ruling: SI formulas; fix: supports only, steps out of balance | fix: audit F2; new sections |
| `services/report_i18n.py` | main | ruling: Spanish text moved to data files | new Spanish in source |
| `services/result_tables.py` | main | ruling: tension positive; fix: supports only | new tables |
| `services/results.py` | main | ruling: tension positive; fix: preload and pushover span forces | buckling, energy, IDA |
| `services/steel_design.py` | both | ruling: tension positive; fix: member labels, bolt holes | fix: SMF, SCBF and OCBF checks |
| `services/tcl_import.py` | both | fix: OpenSees examples, circular patch | fix: `expr` arithmetic |
| `viewmodels/analysis_runner.py` | both | fix: speed of reading the child's output | fix: bounded stderr |
| `viewmodels/stability_checker.py` | both | fix: speed of reading the child's output | fix: bounded stderr |
| `views/controllers/design.py` | main | fix: no change when nothing is edited | new Design commands |
| `views/controllers/display.py` | both | fix: old pushover results, video scale, cases selectable | fix: animation scale |
| `views/controllers/imports.py` | both | fix: Check Model names missing references | fix: audit F2; ETABS import |
| `views/dialogs/case_forms.py` | main | ruling: full precision; fix: command forms | new cases |
| `views/dialogs/concrete_design.py` | main | ruling: full precision; fix: cut columns, no change when unedited | new columns |
| `views/dialogs/project_info.py` | main | fix: no change when nothing is edited | design basis fields |
| `views/docks/results_panel.py` | main | ruling: full precision; fix: window width, notes on steps | new kinds of result |
| `views/main_window.py` | both | fix: saved layout crash, selection after undo, overlays | fix: recovery copies; workspaces |
| `views/ribbon/widget.py` | both | fix: tabs at the left edge on macOS | fix: one right-click handler; ribbon the user arranges |
| `tests/data/results_snapshots.json` | both | pinned results of the fixes | pinned results, new examples |
| `tests/gui/test_concrete_design_gui.py` | main | tests of the fixes | tests of the features |
| `tests/gui/test_results_precision_export.py` | main | tests of the ruling: full precision | tests of the features |
| `tests/gui/test_ribbon.py` | both | tests of the fixes | tests of its fix and features |
| `tests/unit/test_aisc341.py` | both | tests of the fixes | tests of the fixes |
| `tests/unit/test_footing.py` | main | tests of the fixes | tests of the features |
| `tests/unit/test_ifc_import.py` | main | tests of the fixes | tests of the features |
| `tests/unit/test_unit_systems.py` | both | tests of the g fix | tests of its g fix |
| `tools/file-size-budget.txt` | main | ratchet, measured again after the merge | ratchet |
| `tools/mypy-budget.txt` | main | ratchet, 148 | ratchet |

## Maintenance / debt
- ✅ 2026-12-22: `main` is protected by the repository ruleset `main`: a pull request, the green required
  check `test (ubuntu-latest, 3.12)` (it waits for `lint`, `checks` and every Linux shard) and the owner's review.
- ✅ Canonical float serialization in `.osmodel` (closed 2026-09-28; platform last-digit noise
  seen on 18 non-GM examples, 2026-09-24): regenerating every example on
  the Linux container changed only the last digit of some floats in 18
  non-GM `.osmodel` files (and moved them from schema 1 to 2), so the
  regenerated files were discarded and those 18 stay at schema 1 until a
  Windows regeneration. The cause was not investigated (candidates: libm
  differences in the derived values the example scripts compute). Options:
  round derived values in the scripts, or a tolerance-aware example
  round-trip check, so regeneration is diff-clean on both platforms.
  Closed 2026-09-28 (`dd67bf7`): the noise came from sin, cos and exp in 6
  scripts that synthesize time series, now rounded to 6 decimals there; all
  29 examples are at schema 2 and a unit test regenerates the committed bytes.
- ✅ GUI interpreter-exit teardown crash (`0xC0000374`): closed 2026-09-23.
  Root cause: `ProjectCommand` held a strong reference to its view model, which
  owns the `QUndoStack` that owns the command, so every dropped view model was
  a PySide6 cycle, and freeing many of them in pytest's final `gc.collect()`
  corrupted the heap. Fixed with a weak reference (`23ba1d9`) plus a
  session-end Qt/VTK teardown fixture in `tests/gui/conftest.py` (`3d02d77`);
  32 of 32 GUI files exit 0 in three consecutive per-file sweeps
- ✅ ruff tree-wide debt: closed 2026-09-18. CI scope (`src tests`), ruff
  0.16.8: `ruff check` 590 to 0, `ruff format --check` 241 files to 0, so both
  steps of the CI lint job pass. Path: mechanical sweep `e089aa7` (590 to 195),
  config rulings `843e40e` (to 55), E741 `59779d8` (to 50), B023 `069ea05`
  (to 41), reviewed unsafe fixes `d2480a3` (to 11), manual remainder `4ac6333`
  (to 0). Suites after the last step: unit 300 (one test added for the
  renderer closures), integration 55, tools 42, GUI 181/181 with all 31 exit
  codes 0.

  Config rulings in `pyproject.toml`: N802, N806, N815 ignored (engineering
  notation such as `E`, `I`, `A`, `Kinit`, `cR1` is the domain language);
  `allowed-confusables` = multiplication sign and Greek alpha, gamma, nu, rho.
  Real strays were fixed in the text instead: three U+2212 minus signs in
  `main_window.py` docstrings, one en dash in the Steel02 `R0` description.

  Suppressed by design, each with its reason on the line:

  | Rule | Count | Where | Reason |
  |---|---|---|---|
  | E741 | 6 | five integration tests, one example | `I` is the second moment of area, next to `A` and `E` |
  | RUF022 | 1 | `core/__init__.py` | `__all__` is grouped by domain under section comments; sorting scatters them |
  | UP042 | 1 | `core/units.py` | `UnitSystem` is serialized into `.osmodel` files |

  The SIM113 suppression on the transient step counter in
  `services/opensees_runner.py` was dropped on 2026-09-18: the counter is now
  read after the loop (see the `n_steps` box below), so the rule no longer
  fires.

  RUF012 needed no suppression: the three class-level lists are read-only
  constants and are now annotated `ClassVar[list[str]]`. B023: both helper
  closures in `ModelRenderer._build_grid` were only ever called inside their
  own iteration, and are now early bound through keyword defaults anyway.
  B905: all three `zip()` calls got `strict=True` (lengths proven equal).

  Outside CI scope, left as is: `ruff check .` reports 3 in `examples`
  (RUF046 twice, F841 once, all unsafe-fix class) and `ruff format --check .`
  reports 2 (python blocks inside `docs/adr/*.md`).

  Tooling: `codegen.py` runs `ruff format` on its output (`232a07b`); ruff is
  pinned to 0.16.8 in the CI lint job and in `.pre-commit-config.yaml`,
  matching `requirements-lock.txt`.
- ✅ catalog codegen is reproducible byte for byte (2026-09-18). The header
  stamp is derived from the source, never from the wall clock:
  `# Generated from schemas.json sha256:42032585df71, codegen v2`, that is the
  first 12 hex of the sha256 of `schemas.json` (CRLF normalised to LF, so
  Windows and Linux agree) plus `CODEGEN_VERSION` in `codegen.py`. Rule: bump
  the constant whenever a template changes. The switch rewrote exactly one
  header line in each of the 100 generated files; a second regeneration leaves
  `git status` clean. Guarded by `tests/tools/test_codegen_idempotent.py`.
- ✅ `TransientResults.n_steps` is the number of steps actually completed
  (2026-09-18); the requested count lives in `n_steps_requested`, and
  `early_stop` / `steps_summary()` make a short run visible in the results
  panel, the plot labels, the analysis log and the animation export. A run
  where no step converges raises instead of returning empty arrays. The class
  is not persisted, so there is no `.osmodel` or HDF5 schema change. The fix
  exposed the stall recorded in the next box, which the old count had hidden.
- ✅ `rc_frame_earthquake` covers the whole record (closed 2026-11-13). Root
  cause: the example put its Rayleigh coefficient in `rayleigh_beta_k`, damping
  proportional to the **current** tangent, while its docstring and the Tcl
  reference use the committed stiffness (`rayleigh 0 0 0 0.000625`). Once the
  concrete fibres soften, the current tangent changes inside every Newton
  iteration and so does the damping matrix, which is why every algorithm cycled
  without converging. Units, mass and ground-motion factor were consistent
  (kip-in, m = P/g and factor g with g = 386.4). With `rayleigh_beta_k_comm` the
  run completes 400 of 400 steps, peak |Ux| at node 3 1.644 in (1.1 % drift);
  it also completes with the Tcl test 1e-12 / 10, with the record scaled by 0.9,
  1.1 and 1.5, with 1e-6 g of noise, and at dt / 2 (1.650 in, 0.4 % apart).
  The `xfail` is gone, the drift bound is 2 % of the column height, and the
  CLI early-stop test builds the stalling variant itself. The history of the
  investigation follows.
- Former box: `rc_frame_earthquake` stalls at t = 1.93 s: the run completes 192
  of 400 steps (it was 98 before the case went from tol 1e-12 / 10 iterations to
  1e-8 / 50).
  - Since the input record was rounded to 6 decimals (2026-09-28, `dd67bf7`,
    at most 5e-7 g of change) the run stops at step 99 (t = 0.99 s, 98 of 400
    steps), the step the fallback chain used to pass. The cycle data below is
    for the unrounded record.
  - Cycle data at step 193 (`NormDispIncr`): plain Newton reaches an increment
    of 6.64e-6 at iteration 3 and stays frozen there for all 50 iterations,
    while the residual norm alternates 0.664 / 0.657 and never decays. Every
    fallback cycles as well, 1000 iterations each: `Newton -initial` ends at
    5.72e-6, `Broyden 8` repeats three values (2.35e-7, 9.58e-7, 6.84e-6),
    `NewtonLineSearch 0.8` ends at 1.24e-7 with the residual still at 0.11.
    Step 99 (t = 0.99 s) is passed only through the fallback chain.
  - First diagnostic question: model units and displacement magnitude. Node 3
    Ux reaches +/-1.5 in model units. If the model were in metres that would be
    a collapsed frame and the cycle would be physical. The example script
    reports its mass in kip*s^2/in, which points to kip and inch (about 1 %
    drift on a 144 in column), but confirm it and check the ground-motion
    scale factor (g applied twice or not at all), the mass and the unit system
    before touching algorithms.
  - Then candidate numerical routes: sub-stepping on failure, `KrylovNewton`,
    an `EnergyIncr` or `NormUnbalance` test, comparison against OpenSees Ex3.3.
  - The drift assertion (`|Ux| < 14.4`) tolerates that displacement and should
    be tightened once the example is sound.
- ✅ review analysis-case tol 1e-12 in `beam_quad_2d`, `ex1a_canti2d_eq`,
  `rc_frame_gravity`, `rc_frame_pushover` (scripts and their `.osmodel` files).
  The element-level `ForceBeamColumn` 1e-12 / 10 is the OpenSees default for
  the element's internal iteration; leave it. Slice 22 (dba72bc3): what was
  wrong is `ex1a_canti2d_eq`'s, whose cases use Linear, as its Tcl source does,
  which names no test (Linear never evaluates one): the 1e-12 came from no
  source; it keeps the default settings now, results unchanged. The other three
  keep their sources' 1e-12: it is reached in one to four iterations (to 1e-17
  and 4e-16), and `rc_frame_pushover` needs the fallback at the same three steps
  with 1e-8, 1e-10 or 1e-12, because its Newton cycles at 1e-3 there.
- ⬜ mypy debt: 148 errors, the ceiling in `tools/mypy-budget.txt`, which may only go
  down. CI enforces it since 2026-10-03 (`python tools/typecheck.py` in the `checks` job
  of every pull request).

## Out-of-scope (for now)
- ✂️ Code-checking (TBDY-2018, Eurocode 8). ASCE 41-23 is in scope since #436: the
  NSP target displacement (Design → Target Displacement) and the
  IO/LS/CP acceptance of steel (AISC 342-22) and concrete (ACI 369.1-22) beams and
  columns are in; joints, walls and slab-column connections are not.
- ✂️ Soil-structure interaction GUI beyond the solids of #450 (File → New
  Model → Soil Block: stdBrick, bbarBrick, SSPbrick and tri31 elements, the
  multi-yield soils in their elastic stage). Staged plasticity
  (updateMaterialStage) and u-p elements (QuadUP) are not in yet.
- ✂️ Cloud / collaborative editing
- ✂️ Native shell-element rendering / pre-processing (quads exist as a
  primitive, but a proper shell workflow is its own phase)
