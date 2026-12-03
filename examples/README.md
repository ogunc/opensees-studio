# Example models

Pre-built `.osmodel` files plus the Python scripts that produce them.
Each model is set up with whichever case types the post-processing
features need, so you can exercise the full GUI without manually
defining materials, sections, loads, and analysis cases.

## Files

| Model | Nodes | Elements | Cases | Best for demonstrating |
|---|---|---|---|---|
| `cantilever.osmodel` | 6 | 5 | Static × 2, Modal | Point & distributed loads, force diagrams, deformed shape, mode shapes |
| `portal_frame.osmodel` | 4 | 3 | Static, Modal, Transient | All Display features, simplest 3D |
| `simply_supported_load_patterns.osmodel` | 2 | 1 | Static × 5, combination | A 6 m simply supported beam with one load pattern per kind of member load (uniform, midspan point, two points, partial, triangular), each checked by hand in the script; Display → Show Load Assigns draws them all stacked in colours, one at a time, or one kind at a time |
| `space_frame_3d.osmodel` | 12 | 16 | Static, Modal, Transient (5% damping) | Realistic 3D rendering, multiple modes, damped EQ time-history |
| `building_3storey_diaphragm.osmodel` | 39 | 63 | Static × 2, Modal, Response spectrum (CQC) | Storeys from the Z grid, a rigid diaphragm per floor with its retained node at the centre of mass, mass source D + 0.3 L, the Storeys results tab (drift, storey and base shear) |
| `rc_space_frame_3storey.osmodel` | 19 | 24 | Static × 3, Modal, Response spectrum (CQC), Transient EQ | Solved from the author's tutorial, with credit to Dr. Wahab: [Three-Dimensional-Structural-Analysis-with-OpenSeesPy](https://github.com/Dr-Wahab/Three-Dimensional-Structural-Analysis-with-OpenSeesPy). The model was rebuilt with our own API and the ground-motion record comes from the author's script. A 6.5 × 4.8 m, three-storey concrete frame in kN and m with rigid diaphragms and P-Delta columns, gravity 1.2D + 1.6L, the equivalent lateral force on top of it and a 30 s record matched to the ASCE 7 design spectrum. `tests/integration/test_rc_space_frame_3storey.py` checks it against the numbers the tutorial prints |
| `elastoplastic_sdof.osmodel` | 4 | 2 | Transient × 2 | Solved from the example by Amir Hossein Namadchi ([OpenSeesPy-Examples](https://github.com/AmirHosseinNamadchi/OpenSeesPy-Examples), MIT License): the elastoplastic SDOF of Clough and Penzien under a pulse load, with an elastic twin; equal to the original script at every step (see below) |
| `bathe_model_problem.osmodel` | 3 | 2 | Transient × 2 (Newmark, TRBDF2) | Solved from the example by Amir Hossein Namadchi: the three-DOF spring chain of Bathe and Noh driven by an imposed displacement sin(1.2 t), where Newmark keeps a spurious high-frequency oscillation and the Bathe scheme (TRBDF2) damps it; equal to the original script at every step |
| `steel_mrf_2storey.osmodel` | 10 | 10 | Static, Modal, Pushover, Transient EQ | Solved from the example by Amir Hossein Namadchi, after the model of Fernando Gutierrez Urzua: a two-storey steel moment frame in kN and m with fibre columns, elastic beams with Bilin plastic hinges tied by equal-DOF constraints, P-Delta, gravity, two modes, a first-mode pushover to 0.5 m and a 121 s record after the gravity; compared with the original script case by case (see below) |
| `curved_arch.osmodel` | 21 | 20 | Transient (TRBDF2, 150 000 steps) | Solved from the example by Amir Hossein Namadchi, after Chandra et al. (2015): a clamped shallow steel arch in N and mm on a corotational transformation with consistent mass, loaded at the crown until it snaps through to its inverted shape at about 6.4 s; compared with the original script (see below) |
| `steel_mrf_leaning_column.osmodel` | 33 | 32 | Modal, Static, Transient EQ | Solved from the example by Amir Hossein Namadchi, after Kolay and Ricles (2016): a two-storey steel frame of displacement-based fibre members (WFSection2d layout) with a P-Delta leaning column tied to it, Rayleigh damping on the initial stiffness and three times the 1994 Northridge record (RSN960) after the gravity; compared with the original script at every step (see below) |
| `double_layer_dome.osmodel` | 390 | 1410 | Modal, Transient | Solved from the example by Amir Hossein Namadchi, after Namadchi, Fattahi and Alamatian (2017): a shallow steel dome of two layers, 1410 corotational bars with consistent mass, six modes and 800 steps of a harmonic load on the 180 joints of the top layer; equal to the original script (see below) |
| `rc_frame_3d.osmodel` | 8 | 8 | Static, Modal, Pushover × 2, Transient EQ × 2 | Solved from the example by Amir Hossein Namadchi, after the model of Fernando Gutierrez Urzua: a one-storey reinforced concrete frame in 3D with force-based fibre members (confined core, trapezoidal cover as quadrilateral patches, Concrete02 and Steel02), gravity, three modes, pushovers in X and Y to 0.1 m and the record in X and in Y after the gravity; compared with the original script case by case (see below) |
| `steel_frame_design.osmodel` | 9 | 10 | Static × 3, combinations × 3 | Design → Steel Frame Check (AISC 360-16) on W shapes from the Section Library, member overrides (Lb = 2 m on the beams), storeys for the drift check; walked through in [Tutorial 1](../docs/tutorials/01-steel-frame-design.md) |
| `warehouse_gable.osmodel` | 138 | 261 | Static × 2, combinations × 3 | What Define → Create Warehouse builds: a 20 × 30 m gable warehouse of six pinned-base portal frames, purlins and girts at 1.5 m, X bracing in the end bays, groups per kind of member, the RNC-07 light-roof loads on the purlins and the unbraced lengths for the Steel Frame Check (every second purlin has a stabilising angle; the cold-formed purlins and girts, checked by AISI S100-16, have the sheeting screwed to their outer flange and the purlins a line of sag rods at mid-bay) |
| `warehouse_wind.osmodel` | 239 | 454 | Static × 6, combinations × 11 | The Warehouse Wizard's wind page and end walls: a 24 × 36 m gable warehouse with end wall columns and their girts, stabilising angles on every second purlin and girt, and the four RNC-07 Título IV wind cases (zone 2, Group B, terrain R2) as pressures on the purlins, the girts and the end rafters, combined by RNC-07 Art. 15 with each wind in its own sign |
| `warehouse_truss.osmodel` | 440 | 1067 | Static × 6, combinations × 11 | The Warehouse Wizard with roof trusses: a 30 × 36 m gable warehouse of seven frames, each a Pratt truss (HSS chords, 1 m deep at the columns and 3.25 m at the ridge, a panel point under every purlin) on two pinned-base columns; bottom chord ties at the columns, the ridge and every fourth panel point with sway bracing in the braced bays, end wall columns that are the verticals of the end trusses, and the RNC-07 wind cases. Every case uses the sparse solver UmfPack |
| `warehouse_seismic.osmodel` | 158 | 301 | Static × 8, combinations × 31 | The Warehouse Wizard's earthquake page: an 18 × 30 m gable warehouse in Managua with the static NSCM 8.2.1 cases `EQ X` and `EQ Y` (a0 = 0.36667 g, site class C, risk category II, Ro = 2: c = 0.572 of the steel, the roof dead load and 0.3 of the roof live load, shared between the joints by weight and height), the four RNC-07 wind cases of zone 1, and the NSCM LRFD combinations with the earthquake both ways and the 100 % + 30 % rule |
| `warehouse_ash.osmodel` | 138 | 261 | Static × 3, combinations × 4 | The Warehouse Wizard's ash and snow page: a 20 × 30 m gable warehouse in Masaya with the volcanic ash load of NSCM 7.3 and RNC-07 Art. 14 (20 kg/m² of wet ash on the plan of the roof) in the case `ASH`, on the purlins, and the NSCM LRFD combinations, where the ash is a load of its own (CCV) |
| `warehouse_eurocode.osmodel` | 168 | 319 | Static × 17, combinations × 286 | The Warehouse Wizard with the design code EN 1990: a 20 × 30 m gable warehouse at 1 in 5 with the roof imposed load of EN 1991-1-1 (category H), the wind of EN 1991-1-4 (26 m/s, terrain II: wall zones A to E and roof zones F to J, four cases across the ridge and two along it per direction), the snow of EN 1991-1-3 (balanced and the two drifted arrangements) and the EN 1990 combinations, with the favourable permanent action for the uplift |
| `building_office.osmodel` | 67 | 120 | Static × 7, combinations × 68 | What `core.building.plan_building` (the generator behind Define → Create Building) makes of a few numbers: an 18 × 15 m concrete office building of three storeys in Managua (500 × 500 columns, 300 × 600 beams), a storey and a rigid diaphragm per floor with its retained node at the centre of mass, the slab and the NSCM office live load as two-way floor panels, the mass source D + 0.15 L, the NSCM 8.2.1 equivalent lateral force (a0 = 0.36667 g, site class C, Ro = 8, empirical period: Cs = 0.143) as `EQ X ±e` and `EQ Y ±e` with the 5 % accidental eccentricity, and the NSCM LRFD combinations with the 100 % + 30 % rule |
| `bridge_influence_line.osmodel` | 9 | 8 | Influence line | Three-span continuous girder (20 + 25 + 20 m), a unit load walked over 81 stops, the HL-93 design truck as the case's vehicle; Display → Influence Line plots any reaction or member force and envelopes the truck both ways |
| `sdof_pushover.osmodel` | 2 | 1 | Pushover, Modal | Monotonic pushover curve, HystereticMaterial |
| `portal_pushover.osmodel` | 4 | 3 | Pushover, Modal | Fiber sections, BeamWithHinges, nonlinear pushover with yielding |
| `ex1a_canti2d.osmodel` | 2 | 1 | Static preload, Pushover, Transient EQ | Original OpenSees Ex 1a with shared gravity, push, and earthquake cases |
| `ex1b_portal2d.osmodel` | 4 | 3 | Static preload, Pushover, Transient EQ | Original OpenSees Ex 1b elastic portal frame with distributed gravity |
| `ex2a_canti2d_elastic_element.osmodel` | 2 | 1 | Static preload, Pushover, Transient EQ | Variable-driven cantilever example with derived parameters |
| `ex2b_canti2d_inelastic_section.osmodel` | 2 | 1 | Static preload, Pushover, Transient EQ | First nonlinear cantilever with aggregated uniaxial section |
| `ex2c_canti2d_inelastic_fiber_section.osmodel` | 2 | 1 | Static preload, Pushover, Transient EQ | Fiber-section cantilever with coupled axial-flexural nonlinearity |
| `ex3_canti2d_elastic_element.osmodel` | 2 | 1 | Static preload, Pushover, Transient EQ | Example 3 elastic build with unit-scaled parameters |
| `ex3_canti2d_inelastic_section.osmodel` | 2 | 1 | Static preload, Pushover, Transient EQ | Example 3 aggregated-section nonlinear build |
| `ex3_canti2d_inelastic_fiber_section.osmodel` | 2 | 1 | Static preload, Pushover, Transient EQ | Example 3 fiber-section nonlinear build |
| `ex4_portal2d_elastic_element.osmodel` | 4 | 3 | Static preload, Pushover, Transient sine | Example 4 elastic portal frame with separated build/analysis workflow |
| `ex4_portal2d_inelastic_section.osmodel` | 4 | 3 | Static preload, Pushover, Transient sine | Example 4 aggregated-section portal frame variant |
| `ex4_portal2d_inelastic_fiber_section.osmodel` | 4 | 3 | Static preload, Pushover, Transient sine | Example 4 fiber-section portal frame variant |
| `ex1a_canti2d_eq.osmodel` | 2 | 1 | Static preload, Transient EQ | OpenSees Ex 1a style gravity + base excitation workflow |
| `eigen_two_storey_shear_frame.osmodel` | 6 | 6 | Modal | equalDOF floor constraints, mode shapes, eigenvalue workflow |
| `eigen_two_storey_one_bay_frame.osmodel` | 6 | 6 | Modal | classic elastic frame modal example, sway mode shapes |
| `concrete04_cantilever.osmodel` | 2 | 1 | Static (gravity), Pushover | Popovics Concrete04 fiber section; proof-of-concept for the Concrete04 end-to-end stack |
| `isolated_portal2d.osmodel` | 6 | 5 | Static (gravity), Transient EQ | Example 1b frame on two elastomericBearingPlasticity isolators under BM68elc; isolator hysteresis, base slab equalDOF |
| `staged_frame.osmodel` | 9 | 10 | Staged construction, Static | Two-storey concrete frame built storey by storey (each storey carrying its own weight, then finishes) next to the same loads applied at once: roof movement since built, beam moments that differ |
| `isolated_portal2d_fp.osmodel` | 6 | 5 | Static (gravity), Transient EQ | The same frame on two singleFPBearing isolators (Coulomb friction model, Reff 61 in) under the same BM68elc record and scale; companion of isolated_portal2d |

## Quick tour

### 1. Force diagrams — `cantilever.osmodel`
```
File → Open → cantilever.osmodel
Analyze → Cases  → run "Tip-Load"
Display → Show Force Diagram → component "M3" → linear moment, max at fixed end (50 kN·m)
                              → component "V2" → constant -10 kN along the whole span
                              → component "N"  → ~zero (no axial load applied)
                              → component "T"  → ~zero (no torsion → console hint, no diagram)
Display → Show Deformed Shape  → classic cantilever curve
```
The load is applied along the global Y axis (perpendicular to the beam,
in the horizontal plane). With the default 3D vertical-reference
convention this gives V2 / M3 — i.e. the "in-plane bending" pair.

**Distributed load (UDL) variant** — run the second case to see a
parabolic moment diagram:
```
Analyze → Cases → run "Uniform-Load"
Display → Show Force Diagram → M3 → parabolic, max 25 kN·m at fixed end
                              → V2 → linear, max 10 kN at fixed end
```

### 2. Mode shapes — `portal_frame.osmodel` or `space_frame_3d.osmodel`
```
File → Open → space_frame_3d.osmodel
Analyze → Cases  → run "Modal-6"
Display → Animate Mode Shape → mode 1 = X-sway, mode 2 = Y-sway
                             → ▶ Play, scrub timeline, change scale
```

### 3. Time-history & hysteresis — `portal_frame.osmodel` or `space_frame_3d.osmodel`
```
File → Open → space_frame_3d.osmodel
Analyze → Cases  → run "EQ-4s"  (~5-10 sec on a modern laptop)
Display → Time-History Plot
   - Node 12 (roof corner) + DOF 1 (X displacement) → "Add trace"
   - Node 9 + DOF 1 → another trace, compare phase
Display → Hysteresis Plot
   - X = Node 12 / DOF 1, Y = Node 12 / DOF 3 → orbit
```

### 4. Pushover — `sdof_pushover.osmodel`
```
File → Open → sdof_pushover.osmodel
Analyze → Cases → run "Push-X"
Display → Show Pushover Curve
   → linear segment from origin, then softens through yield
```
Note: this demo keeps the column elastic (proper nonlinear hinges require
BeamWithHingesElement with fibre sections — infrastructure is in place,
fibre-section editor is future work).

### 5. Nonlinear pushover with fiber hinges — `portal_pushover.osmodel`
```
File → Open → portal_pushover.osmodel
Analyze → Cases → run "Push-X"
Display → Show Pushover Curve
   → initial linear stiffness, then yield plateau as base hinges form
   → peak base shear corresponds to concrete crushing + rebar yield
```
The columns use BeamWithHingesElements with FiberSections (concrete core
+ rebar layers) wrapped in a SectionAggregator (torsion spring).

### 6. Gravity + time-history chain — `ex1a_canti2d_eq.osmodel`
```bash
File → Open → ex1a_canti2d_eq.osmodel
Analyze → Cases → run "Earthquake"
Display → Time-History Plot
   - Node 2 + DOF 1 (Ux) → horizontal response of the cantilever tip
   - Node 2 + DOF 2 (Uz: a 2D model lives in the X-Z plane) → verify gravity stays essentially locked
```
This model is intentionally tiny but important for workflow coverage:
it demonstrates the general transient recipe of
`Static preload → loadConst reset → UniformExcitation transient`
using a real ground-motion record imported into a `PathTimeSeries`.

### 7. Original OpenSees Ex 1a bundle — `ex1a_canti2d.osmodel`
```bash
File → Open → ex1a_canti2d.osmodel
Analyze → Cases → run "Push" or "Earthquake"
Display → Show Pushover Curve / Time-History Plot
```
This is the original cantilever-column Example 1a packaged as one model
with a shared gravity preload plus both lateral load variants. It is a
good small benchmark for checking that pushover and transient workflows
behave consistently on the same geometry.

### 8. Original OpenSees Ex 1b bundle — `ex1b_portal2d.osmodel`
```bash
File → Open → ex1b_portal2d.osmodel
Analyze → Cases → run "Push" or "Earthquake"
Display → Show Pushover Curve / Time-History Plot
```
This is the original elastic portal-frame Example 1b bundled as one
project. It is especially useful because the gravity preload is carried
by a distributed beam load instead of nodal loads only.

### 9. Variable-driven cantilever example — `ex2a_canti2d_elastic_element.osmodel`
```bash
File → Open → ex2a_canti2d_elastic_element.osmodel
Analyze → Cases → run "Push" or "Earthquake"
Display → Show Pushover Curve / Time-History Plot
```
This is the Ex2a cantilever tutorial recast as a project model. It is
useful when we want the same basic physics as Ex1a but with all major
dimensions and derived quantities exposed as named parameters.

### 10. Nonlinear aggregated-section cantilever — `ex2b_canti2d_inelastic_section.osmodel`
```bash
File → Open → ex2b_canti2d_inelastic_section.osmodel
Analyze → Cases → run "Push" or "Earthquake"
Display → Show Pushover Curve / Time-History Plot
```
This is the first nonlinear cantilever benchmark in the tutorial series.
It demonstrates how separate axial and flexural uniaxial responses can
be aggregated into one section and used by a force-based beam-column element.

### 11. Fiber-section cantilever example — `ex2c_canti2d_inelastic_fiber_section.osmodel`
```bash
File → Open → ex2c_canti2d_inelastic_fiber_section.osmodel
Analyze → Cases → run "Push" or "Earthquake"
Display → Show Pushover Curve / Time-History Plot
```
This is the Ex2c fiber-section counterpart to Ex2b. It is useful for
checking coupled axial-flexural section behavior with inelastic concrete
and steel materials assigned directly to fibers and rebar layers.

### 12. Example 3 build variants — `ex3_canti2d_*.osmodel`
```bash
File → Open → ex3_canti2d_elastic_element.osmodel
Analyze → Cases → run "Push" or "Earthquake"
```
The Example 3 family is useful when we want the same cantilever analyses
to run on three different build styles: elastic element, aggregated
uniaxial section, and fiber section, all with unit-scaled parameters.

### 13. Modal shear-building example — `eigen_two_storey_shear_frame.osmodel`
```bash
File → Open → eigen_two_storey_shear_frame.osmodel
Analyze → Cases → run "Modal-2"
Display → Animate Mode Shape
   - mode 1 → in-phase storey sway
   - mode 2 → out-of-phase storey sway
```
This example is useful for validating modal workflows on a tiny model
that still needs multi-point constraints (`equalDOF`) to behave like an
idealized shear frame.

### 9. Modal elastic frame example â€” `eigen_two_storey_one_bay_frame.osmodel`
```bash
File â†’ Open â†’ eigen_two_storey_one_bay_frame.osmodel
Analyze â†’ Cases â†’ run "Modal-2"
Display â†’ Animate Mode Shape
   - mode 1 â†’ in-phase sway of the two storeys
   - mode 2 â†’ upper storey reverses relative to the first storey
```
This is the Chopra Example 10.5 frame counterpart to the shear-building
example above. It gives us a small modal benchmark with ordinary
beam-column frame behavior and no multi-point constraints.

### 13. Example 4 portal-frame variants
```bash
File -> Open -> ex4_portal2d_elastic_element.osmodel
Analyze -> Cases -> run "Push" or "Sine-Uniform"
Display -> Show Pushover Curve / Time-History Plot
```
The Example 4 family keeps the OpenSees split between model-building
and analysis files, but moves it into project variants. These are
useful benchmarks for pinned-base frame sway, distributed gravity on the
beam, and support-motion dynamics without depending on an external
earthquake file. The fiber-section transient is intentionally retained
as a strong nonlinear stress test and may stop early while still
producing useful partial histories.

## Solved from OpenSeesPy-Examples (Amir Hossein Namadchi)

These examples are solved from the notebooks of the repository
[AmirHosseinNamadchi/OpenSeesPy-Examples](https://github.com/AmirHosseinNamadchi/OpenSeesPy-Examples)
by Amir Hossein Namadchi (MIT License, kept in
[`data/namadchi/LICENSE`](data/namadchi/LICENSE)). Each was validated the same
way:

1. The original script runs in OpenSeesPy and writes its results with 17
   significant digits (`tests/data/namadchi/<name>_reference.py` writes
   `<name>.reference.json`).
2. The model is built with this application's API (`examples/<name>.py`), and
   `tests/gui/test_examples_command_layer.py` builds it again through the
   commands the interface pushes, which must save the same bytes.
3. `tests/integration/test_<name>.py` runs the committed `.osmodel` through the
   analysis CLI and compares it with the reference.

| Example | Analysis | Compared | Largest relative difference |
|---|---|---|---|
| `elastoplastic_sdof` | Transient, nonlinear (ElasticPP) and linear | Displacement of the mass at all 100 steps, both cases | 0 (identical) |
| `bathe_model_problem` | Transient, linear, imposed motion, Newmark and TRBDF2 | Displacement, velocity and acceleration of joints 2 and 3 at all 39 steps, both cases | 0 (identical) |
| `steel_mrf_2storey` | Static (Newton), modal, pushover, transient (nonlinear) | Gravity reactions, displacements and end forces; both eigenvalues; roof and floor displacement and base shear at all 5000 pushover steps, end forces every 50th; floor displacements and hinge moments every 0.02 s of the time history and their peaks | Static, modal, pushover: below 1e-14. Time history: 1.4e-14 with the max-norm in its convergence test, as the script asks (2.6e-7 while only the 2-norm was offered) |
| `curved_arch` | Transient, geometrically nonlinear (corotational), TRBDF2 | Crown displacement every 10th of 150 000 steps, its minimum, last value and the step it snaps through; sway and rotation of joint 6 every 100th step | 1.3e-8 in the sway of joint 6, 4.5e-9 at the crown: round-off of the three-point load against the script's 150 000 samples, amplified by the snap-through; the script run with the three-point load gives these results exactly (1.3e-8 at the crown while the element was written in its section form) |
| `steel_mrf_leaning_column` | Modal, static, transient (nonlinear fibres, P-Delta) | Both eigenvalues; gravity reactions and displacements; roof, first-floor and leaning-column sway at all 2000 steps | 2.2e-13, from the fibre layout: WFSection2d in the script, the same fibres as rectangular patches here |
| `double_layer_dome` | Modal (ARPACK, 1080 free DOF), transient, geometrically nonlinear (corotational trusses, consistent mass) | The six eigenvalues; the apex displacement at all 800 steps and every free joint's vertical displacement every 20th step | 0 (identical) on Linux, below 1e-12 on Windows; 1.4e-7 on macOS, that build's round-off at the 1e-7 unbalance tolerance (the application equals the script's calls on the same build). The script gives `timeSeries Path` both `-dt` and `-time`, and OpenSees takes `-dt`: the example is a Path of constant step (8e-9 with the times) |
| `rc_frame_3d` | Static (Newton), modal, pushover, transient (nonlinear fibres, P-Delta) | Gravity reactions, displacements and end forces; the three eigenvalues; top joint displacements and base shear at all 10 000 steps of each pushover, end forces every 50th; top joint displacements and accelerations every 10th of 17 537 steps of each time history, end forces every 100th, and their peaks | Gravity below 1e-17, modal 3.5e-15 (dense solver against the script's ARPACK), time histories 4.7e-14; pushovers 9.7e-12, round-off through 10 000 steps of line search |

The relative difference is the largest `|ours - reference|` over a history or a
set of values, divided by the largest `|reference|` of it. Screenshots of the
solved models are in [`docs/screenshots/examples`](../docs/screenshots/examples).

## Regenerating the .osmodel files

If you change the Python scripts, run them to regenerate the saved models:

```bash
python examples/cantilever.py
python examples/portal_frame.py
python examples/warehouse_gable.py
python examples/warehouse_wind.py
python examples/warehouse_truss.py
python examples/warehouse_seismic.py
python examples/warehouse_ash.py
python examples/warehouse_eurocode.py
python examples/building_office.py
python examples/space_frame_3d.py
python examples/rc_space_frame_3storey.py
python examples/elastoplastic_sdof.py
python examples/bathe_model_problem.py
python examples/steel_mrf_2storey.py
python examples/curved_arch.py
python examples/steel_mrf_leaning_column.py
python examples/double_layer_dome.py
python examples/rc_frame_3d.py
python examples/sdof_pushover.py
python examples/portal_pushover.py
python examples/ex1a_canti2d.py
python examples/ex1b_portal2d.py
python examples/ex2a_canti2d_elastic_element.py
python examples/ex1a_canti2d_eq.py
python examples/ex2b_canti2d_inelastic_section.py
python examples/ex2c_canti2d_inelastic_fiber_section.py
python examples/ex3_canti2d_elastic_element.py
python examples/ex3_canti2d_inelastic_section.py
python examples/ex3_canti2d_inelastic_fiber_section.py
python examples/ex4_portal2d_elastic_element.py
python examples/ex4_portal2d_inelastic_section.py
python examples/ex4_portal2d_inelastic_fiber_section.py
python examples/eigen_two_storey_shear_frame.py
python examples/eigen_two_storey_one_bay_frame.py
```

Each script builds the project, saves it, reloads it, and asserts a clean
round-trip. The Python source is the source of truth; the `.osmodel` files
are generated artifacts checked in for convenience.
