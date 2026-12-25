# Changelog

Notable changes per release. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html), with the caveat
that this is pre-alpha: minor and patch releases may change the `.osmodel`
schema (it carries a `schema_version`, and a file from a newer build is now
refused instead of silently downgraded).

## [Unreleased]

### Added

- **"Not yet verified" mark.** A calculation nobody has confirmed with an independent one yet says so where its results are: at the top of its window, in its chapter of the report, in the calculation memory, on the caption of the model view and on the drawing sheets. It names the module, the edition (AISC 360-22, ACI 318-25, EN 1993-1-1:2022) or the option it means.

### Changed

- **The drawing sheets are English unless you pick Spanish.** File → Export → Drawings has a Language list, which opens in the language of the interface; the sheets were always in Spanish. The Spanish sheets are the same as before.
- **Every release bundle is scanned before it is uploaded and before it is published**: a SAP2000 file, the table that opens one, or a licence number anywhere in it, packed modules and nested archives included, stops the release.

### Results changed

- **Single angles in bending: Cb of the major axis no longer raises or lowers the minor axis strength** (AISC 360 F10). It is 1.0 there, as F1 permits. Round-off in the other moment could change the ratio (0.28 or 0.33 for the same brace of `warehouse_gable` in different units). Box sections bent about the minor axis take the same rule.
- **Slender concrete columns: an axis without moment takes Cm = 1 and the limit of 22** (ACI 318 6.2.5.1, 6.6.4.5). Round-off decided it, so a column could pass as not slender.
- **Girder bridges: the shear at an axle takes both sides of it**; it was up to 1.5 % low.
- **Concrete walls: Grade 60 bars entered in SI count as Grade 60** in the limits that name it.
- **BRBF: when two load sets give the same strain, the larger drift is reported.**

### Fixed

- **The report reuses the Concrete Frame Check already made** for the same model, results and settings, as it does the steel one; it ran it again.
- **Hiding every joint no longer raises an error.** View → Invert Visible with nothing hidden (or Hide Selected with everything selected) failed while drawing, and so did every redraw until something was shown again.
- **Every table of every dialog copies all the digits** of the numbers it shows short. About 25 dialogs that came from the fork copied the rounded text.
- **Double Angles and Storey Checks keep the values they open with.** A gap, a connector spacing or a gravity factor with more than six digits was rounded in the project when the dialog was accepted.
- **Pier and spandrel forces show P tension positive**, in the table, its copy and exports, as every other axial force. It was compression positive.
- **A concrete column in tension gets the ties it needs.** Design → Concrete Reinforcement did not take the tension off the concrete's shear strength (ACI 318 22.5.5.1), so the ties could be too far apart for Design → Concrete Frame Check; nor did it cap the gain from a high compression (22.5.5.1.2). Design again the columns in tension, or with Pu > 0.3 Ag f'c, whose ties the shear governs.
- **SPSW panels with strips modelled in both directions** add the strips in tension and in compression; they cancelled out and the shear came out too low. Only a project without storey shears reads the strips.
- **A design window accepted without an edit leaves the project as it was.** About a dozen (Design Basis, Steel Design Settings, BRB Braces, Concrete Walls, Composite Beams, Floor Vibration, Slabs, Deck Diaphragms, Joint Connections, Double Angles, Target Displacement and others) rounded, replaced or deleted stored values they do not show; Design Basis deleted SDS = 1.0 and Joint Connections the stored shear tabs.
- **A quad, triangle or brick with its joints the wrong way round is refused** by Check Model and Run, which name the element. OpenSees solved it with a negative stiffness and gave every displacement the opposite sign without a message. Edit → Mirror made such elements; the mirror image goes round the right way now.
- **A model whose joints are all fixed runs**: a beam between two fixed joints stopped with "Static analysis failed" because no equation was left.
- **Auto Select Sections keeps a deflection limit whose combination was deleted** as it is, instead of moving it to the first combination of the list.
- **Two-node links, zero-length sections and triple friction pendulum bearings are drawn** in the model view; they were not visible.
- **ETABS text import** reads UTF-16 files and section names with tabs, and names the file and line of a decimal comma or of a value that is not a number.
- **The wall tables of the report name the unit** of the bar and tie spacings.
- **A concrete member pulled past what its bars carry, with bending about both axes, is reported as failing** instead of stopping the check with an error.

Entries after this repository's own come from marcel1983's fork, its releases 0.0.86 to 0.0.95 and what followed (fork PRs #343–#524); the fork numbers its releases on its own.

**Check again the concrete special moment frames designed with the fork's 0.0.94 or earlier
before building from them.** Open the project, run the analysis and then Design →
Concrete Frame Check. Those versions could ask for too few hoops and allow bars too
far apart in columns with a high axial load (Pu > 0.3 Ag f'c), and could take too low
a shear by capacity in T and L beams. In any frame, check again the shear of T and L
beams, whose strength was too high, and the members with torsion, which was only
flagged. The details are under Results changed.

### Added

- **Deck diaphragms.** Design → Deck Diaphragms: per storey and direction, the
  diaphragm force Fpx of ASCE 7-16 Eq. 12.10-1 to 12.10-3 from the ELF case and
  the level weights of the model, the end and unit shear, the chord force and
  the collector force with Ω0 of a diaphragm spanning between two lines of
  resistance, and the strength of its wide rib roof deck by the SDI Diaphragm
  Design Manual, 4th edition (AISI S310-13: edge, interior and corner
  connections with arc spot welds, screws or button punches, plate buckling,
  seismic φ and Ω) and its stiffness G'. Reproduces DDM4 Example 17 (except its
  plate buckling value, which takes I for I³) and Table 11-5. Results in the
  report and the calculation memory.

- **SPSW panels.** Design → SPSW Panels (AISC 341-22 F5): each panel is the
  group of tension strips (truss elements) of one web plate; the boundary
  elements are the frame members on its four sides. The check gives φVn =
  0.42 Fy tw Lcf sin 2α (F5.7a reduction and 45° for perforated plates; α from
  the boundary elements otherwise, as in AISC Design Guide 20) against the
  storey shear of the wall, the stiffness of the VBEs and HBEs (F5.4a), the
  tension field on the HBEs (w, P(VBE), P(web), twice the simple-span moment
  against φMp, F5.5c) and on the VBEs (F5.3b). It reproduces Example II of
  Design Guide 20 and Tables 4-5 to 4-7 of SEAOC Vol. 4 Example 4. Results in
  the report and the calculation memory.
- **Eurocode 3 in the Steel Frame Check.** Design → Steel Frame Check has
  EN 1993-1-1:2022 as a third edition: section classification (7.5.2),
  section resistances with shear and axial reductions (8.2.3 to 8.2.9),
  flexural and torsional buckling (8.3.1), lateral-torsional buckling of I
  shapes (8.3.2.3) and the Eq. 8.88/8.89 interaction with the factors of Table
  8.7, for I and H shapes and hollow sections, with editable partial factors
  γM0, γM1, γM2 (recommended 1.00, 1.00, 1.25). Checked against the published
  buckling curves and closed forms (#449).

- **SJI steel joists.** Design → Steel Joists (SJI) checks K and LH joists
  against the SJI 100-2020 load tables (total load interpolated between spans,
  short spans capped, live load deflection L/360 or L/n with the red load
  prorated) and joist girders against their designation's panel point load and
  I = 0.027 N P L d. The program ships no SJI tables: the dialog imports them
  from the user's own copy of the load tables PDF (or a CSV,
  `python -m opensees_studio.services.joist_catalog`) into a catalog saved
  with the project. The Steel Frame Check leaves those members to this check,
  and the report and calculation memory print it in English and Spanish.

- **EBF capacity design.** The Steel Frame Check designs the braces, the
  beams outside the links and the columns of eccentrically braced frames for
  the adjusted link shear 1.25 Ry Vn (AISC 341-22 F3.3): each link's
  α = 1.25 Ry Vn / VE multiplies the earthquake forces of the braces at its ends
  and, times 0.88, of the beams outside it; a column's axial force takes
  Σ 1.25 Ry Vn / Σ VE of the links above it. SEAOC Vol. 4 Example 5, inverted-V
  frame: first-storey column 591 kips against the manual's 603.5 before the
  0.88 of AISC 341-10 (531), brace and beam within the 5 % of the link shear.

- **BRBF capacity design.** The Steel Frame Check designs the beams and
  columns of buckling-restrained braced frames for the adjusted brace strengths
  (AISC 341-22 F4.3): each brace of Design → BRB Braces at ω Ry Pysc in tension
  or β ω Ry Pysc in compression, the column and beam axial forces by the same
  statics as the SCBF capacity design, moments and shears from the analysis.
  Only the frames along the earthquake yield. SEAOC Vol. 4 Example 3, line 4:
  the column forces of Table 3-10 within 0.5 kips. The capacity-design table of
  the report is now "Capacity design of braced frames".
- **Solids and soil blocks (#450).** New elements `Brick` (OpenSees
  `stdBrick`, `bbarBrick`, `SSPbrick`) and `Tri31` (`tri31`), and File → New
  Model → Soil Block: a block of bricks on a fixed base with its sides on
  rollers and its weight as a body force, or a 2D plane-strain mesh. The
  viewport draws solids by their outer faces and selects them by click (label
  `V`). Verified against the closed-form settlement of a soil column under its
  own weight, also with a PressureIndependMultiYield soil in its elastic stage.
- **Masonry → Reinforced Walls (TMS 402, #448).** Strength design of the
  reinforced masonry walls with TMS 402-16 chapter 9: flexure and axial load by
  strain compatibility, axial strength with slenderness, shear (Vnm + Vns,
  γg), capacity design of special walls (1.25 Mn, at most 2.5 Vu), maximum
  flexural reinforcement, bar spacing and the minimum ratios of special walls.
  The forces are the storey shears and overturning moments of the simplified
  check. The bars are given per wall; Save Report writes the memory in English
  or Spanish. Reproduces Taly (2011) Examples 7.16 to 7.18 and Klingner (2010)
  6.4.3.
- **Faster large models (#446).** Above 5 000 elements the viewport uses
  FXAA instead of SSAA anti-aliasing, which halves the time to draw a frame;
  preparing a run of a large model and drawing its loads are about three and
  1.6 times faster. `tools/render_bench.py` gained a model of the target size
  (10k joints, 29k frames) and a `--gl` option that times a drawn frame.
- **Design → Slabs (ACI 318-19, #445).** Two-way slabs modelled with shells:
  design strips (laid out from the column grid, 8.4.1.5) with the shell
  moments integrated across their width, strip reinforcement (8.5 to 8.7),
  two-way shear at each column with the unbalanced moment (22.6, 8.4.4.2) and
  the cracked long-term deflection (Ie of 24.2.3.5, λΔ). The punching
  strength is the one footings use. Validated against StructurePoint's flat
  plate example.
- **Area auto-mesh and semirigid diaphragms (#444).** Assign → Frame → Auto
  Mesh… on shells gives them a maximum cell size: Run replaces each such area
  by a grid of shells, with matching divisions on shared edges and a grid line
  at every joint and beam on an edge (beams are split there). Assign → Joint →
  Diaphragm has a Behaviour: *Semirigid* keeps the floor as a storey but ties
  nothing, so the meshed slab carries it in its plane; its mass stays at the
  joints and its seismic force is spread by mass.
- **Target displacement of the ASCE 41-23 Nonlinear Static Procedure.**
  Design → Target Displacement reads a pushover case, idealizes its curve
  (Figure 7-3: Ke at 0.6 Vy, equal areas up to Δd, α2 where it falls to
  0.6 Vy) and computes δt = C0 C1 C2 Sa Te² g / 4π² (Eq. 7-29) with Te from Ti
  and Ke, C1 and C2 from μstrength, C0 and Cm from Tables 7-5 and 7-4, and the
  μmax limit of Eq. 7-33. The plot shows the curve, the idealization and δt;
  the report repeats it (#436).
- **End-plate and WUF-W moment connections (AISC 358-22 Chapters 6 and 8).**
  Design → Steel Connections → Moment Connections keeps a list of bolted
  extended end plates (4E, 4ES, 8ES) and WUF-W connections, each between a beam
  and its column, and checks them: Mpr, Sh, Vh (with the gravity shear of the
  DEAD, LIVE and SNOW cases) and Mf; bolt diameter, plate thickness with the
  yield line parameters of Tables 6.2 to 6.4, extension shear, stiffeners,
  bolt shear and bearing; the column flange (Tables 6.5 and 6.6, stiffened when
  continuity plates are given), web yielding and crippling; the Table 6.1 and
  8.3 limits. The DG4 examples reproduce the yield line parameters. The report
  lists every check (#440).
- **Hinges of steel beams and columns at the target displacement (AISC
  342-22).** The Target Displacement dialog and the report list, for every
  end of an I-shaped steel beam or column, the plastic rotation at δt against
  the IO, LS and CP rotations of AISC 342-22 Table C2.2 (beams) or C3.6
  (columns), interpolated by the width-to-thickness ratios of AISC 341-22
  Table D1.1 (#436).
- **AISC 360-22 as an edition of the steel frame check.** Design → Steel Frame
  Check has an Edition choice (360-16 stays the default, so existing projects
  keep their ratios). Under 360-22 a round or rectangular HSS also gets the H3
  torsion check (H3-1 to H3-5) and the H3-6 interaction of axial force, both
  bending axes, shear and torsion when `Tr > 0.2 Tc`. The report, the
  calculation memory and the ratio view name the edition (#449).
- **ACI 318-25 as an edition of the concrete frame check.** Design → Concrete
  Frame Check has an Edition choice (318-19 stays the default). Every provision
  the check uses was compared with the 318-25 text and has the same values, so
  the edition only changes what the report and the memory cite (#449).
- **Import ETABS text (.e2k).** File → Import → ETABS Text reads a building
  drawn on storeys: points and lines placed on each storey become joints and
  frames, with the storeys, grid lines, rigid diaphragms, materials, frame
  sections, local axes, releases, point and frame loads, linear static cases
  and combinations. Floors, walls and their loads are reported as not
  imported. Written from the text format alone, without CSI software (#447).
- **Energy balance of a time history.** A transient case can record the input,
  kinetic, deformation (strain plus hysteretic) and damping energy at every
  step (Record the energy balance). Display → Time History → Energy balance
  plots them and the report lists them, in Spanish too. The terms are computed
  independently (applied load, nodal masses, element resisting forces and
  Rayleigh forces), so the balance is a check: an elastic cantilever under an
  earthquake closes to round-off (issue #442).
- **ASCE 7-16 Chapter 16 record suites.** Define → Ground Motions scales a set
  by the period-range method of ASCE 7-16 16.2.3 (Standard: 0.2 to 2 T1, the
  average maximum-direction spectrum of the pairs not below 90 % of the target).
  The maximum-direction (RotD100) spectrum is new: the largest response of the
  oscillator to both components over every direction. Design → Record Suite
  reads the transient runs of a suite and checks the mean peak storey drift
  against twice the Table 12.12-1 limit (16.4.1.2), with a run that did not
  converge counted as an unacceptable response and the 120 % median rule of the
  16.4 Exception (issue #442).
- **Incremental dynamic analysis (IDA).** A new case type runs a transient case
  at increasing scale factors of its ground motion, takes the peak storey drift
  of each run and stops at collapse (a run that does not converge or passes the
  collapse drift), then bisects towards the collapse intensity. The IM-EDP curve
  is in the Results panel, the report (in Spanish too) and the results
  database (issue #442).
- **Special structural walls (ACI 318-19 18.10).** A wall modelled as a stack
  of frame members (a wide column) is checked with its own section: the end
  bars and web curtains, the horizontal bars and the boundary ties saved in the
  design settings (`DesignSettings.concrete.walls`, `services.concrete_walls`).
  The check computes flexure with axial force on the wall's fibres, the
  amplified design shear Ve = Ωv ωv Vu ≤ 3Vu and Vn of 18.10.4 with its cap, the
  minimum distributed ratios and curtains, the end bars of 18.10.2.4, special
  boundary elements by displacement (18.10.6.2, with the drift capacity of
  Eq. 18.10.6.2b) or by stress (18.10.6.3), their length, hoops and spacing,
  the end ties of 18.10.6.5 and sliding at the base (22.9). SEAOC Vol. 3
  Design Example 1 (`examples/seaoc_v3_e1_wall`) is the validation case.
  Design → Concrete Walls defines each wall from the selected frame members,
  edits its section and bars, and shows every wall, its members and each
  check with its clause.

- **Buckling-restrained braces.** Design → BRB Braces (AISC 341-22 F4): each
  brace is an element of the model (usually a truss of area Keff Asc) with the
  manufacturer's data, Asc, Fysc, the expected Ry Fysc, the yielding length,
  ω, β and the strain they were tested at. The check gives φPysc against the
  largest brace force, the adjusted strengths ω Ry Pysc and β ω Ry Pysc, and
  the core strain at twice the design drift (at least 2 %) from the design
  earthquake cases, as in SEAOC Vol. 4 Example 3 (Tables 3-13 and 3-14). The
  Steel Frame Check leaves the braces to it and the calculation memory prints
  the table, in Spanish too.
- **Damped structure (ASCE 7-16 Chapter 18).** Design → Damped Structure works
  the equivalent lateral force procedure of §18.7.2 for one direction of a
  structure with dampers: fundamental and residual mode, effective damping and
  the B coefficients of Table 18.7-1, the base shear with Vmin of §18.2.1.1, and
  the deflections, drifts and velocities at the design earthquake and the MCER
  (`DesignSettings.damped`). The viscous damping of both modes can come from
  the dampers of each storey (count, C, α, angle; Eq. 18.7-50), which also
  gives each damper's axial drift, velocity and force and the force
  coefficients of Tables 18.7-2 and 18.7-3. Checked against SEAOC Vol. 5
  Example 2.
- **Isolation system, dynamic procedures (ASCE 7-16 17.6.4).** For a response
  spectrum or response history analysis, Design → Isolation System gives the
  minimum DTM (with DM0 of Eq. 17.6-1), Vb and Vs, the drift limit with Cd = RI,
  and the scale factors of §17.6.4.3 from the analysis' base shears.
- **Isolators From Model.** Design → Isolation System reads the isolator types
  from the model's bearings (elastomeric, friction pendulum, flat slider) and
  shear links, grouping equal loops.
- **Isolation system (ASCE 7-16 Chapter 17).** Design → Isolation System works
  the equivalent lateral force procedure of §17.5 for isolator types given by
  Qd, K2, Dy and their λ factors (`DesignSettings.isolation`,
  `core.design.asce7_isolation`): kM and βM at DM, DM by iteration, DTM, Vb,
  Vst and Vs with the limits of §17.5.4.3 and the forces over the height, for
  the upper and the lower bound, and the conditions of §17.4.1. Checked
  against SEAOC Vol. 5 Design Example 1.
- **Cast-in-place piles (ACI 318-19 18.13.5).** Design → Concrete Piles checks
  uncased drilled piles modelled as frame members (`DesignSettings.concrete.piles`,
  `services.concrete_piles`): flexure with axial force on the circular section's
  fibres and shear at every station, the minimum longitudinal ratio and bars,
  the minimum reinforced length of Table 18.13.5.7.1 (including the length to
  where 0.4 Mcr exceeds Mu), the transverse bar size, spacing and ρs in the
  confinement zone and below it. A spiral that does not meet 25.7.3 takes the
  tied φ factors. Checked against SEAOC Vol. 3 Design Example 5.
- **Coupling beams (ACI 318-19 18.10.7).** The coupling beams of special walls
  (`DesignSettings.concrete.coupling_beams`, `services.coupling_beams`) are
  checked with the wall check: when diagonal bars are required (18.10.7.2),
  Vn = 2 Avd fy sin α ≤ 0.83√f'c Acw with φ = 0.85 (21.2.4.4), four bars per
  group, and the confinement of each diagonal group (18.10.7.4(c)) or of the
  whole section (18.10.7.4(d)): Ash, hoop spacing and leg spacing; without
  diagonals, shear as a beam with Vc = 0. SEAOC Vol. 3 Design Example 2
  (`examples/seaoc_v3_e2_coupled_wall`) is the validation case.

- **SMF joints in 3D models.** The strong-column/weak-beam ratio (AISC 341-22
  E3.4a), the panel zone (E3.6e) and the continuity plates (E3.6f) now run on
  3D models too, once per vertical frame plane through each joint (the report
  shows the direction, X, Y or an angle). The columns bend about the axis the
  plane gives them: Zx, their depth and a panel zone where the beams frame into
  the flanges, Zy and no panel zone where they frame into the web. A beam pinned
  for its strong-axis moment at the joint (a gravity beam) takes no part, in 2D
  too. The SEAOC Vol. 4 Example 1 building gives the panel zone of its 2D line.

- **EBF links.** Design → EBF Links (AISC 341-22 F3): each link is a frame
  element with an I-shaped section (rolled, built up, or a section with its
  plate dimensions). The check gives φv Vn (shear or flexural yielding, reduced
  by the axial force) against the largest link shear, the length limit with the
  axial force, the link rotation γp = (L/e)(Cd/Ie − 1)θe from the storey drift of
  the design earthquake cases, the end and intermediate stiffeners, the
  width-to-thickness ratios, and the adjusted link shear 1.25 Ry Vn with the
  factor α on the earthquake forces for the capacity design of the braces, the
  beams outside the link and the columns. Pinned to SEAOC Vol. 4 Example 5
  (W10x68 link: Vp 125 k, φVn 113 k, stiffeners every 17.2 in at 0.05 rad). The
  calculation memory prints the table, in Spanish too.

- **Linear buckling analysis.** Analyze → Cases → Add → *Buckling* gives the
  load factors λ at which a reference load (load patterns, with their factors)
  makes the structure buckle, and the buckled shapes. It solves
  `(K + λ KG) φ = 0` with the consistent geometric stiffness of every frame
  and truss, over the same constraints, releases and diaphragms as the other
  analyses; an Euler column and Timoshenko and Gere's portal frame come out
  within 0.5 % with four members each. The Results panel and the report list
  the factors and each member's axial force and critical axial force in mode 1;
  Display → Mode Shapes animates the buckled shapes. Scripts and the analysis
  command line get `BucklingCase` and `BucklingResults` (issue #441).
- **SEAOC validation examples.** `examples/seaoc_*` rebuild worked examples of
  the 2012 IBC SEAOC Structural/Seismic Design Manual, starting with Vol. 4
  Design Example 1 (six-storey steel special moment frame with RBS
  connections), and [docs/validation/seaoc.md](docs/validation/seaoc.md)
  compares the manual's numbers with the program's: the equivalent lateral
  forces, the RBS geometry and probable moment, the hinge shear, the panel
  zone and the storey checks agree. Design Example 2 (SCBF on line 1) agrees
  on the brace and column forces, the brace strengths and the capacity-limited
  column and beam forces. Design Example 3 (BRBF, 3D)
  agrees on the storey forces, the line-4 drifts and brace forces, and the
  displacements within about 10 %. Design Example 4 (plate shear wall, strip
  model) gives the manual's period, with deflections 15 to 22 % smaller.
  Design Examples 8 and 9 (base plates) reproduce the Design Guide 1 numbers;
  the manual departs from DG1 in the plate thickness and the rod strength.
  Of Design Example 7 (deck diaphragms) only the composite collector is
  compared.
- **SEAOC validation, Vol. 4 Examples 5 and 6.** `examples/seaoc_v4_e5_ebf`
  (eccentrically braced frames) and `examples/seaoc_v4_e6_ocbf` (multi-panel
  OCBF) rebuild two worked examples of the 2012 IBC SEAOC Structural/Seismic
  Design Manual, compared in [docs/validation/seaoc.md](docs/validation/seaoc.md).
  EBF: the ELF, the link, beam, brace and column axial forces and the AISC 360
  strengths agree; the manual's two periods look swapped and its drifts are
  15 to 20 % larger than its own periods give. OCBF: brace and column forces,
  the Ω0 column loads, the cantilever moment of the critical-panel analysis and
  the strengths agree; the manual's drifts are those of the frame without its
  compression braces.
- Validation examples from the 2012 IBC SEAOC Structural/Seismic Design Manual, Vol. 1 (Design Examples 2, 12, 18, 26, 30-37, 44): `examples/seaoc_v1_*`, with the manual against the program in `docs/validation/seaoc.md` and a test each.
- **SEAOC validation, Vol. 5 (isolation and dampers).** `examples/seaoc_v5_e1_lrb`,
  `seaoc_v5_e1_fp` and `seaoc_v5_e1_effective` (Design Example 1, isolated
  building) and `examples/seaoc_v5_e2_smf_dampers` (Design Example 2, SMF with
  viscous dampers) rebuild two worked examples of the 2012 IBC SEAOC
  Structural/Seismic Design Manual, compared in
  [docs/validation/seaoc.md](docs/validation/seaoc.md). Isolation: the
  lead-rubber loops (Keff and energy, nominal and bounds), the friction pendulum
  test loops, TD, DD and DM agree; the torsion amplification of the model's
  bearings is 1.10 against the 1.15 of Eq. 17.5-5, and the program's friction
  pendulum element is 0.6 to 2 % stiffer than the manual's straight bilinear
  line. Dampers: the ELF, the P-Delta deflections and periods, the
  first mode shape and the dampers' damping ratio (24.9 % and 12.4 % against
  25 % and 12 %) agree; the program's modal analysis has no P-Delta, so its
  periods are 4 to 8 % shorter. Chapters 17 and 18 of ASCE 7 are not part of
  the program, and the manual's response history records are not published.

- **SEAOC Vol. 3 validation examples.** `seaoc_v3_e3_rc_smf` rebuilds the
  seven-storey reinforced concrete special moment frame of the 2012 IBC SEAOC
  Structural/Seismic Design Manual Vol. 3, Design Example 3, and
  `seaoc_v3_e6_diaphragm` the third-floor slab with its large opening of Design
  Example 6. [docs/validation/seaoc.md](docs/validation/seaoc.md) compares the
  manual's numbers with the program's: the base shear and storey forces, the
  frame's displacements (within 2 %) and its beam and column moments and shears
  agree; the differences (axial loads of the end columns, chord forces beside
  the opening) are explained there and pinned in the tests.

- **Top bars of isolated footings.** Where a strength load pulls a column up
  and the footing's weight holds it down, the slab hangs from the column:
  Design → Footings checks the hogging moment at the column face against
  *Top bars (both ways)* and sizing picks them. Such a footing no longer reads
  *requires verification*.

- **Footing support at the underside.** *Support at the underside* is for a
  model that has the pedestal down to the footing: the reaction is not moved
  down again (`rnc07_ejemplo_iii_fundacion` models the pedestals, so the tie
  beams also take the pedestal's shear times Df).

- **Seismic checks per storey.** Design → Storey Seismic Checks and a
  *Seismic checks* tab in the Results panel (next to *Storeys*), for ASCE 7-16,
  NSCM and RNC-07: the base shear of each response spectrum case against the
  equivalent lateral force one (100 %, or 80 % in RNC-07 Art. 33 a) with the
  scale factor it needs and an *Apply scale factors* button (one undo step);
  per storey the stability coefficient θ (RNC-07 Ec. 16), Δmax / Δavg and the
  torsional amplification Ax, the soft, mass and geometry irregularities with
  their exceptions, NSCM's ΦP and ΦE, RNC-07 Art. 23 regularity and ASCE 7
  redundancy ρ. The report prints the chapter, in Spanish too.

- **Wind loads on any model.** Define → Wind Loads (Storey Forces) gives a
  building drawn by hand the wind of RNC-07 Título IV (zone, group, roughness,
  topography) or ASCE 7-16 chapter 27 (V, exposure, Kzt, Kd, Ke, G): the
  windward and leeward wall pressures of the Warehouse Wizard on the box
  around the model, gathered per storey and applied to each floor's
  diaphragm or joints, as `WIND X` / `WIND Y` load cases that the combination
  generators read as wind. ASCE 7 adds the torsion cases of Figure 27.3-8
  Case 2 (`WIND X ±e`: 75 % at 0.15 B); a 2D frame takes its tributary width.
  The roof uplift and the pressures on cladding are not applied yet.

- **Floor walking vibration (AISC Design Guide 11, Chapter 4).** Design →
  Floor Vibration lists floor bays: a slab of Design → Composite Beams, rolled
  beams or open-web joists (Ichords, depth, yc; Eqs. 3-7 to 3-9b), rolled
  girders (or none, beams on walls; joists on seats with Eq. 3-11), the
  occupancy (Table 3-1 live load, Table 4-1 limit), damping (Table 4-2), floor
  width and length, free edges and continuity. It computes the beam, girder and
  combined panel modes, the effective panel weight and `ap/g = Po e^(-0.35 fn) /
  (β W)`, flags floors below 3 Hz, and matches the Design Guide's Examples 4.1
  and 4.2 within 1 %. The calculation memory prints every step of each bay, in
  English and Spanish.

- **Composite beams (AISC 360-22 Chapter I).** Design → Composite Beams lists
  slabs (solid, or on a deck with ribs perpendicular or parallel to the beam)
  and the members that act with them. For each beam it finds the effective
  width (I3.1a, from the spacing to the parallel beams in the model or the slab
  edge), the strength of a headed stud (I8.2a, Rg and Rp by deck and position),
  designs the studs per half span when none are given (between 25 % and full
  composite action, and over 30 ft one of the Commentary's ductility
  conditions), and checks the construction stage on the steel alone (I3.1b),
  the positive moment (plastic I3.2a(a) or first yield with Seff), shear on the
  steel (I4.3), the stud detailing (I8.2d) and the live load deflection with the
  lower-bound (C-I3-1) or equivalent (C-I3-3, without the 0.75 factor of
  360-16) moment of inertia, with the camber for 80 % of the dead load. It
  matches the Manual's Design Examples I.1 and I.2 within 1 %. The Steel Deck
  Slab Wizard has a concrete f'c field and offers its slab to this check; the
  Steel Frame Check leaves a composite beam to it, and the calculation memory
  prints its tables (in Spanish too).

- **Example III on its foundation.** `rnc07_ejemplo_iii_fundacion` is the RNC-07
  building on what would be built: tie beams VF-1 30 × 60 joining the column
  bases, pedestals down to the footings, and every footing on soil springs (a
  zero-length element to a fixed ground node: ks A vertical with
  ks = 40 FS qa, stiff horizontally, no rocking spring, so the tie beams take
  the whole base moment). Designed, every member and footing passes and no
  footing lifts (1.9 to 3.05 m against 3.45 to 4.25 m fixed at the base); the
  fixed-base `rnc07_ejemplo_iii` stays as the code's example.

- **Tied footings.** Design → Footings has *Joined by tie beams*: those footings
  are checked for sliding together (μ Σ N against |Σ H| under each service
  load) instead of one by one.

- **Uplift under strength loads.** A strength load that pulls a column up is
  checked against 0.9 × the weight of the footing, pedestal and fill, and the
  column bars are then developed in tension with a hook (ACI 318-19 25.4.3.1).

- **Tie beams on the foundation plan.** Sheet S-100 draws the concrete beams
  level with the footings between two of them, from footing edge to edge, with
  their names.

- **Footings of the Example III models.** `rnc07_ejemplo_iii` and
  `nscm_ejemplo_iii` carry a starting footing under every column on an assumed
  soil (qa = 2 kg/cm², Df = 1.5 m; the code's example gives none) and the
  elastic / ASD combinations the soil is checked with; Design → Footings sizes
  them from the results and File → Export → Drawings adds S-100, S-5xx and S-602.

- **Footing depth Df.** Design → Footings has *Depth Df to the underside*: when
  set, sizing keeps the bottom of the footing there (pedestal and fill are
  Df − h for every thickness it tries).

- **Column bars into the footing.** With the column bars designed, Design →
  Footings checks that they develop within the footing over the bottom mat: in
  compression (ACI 318-19 16.3.5, 25.4.9.2), or hooked in tension in a special
  moment frame (18.13.2.2, 25.4.3.1); sizing thickens the footing when they do
  not fit.

- **Automatic sheet size for the drawings.** File → Export → Drawings offers
  *Automatic* (now the default) besides A1, A2 and A3: each sheet goes on the
  smallest size it fits on, A3, then A2, then A1, so the notes and plans can be
  A3 while the concrete beam sheets take A2 or A1.

- **Design basis in Project Information.** File → Project Information has the
  seismic code, seismic parameters, wind code, wind speed and exposure, load
  combinations code and design live load that the general notes of the
  drawings (S-001) print instead of `POR DEFINIR`. The RNC-07 and NSCM Example
  III models fill them in.

- **Wind of Managua in the Example III models.** `rnc07_ejemplo_iii` and
  `nscm_ejemplo_iii` gain `WIND ±X` and `WIND ±Y` (RNC-07 Título IV: zone 1,
  VR = 30 m/s, urban terrain R3, flat topography T3, closed building) on the
  floors' diaphragms and as suction on the roof, in their combinations.

- **Concrete drawings.** File → Export → Drawings adds, when Design → Concrete
  Reinforcement Design saved bars, the beam sheets (S-3xx: each beam type as an
  elevation with its continuous and added bars, lengths, hooks, every stirrup
  and two sections) and the column schedule (S-4xx: each column type's section
  with bars, hoop and crossties, ties and the confined ends, where it stands),
  with a table of development and lap lengths per bar size (ACI 318-19
  25.4.2.3, 25.4.3.1 / 18.8.5.1, class B splices). Equal designs share a mark
  (V-1…, C-1…).

- **Special moment frames of concrete (ACI 318-19 Chapter 18).** A *Frame
  system* choice in Design → Concrete Frame Check and Concrete Reinforcement
  Design: a special moment frame designs beam bars and end hoops for the
  capacity shear, columns with a tie on every bar, confined ends (lo, so, Ash)
  and the strong-column rule, and checks the beam-column joints (strong
  column, joint shear, 20 db). The calculation memory lists the joints. The
  NSCM version of the RNC-07 Example III building (seismic design category D)
  is now saved as a special moment frame.

- **Design → Concrete Reinforcement Design (ACI 318-19).** Designs the bars
  of every rectangular reinforced concrete beam and column from the results:
  beams per face at each end and in the middle (required steel, As,min, one
  bar size per face in one or two layers, then checked by strain
  compatibility until φMn ≥ Mu and εt ≥ 0.004) with their stirrups at the
  ends and in the middle; columns with the lightest layout of the Concrete
  Section Wizard that carries axial force with biaxial bending, 1 % ≤ ρ ≤
  4 %, with their ties. OK saves the bars per member; Design → Concrete Frame
  Check then checks those bars, and the report has a concrete chapter with the
  reinforcement of every member and its check (in Spanish too).

- **File → Export → Results Workbook (XLSX / ODS).** Every result table of
  every case and load combination in one spreadsheet, one sheet per kind of
  table (displacements, support reactions, element forces, storeys, section
  cuts, modal periods, spectrum modes, pushover curves) with the case or
  combination in the first column, the header frozen and filtered, and every
  digit kept. Written with the standard library: no new dependency. The legacy
  binary `.xls` is not written; every Excel since 2007 opens `.xlsx`.

- **Reaction totals.** ΣFx, ΣFy, ΣFz, ΣMx, ΣMy and ΣMz of the supports, moments
  about the origin, per case and per combination: a Totals tab in the Results
  panel, a sheet of the workbook and a chapter of the report. Support springs
  count as supports; a joint tied only by a diaphragm does not. An envelope
  gives the largest and smallest total of its terms and the combination that
  gives each; a response spectrum case combines its totals mode by mode with
  its own rule instead of adding up the peak reactions of the joints.

- **Display → Material Quantities.** Count, length, area, volume and mass by
  material and section, in m, m², m³ and kg: steel members, concrete members
  and shells, the longitudinal bars of RC fibre sections (and of the Concrete
  Section Wizard's elastic twins), and the floor areas of the floor load
  panels. In the report, the calculation memory and the workbook too, in
  English and Spanish. A reinforcement design can add its own rows (stirrups)
  through `services.material_quantities.register_reinforcement_source`.

- **Example `rnc07_ejemplo_iii`: the worked Examples III and IV of RNC-07
  Anexo D.** The four-storey concrete building in Managua (pp. 139-156) as a
  model: a 3D frame with a rigid diaphragm per floor carrying the example's
  weights, the Art. 32 static forces with and without the period (with the
  ±0.1 b accidental eccentricity) and the modal spectral analysis of Example IV
  on the RNC-07 reduced spectrum. Tests compare it with the code's tables: the
  period-reduced forces (155.90 t), the torsion and drift tables and the
  0.8 a W0 / (Ω Q') = 124.7 t of Art. 33 a exactly, the periods, mass
  participation (81 % and 82 % in the first modes) and modal base shear
  (128.1 t and 129.6 t against 126.11 t and 127.46 t) within a tolerance,
  since the example gives no f'c. The example's own inconsistencies (a0 of
  0.30 and 0.31, a roof of 101.95 t and 96.67 t) are written down in the
  script.

- **Example `nscm_ejemplo_iii`: the same building under the NSCM (Managua).**
  Same frame and dead load, with W = CM + 0.15 CV, a0 = 0.36667 g, site class
  C and the special concrete moment frame that seismic design category D
  requires (Ro = 8, Cd = 5.5, drift limit 0.020): Cs = 0.143 and a base shear
  of 67.8 t against the 155.9 t of RNC-07, 5 % accidental eccentricity, and
  the CQC modal cases scaled to 100 % of the static base shear (Ec. 8.2-14).
  Tests check the forces, the scaling and the drifts, and compare it with the
  RNC-07 model.

- **Both Example III buildings are designed in concrete.** Their members are
  Concrete Section Wizard sections with their bars (C-1 55 × 55 with 16 φ25,
  T-2 25 × 60 with 8 φ28, T-1 30 × 60 with 10 φ28, φ10 ties at 100 mm, f'c
  280 and fy 4200 kg/cm²), the frame carries the dead load and the live loads
  (200 kg/m² floors, 100 kg/m² roof) as two-way floor panels, and each model
  has its code's combinations (RNC-07 with the period cases and both
  eccentricities, 100 % + 30 %; NSCM LRFD with Ev = 0.2 a0 Fas CM in the dead
  load). Design → Concrete Frame Check passes every member under both codes
  (largest ratio 0.92 with RNC-07, 0.62 with the NSCM).

- **Roof beam design of concrete tanks.** Design → Concrete Tank
  Reinforcement has a **Roof beams** tab: bottom and top bars of each line of
  beams (strength, durability with `fs,max` of 10.6.4, minimum of 10.5.1) and
  the stirrup spacing (`Vc` of 11-3/11-8, `Vs ≥ Sd (Vu − φVc)/φ` with the
  stirrup `fs,max` of 9.2.6.4, minimum of Eq. 11-13, spacing limits of
  11.4.5), per ACI 350-20.

- **Partial partitions in concrete tanks.** The Concrete Tank wizard takes
  partitions that stop short (`x=4: 0-5; y=3: 2-8`): the same shells as a
  partition, full height, with no liquid load (the liquid passes round them,
  so they do not make cells) and their own earthquake inertia.

- **Roof beams of concrete tanks.** The Concrete Tank wizard puts beams under
  the roof slab, parallel to X or Y, equally spaced within each cell at no
  more than a spacing, with their width and whole depth: elastic frames on the
  roof's joints, offset down to their centroid so they work with the slab as
  T beams, weighing their stem only, with their own earthquake inertia.

- **Concrete tank cells of different sizes.** The Concrete Tank wizard takes
  **Partitions at X** and **Partitions at Y**, the position of each partition
  wall (empty: equal cells as before). With the earthquake, each size of cell
  gets its own impulsive and convective forces and pressures (ACI 350.3-20
  with its own `L` and `B`), and a partition takes the push of the cell on
  each side. With three or more cells in a row, a middle cell's inside length
  now takes off half a partition on each side (it took half a wall and half a
  partition, as an end cell), so its earthquake forces change slightly.

- **Soil support of concrete tanks.** The Concrete Tank wizard takes the
  **Allowable bearing qa** for Bowles' subgrade modulus `40 FS qa`, and
  **Compression-only springs** under the slab (each combination a Newton case
  of its own; combinations under which the tank floats are left out and
  named). Design → Concrete Tank Reinforcement has a **Soil under the slab**
  tab: the largest bearing pressure of each combination against `qa` and the
  area of slab that lifts off.

- **A ribbon you arrange.** The ribbon has a row of its own above the View
  toolbar (it used to share one and was squeezed with a scroll bar), and four
  display modes from the button beside **Menús** or a right click: Full (as
  before), Compact (one row of small icons with their text), Icons Only, and
  Tabs Only, where a click on a tab shows its groups over the view and a double
  click on a tab switches between Tabs Only and the mode before. A Quick Access
  bar left of the tabs (Save, Undo, Redo, Run by default) takes any command
  with a right click, **Hide the Group** takes a group out of its tab, and
  **Restore Default Ribbon** puts everything back. The choice is kept per user,
  never in the project; the menus keep every command.
- **Customize the Ribbon…** (right click on the ribbon, or the button beside
  **Menús**): tick which tabs and groups show, move tabs, groups and commands
  up and down, make tabs and groups of your own with the commands you use
  most, rename or delete those, and import or export the arrangement as a JSON
  file. A tab or group that a later version adds still appears.
- **An icon for every entry of the ribbon's drop-down lists**: the recent
  files and Clear List, Language, Autosave Recovery Copy, Keyboard Shortcuts,
  View → Panels and the Select → By … lists.
- **Buttresses and a slab projection for rectangular concrete tanks.** The
  Concrete Tank wizard's first page takes **Buttresses** (thickness and
  projection beyond the wall's face, at the partitions and at most every
  **Buttress spacing**, full height, sharing the walls' joints, own group) and
  **Slab projection** (the bottom slab beyond the walls on every side, with the
  backfill on it as dead load that also counts against flotation). Design →
  Concrete Tank Reinforcement keeps the walls' inner and outer faces with them.

- **Earthquake earth pressure of buried concrete tanks (ACI 350.3-20
  Chapter 8).** With backfill and the earthquake on, the Concrete Tank wizard
  adds per direction `EQ +X EARTH` and `EQ -X EARTH` (R8.1b at rest, or R8.1a
  with **Walls yield**; below the ground water the buoyant soil plus the
  water's increment at a third of its depth), `EQ X INERTIA` (the walls and
  roof alone), and the combinations `EQ +X`, `EQ -X` in place of `EQ X`, with
  their empty-tank `(empty)` ones and 9.2.1 combinations.
- **Period of cantilever walls (R9.2.4)** for open rectangular tanks
  (**Flexible walls**), so `Ci` comes from the spectrum at `Ti` instead of
  `SDS`; and **Partially buried: interpolate Ri** (Table 4.1.1b footnote).

- **Circular concrete tanks (ACI 350-20, phase T5).** The Concrete Tank wizard
  has a Shape choice: Circular builds a cylindrical tank of one cell (diameter
  between the wall's centre lines), its wall meshed along the hoop so the
  shells' F11 is the ring tension, and the bottom and roof slabs as an O-grid.
  The liquid, soil, ground water, combinations and flotation check are those
  of the rectangular tank, and Design → Concrete Tank Reinforcement labels the
  circular wall's faces inner and outer.
- **Earthquake of circular concrete tanks (ACI 350.3-20 9.3).** The
  Earthquake page now works for a circular tank too: Wi, Wc, the heights, Tc,
  and with a fixed or hinged base the wall's period Ti (9.3.4) with Ci from the
  spectrum; the impulsive and convective pressures as `cos θ` around the wall
  (R5.3.3), each totalling Pi and Pc. The text's `1.034` in Cw of 9.3.4 is
  taken as `0.1034`, which matches Fig. 9.3.4a.
- **Earthquake of concrete tanks (ACI 350.3-20, phase T4).** The Concrete
  Tank wizard has a new last page, Earthquake: SDS, SD1, TL, risk category,
  the base of the walls (Ri of Table 4.1.1b) and b. It adds the cases EQ X/Y
  IMPULSIVE (half Pi per wall across the earthquake with the linear
  distribution of R5.3.1, plus the wall and roof inertia) and EQ X/Y
  CONVECTIVE (half Pc), the combinations EQ V (üv of 4.1.4), EQ X and EQ Y
  (square root of the sum of the squares, 5.3.2), and the strength
  combinations 1.2(D + F) + 1.0E and 0.9D + 1.2F + 1.0E of ACI 350-20 9.2.1;
  the slab then rests on horizontal springs instead of two held joints. Rigid
  walls (Ci = SDS); no dynamic earth pressure, no sloshing height yet. Also
  fixed: the soil and ground water pressure of a buried tank leaked into the
  wall shell just above the backfill or ground water line, and a surcharge
  now acts down to the backfill line itself.
- **Partial filling of concrete tanks (ACI 350-20, phase T3).** A concrete
  tank of several cells gets combinations for each cell full alone, each cell
  empty alone and the two checkerboards (`D + F[C1] (service)`,
  `1.4(D + F[C1])`, and the `Lr` and `H` ones), so the partitions are designed
  for a full cell next to an empty one. The example `concrete_tank_2cells`
  gained them.

- **Buried concrete tanks (ACI 350-20, phase T2).** Define → Create Concrete
  Tank takes a backfill height and a ground water level: new cases SOIL (the
  at-rest pressure `K0 (σ'v + q)` on the outer walls) and GROUND WATER (the
  water pressure on the walls and the uplift under the bottom slab), each from
  a joint pattern of the pressure at every joint, the combinations of 9.2.1
  with H (Eqs. 9-2, 9-6, 9-7, and `0.6H` with the tank full per 9.2.1(d)) with
  their service ones, and the ratio of the empty tank's weight to the uplift on
  the wizard's last page, checked against an editable flotation safety factor
  (1.25 by default; ACI 350-20 gives none, so it is a value of practice). The wizard's summary no longer says that only
  service combinations are generated.

- **Concrete Tank Reinforcement (ACI 350-20).** Design → Concrete Tank
  Reinforcement gives the steel each face of every wall and slab needs, in
  each bar direction, against the bars you give: the largest of strength
  (factored combinations, φ = 0.90), durability (service combinations,
  `Mn ≥ (fy / fs,max) Ms` with `fs,max` of 10.6.4 and 20 ksi in direct tension,
  the equivalent of `Sd` in R9.2.6) and the shrinkage and temperature minimum of
  Table 12.13.2.1 (reduced restraint for wall vertical bars, maximum in the
  first 6 ft of long walls). Wood-Armer moments and half the Nielsen membrane
  tension per face. The Concrete Tank wizard now also writes the factored
  combinations of 9.2.1 (`1.4(D + F)`, `1.4D`, `1.2(D + F) + 1.6Lr`,
  `1.2D + 1.6Lr`) and the service ones of the empty tank; the example
  `concrete_tank_2cells` gained them. Shear is not checked yet.

- **Wood-Armer design moments of shells.** Display → Shell Contours has a
  **Design** group: `M1*` and `M2*` of the +3 and -3 faces, the moments per
  unit length the bars along the element's local 1 and 2 axes must resist
  (Wood 1968, Armer 1968), from the case or combination shown, with no code
  factor. `core.design.wood_armer` also has the sandwich model (membrane and
  bending per face over a lever arm), the start of the reinforcement design of
  concrete tank walls and slabs (ACI 350-20).

- **Concrete Tank wizard (ACI 350-20, first phase).** Define → Create Concrete
  Tank builds a rectangular reinforced concrete tank on the ground: plan,
  wall height, liquid depth, cells along X and Y (the interior partition walls
  are shared by two cells), wall, partition, bottom and roof thicknesses (or an
  open tank) and a mesh size. Walls and slabs are ShellMITC4 with
  `Ec = 4700 √f'c`; the bottom slab rests on vertical springs of the subgrade
  modulus. Each cell's liquid is its own case (the hydrostatic pressure on the
  bottom and on every wall around it, pushing outwards, from a `Water depth`
  joint pattern), with DEAD, LIVE ROOF and the service combinations. The
  reinforcement of the walls and slabs (Wood-Armer, `Sd`, cracking), soil,
  flotation, alternate filling and the ACI 350.3 earthquake come in the next
  phases. New example `concrete_tank_2cells`.

- **Sag and tension of the wires (ASCE MOP 74 Sec. 4.4).** Wire Loads From
  Conductors has **Tension From Sag-Tension…**: the horizontal tension of a
  wire in the hypothesis's weather and temperature from a known state (ruling
  span, EA, α, the bare wire's tension at a temperature), by a linear elastic
  change of state on the catenary; the sag is shown. Checked against Table 5-1
  of the manual. `core.towers.sag_tension` also has the ruling span (Eq. 4-1)
  and the low point of an inclined span (Eqs. 4-5, 4-6).
- **Pedestrian Bridge wizard: orientation of the truss members.** **Truss
  members** turns the chords, end posts, verticals and diagonals with their
  wider side across the bridge (the default, as in the AASHTO Guide's Design
  Example) or keeps their depth in the truss plane. The wind on the trusses
  takes the face that stands in the truss plane.
- **Results changed: pedestrian bridge example.** `footbridge_72ft` now has
  its tubes turned across, as in the Guide's example: the verticals bend about
  their strong axis in the U-frames (U-frame C 2.863 kip/in, as the example),
  so the chord, post and vertical forces move by up to a few percent
  (`docs/results-changes.md`).
- **Design → U-Frames (Pedestrian Bridges).** Art. 7.1 of the AASHTO
  pedestrian bridge Guide on a half-through truss: the U-frame stiffness C
  (Galambos, as the Guide's example), K of every top chord member from Table
  7.1.2-1, the lateral force Hf = 0.01/K (at least 0.003) of the average
  factored chord compression at the top of each vertical with its moment Hf h,
  and 1 % of the axial load on the end posts. Pinned to the Guide's Design
  Example (C 2.863 kip/in, K 1.47, Hf 0.91 kip, end post 0.34 kip).
- **Maintenance vehicle in Design → Bridge Live Load (pedestrian bridges).**
  **Live load** can now be the H5 or H10 truck of the AASHTO pedestrian
  bridge Guide (Art. 3.2) instead of the HL-93 lanes: one truck moved along
  the span both ways and across the clear deck, its wheel lines shared between
  the stringer lines by the lever rule, no IM and no `m`, in Strength I only
  (Service I is DC + DW). The Pedestrian Bridge wizard's note points to it.
- **Maintenance vehicle on influence lines (pedestrian bridges).** Display →
  Influence Line has a **Maintenance vehicle** button: the H5 or H10 truck of
  the AASHTO Guide Specifications for Pedestrian Bridges (Art. 3.2, Table
  3.2-1; 0.2 W and 0.8 W, 14 ft apart) crossed both ways, no IM, unfactored
  (Strength I only, never with the pedestrian load).
- **File → Export → Drawings (DXF / PDF)**: the structural sheets after the
  `planos-estructurales-cad` conventions (AISC, AWS, ACI, National CAD Standard
  layers and sheet numbers, ISO A sizes, title block on the right). First
  sheet: **S-001 general notes and symbols**, from the project's codes,
  materials, base plates and footings; what the model does not give reads
  **POR DEFINIR** and is listed after the export. One DXF (R2013) and one PDF
  (full size, black and white, pen widths) per sheet; the PDF needs PyMuPDF,
  now part of the desktop install.
- **Drawings: plans, elevations and member schedule.** File → Export →
  Drawings now lists the sheets the model gives: a framing plan per storey (or
  Z grid line) S-1xx, an elevation per X/Y grid line with members S-2xx (one
  for a 2D model) and the member schedule S-601 (designation, grade, count,
  length, kg/m and kg). Each view is at the largest ISO scale that fits, with
  grid bubbles, dimension chains, level tags and supports; collinear pieces are
  labelled once and parallel ones as TÍP.; a label without room is counted
  under the view title. A title block value longer than its cell is cut with
  "...".
- **Drawings: foundations.** With footings designed, File → Export → Drawings
  adds the foundation plan S-100 (outlines, pedestals and marks on the grid),
  the footing details S-5xx (plan with both bar layers and section A-A with
  bars, pedestal, anchor rods, ground line, levels and ACI-style call-outs,
  two types per sheet) and the footing schedule S-602. Equal footings share a
  mark (`Z-1`…), combined footings are `ZC-1`…; the anchor rods' projection
  reads POR DEFINIR.
- **Drawings: base plate and shear tab details.** After the footing details,
  File → Export → Drawings adds the designed base plates (PB-k: plan with the
  column outline and the rods in the check's rows, section with the
  embedment) and shear tabs (PC-k: elevation with bolts, edge distances and
  the AWS A2.4 fillet symbol on both sides with its electrode), four per sheet.
  The plate weld, grout, holes, rod projection and bolt joint type read POR
  DEFINIR.
- **File → Project Information** has Client, Location and Checked by, for the
  drawings' title block.

- **Design → Girder Bridge (AASHTO LRFD)**: the interior and exterior girder
  of a girder bridge at every cross-frame, tenth point and member middle. HL-93
  on the influence line (with the 90 % dual trucks between the DC1 points of
  contraflexure) times the distribution factors of 4.6.2.2 (`L` of Table
  4.6.2.2.1-2); Strength I positive flexure (6.10.7), negative flexure
  (Appendix A6, else 6.10.8, `Cb` from the moments at the cross-frames) and
  shear (6.10.9); Service II flange stresses (6.10.4.2.2, the deck cracked
  past `2 fr`, `Fcrw`). Pinned to Steel Bridge Design Handbook Design Example
  2B (Strength I 4,253 and -5,402 kip-ft, shear 339 kip, Service II -46.42 ksi).
- **A girder bridge wizard** (Define → Create Girder Bridge): continuous steel
  I-girders under a composite concrete deck, for the line-girder analysis of
  AASHTO LRFD 4.6.2.2: DC1 (steel, slab, haunch, overhang taper, forms,
  details), DC2 (barriers) and DW per girder on one girder line that stands
  for all of them, its influence line case, and the deck, bars and cases kept in the design settings for the
  girder check. Its live load distribution factors (Tables 4.6.2.2.2b-1 to
  4.6.2.2.3b-1 and the rigid cross-section of 4.6.2.2.2d) and the flexure and
  shear of composite I-girders (6.10, Appendices A6 and D6) are reproduced
  from Steel Bridge Design Handbook Design Example 2B. New example
  `girder_bridge_2span`.
- **Design → Bridge Members (AASHTO LRFD)**: the axial check of a truss
  bridge's chords, end posts, verticals, diagonals and bracing to AASHTO LRFD 9th
  ed. 6.8 (yield and fracture, with An/Ag, Rp and U) and 6.9 (flexural buckling,
  slender elements by the effective area of 6.9.4.2, single angles by 6.9.4.4),
  with the slenderness limits of 6.8.4 and 6.9.3.
- **ASCE MOP 74 in the transmission tower wizard**: the wind on the steel can
  follow MOP 74 (4th ed.) 2.1 (`Gt`, `δΨ`, round members), or the larger of
  ASCE 7-22 and MOP 74 on each panel (the new default); **From Conductors (MOP
  74)…** fills a load tree from the wires (diameter, weight, tension), the
  spans, the line angle, the wind and glaze ice. New example
  `transmission_mop74` (the manual's section 5.0 suspension tower).
- **A transmission tower wizard** (Define → Create Transmission Tower): a square
  lattice body (the line along X) with cross-arms along ±Y, each a pyramid of
  four chords to its tip with struts, verticals and diagonals; the tips are the
  wire attachments. The load hypotheses are the user's load trees: factored
  vertical, transverse and longitudinal wire forces per attachment, with a wind
  azimuth and factors for the wind on the steel and the self weight. The wind on
  the steel is ASCE 7-22 29.4 (trussed towers, `Kd 0.85`, `G 0.85`, Note 4 on a
  diagonal) or RNC-07 Art. 54 Caso III (`Cp 2.0` with the shielded leeward
  face). Cases `DEAD`, `WIND <azimuth>°`, `WIRES <hypothesis>`, a combination
  per hypothesis and their envelope. Design → Tower Members checks the cross-arm
  members as braces.
- **ASCE 10-15 for lattice members** (transmission towers): Design → Tower
  Members (renamed from "Tower Members (TIA-222-H)") has **Legs and braces
  checked to** TIA-222-H or ASCE 10-15. ASCE 10-15 takes `Fa` of 3.6 with the
  local buckling `Fcr` of 3.7.3, `KL/r` of 3.7.4 (Eqs. 3.7-4 to 3.7-10), `Ft`
  of 3.10 (0.9 `Fy` for a brace bolted by one leg) and the limits of 3.4, with
  no resistance factor. `core.design.asce10` also has the beam, interaction,
  redundant-member and bolt rules of chapters 3 and 4, pinned by the examples
  of Appendix B.
- **A truss bridge wizard** (Define → Create Truss Bridge, AASHTO LRFD 9th
  edition, 2020): a simply supported steel through-truss road bridge, Pratt or
  Warren, from the span, panels, depth, width between trusses, roadway and
  lines of stringers; continuous chords and end posts, pinned web members,
  floor beams, simple-span stringers, top and bottom X bracing joined at the
  crossing, struts and rigid portals. Loads: DC (steel, slab, barriers), DW,
  the Strength III wind across the bridge (`PZ = 2.56e-6 V² KZ G CD`, CD 2.0
  / 1.0 on the trusses, 1.3 on the floor, and the vertical wind of 3.8.2), and
  one unit-load influence line case per line of stringers for the HL-93
  button of Display → Influence Line. Strength I, Strength III and Service I
  combinations without the live load. A new **Bridge** workspace. Example
  `examples/truss_bridge_60m.osmodel`. The wind rules are in
  `core.bridges.aashto_wind`. The geometry page warns when the overhead
  bracing is under 17.5 ft (Art. 2.3.3.2), the depth under 0.100 L (Table
  2.5.2.6.3-1) or the diagonals outside 40° to 60° (Steel Bridge Design
  Handbook 2022). The HL-93 envelope is pinned to Table 3 of the Handbook's
  Design Example 2B (two 90 ft spans).
- **A pedestrian bridge wizard** (Define → Create Pedestrian Bridge, AASHTO
  LRFD Guide Specifications for the Design of Pedestrian Bridges, 2009 with the
  2015 interim): a steel half-through (pony) Pratt truss with vertical end
  posts, no overhead bracing, verticals rigid with the floor beams as U-frames
  and X bracing under the deck. Loads: DC, the 90 psf pedestrian load (Art.
  3.1), the wind of Art. 3.4 (`Pz = 0.00256 Kz G V² Ir Cd` of AASHTO Signs,
  Ir 1.15) with the vertical 0.020 ksf at the windward quarter point, and an
  influence line case per stringer line; Strength I, Strength III (1.40 WS)
  and Service I (0.30 WS) as in the Guide's example. The rules of the Guide
  (maintenance vehicles H5/H10, L/360, vibration 3.0 / 1.3 Hz and Eqs. 6-1,
  6-2, Table 7.1.2-1 for the top chord's K, the U-frame stiffness and the
  lateral frame force of 7.1.1) are in `core.bridges.pedestrian`, pinned to the
  Guide's design example (C = 2.863 kip/in, K = 1.47, Hf = 0.91 kip, Pz =
  58.4 psf, 4.85 / 5.24 Hz); the solved truss matches its member forces within
  1 %. Example `examples/footbridge_72ft.osmodel`. Trusses of the Truss Bridge
  planner can also take vertical end posts.
- **Design → Bridge Live Load (AASHTO LRFD).** The HL-93 load in design lanes
  placed across the roadway where they are worst, on the influence lines of a
  bridge's stringer lines: a wheel between two stringers goes to them by the
  lever rule (4.6.2.4), lanes of 12 ft with wheels no closer than 2 ft to
  their edge and the lane load over 10 ft, one to every lane loaded with the
  multiple presence factor. With the DC and DW cases it lists the axial force
  of every member for Strength I (`γp` where worse, 1.75 LL) and Service I.
  On the Bridge tab of the ribbon. `core.bridges.lanes` (with `Hl93Batch`, the
  one-line envelope for many lines at once).
- **An elevated tank wizard** (Define → Create Elevated Tank, AWWA D100-21): a
  steel water tank on columns braced by tension-only rods, from the number of
  columns, the radii at the base and the tank, the panels and the size of the
  tank; the water, the wind of Sec. 3.1.6 on the tank and every member, the
  earthquake of Sec. 13 (`Ai = 0.7 Sai IE / Ri` on the full tank and the
  vertical `Av`), and the ASD combinations, each solved as a Newton case. A
  new **Tank** workspace. Example `examples/elevated_tank_200m3.osmodel`. The
  rules of the standard (wind, allowable stresses, shell buckling, plate
  thicknesses, earthquake, anchor uplift) are in `core.tanks.awwa_d100`.
- **Design → Tank Members (AWWA D100-21).** The allowable stress check of an
  elevated tank's columns and struts (pipes: `fa/Fa + fb/Fb ≤ 1` with `Fa =
  FL Kj`, `FL` the lesser of the structural one and the shell's by Method 1,
  the weight of a pinned strut at mid-span, `KL/r` 120 or 175) and rods (Table
  5), the one-third increase for wind and earthquake combinations.
- **HL-93 on influence lines (AASHTO LRFD 9th ed.).** Display → Influence
  Line has an **HL-93** button: the design truck (rear spacing swept from 14 to
  30 ft) or tandem times 1 + IM, plus the lane load where the line has the same
  sign, optionally the two trucks of negative moment, for one lane and times
  the lanes and the multiple presence factor. The rules of Section 3 (lanes,
  vehicles, IM, braking, load factors) are in `core.bridges.aashto_lrfd`.
- **Design → Ground Tank (AWWA D100-21).** A calculator for a ground-supported
  flat-bottom steel water tank: thickness of every shell course (Eq 3-37,
  Table 12), wind overturning and anchor uplift, the impulsive and convective
  earthquake of Sec. 13.5 (`Ms`, `Vf`, the overturning ratio `J` with the
  bottom annulus, shell compression with the pressure increase, hydrodynamic
  hoop stress per course), sliding, freeboard (Table 25) and anchors. The
  equations are in `core.tanks.ground`.

- **Pattern loads on towers (TIA-222-H 3.7).** A tick on the Wind page of the
  telecom tower and guyed mast wizards adds, per direction, wind cases with
  the mean pressure (0.55, 0.60 or 0.65 by exposure) above and below the change
  of slope of a lattice tower, or in each of the top three spans of a guyed mast
  when one is longer than 80 ft, each combined with `1.2D` only; the guys keep
  their full wind. Ported from openXtorre.

- **Earthquake on towers (TIA-222-H 2.7).** The telecom tower, monopole and
  guyed mast wizards take Ss, S1, the site class, TL and optionally the period
  on their Wind page: the equivalent lateral force (Fa, Fv, SDS, SD1, Ie, Cs
  with R = 3.0 or 1.5 and ke, ported from openXtorre and pinned to its
  results) from the weight of the members, appurtenances, feed lines and half
  of every guy, one case `EQ` per direction, and the combinations
  `(1.2 + 0.2 SDS) D + 1.0 E` and `(0.9 - 0.2 SDS) D + 1.0 E`. The period is
  the lattice formula, the guyed mast formula, or Rayleigh on the pole.

- **Ice on towers (TIA-222-H).** The telecom tower, monopole and guyed mast
  wizards take ice on their Wind page (thickness of the map, wind speed with
  ice, risk category): a case `ICE` with the weight of the ice on every member,
  the pole, the guys, the appurtenances and the feed lines (the design thickness
  grows with height and topography, `ti Ii Kiz Kzt^0.35`, ported from openXtorre
  and pinned to its results), a `WIND ICE` case per direction on the iced
  structure, and the combination `1.2D + 1.0Di + 1.0Wi`. The appurtenance table
  has optional columns for the EPA with ice and the ice weight.

- **Guyed mast wizard.** Define → Create Guyed Mast builds a straight lattice
  mast with guys at chosen levels to anchors on three or four radials: each
  guy a corotational truss of EHS strand that works in tension only, pretensioned
  (percent of its breaking strength) and with the equivalent modulus of Ernst
  for its sag, half its weight on the mast, the TIA-222-H wind on the mast
  (Gh of a guyed mast) and on every guy, and every combination solved as a
  Newton case. Design → Tower Members checks the guys too (0.6 of the breaking
  strength, TIA-222-H 4.9.7). Example `examples/guyed_mast_30m.osmodel`.

- **Tower member check.** Design → Tower Members (TIA-222-H) checks the legs,
  diagonals and horizontals of a tower built with its wizard over every load
  combination with results: `KL/r` with K = 1 for legs and tables 4-4/4-5 for
  bracing (the half of an X, one or several bolts), `φPn` of 4.5.4, `φTn` of the
  gross section and the slenderness limits of 4.4.2, with the governing
  combination; the failing members can be selected. Also on the Tower tab.
  It checks a monopole's shaft too: the interaction of 4.8.2 at both ends of
  every member, with the round and polygonal strengths of 4.5.4.1, 4.7 and
  table 4-8 ported from openXtorre and pinned to its results.

- **Polygonal tube sections.** A section's shape can be a regular polygon
  (`{"kind": "polygon", "sides", "d", "t"}`, `d` across the flats): the 3D view
  draws it, and the monopole wizard gives it to its polygonal shafts
  (`examples/monopole_30m.osmodel` regenerated; its results do not change).

- **Monopole wizard.** Define → Create Monopole builds a tapered steel pole
  (round or 8, 12, 16 or 18 sides) from its shafts and slip-joint laps, cut
  into members with the section of their diameter and P-Delta
  transformations, its antennas and feed lines, the TIA-222-H wind on a pole
  (Kd 0.95, Gh 1.10, CF of tables 2-8a/2-8b) along +Y and +X, and the TIA-222-H
  combinations, each solved as a Newton case of its own. Example
  `examples/monopole_30m.osmodel`.

- **Telecom tower wizard.** Define → Create Telecom Tower builds a
  self-supporting lattice tower (3 or 4 legs, taper, X, single, K or diamond
  bracing), its antennas, dishes and feed lines, and the TIA-222-H wind: per
  panel `qz Gh CF (Df ΣAf + Dr ΣAr Rr)` with Kz, Kzt, Ke and Gh, per
  appurtenance `qz Gh Ka EPA`, at 0°/45° (square) or 0°/60°/90° (triangular),
  plus service cases, with the TIA-222-H combinations 1.2D + 1.0W, 0.9D + 1.0W
  and 1.0D + 1.0Ws. The wind functions are ported from openXtorre and pinned to
  its own results. New **Tower** workspace; example
  `examples/tower_lattice_30m.osmodel`.

- **Stair walking vibration.** The stair wizard checks a straight stair
  against AISC Design Guide 11 (2nd ed.) 4.3: vertical and lateral natural
  frequencies of the flight (≥ 5 and 2.5 Hz) and the peak acceleration of a
  normal and a rapid descent and of a group (1.7, 3 and 4.5 %g), with the
  damping on the Loads page (0.01 bare, 0.03 to 0.04 with soffit). A U or L
  stair is pointed to a modal analysis. New module `core.design.footfall`.

- **Stair wizard.** Define → Create Stair builds a steel stair, straight, U or
  L with a landing on posts or pinned to the building: two stringers per
  flight with a welded tread at every step, the finishes and the live load of
  the code on the plan (ASCE 7-22 Table 4.3-1 100 psf, or 40 psf in a dwelling;
  RNC-07 Tabla 1 and NSCM Tabla 7.1.1 500 kg/m²) and its combinations. The tread
  and handrail loads of the code are listed for their local checks. The project
  switches to the new **Stair** workspace. Example `examples/stair_u.osmodel`.

- **Sign wizard.** Define → Create Sign builds a sign or billboard on one or
  two posts: the rails and studs of the panel, its weight, and the wind cases
  of ASCE 7-22 Chapter 29 (Cases A, B and C of Figure 29.3-1, openings under
  30 %, the posts as round or square chimneys of Figure 29.4-1) or RNC-07 Art. 54
  Caso II (normal and 45° with the d/10 eccentricity), each along +Y and -Y,
  with the combinations of ASCE 7, RNC-07 or NSCM. The project switches to the
  new **Sign** workspace. Example `examples/sign_billboard.osmodel`.

- **Unequal-leg angles in the steel check.** An L with unequal legs is no longer
  reported as not designed: compression by E3 or the E4-4 cubic of an
  unsymmetric member and E7, flexure about the principal axes by F10 (lateral-
  torsional buckling with βw), shear by G3 and the H2-1 interaction. E5's
  effective slenderness of an angle loaded through one leg is available to the
  tower and truss wizards to come.

- **Workspaces.** A picker at the bottom right of the status bar adds a
  contextual ribbon tab for the kind of structure, next to Home: **Warehouse**
  (wizard, cases, run, steel checks, report) or **Building** (wizard, storeys,
  mass source, seismic loads, diaphragms, checks, report). The Warehouse and
  Building wizards switch to theirs, and the project saves the choice
  (`meta.workspace`, left out of the file while it is `general`). The menus and
  the general tabs never change, and the choice leaves results current. First
  piece of the common base for the steel-structure wizards.

- **Double angles (2L).** Design → Double Angles defines a pair of AISC
  angles back to back, in contact or with a gap (the gusset plate), long or
  short legs back to back, with their stitch connectors (welded or snug-tight
  bolts) and spacing. It adds the analysis section, and the Steel Frame Check
  designs it to AISC 360-16: E4 flexural-torsional buckling with the E6
  modified slenderness, F9 in the plane of symmetry, G3 on the legs. Auto
  Select tries the angles of a list as pairs with the same gap.

- **Design → Member Classification → Lengths back to automatic.** Removes the
  Lx, Ly and Lb entered for the selected members (by a wizard or in the Steel
  Frame Check overrides), so the check takes them from the bracing points. A
  warehouse generated before 0.0.85 keeps the rafter lengths its wizard wrote
  (the whole eave-to-ridge length with roof stiffeners): select its rafters and
  press it to get the lengths between the stiffeners.

- **Bar bending schedule.** Design → Bar Bending Schedule lists every bar of the
  designed beams, columns and footings with its mark, a sketch of its shape, the
  out-to-out dimensions, the length to cut (bends and hooks of ACI 318 Tables 25.3.1
  and 25.3.2), the count and the mass, and how many commercial bars to buy of each
  size (12 m, or the length you set). Bars longer than that are lapped where the code
  allows. It exports to XLSX or ODS and is in the report, the results workbook and the
  drawings (sheets S-603 on), and the beam, column and footing sheets carry its marks.

- **Special walls and coupling beams after ACI 318-25.** Design → Concrete Walls has an
  Edition box. With 318-25 only the earthquake's part of the shear is amplified, by the
  Ωv and ωv of Table 18.10.3.3.3; the shear limit of a wall with flanges rises up to
  20 % (αsh); and the hoops of coupling beams are spaced by the grade of their bars.
  The help no longer says that both editions have the same values.

- **Beams, columns, piles and flexure of walls after ACI 318-25.** With that edition φ is
  held to the line of 21.2.2.3 between 0.1 f'c Ag and the balanced point, which lowers the
  strength of sections with flanges or with more steel in one face, and the beams of a
  special moment frame need the larger, not the smaller, of 0.3 h and 250 mm (18.6.2.1).

- **Footings and hooks after ACI 318-25.** Footings take the edition of the concrete
  design: Vc = 0.17 λ √f'c b d in one-way shear and no size effect in punching (13.2.6.2).
  The 90° hooks of footings, pile caps and drawings have the length of 25.4.3.1, with the
  coefficient of the inch-pound edition (the SI edition has a misprint).

- **Anchor rods after ACI 318-25.** Design → Base Plates has the same Edition box. With
  318-25 the concrete breakout takes the new φ and ψa, with ticks for a redundant
  connection and for supplementary reinforcement, and tension with shear is checked
  apart for the steel and for the concrete.

- **Mat foundations.** Design → Mat Foundations (ACI 318) checks and reinforces a
  mat of shells on area springs: soil pressure, contact and settlement with the
  service loads; the bottom and top bars of every strip, one-way shear and punching
  at every column, at an edge or a corner too, with the strength loads. Generate
  lays the strips out from edge to edge, and Needed Thickness finds the thinnest
  mat that passes. The report has its chapter in English and Spanish.

- **Pattern live load.** Define → Pattern Live Load places the live load on alternate
  bays, on every two adjacent bays and as a checkerboard (ACI 318 6.4), each as a
  load pattern and a static case, and puts their envelope with the full live load in
  the live case's place in the combinations, so every design check takes the worst.
  The bays come from the columns, walls and supports of each level. Repeating the
  command makes them anew, and the checks say when they are out of date.

- **Live load reduction.** Design → Live Load Reduction: each beam and column is
  designed with the live load times its own factor, from the floor area it
  supports, by ASCE 7-22 (4.7, 4.8), NSCM (7.1.6), RNC-07 (Arts. 10 and 12) or EN
  1991-1-1. The tributary areas are followed from the floor panels or shells down
  beams, girders and columns, and AT, KLL or the factor can be typed. The steel and
  concrete frame checks, Auto Select, the reinforcement design and the strength of
  composite beams use it; slabs, deflections, reactions and foundations keep the full
  live load. The report and the calculation memory print the table. A project that
  does not use it gives the same results as before.

- **Define → Slab with Openings.** A horizontal slab of any outline (L-shaped, skew, curved)
  with rectangular, round or polygonal openings and zones of another shell section, meshed
  into quadrilaterals around its columns, beams and walls. With shells selected it reads
  their outline and openings back, so an opening is cut in a slab that is already meshed;
  the loads, groups, area springs and diaphragm follow the new shells, in one undo step.

- **Define → Ribbed Slab Wizard.** Ribbed, waffle and joist-and-block slabs as an
  orthotropic shell section with the stiffness, weight and mass of their topping, ribs and
  fillers, checked against the limits of joist construction of ACI 318-19 8.8 and 9.8. It can
  add the solid section of the same depth, and Define → Slab with Openings puts solid heads
  at the columns (**Add Heads**) and turns the shells so that the ribs follow a given angle.
  The material quantities count the real concrete.

- **Design → Slabs of ribbed, waffle and joist-and-block slabs (ACI 318-19 8.8, 9.8).** Each
  rib is designed as a T section, with the bars per rib, its shear without stirrups, the
  steel of the topping across one-way ribs and the cracked stiffness of the T for the
  deflection. Solid heads are designed apart, and the report has the new tables.

- **Design → Slabs with openings (ACI 318-19 8.5.4, 22.6.4.3).** The strips are designed
  with the net width beside each opening; a new Openings table gives the bars each one
  interrupts, those to add at its sides and the limit of 8.5.4.2; an opening within `4h` of a
  column reduces its critical section. Triangular shells count in the strips, and shells of
  another section inside a strip (a drop panel) are designed with their own thickness.

- **Flange plates, gussets and HSS joints.** Design → Steel Connections → Flange
  Plates, Gussets and HSS Joints checks, with AISC 360-22 Chapters J and K, moment
  connections with bolted or welded plates on the beam flanges, gusset plates of
  braces and truss diagonals without seismic requirements (uniform force method), and
  welded K, T, Y and cross joints of HSS trusses. It suggests a first detail from the
  members and takes the forces from the design load sets; the report and the
  calculation memory print the checks, in English and Spanish. Connections by Joint
  now suggests them. Compared with the AISC Design Examples v16 and Design Guides 24
  and 29 (Verification Manual D-51 to D-55).

- **Slender concrete columns** (ACI 318 6.6.4). Design → Concrete Frame Check and
  Concrete Reinforcement Design magnify the column moments: the loads that sway a storey by
  1/(1 − Q), which the beams get too, and each slender column along its length. Cases
  with P-Delta are not magnified for sway. The dialogs can neglect it. Verification
  Manual D-43.

- **Pile caps.** Design → Pile Caps (ACI 318) stands a support on 2 to 12 piles
  in the usual arrangements, or on any group. It checks the compression, tension
  and lateral force of every pile with the service loads; with the strength
  loads, one-way shear, punching at the column and at the piles, flexure, bearing
  and the development of the bars, and a strut-and-tie model (Chapter 23) when the
  piles are close to the column. It sizes the number of piles, the thickness and the
  bars. The report has its chapter in English and Spanish, and the 3D view draws
  the cap and its piles.

- **Pier and spandrel labels, and the forces of a shell wall.** Assign → Area →
  Pier and Spandrel Labels says which shells act together as a wall pier (per
  storey) or as the beam over an opening. The Results panel, the report and the
  results workbook then give P, V2, V3, T, M2 and M3 at the ends of each one, for
  static cases, response spectrum cases (combined from the forces of each mode)
  and load combinations. View → Color By paints the walls by label, the ETABS
  import keeps the labels of the file, and the new example `coupled_shell_wall`
  shows it.

- **Accidental eccentricity and several directions in a response spectrum case.**
  Analyze → Cases, Response Spectrum: an accidental eccentricity (5 % in ASCE 7
  and NSCM, 10 % in RNC-07) adds the absolute response to a static torque on
  every floor, and the case can act in a second and third direction, each with
  its own spectrum and scale factor, joined by SRSS or by 100 % of one plus a
  share (30 %) of the others. Displacements, reactions, member forces, storey
  shears and drifts, reaction totals, the report and the results workbook carry
  both; the torques have a table of their own. The storey checks scale each
  direction of such a case on its own, and the combination generator does not
  pair it again with the 100 % + 30 % rule.

- The **SAP2000 import and export** keep a spectrum case's accidental
  eccentricity and its directions, which used to leave the case out.

- **Design of concrete walls of shells, and ordinary walls.** Design → Concrete Walls
  adds a wall for each pier label and a coupling beam for each spandrel label, and
  checks every storey with the forces of the shells. A wall is special (ACI 318-19
  18.10) or ordinary (Chapter 11: shear, least steel, spacing and out-of-plane axial
  strength). A coupling beam without diagonals can have longitudinal bars: its
  flexure is checked and, in a special wall, its shear is not less than 2 Mpr / ln.
  The report gains a chapter on walls with the bars and boundary elements of each
  pier. Verification cases D-39 (SEAOC Volume 3, Example 1, with shells) and D-40.

- **Concrete walls with flanges (T, L, C, I or box).** A pier label may cover shells
  that turn a corner: Design → Concrete Walls checks it with its effective flanges
  (18.10.5.2), bending about both axes at once, and the shear of the webs and of the
  flanges. Verification case D-41.

- **Wind on the roof and the cladding of any 3D model.** Define → Wind on Roof
  and Cladding loads the purlins, girts, rafters, columns or shells of a model
  that no wizard made, with RNC-07 or ASCE 7-16: the wind of the main system
  **with the uplift of the roof** (`WIND +X` …), or components and cladding by
  zones and effective area (RNC-07 Arto. 58, ASCE 7-16 chapter 30;
  `WIND CC SUCTION`, `WIND CC PUSH`). It reads the envelope (flat,
  single-pitched or gable, ridge along X or Y) from the model.

- **Crane loads on the runway beams of any 3D model.** Define → Crane Loads
  puts a bridge crane (two lines of runway beams) or a monorail (one line) on
  the selection, with RNC-07 Arto. 10 or ASCE 7-16 4.9: wheel loads from the
  weights or the data sheet, impact, transverse and longitudinal forces, with
  the crane over each support and in each span. The cases go in a `CRANE`
  envelope, which Define → Load Combinations takes as one live load.

- **Torsion, T, L and circular members in the concrete design** (ACI 318-19 and
  318-25). Design → Concrete Frame Check checks torsion over its threshold: the
  size of the section, the closed stirrups with the shear, the longitudinal steel
  with the bending and the stirrup spacing (22.7, 9.5.4.3, 9.7.6.3.3), as
  equilibrium torsion or reduced to φTcr as compatibility torsion (22.7.3.2).
  Design → Concrete Reinforcement Design now designs T and L beams, circular columns
  with ties or a spiral, and the steel of torsion with bars on the side faces. The
  calculation memory and the drawings show the new bars and shapes. Verification
  Manual D-42, D-48 and D-49.

- **Direct Analysis Method with a response spectrum.** Design → Direct Analysis
  Method no longer leaves out the combinations with a response spectrum: their
  gravity part is a second-order case, a modal case starts from it with the
  stiffness x0.8, the spectrum runs again on that modal case, and a load
  combination `DAM …` adds the two and is the load set of the Steel Frame Check.
  The Steel Frame Check says when no load set carries second-order effects, and
  the Warehouse Wizard ticks the direct analysis method by default (LRFD codes).

- **Modal cases on a preloaded structure.** Analyze → Analysis Cases, Modal:
  preload static cases run first and stay on the structure; with P-Delta on the
  preload (1.2D + L, say) the periods are those of the loaded structure. The
  ETABS import turns ETABS's preset P-Delta into such a preload of its modal
  cases, so their periods come close to ETABS's. A response spectrum case on such a
  modal case takes its preloads and stiffness factor too: its forces are the
  earthquake's on the P-Delta stiffness of the gravity load, without the gravity
  forces themselves. The linear static cases ETABS solves on its preset P-Delta
  are imported the same way: each runs on the stiffness of the structure under
  that load and reports its own loads only, so they still add up in combinations.

- **Help → Verify Calculations.** Solves the cases of the Verification Manual on the
  user's computer with the installed solver, in a few seconds and without touching the
  project; lists every quantity beside its reference, error and tolerance; and saves a
  PDF certificate with the version, the solver, the system and the date, in English or
  Spanish. The analysis command line does the same with `--verify`, and the smoke test
  of the packaged application runs it before a release.

- **ETABS import: footings and mats on soil springs.** A floor with an area
  spring (`AREASPRING ... U3`, compression only when ETABS says so) becomes a
  meshed shell on its spring bed, so a building that stands on soil springs has
  vertical support. Filled decks now weigh their concrete and sheet; cold-formed
  lipped channels are built from their bent plate; joints, frames and shells
  keep their ETABS label and storey as their name (`B12@Story1`); a bay closed
  where two beams cross takes its floor load; and a file of ETABS tables (not a
  model) is refused with what it is. A floor without a diaphragm now ties its
  storey as a rigid one (ETABS stiffens the deck in its plane), and frames ETABS
  does not mesh at crossings, such as bracing rods, keep Run's auto-mesh off, so
  the periods come close to those of ETABS.

- **Stiffness factor of a modal case.** Analyze → Analysis Cases, Modal: the
  factor on the frames' stiffness (1 by default; 0.8 to compare with a program
  that keeps the direct analysis reduction in its periods). The ETABS import
  says when a file's steel design uses direct analysis.

- **Import ETABS text (.e2k).** File → Import → ETABS Text reads a building
  drawn on storeys: points and lines placed on each storey become joints and
  frames, with the storeys, grid lines, rigid diaphragms, materials, frame
  sections, local axes, releases, point and frame loads, linear static cases
  and combinations. Each storey of a wall is a shell that Run meshes into
  pieces of at most 1 m, with its uniform loads. A floor is not modelled (unless it stands on soil springs): its
  uniform loads and load sets, and its slab's own weight (as the load pattern
  `Slab self weight`, in every static case that carries self weight), go to the
  beams of the framed bays it covers as floor loads, and its diaphragm takes
  every joint of the storey inside it. The mass source, eigen modal cases and
  response spectrum cases on a tabulated spectrum come across too. Sections
  from a database (W, HSS, L… with `FILE "AISC15"`) are looked up in the AISC
  v16 table, channels, angles, double angles and tees given by their
  dimensions are built from their plates, rods and circles need only their
  diameter, and a point's third coordinate puts it below its storey. A joint
  only pinned members reach has its rotations held, and a joint no element
  reaches is removed, so the model solves where ETABS drops those DOFs. Ramps,
  null areas, cold-formed shapes other than lipped channels and code spectra are
  counted and reported, and the log says so when no joint is held
  vertically and when a seismic, wind or notional pattern (ETABS automatic
  loads) arrives empty. Joints within 5 mm of each other are merged, as ETABS
  joins them. Imported static cases solve with UmfPack. Written from the text format alone,
  without CSI software, and checked against the key names of real models (no
  file ETABS saved is in the repository) (#447).

- **SEAOC validation examples.** `examples/seaoc_*` rebuild worked examples of
  the 2012 IBC SEAOC Structural/Seismic Design Manual, starting with Vol. 4
  Design Example 1 (six-storey steel special moment frame with RBS
  connections), and [docs/validation/seaoc.md](docs/validation/seaoc.md)
  compares the manual's numbers with the program's: the equivalent lateral
  forces, the RBS geometry and probable moment, the hinge shear, the panel
  zone and the storey checks agree. Design Example 2 (SCBF on line 1) agrees
  on the brace and column forces, the brace strengths and the capacity-limited
  column and beam forces. Design Example 3 (BRBF, 3D)
  agrees on the storey forces, the line-4 drifts and brace forces, and the
  displacements within about 10 %. Design Example 4 (plate shear wall, strip
  model) gives the manual's period, with deflections 15 to 22 % smaller.
  Design Examples 8 and 9 (base plates) reproduce the Design Guide 1 numbers;
  the manual departs from DG1 in the plate thickness and the rod strength.
  Design Example 7 (deck diaphragms) agrees on the diaphragm forces, the
  collector level forces and the end shears of Example 7A.

- **SEAOC validation, Vol. 5 (isolation and dampers).** `examples/seaoc_v5_e1_lrb`,
  `seaoc_v5_e1_fp` and `seaoc_v5_e1_effective` (Design Example 1, isolated
  building) and `examples/seaoc_v5_e2_smf_dampers` (Design Example 2, SMF with
  viscous dampers) rebuild two worked examples of the 2012 IBC SEAOC
  Structural/Seismic Design Manual, compared in
  [docs/validation/seaoc.md](docs/validation/seaoc.md). Isolation: the
  lead-rubber loops (Keff and energy, nominal and bounds), the friction pendulum
  test loops, TD, DD and DM agree; the torsion amplification of the model's
  bearings is 1.10 against the 1.15 of Eq. 17.5-5, and the program's friction
  pendulum element is 0.6 to 2 % stiffer than the manual's straight bilinear
  line. Dampers: the ELF, the P-Delta deflections and periods, the
  first mode shape and the dampers' damping ratio (24.9 % and 12.4 % against
  25 % and 12 %) agree; the example's modal case is first order, so its
  periods are 4 to 8 % shorter. The manual's response history records are not
  published.

### Changed

- **No SAP2000 file is ever committed**: the S2K tests build their files at run time, and a test fails if the repository tracks a `.s2k`, `.$2k`, `.sdb` or `.e2k` file or a file holding SAP2000's program control table.

- **Masonry → Reinforced Walls checked against the TMS 402-16 text.** A squat
  wall (Mu/(Vu dv) below 1) of any class now has the maximum flexural
  reinforcement of α = 1.5 (9.3.3.2.4: no limit only with R ≤ 1.5), where an
  ordinary wall had none; an intermediate wall's horizontal bars may be 120 in.
  apart (7.3.2.3.1; the 48 in. of 7.3.2.5 is for the vertical bars only); and a
  special wall's vertical reinforcement must be at least a third of the shear
  reinforcement required (7.3.2.6 c). The other clauses and equations (φ,
  εmu, stress block, Equations 9-15 to 9-21, 7.3.2.6.1.1) were confirmed.
- **Deck diaphragm collectors.** Design → Deck Diaphragms designs a collector
  for the level force of ASCE 7-16 12.10.2.1, the largest of Ω0 Fx, Ω0 Fpx and
  Fpx,min but not more than Fpx,max, instead of Ω0 times the diaphragm shear
  without that cap. Checked against SEAOC Vol. 4 Example 7A (Tables 7A-2 and
  7A-4).

- **Beam end stirrups run to the end quarter.** Design → Concrete Reinforcement
  Design chooses the end stirrups for the shear of the quarter of the span at
  each end, so their zone is now at least L/4 long (2 h when longer); it was
  2 h, and Design → Concrete Frame Check found the middle spacing short just
  past it. The drawings label the zone *EXTREMO*.

- **Footings under a large base moment.** When the column's factored reaction
  alone falls outside the footing, the strength checks take the pressure of the
  reaction plus 0.9 × the weight of footing, pedestal and fill (which loads the
  slab back) instead of failing at any size. Sizing a footing is several times
  faster (the pressure planes and strip integrals are cached), and the footings
  chapter of the report is in Spanish when the report is.

- **Minimum flexural steel only where it is needed.** Design → Concrete
  Frame Check applies As,min (9.6.1.2) to a face only when the member puts it
  in tension, and not where φMn is at least 4/3 of the moment (9.6.1.3); it
  used to flag the compression face of a beam too.

- **The concrete frame check is about fifteen times faster.** The design
  curve of a section (φPn, φMn) is built once per curve and sign, not once per
  station and load set.

- **Results changed: skewed pinned members.** A member pinned at an end
  (M2 and M3 released, torsion kept) whose axis is skewed to the global axes
  is released inside its element when the element can do it exactly
  (`elasticBeamColumn`, elastic section without shear areas, only full-length
  uniform loads), instead of hanging off a hidden node held by a penalty
  spring. The telecom tower's sections have no shear areas now, so its braces
  take that route: the legs' spin was held only by those springs (condition
  number 1e11) and the tower's results differed between processors in the
  fifth digit. `tower_lattice_30m` moves by up to 0.1 % (`docs/results-changes.md`).

- **The steel frame check designs steel members only.** A member whose
  section is made of a concrete or masonry material is left out with a note,
  even when its section is named after an AISC shape or the overrides name
  one. A hot-rolled member with no grade of its own or of its family takes Fy
  and Fu from its section's steel material (A36 is checked with 36 ksi), no
  longer from the dialog's values, which now apply only to members without a
  steel material.
- **The Windows executable has an icon and a version.** `OpenSeesStudio.exe`
  shows the OpenSees Studio icon in Explorer and the taskbar, and its
  Properties → Details tab names the product, the version and the license.
  Its bootloader is now built from source for each release instead of the
  stock PyInstaller one, which a few antivirus engines flag in every program
  that uses it.

- **Results changed: concrete frame check.** Columns and the beams that meet them carry
  second-order moments by default. A frame with Q ≤ 0.05 and stocky columns does not change.

- The beam sheets draw each bar as the piece to cut: the added bars over an inner
  support are one bar instead of two halves, long bars show their laps, and in a
  special moment frame the stirrups are closer along them (18.6.3.3).

- Material Quantities counts the reinforcement of designed beams and columns from the
  bending schedule, with stirrups, ties, hooks and laps, instead of the bars of the
  section.

- **ACI 318-25 is the edition of new projects** in every concrete, footing, pile cap and
  base plate design; 318-19 is still in the Edition box. A project saved with one of those
  designs stays on 318-19 and gives the same results; its file now names the edition. A
  project saved without any starts with 318-25.

- **Hinges of concrete beams and columns at the target displacement (ACI
  369.1-22).** Design → Target Displacement and the report list, for both ends of
  every concrete beam and column, the plastic rotation at δt against the IO, LS and
  CP limits of ASCE 41-23 Chapter 10, next to the steel table. The limits depend on
  the axial load, the stirrups and the shear at yielding. The dialog asks what the
  model does not say: splices, embedment, the hooks of the ties, and whether the
  strengths are nominal. Joints, walls and slab-column connections are not assessed
  yet.

- **Load combinations take a wind of one direction with one sign.** Define →
  Load Combinations no longer reverses `WIND +X`, `WIND -X A`,
  `WIND CC SUCTION`…: the opposite wind is another case, and a reversed
  suction is not a wind. `WIND X` and `WIND Y` still act both ways.

- The example `rnc07_ejemplo_iii_fundacion` has thicker corner footings (1.0 m):
  the torsion of the corner columns asks for larger bars, and their hooks need the
  depth. Its analysis results are the same.

- **Verification Manual: reports.** Ten new cases (R-01 to R-10) read the finished
  files back and compare their numbers with closed forms or with the stored
  results: the report (static, modal, spectrum and storey results, steel and
  concrete ratios) in every unit system, in Word and in Spanish; the calculation
  memory in its four formats and two languages; and the results workbook in .xlsx
  and .ods.

- **Steel design to AISC 360-22.** New projects are checked with AISC 360-22;
  a project saved with 360-16 keeps it until you change **Edition** in Design →
  Steel Frame Check. A file that never stored design settings takes 360-22. Under
  360-22, besides the HSS torsion of H3 that was already there: minor-axis bending
  with slender flanges uses 0.70 E (F6-4, 1.4 % more), noncompact HSS walls the exact
  interpolation of F7-2 and F7-6 (under 0.1 %), and a column whose girts or purlins
  hold one flange only can be checked for torsional buckling about them (E4-10) with
  the new **Bracing offset ya**. A new **Lz** gives an I-shape its own torsional
  length in both editions. Both are saved only when used.

- **Connection checks to AISC 360-22.** Fillet welds take the load angle
  (`kds`, J2-5), and kds = 1.0 for welds to the end of a rectangular HSS in tension;
  shear tabs offer ASTM F3148 bolts (Group 144); bolt groups and section numbers are
  those of the 2022 edition.

- **Verification Manual as quality control.** `docs/verification-manual.md` is
  organised as Analysis (linear static, nonlinear static, linear dynamic,
  nonlinear dynamic), Design by material and Reports, with a coverage table that
  also lists what has no case yet. Fifteen new analysis cases (V-23 to V-37):
  chained cases, a factored combination with 0.8 E, Euler columns, a three-bar
  truss and a portal frame pushed to collapse, snap-through, tension-only X
  bracing, damped free vibration, resonance, SRSS and CQC of a two-storey
  building, an elastic and an elastoplastic oscillator under a ground motion
  against solutions computed without OpenSees, a sudden load on a yielding
  spring, Coulomb friction and a pendulum released at 90°. The cases moved from
  `tools/verification_manual.py` to `opensees_studio.services.verification`.

- **Verification Manual: sources and models to open.** Every case says where its
  reference comes from (work, edition, example or equation, page) and how the
  citation was confirmed; one not compared with the publication yet is marked.
  The models of the analysis cases, and of the two design cases that start from
  an analysis, are in `examples/verification/`, and the manual says where to read
  each quantity. Three AISC citations were wrong and are corrected, with no change
  in the program's results: D-01 is 893 kips in Example E.1A (not 892), D-02 is
  305 kip-ft in F.1-2B (not 306 in F.1-2A) and D-04 is Example H.1B (not H.1A).

- **Verification Manual: design by material.** Twenty-two new design cases (D-16
  to D-37) from published examples, each compared with its publication: end plates
  and plate shear walls (AISC Design Guides 4 and 20), special walls, coupling
  beams and flat plates (SEAOC, StructurePoint), cold-formed members and deck
  diaphragms (AISI, SDI), reinforced masonry walls and the simplified method of
  RNC-07 (Taly, Klingner, RNC-07), composite beams, floor vibration and joists (AISC,
  AISC Design Guide 11, Vulcraft), and base plates, footings and piles (AISC Design
  Guide 1, ACI 318, SEAOC). Cold-formed steel, masonry, composite members and
  foundations had no case before.

- **Verification Manual: the design codes compared with their text.** The eleven
  cases that cited AISC 360-16, AISC 341-22 or ACI 318-19 without having been
  compared with them (V-24, D-05 and D-07 to D-15) now give the page of each
  clause. No equation or expected value changed; D-12 to D-14 now say that they
  check nominal strengths, and D-13 gives all the dimensions it uses.

### Results changed

- **Concrete frame check.** The shear of a T or L beam takes its
  web as bw; it was the gross area over the depth, which is wider and gave a shear
  strength that was too high. A circular member is checked for the resultant
  shear with bw = D and d = 0.8 D, and for the resultant moment. Torsion over the
  threshold is checked with the stirrups and bars instead of only flagged. The
  moment strength of a member with more steel in one face, or with a flange, could
  come out too low (up to a half in a T beam with bars in one face only): the
  interaction curve joined points of the two senses of bending. In a special moment
  frame that also lowered the shear by capacity, which was unsafe.

- **Columns of special moment frames.** With Pu > 0.3 Ag f'c the
  hoops of the ends take kn = nl / (nl - 2) of Table 18.7.5.4, which was 1 and
  asked for too little steel, and the bars held by ties stand at most 200 mm apart
  (18.7.5.2(f)). The joints take the coefficients of ACI 318-19 Table 18.8.4.3
  (1.7, 1.3, 1.0, 0.7), by the direction of the shear.

- `seaoc_v1_e2_spectrum`, case RS X: the 10 s oscillator takes SD1 TL / T²
  instead of Sa(TL) (see `docs/results-changes.md`).

### Fixed

- Pressing OK in Design → Concrete Frame Check no longer drops the coupling beams and
  the piles saved with the project.

- The SAP2000 export wrote a response spectrum case without its scale factor.

- Display → Response Spectrum drew the spectrum without the case's scale factor,
  so the mode markers did not fall on the curve.

- **Run's auto-mesh: a bar cut at a crossing is still split at the joints on
  it.** Its pieces were new elements outside the selection, so a member ending
  on such a bar beyond the crossing was left unconnected and vibrated on its own.

- **Run's auto-mesh: a frame ending near another's end.** A beam that ends on a
  chord a few centimetres from the chord's joint was taken as ending at the joint
  and left unconnected; only a node within a tenth of the tolerance of a bar's
  end is now its end.

- **Results changed: shear of tee stems.** The stem of a tee now takes its shear
  strength from G3 (`Cv2` with kv = 1.2), as both editions of AISC 360 ask, where
  it took the web formula of G2.1. Only five shapes with very thin stems change
  at Fy = 50 ksi (MT6X5.4 and MT6.25X6.2 among them): 3 to 11 % less strength.

- **Labels of flexural-torsional buckling.** Tees and channels cite E4-3, the
  equation they use, where they said E4-5.

- **A pushover could stop one step before its target.** When the target
  displacement divided by the step size is a whole number that floating point
  writes just below it (0.3 with steps of 0.1, 0.88 with steps of 0.002), the
  last step was not run. No bundled example was affected. Found by the
  snap-through case of the Verification Manual.

- **Results changed: zees with inclined lips were slightly too small.** The
  flange and the lip of a cold-formed zee stopped short of the outside corner
  when the lip is not at 90°. An 8ZS2.25x059 with lips at 50° had 0.5 % less area
  and Ix and 3 % less Iy than the AISI Manual prints; it now agrees to the printed
  figures. The old values were on the safe side for strength and stiffness. Cees and zees with lips at 90°
  do not change, and no bundled example uses a zee. In a project already
  saved, the analysis keeps the stored section properties and the design check uses
  the corrected ones; pick the section again to update both. Found by the Verification Manual.

- **Results changed: reaction totals of a joint with a restraint and a spring.**
  The reaction of such a joint (a footing fixed in plan on a vertical spring)
  already carries its spring, and the reaction totals per case and combination
  added the spring a second time: a 6 m beam under 20 kN/m gave 180 kN instead of
  120 kN. The reaction of each joint, the forces and the displacements were right.
  Found by the Verification Manual.

- **The report's support reactions leave no support out.** Joints held only by
  springs were missing from the table of support reactions, from its sum and from
  the count of supported joints.

- **The calculation memory prints the largest value of each limit state.** The
  table and the calculation steps of a steel or cold-formed member showed every
  limit state at the governing station only, so the shear of a simple beam that
  governs in bending was printed as zero. Each limit state is now shown where its own
  ratio is largest, with its load set and station. The governing ratio and the
  status of every member are the same as before.

- **SAP2000 import: a case's scale factor on area loads.** A SAP2000 static
  case that applies a load pattern with a factor other than 1 made a copy of
  the pattern with every frame and joint load scaled but its area pressures
  and floor loads left as they were; they are scaled now.

- **Run's auto-mesh in a model drawn in millimetres.** A frame whose end lands
  on another one's span, or two frames that cross, were not divided in a model
  in millimetres or inches (the tolerance that keeps the ends clear was taken
  as a fraction of the bar instead of a length), so the joint stayed
  unconnected and the analysis could fail with a singular matrix. The search is
  also much faster on large models: tens of thousands of frames now take
  seconds, not minutes. Several crossings at one point no longer leave a
  piece from a joint to itself, and a crossing next to an existing joint
  reuses it instead of laying a new one on top without joining them.

- **OCBF brace slenderness (AISC 341 F1.5b) only for V braces.** The
  `4 sqrt(E/Fy)` limit is for braces in V or inverted-V configurations; it was
  applied to every OCBF brace and flagged X braces (SEAOC Vol. 4 Ex. 6, ratios
  1.01 to 1.05). A brace is in a V when an end meets a beam away from the
  columns and every brace meeting there comes from the same side.

- Design → Concrete Frame Check no longer drops the special walls of
  Design → Concrete Walls when its settings are saved.

- **SMF hinge shear and panel zone (AISC 358 / 341).** The shear at an RBS
  hinge is now Eq. 2.4-3, `2 Mpr / Lh + Vgravity`, with `Lh` between the
  hinges (the span less half of each column depth and `2 Sh`) and the
  gravity shear of 1.2D + 0.5L + 0.2S at the hinge; before it took `L - 2 Sh`
  and no gravity. The panel zone demand is projected from `Mpr` at the hinges
  (E3.6e) less the column shear of the mechanism, with φv = 1.00 (Ωv = 1.50)
  instead of 0.90. SEAOC Vol. 4 Ex. 1 now agrees (V 137 kips; panel zone Ru
  1158 kips: the manual's 1034 drops the `Vh Sh` term with the wrong sign).

- **SCBF capacity design (AISC 341 F2.3).** Each brace takes Ry and Fy of its
  own steel grade (A500 Gr. B round HSS: 42 ksi, Ry 1.4), not the global
  settings, and the columns and beams take the forces of the two mechanisms
  (all braces at their expected strength; compression braces post-buckled) by
  statics, instead of every seismic force times the largest brace ratio.
  SEAOC Vol. 4 Ex. 2 columns (640 kips) and beams (296/335 kips) now agree.

- **AISC 341-22 Table D1.1 limits.** Round HSS walls (cases 3, 6, 16, 18) are
  linear in `E / (Ry Fy)`, not in its square root, and cases 2 (0.65/0.76) and
  15 (0.64/1.67) take the values of the 2022 table.

- **Torsional irregularity and Ax (ASCE 7 Table 12.3-1, Eq. 12.8-14).** The
  average of the two ends is algebraic: when they move opposite ways it is
  smaller than the mean of their magnitudes, and the ratio and Ax are larger
  (SEAOC Vol. 1 Ex. 12: Ax 3.0, the program gave 1.86). A pure rotation is an
  extreme torsional irregularity.

- **Response spectrum scale check.** *Needed* multiplies the case's own scale
  factor by max(1, V / Vt), so an elastic spectrum with Ie / R in the scale
  factor keeps it (it used to ask for 1.0, and Apply dropped R / Ie).

- **ASCE 7 case spectra past TL.** A response spectrum case made from an ASCE 7
  target goes on along SD1 TL / T² up to 4 TL; it used to stop at TL and hold
  Sa(TL) for every longer period.

## [0.0.94] - 2026-12-22

**Action needed.** SAP2000 text files (.s2k) with tapered sections, partial fixity, projected gravity loads, or areas written by SAP2000 26 were imported differently before (loads, springs or areas could be missing, and tapers were too heavy or too stiff): import those files again. Reaction tables listed joints held by a diaphragm, an equalDOF or a rigid link as supports; they now list real supports only, so read again any support count or table you copied. If you defined tapered sections in the application, open each one and check its variation: it now describes the bending stiffness, and a rectangle whose depth tapers is Cubic.

### Fixed

- **S2K import of files written by SAP2000 itself** (checked against SAP2000 26.3.0): a partial fixity keeps its spring when the general release table has no `PartialFix` field (the member came in fully released); a load along projected gravity written as `Dir="Grav Proj"` comes across (it was dropped and reported); a non-prismatic section whose segments have `LengthType=Variable` imports. **Import again** any SAP2000 model with partial fixity, projected gravity loads or variable-length tapers.
- **S2K import: areas written by SAP2000 26 are no longer dropped.** SAP2000 26 writes an area's `Joint1` to `Joint4` without a `NumJoints` field, and every such area was dropped as "area with other than four joints". **Import again** any SAP2000 26 model with shells.
- **S2K import names a material no frame or area uses** (SAP2000 writes its default materials and any rebar) under "Not imported"; it used to disappear without a word.
- **S2K import: tapered sections follow the file's variation law.** EI, its square root or its cube root varies linearly along a segment, for EI33 and EI22 each as the file says, and area, shear areas, torsion, mass and weight always linearly; each end section keeps its own material, and Absolute and Variable segment lengths can be mixed. The dead load reactions of a model written by SAP2000 differed by 0.6 % and now equal its own. **Results changed**: tapered (nonprismatic) sections made in the application follow the same law ([before and after](docs/results-changes.md)); a rectangle whose depth tapers, which "Linear" used to take from the drawn shape, is now "Cubic". Members already split keep their sections until the taper is edited or assigned again. **Import again** any SAP2000 model with tapers.
- **Reaction tables list supports only.** A joint held by a rigid diaphragm, an equalDOF or a rigid link was listed and counted as a support, because OpenSees reports the constraint's forces there; the Reactions panel, the Results table and the report now list the joints with a restraint or a support spring. The sum still balances the loads.
- **A layout saved from an oversized window no longer crashes the start** (17 starts in 20 crashed with such a layout).
- **The window no longer grows past the screen once a case is on show.** At 125 % on a 1536 x 864 screen the Results and Force Diagram panels raised the window's minimum height above the screen, pushing the status bar under the taskbar and cutting the Scale field's text; both panels now scroll when they are short.
- **Colour bars read at 125 %**: the title of a force diagram or shell contour bar no longer sits on its middle label, and the labels read "357" and "0" instead of "357." and "0.00".
- **Tables no longer cut their text at 125 %**: the Concrete Frame Check's titles and values ("Governing check" read "verning che", "0.335" read "0.3..."), the Reactions panel's values after Run All ("14.466" read "14.4...") and the Project panel's ids and coordinates ("#9001" read "#90..."); a table wider than its panel scrolls sideways.
- **Canvas: loads drawn after a run keep their pattern key.** With results in memory the case name took the top-left corner and the "Patterns (n)" key was hidden, leaving the colour of each pattern unexplained; the key now sits under the case name.

- **OCBF brace slenderness (AISC 341 F1.5b) only for V braces.** The
  `4 sqrt(E/Fy)` limit is for braces in V or inverted-V configurations; it was
  applied to every OCBF brace and flagged X braces (SEAOC Vol. 4 Ex. 6, ratios
  1.01 to 1.05). A brace is in a V when an end meets a beam away from the
  columns and every brace meeting there comes from the same side.
- Design → Concrete Frame Check no longer drops the special walls of
  Design → Concrete Walls when its settings are saved.

- **SMF hinge shear and panel zone (AISC 358 / 341).** The shear at an RBS
  hinge is now Eq. 2.4-3, `2 Mpr / Lh + Vgravity`, with `Lh` between the
  hinges (the span less half of each column depth and `2 Sh`) and the
  gravity shear of 1.2D + 0.5L + 0.2S at the hinge; before it took `L - 2 Sh`
  and no gravity. The panel zone demand is projected from `Mpr` at the hinges
  (E3.6e) less the column shear of the mechanism, with φv = 1.00 (Ωv = 1.50)
  instead of 0.90. SEAOC Vol. 4 Ex. 1 now agrees (V 137 kips; panel zone Ru
  1158 kips: the manual's 1034 drops the `Vh Sh` term with the wrong sign).
- **SCBF capacity design (AISC 341 F2.3).** Each brace takes Ry and Fy of its
  own steel grade (A500 Gr. B round HSS: 42 ksi, Ry 1.4), not the global
  settings, and the columns and beams take the forces of the two mechanisms
  (all braces at their expected strength; compression braces post-buckled) by
  statics, instead of every seismic force times the largest brace ratio.
  SEAOC Vol. 4 Ex. 2 columns (640 kips) and beams (296/335 kips) now agree.
- **AISC 341-22 Table D1.1 limits.** Round HSS walls (cases 3, 6, 16, 18) are
  linear in `E / (Ry Fy)`, not in its square root, and cases 2 (0.65/0.76) and
  15 (0.64/1.67) take the values of the 2022 table.
- **Torsional irregularity and Ax (ASCE 7 Table 12.3-1, Eq. 12.8-14).** The
  average of the two ends is algebraic: when they move opposite ways it is
  smaller than the mean of their magnitudes, and the ratio and Ax are larger
  (SEAOC Vol. 1 Ex. 12: Ax 3.0, the program gave 1.86). A pure rotation is an
  extreme torsional irregularity.
- **Response spectrum scale check.** *Needed* multiplies the case's own scale
  factor by max(1, V / Vt), so an elastic spectrum with Ie / R in the scale
  factor keeps it (it used to ask for 1.0, and Apply dropped R / Ie).
- **ASCE 7 case spectra past TL.** A response spectrum case made from an ASCE 7
  target goes on along SD1 TL / T² up to 4 TL; it used to stop at TL and hold
  Sa(TL) for every longer period.

- **A column with a moment that is only round-off failed the biaxial check.**
  An eccentricity below the smallest of the interaction curve gave a zero
  capacity, so a column loaded almost axially had an infinite Bresler ratio;
  it now takes the capped plateau φPn,max.

- **File → Project Information** no longer resets the display units and the
  workspace (the contextual ribbon tab) when you press OK.
- Design → Tower Members found no members in a tower built with the interface
  in Spanish (its groups are "Patas", "Diagonales", "Horizontales", "Poste").

- **Results changed: chained preloads.** A case whose preload case has a
  preload of its own now starts from the whole chain: case 1 preloaded by 2,
  itself preloaded by 3, ran 2 and then 1 and left 3 out (an external
  validation of 0.0.88 found a reaction of 101 instead of 121). And a case
  with two or more preloads whose patterns use a Linear series applied the
  first one twice (2 x 20 + 100 instead of 120): each preload is now locked
  with `loadConst -time 0.0` before the next one starts. Static, pushover and
  transient cases are all fixed; a case with a single preload is unchanged.
- **The exported OpenSees script runs the same analysis as the application.**
  A static case with a stiffness factor or P-Delta exported the full-stiffness,
  first-order model (a cantilever with factor 0.5 deflected half as much in the
  script), and a transient case exported no preload, so a sustained load
  started from zero. The script now builds the case's own model, runs and locks
  the preloads before a transient case, computes mode-1 Rayleigh damping from
  its own eigenvalue, takes off the removed patterns, and stops with an error
  when a step does not converge (a transient step first tries the
  application's fallback algorithms).

- **A Warehouse Wizard stiffening truss no longer leaves its bottom chord
  loose.** Every web member was pinned both ways, so nothing held the bottom
  chord across the building: the model had a mechanism, and its sideways
  displacements were whatever the solver's round-off made them (0.45 m under
  the live load on one machine, 2 mm on another). Each vertical is now pinned in
  the plane of the truss and framed into the rafter in the plane of the frame.
  A warehouse generated before this keeps its model: generate it again to get
  the fix.

- **The load dialogs no longer pre-select another project's load pattern.**
  They offer the pattern used last, but after New or Open a pattern with the
  same number and another name (pattern 2 was LIVE, now it is WIND) is no
  longer chosen for you.
- **Catalog materials run.** Only the Elastic one of the 34 gidopensees catalog
  materials could be analysed; the others stopped the run. Each one that is a
  Library material (Steel01/02, the concretes, Hysteretic, the soil springs, the
  wrappers…) now runs as that material, with exactly the same command; the
  hyperbolic gap, the bond-slip (kip-in projects), the multi-yield soils in
  their elastic stage and the contact material have their own. Ramberg-Osgood,
  Damage2p and user materials are not in this OpenSees build and say so.
- **Poisson's ratio must be below 0.5.** An elastic isotropic material or a
  plate section with ν = 0.5 is incompressible: its bulk modulus is infinite and
  a solid or shell model is singular. ν now has to be below 0.5; a file saved
  with exactly 0.5 still opens, with ν = 0.49999999 and a line in the log naming
  the material or section.
- **Two windows with unsaved new projects no longer share one recovery copy.**
  Each window now writes its own autosave of a never-saved project, so one can
  no longer overwrite (or, on closing, delete) the other's. The start page
  offers to recover only the copy of a window that is gone, and a copy left by
  an earlier version is still offered.
- **g is the same exact value in every unit system.** The ft-kip and in-kip
  systems used a g rounded to seven digits (32.17405 ft/s², 386.0886 in/s²);
  they now take it from 9.80665 m/s², like the others (a change of 5 in 10⁸).
  Define → Add Path TimeSeries starts its factor at g in the project's units
  instead of 386.4 in/s² whatever the units were.
- **A NaN or an infinity can no longer cost you the project file.** A value like
  `nan`, `inf` or `1e400` typed in the Model Tables (or set from a script) was
  accepted, saved as `null`, and the saved file then refused to open — after
  replacing the good one. Every model field now refuses a non-finite number, the
  Model Tables name the cell, and a save that still finds one writes nothing.
- **Seismic Loads with two diaphragms on one floor.** The equivalent lateral
  force of a storey went whole to the first diaphragm found on it, so a second
  block on the same level (an expansion joint, two towers on one podium, a split
  slab) got none. Each diaphragm now takes the share of the floor's mass it
  carries, with its own accidental torsion, and joints no diaphragm ties keep
  theirs. A floor with one diaphragm or none is loaded as before.
- **Time-history animation shows the real amplitude.** File → Export →
  Time-History Animation scaled every frame on its own, so a quiet instant
  looked as deformed as the peak. One scale, from the peak of the whole
  history, now holds for every frame.
- **The ft-kip unit system names its mass unit.** It read "US (ft, kip, slug,
  s, ksf)", but a mass in that system is in kip·s²/ft, a thousand slugs: a mass
  typed in slugs gave periods about 31 times too long. Lists, logs and reports
  now show "US (ft, kip, kip·s²/ft, s, ksf)"; files are unchanged.
- **Editing groups or grid lines keeps the results.** They no longer count as a
  model change, so the model lock does not ask to unlock and the results stay
  current. Batch results stored by an earlier version are still offered.
- **A project that refers to something it does not hold says so when it
  opens.** A node, section or pattern missing from a hand-edited or damaged
  file is now listed in the log as the file opens, instead of failing later at a
  drawing or a run.
- **File → Import → OpenSees Tcl follows Tcl's arithmetic.** `expr 7/2` gave
  3.5 where Tcl gives 3, `^` was read as a power where Tcl reads XOR, `int()`,
  `round()`, `double()`, `fmod()` and `hypot()` were left unevaluated, and an
  exponent tower such as `9**9**9` kept the import busy. A script that counts
  elements or steps with integer division now imports the model Tcl builds.
- **Define → Coordinate System/Grids refuses a grid ordinate
  that is not a number.** A cell such as `3,5x` became 0 without a word; OK now
  names the axis and row and keeps the dialog open.
- **Smaller fixes from the code audit.** A long run no longer keeps its whole
  solver output in memory (only the last 2,000 lines); a member with no axial
  force and no axial capacity is no longer reported at an infinite ratio; ASCE
  7-16 says "R and Ie must be positive" instead of failing on a division by
  zero; a response spectrum case warns when a mode has a negative eigenvalue
  (an unstable model); a number that rounds to a million is shown as 1e6, not
  1000000; a save is on the disk before it replaces the file; and Options →
  Solver stops a download longer than the published file and keeps the
  previous OpenSeesPy if the new one cannot be put in place.

- **The fork's design checks read the axial force tension positive, as everything here
  does.** The SMF joint check (Pr), the special RC frame, the automatic reinforcement,
  special walls and piles turn the diagrams back to compression positive. The SCBF and
  BRBF capacity designs and the tank beams' tension were already written tension
  positive and read the opposite brace or face before: the SCBF beams of
  `seaoc_v4_e2_scbf` and the BRBF members of `seaoc_v4_e3_brbf` change.
- **The concrete frame check is fast again with the exact interaction capacity.** Each
  station is screened with the curves read linearly, and the stations near a member's
  largest flexure or biaxial ratio are checked again exactly, so every ratio is the
  exact one (the fork's RNC-07 and NSCM buildings: about ten times faster).
- **Guy tensions of a guyed mast check are the axial forces again.** A corotational
  truss now stores its axial force in the layout of a truss, and the tower check read
  the guy's tension from the old global end forces.
- **Span diagrams after chained preloads hold each preload where it ended.** The
  runner freezes each preload before the next one starts; the diagram drew the first
  preload's linear patterns ramped through the whole chain.
- **A soil block weighed by its body forces runs.** A case whose patterns are empty is
  not refused when quads or bricks carry body forces, which act in every case.
- **Bond_SP01 is accepted by the solver.** OpenSees's reminder that its model is in ksi
  and inches no longer reads as a refusal.
- **An IFC export names the static cases it cannot carry** (a combination of patterns
  or a case with preloads; IFC's load cases are the patterns).

### Results changed

- `seaoc_v1_e2_spectrum`, case RS X: the 10 s oscillator takes SD1 TL / T²
  instead of Sa(TL) (see `docs/results-changes.md`).

- **`rnc07_ejemplo_iii_fundacion`: pedestals.** The model gains the pedestals
  down to the underside of the footings and the springs follow the resized
  footings. See `docs/results-changes.md`.

- **`rnc07_ejemplo_iii` and `nscm_ejemplo_iii`: live load and wind.** The
  roof live load is the 200 kg/m² the RNC-07 example states (p. 141, a
  terrace slab), not 100; the NSCM model's roof seismic weight follows
  (100.57 t instead of 98.58 t, base shear 68.1 t) and its modal X case is
  scaled by 1.231. Both gain the wind cases. See `docs/results-changes.md`.

- **`rnc07_ejemplo_iii` and `nscm_ejemplo_iii`.** The frames now use the
  elastic twins of the wizard's reinforced sections (periods 0.3 % longer)
  and gain the gravity cases; the NSCM modal X case is scaled by 1.227
  instead of 1.224 so it still reaches 100 % of the static base shear. See
  `docs/results-changes.md`.

## [0.0.93] - 2026-12-06

**Action needed.** Displayed and exported axial forces changed sign: tension is now positive in the force diagrams, the Results table and its CSV export, the influence lines, the envelopes and the report, so anything you read or copied with compression positive must be read the other way (design ratios are unchanged). Concrete section capacities changed by up to 1.2 % (φMn) and the net tensile strain of coarse fibre meshes by more: run Design → Concrete Frame Check again. A case whose steps were accepted out of balance now warns in the Results panel, on its row in the Model Explorer and in the report: run it again with a force-based or tighter convergence test. The Reactions panel now lists a 2D frame's support moment under My (it was under Mz) and shows the reactions of 2D and 3D trusses. Hidden joints and members no longer leave their supports, loads, masses or axes drawn. The force diagram's two labels now give the exact extreme values. Tcl files written without `-ndf`, with Tcl lists, `fixX`/`fixY`/`fixZ`, in UTF-16 or with old Mac line ends now import (import them again if they came in short), and UTF-16 S2K files import.

### Changed

- **Axial force is shown tension positive everywhere** (the owner's ruling, as in SAP2000 and ETABS): the force diagram and its colour bar ("N [unit], tension +"), the member diagram window, the influence lines, the envelopes of combinations (an axial maximum is the largest tension), the Results table (N i and N j both tension positive), its copy and CSV export, and the SCBF capacity design's analysis force in the report and the calculation memory. Every design ratio is unchanged. Stored results and the results database keep OpenSees' raw end forces, so older files open and show the new sign.
- **Concrete and footing checks say that ACI limits use the SI formulas in every unit system** (the owner's ruling): in their notes, the report's footing chapter and the help, naming that the inch-pound formulas give values a percent or two apart. No number changes.

### Fixed

- **Steps accepted out of balance are reported.** After every accepted step of a static case solved by iteration, a pushover and a time history, the run measures what is left unbalanced at the free joints; above 0.1 % of the step's largest support reaction the result warns (how many steps, the largest value and its step, and to choose a force-based or tighter convergence test). An inelastic time history damped on the committed stiffness carries a note that its recorded reactions may differ from equilibrium by a few percent. Both show in the Results panel, on the case in the Model Explorer and in the report; older result files show nothing.
- **A stored static result keeps its warnings** when read back.
- **Concrete section capacity is within 0.1 % of the exact value.** The concrete check measures depths from the section's real faces and covers exactly the concrete in the stress block (it took fibres as points: φMn up to 1.2 % high on wizard sections, the net tensile strain of a coarse mesh up to 67 % high), and solves φMn and Bresler's capacity for the neutral axis instead of reading a chord of the sampled curve (up to 0.19 % unconservative). **Results changed**: run Design → Concrete Frame Check again.
- **Canvas: a hidden joint or member keeps none of its overlays** (its supports, springs, masses, loads, local axes, releases and constraints were still drawn).
- **Canvas and Reactions panel: reactions follow the model's degrees of freedom.** A 2D truss had no reaction row or arrow, a 3D truss's vertical reaction was drawn as a moment, and a 2D frame's moment was listed under Mz instead of My.
- **Canvas: the force diagram's two labels are the true extremes** (they were rounded to "1.23k"), and the axial band is as wide as the force at each end.
- **Tcl import** of the OpenSees examples: a `model` command without `-ndf` takes OpenSees' default (3 in 2D); the list commands (`list`, `llength`, `lindex`, `lrange`, `lappend`, `concat`, `split`) are evaluated instead of giving empty values; `fixX`, `fixY` and `fixZ` restrain joints; a stop names the file, the line and the command; UTF-16 files, old Mac line ends and empty files are read or refused with a message; 100 000 joints and members read in 11 s instead of over two minutes.
- **S2K import** reads UTF-16 files and table names separated by tabs.
- **IFC import**: a file that would make an invalid project stops with a message instead of a traceback, and a file whose members carry only meshes says so, naming the first by its entity number.

## [0.0.92] - 2026-12-06

**Action needed: run the design checks again.** This version fixes the design checks against the clauses of their codes: run Design → Steel Frame Check (I-shapes with P-delta and slender elements, built-up shapes, tees, single angles, cantilevers and overhangs, ASD seismic systems, round HSS in seismic systems, sharp-cornered cold-formed sections), Auto Select in 2D models in m, ft or tonf, Concrete Frame Check (every RC model), Footings (under steel columns, near 50 % contact), Base Plates and Connections by Joint again. No analysis result changes.

### Fixed

- **Steel frame check, AISC 360 I-shapes.** The minor-axis flange limits of a built-up I-shape are those of Table B4.1b case 13 (they took the major-axis case 11, which was conservative); the P-delta amplifier B1 of a member with slender elements takes τb on `Pns = Fy Ae` (it took `Fy Ag`, a B1 too small); an F5 girder takes `rt` with `aw` uncapped (only Rpg limits it to 10; the cap gave a longer Lp and Lr). **Results changed** for built-up I-shapes (minor flexure), slender-element members with P-delta on, and slender-web girders with `hc tw > 10 bfc tfc`: run Design → Steel Frame Check again.
- **Steel frame check, channels, tees, angles and HSS.** A tee's stem shear is G3 with Cv2 (it took G2.1(b) with Cv1, too high for slender stems: MT shapes at 50 ksi, WTs with `d/tw > 30.5` at 70 ksi); a single angle takes flexural-torsional buckling only where E5 asks for it (`b/t > 0.71 √(E/Fy)`), so short struts gain 3 % to 26 %; F7-3 drops the lost strip's own inertia (1e-5). **Results changed** for tee and angle members: run the check again. The checks also say what they leave out (torsion H3, principal-axis bending and H2 of angles, F6 by analogy for a tee's minor axis), the equation numbers are those of 360-16 (E4-3, F9-4, F9-13, F7-6) and no calculation step is lost when a strength gets a note.
- **Steel frame check: every shape family says torsion (AISC 360 H3) is not checked**, and a cold-formed member says bending with torsional loading (AISI S100 H4) is not.
- **Steel frame check, cold-formed (AISI S100).** A section drawn with sharp corners reaches its outer face in the section modulus of F2 to F4 (Sx was 0.03 % too large, a plain channel's web side 0.5 %); the B4.1 limits and the depths of Table I6.2.1 hold exactly on the boundary in every unit system (a 6.5 in purlin typed in kgf and cm took R = 0.65 instead of 0.70). **Results changed** for sharp-cornered user sections and sheeted members exactly on a limit: run the check again.
- **Concrete Frame Check (ACI 318-19).** Vc takes equation (c) of Table 22.5.5.1 when the stirrups are below Av,min; `Nu/(6 Ag)` is at most `0.05 f'c`; √f'c is at most 8.3 MPa in shear and torsion; the torsion threshold takes the axial force (Table 22.7.4.1(a)); fyt in Vs is at most 420 MPa; εt of 9.3.3.1 is found at Pn = 0 by bisection (a 300 × 500 beam with 7 φ25 read 0.00044 instead of 0.0025); the beam rules (9.3.3.1, 9.6.1.2) apply to beams only and a column gets its steel limits `0.01 Ag ≤ Ast ≤ 0.08 Ag` (10.6.1.1); a flanged or hollow section is told that `bw = Ag/h` is wider than its web. **Results changed**: run Design → Concrete Frame Check again for every RC model.
- **Footings (ACI 318-19).** Under a steel column on a base plate, one-way shear and punching are measured from the section of 13.2.7.1 halfway to the plate edge (13.2.7.2), not from the plate edge, which gave too small a shear; the contact share is computed exactly (a footing with 49.7 % in contact passed the 50 %); a check exactly at its limit, and a punching side exactly on the footing's edge, no longer depend on round-off of the unit system. **Results changed**: run Design → Footings again for footings under steel columns without a pedestal (their shear ratios go up) and those near 50 % contact.
- **Base plates and connections.** A base plate with rods on its centre line under uplift no longer stops the whole Design → Base Plates check; a heavy I-shaped column (`tf > 0.05 d`) takes the tension-side lever arm to its flange's centre; the plate thickness uses the exact constants √(2/0.9) and √(4/0.9) of DG1. A shear tab's bearing takes the most loaded bolt and the bolt spacing (interior tearout), and 1 in bolts their standard hole; an RBS bolted web plate's net area adds the 1/16 in of B4.3b; the prying calculator's "t for no prying" is the thickness that needs none (it was 1.3 times too thin); a Chapter J bearing check saved without a hole takes the standard hole in the project's units; an RBS cut typed exactly at a 5.7 limit passes in every unit system. Base plates and shear tabs say which anchor and Part 10 limit states they do not check. **Results changed**: run Design → Base Plates (bases under uplift or with heavy columns) and Connections by Joint (shear tabs) again; check RBS connections with a bolted web plate again.
- **Masonry → Simplified Check memory**: the units row states the model's own force unit, and the plans draw every wall the storey checked (a wall a few millimetres off its storey base in a mm, in or cm model was checked but not drawn).
- **Report**: drift ratios are no longer printed as 0 beside large storey shears (noise is judged per quantity); the drift check prints round-off as 0; material, section, combination and calculation-step numbers go through the application's number format; the load pattern sums, the steel check's Fy and Fu and the footing sizes and q,max carry their units in the display units; members, footings and the pushover control joint are named by their labels; a cut pushover curve keeps its peak base shear and its last step; a footing's q,max names its own load set when another governs its row. No result changes.
- **File → Export → OpenSees script.** The script of a static case stops, with the application's message, on the unbounded solution of a mechanism or a model without supports (it ran on, printing nothing), and the script of a case with a temperature load reports the heated members' end forces as the application does (OpenSees' forces plus the members' fixed-end forces), in `heated_end_forces`.
- **Assign → Frame → Section and Assign Material start from the selection's own**: an OK without an edit put every selected member on the first section of the library; with a mixed selection the first item keeps each element's own.
- **A saved window layout with every panel hidden is not restored**: the next launch opens with the panels as built (macOS crashed showing such a window; Linux opened it with no panel at all).
- **Design → Auto Select keeps a 2D beam on its strong axis in every unit system.** In SI (m, kN), SI (m, N), US (ft, kip) and Metric (m, kgf or tonf) the proposed shape was turned to its weak axis, so it failed the check and a heavier shape (or none) was proposed. **Results changed** for those auto selections: run them again.
- **Steel frame check: a cantilever takes Cb = 1.0 (AISC 360 F1).** The segment that ends at a free tip took F1-1 from its diagram (about 2.3 under a uniform load), which can lift its lateral-torsional buckling strength up to Mp. **Results changed** for cantilevers and overhangs without a Cb override: run Design → Steel Frame Check again.
- **AISC 341 D1.1: the D/t limits of round HSS walls are a coefficient times `E/(Ry Fy)`.** They were taken times its square root, a limit below 1 that no tube passes (cases 3 and 16; also 6 and 18). **Results changed**: round HSS members of a seismic system now get their real D1.1 ratio; run Design → Steel Frame Check again.
- **AISC 341 D1.1: Ca of an ASD check is `αs Pr/(Ry Fy Ag)`.** It divided by `αs` = 1.5 instead of multiplying, so in ASD the web limits of cases 11 and 13 were taken at 1/2.25 of the axial ratio (too lenient). **Results changed** for ASD checks with a seismic system: run Design → Steel Frame Check again.

## [0.0.91] - 2026-12-06

**Action needed: check some footings again.** A footing whose bar grade is 420 MPa typed in SI (m, kN), Metric (m, tonf) or Metric (cm, kgf) was checked with the development length of a higher grade (15 % longer) or, in kgf/cm², with the minimum steel of a lower one; run Design → Footings again for those models. Results that use g in US (in, kip) and US (ft, kip) move by at most 4.5e-9 and 4.5e-8 of their value; no other result changes.

### Fixed

- **A dialog accepted without an edit leaves the model unchanged.** Define → Coordinate System/Grids, Storeys, Groups, Joint Patterns, Section Cuts, Mass Source and Custom OpenSees Commands; Edit → Interactive Table Editing, Check Model for Duplicates, Merge Joints, Delete Loads and Move; Assign → Joint and Frame commands that set what the selection already has; File → Project Information; Design → Design Basis, Steel Frame Check, Storey Drift Check and Concrete Frame Check pushed an undo entry and marked the project changed with nothing changed.
- **Assign → Joint → Restraints and Masses start from the selection's own values.** Accepted unedited they set the selected joints to Pin and to no mass; Springs already started from the selection.
- **A joint, distributed or temperature load of zero is refused with a warning** instead of being stored as a zero load, as the frame point and trapezoidal loads already were.
- **Assign → EqualDOF without a DOF says so and stays open** instead of an error box after OK.
- **File → Project Information keeps the display units and an empty date.** Accepted, it dropped the display units the user had picked and stored the date it only offered.
- **The steel, drift and concrete checks store no settings until one is changed.** Opened and accepted, they wrote the default settings into a project that had none (the concrete check also its default stirrups, in the project's units).
- **Standard gravity is exact in US (in, kip) and US (ft, kip).** It was 386.0886 in/s² and 32.17405 ft/s², 4.5e-9 and 4.5e-8 away from 9.80665 m/s²; whatever g enters (a record in g, a mass from a weight, the mass source) moves by that much. The ten examples in kip and inches store the exact record factor.
- **A footing's code limits do not depend on the unit system.** A bar grade at 420 MPa typed in kPa, tonf/m² or kgf/cm² arrived with round-off above or below 420 MPa and took the wrong ψg (25.4.2.3) or minimum steel ratio (24.4.3.2). **Results changed** for those footings: check them again.
- **File → Export → OpenSees script works for a static case with a temperature load.** It stopped with "operands could not be broadcast together"; the script now also says that the application adds the heated members' fixed-end forces to OpenSees' end forces.
- **A uniform load on a deleted member is refused before the run**, named like the other loads, instead of OpenSees refusing it mid-run.
- **Check Model names what Run refuses.** A missing section, material, joint, member or time series, a case that names a missing pattern or preload, a static case whose patterns carry no load, a modal case asking for more modes than the model has, a dynamic case without mass; and, as a warning, two joints at the same place that nothing joins.
- **Run stops at a case that would give a result that only looks valid**, naming the case and the cause, and keeps nothing for it: a zero-length frame or bar (OpenSees ended the process), a static solution of a mechanism or of a model without supports (displacements of 1e12 m), a static case with no load, a modal case without mass or with more modes than the model has (eigenvalues of 1.8e308), a ground motion on a model without mass (a history of zeros). The run's error always names its case.

## [0.0.90] - 2026-12-05

**Action needed: run some staged analyses again.** A staged construction case in which a stage adds a corotational truss on joints that have already moved started that member with the force of their movement in versions before this one; run such staged cases again. No other result changes.

### Fixed

- **A canvas keeps its overlays after another window closes.** A canvas left unfinalized in a closed window blanked the canvas on screen once it was collected (no model, gradient or corner label). Any window holding a canvas now finalizes it when it closes, as the main and view windows did. This fix was taken out of 0.0.89 because of a macOS test failure that turned out to be the test's own (fixed in 0.0.89).
- **A corotational truss added by a construction stage on joints that have moved starts stress-free.** OpenSees' `corotTruss` records no initial displacement, so a prop added under a beam that had sagged started with the force of that sag (49,789.9 N in the test model, 0.0 N now); the exported script does the same. One that the joints would stretch past its material's elastic range is refused with what to do instead. **Results changed** for staged cases in which a stage adds a corotational truss on joints that have moved: run them again.
- **File → Export → OpenSeesPy script works on a model with a corotational truss.** With any case selected it stopped with an `IndexError`.
- **The selection follows undo and redo.** Undoing an Add, Extrude, Replicate, Mirror or Mesh, or redoing a Delete, Join, Merge Joints or Fix Duplicates, left joints and elements that no longer existed selected, so Delete, the Properties panel and Select → Previous acted on them.
- **Assign → Rigid Link says what is missing instead of failing** when it has no joints to offer.
- **A file that holds no project is refused with a clear message.** An empty file, one cut short, one that is not JSON or not text showed the parser's own words ("Expecting value: line 1 column 1 (char 0)"); the message now names the file and what is wrong with it. The open project stays as it was.
- **A migrated project carries the current schema.** A 3D file of schema 1 or 2 kept its old `schema_version` in memory after loading, so it was not equal to the same project loaded from its next save. No file changes.

## [0.0.89] - 2026-12-05

**Action needed: run some analyses again.** A staged construction case in which a stage adds a frame or a truss on joints that have already moved built that member along its moved position in versions before this one, so its loads and end forces were slightly off; run such staged cases again. The `portal_pushover` example stored a few steps that were not in balance; open it again and run it again. Support reactions of an inelastic time history damped on the committed stiffness (or with mode-1 damping) can still be off by a few percent at the steps where members yield (see Known issues); displacements and member forces are not affected.

### Fixed

- **A member built on joints that have already moved starts on its design chord.** OpenSees built a member that a construction stage adds on moved joints along the moved chord: its own loads turned with it and its end forces balanced about that chord, so `staged_frame`'s reactions missed its loads by 1.9e-7 and a beam built on a moved corner differed from the same beam in ten pieces by 1.5e-4. It now starts stress-free on its design chord, and the exported script does the same. **Results changed** for staged cases in which a stage adds a frame or truss on joints that have moved (`staged_frame`: member forces by up to 0.14 N of 290 kN): run them again.
- **`portal_pushover` stores only steps in balance.** Its NormDispIncr 1e-6 test accepted step 100 after one iteration while 157 kN stayed out of balance at a joint; the example now tests the unbalance (NormUnbalance 1e-6 N). **Results changed** for that example: 14 steps between 0.0495 and 0.0675 m move, at most by 9.3 kN (step 100: 199.3 kN before, 208.5 kN now); the peak is the same. Open it and run it again. A displacement test can accept such a step in any model; a case that needs its steps in balance tests the unbalance.
- **A pushover or time history says when a fallback algorithm saved a step.** When the case's own algorithm fails on a step, Newton with the initial tangent, Broyden and Newton with line search are tried in turn; the run now names the steps each one saved, and a pushover in which none converged says at which step it stopped (its curve used to end there without a word). The analysis log and the results carry it; no result changes.
- **The performance monitor keeps every digit.** It stored each time with three decimals, so its table and its JSON copied no more, and a cell showed the stored value rounded twice.
- **`ex1a_canti2d_eq` names no convergence test its source does not.** Both its cases use the Linear algorithm, as its Tcl source does, which never evaluates a test; the example carried NormDispIncr 1e-12 from no source. No result changes.

### Known issues

- **Support reactions of an inelastic time history damped on the committed stiffness** (Rayleigh on the committed stiffness, or mode-1 damping, which uses it) carry the damping of the stiffness committed at the end of each step, while the step was solved with the one committed at its start: OpenSees commits the elements before it records. They miss the loads, inertia and damping by up to 3.2 % of the largest force at the steps where members yield (`ex4_portal2d_inelastic_fiber_section`; 1.6 % in `rc_frame_earthquake`). Displacements, accelerations and member forces are not affected.

## [0.0.88] - 2026-12-04

**Action needed: run some analyses again, import some files again and export some scripts again.** An Imposed Support Motion case whose constraint handler was Plain (the default) did not move the support at all in versions before this one; run those analyses again. A model imported from a SAP2000 `.s2k` file whose frames are turned by an angle other than a quarter turn (purlins and girts on a sloping roof) had those frames turned to the nearest quarter turn, with the strong axis on the wrong side; import the file again. A model imported from an IFC file written by this application gave its weightless trusses the weight of their material, which a pattern with self weight then loaded; import the file again. An OpenSeesPy script exported for a time history with a preload, mode-1 Rayleigh damping or removed patterns, for a pushover or time history that needed a retried step, or for a static case with P-Delta or a stiffness factor did not run the analysis the application runs; export it again. A time history run before this version has no support reactions; run it again to see them.

### Fixed

- **An HHT alpha outside 2/3 to 1 is refused.** HHT is defined only for alpha from 2/3 to 1 (1 is Newmark average acceleration). The case form does not accept another value, a file that holds one says so when it opens, and such a case stops at Run with that message; set alpha in Analyze → Cases. A case saved with the earlier default 0.5 is one of them.
- **CentralDifference runs with Linear.** CentralDifference is explicit: with an iterating algorithm (Newton and the rest) OpenSees stopped after the first step. The case form switches the algorithm to Linear when CentralDifference is chosen, and a file whose CentralDifference case names another algorithm stops at Run with that message.
- **An imposed support motion moves the support with every constraint handler.** With the Plain handler OpenSees ignored the imposed displacement and the support stayed still; such a case now runs with Transformation, as a case with imposed joint displacements already did. **Results changed** for an Imposed Support Motion case whose handler is Plain (the default); no example has one.
- **A zero-length link takes the global axes.** A link between two joints at one point with no orientation had no local axes and gave NaN; it now takes the global axes, as the Link dialog says. Such links never gave a result, so no result changes.
- **A 2D link's orientation is sent in OpenSees' plane.** A 2D model lives in the global X-Z plane, but the orientation was sent as typed, so the dialog's own proposal for coincident joints (x along Z) ended the analysis process. The local x axis is now mapped to OpenSees' plane, as every other 2D vector is.
- **An exported script runs the transient case it names.** File → Export → OpenSees Script left out a transient case's static preload, the eigen call its mode-1 Rayleigh damping takes its stiffness coefficient from, and the patterns it removes, so a free vibration after a push moved nothing in the script. Export again the scripts of such cases; results in the application do not change.
- **An exported script retries a step as the application does.** A pushover or time history step that does not converge is retried with Newton (initial tangent), Broyden and Newton with line search, and the run stops where those fail too; the script ran every step once and went on, 42 % away from the stored results of `concrete04_cantilever`'s pushover. Export again the scripts of pushover and time history cases.
- **An exported script of a P-Delta case carries P-Delta.** A static case with P-Delta or a stiffness factor runs on a copy of the model; the script wrote the model as drawn (Linear transformations, full stiffness). Export again the scripts of such cases.
- **An exported response spectrum script writes no empty load cases.** It wrote one static solve per mode with no load (a dry run has no modes); it now ends with the eigen call and says that the spectrum and the combination come from those modes.
- **A time history records its supports' reactions.** The Reactions panel and overlay showed nothing for a transient case; they now show the last step, and the history is stored with the joint histories (the force the support carries in motion: static reaction plus member damping and inertia at the support). Run a time history again to get its reactions; its other results do not change.
- **A force diagram is coloured along the member.** Each polygon took the average of its two ends, so a member in double curvature came out in the neutral colour; the colour now follows the value at each point.
- **The force diagram's signs are stated as drawn.** The axial force is drawn positive in compression (a bar in tension draws negative), as the steel check reads it; the help page now says so, and the code's own description, which said the opposite, is corrected. Nothing drawn changes.
- **A SAP2000 frame turned by any angle imports turned.** A frame whose local axes SAP2000 turns by an angle other than a quarter turn came in at the nearest quarter turn (every purlin and girt of a sloping roof), with its strong axis on the wrong side. **Results changed** for models imported from `.s2k` files with such frames: import them again.
- **An IFC export names what IFC cannot carry.** Joint and member masses, the consistent mass flag, the mass source, analysis cases other than static, ground motion patterns, temperature and tendon loads, rigid diaphragms, joint constraints and rigid links were left out with nothing said, and inelastic members and corotational bars were written as elastic members and plain bars; the export summary now names each with its count.
- **A weightless bar comes back weightless from IFC.** The import gave a truss without unit weight its material's weight, so a pattern with self weight loaded it. **Results changed** for models imported from this application's IFC files with such bars and a self-weight pattern: import them again.

## [0.0.87] - 2026-12-04

**Action needed: recheck four kinds of analysis case; versions 0.0.1 to 0.0.86 did not run them as the case showed.** A transient case set to HHT ran as plain Newmark average acceleration, whatever its alpha. A static case set to DisplacementControl or ArcLength ran as LoadControl; those options are removed, such a model stops at Run, and the case is rebuilt as a Pushover case or with LoadControl. A model whose case uses the Penalty constraint handler, which ran with OpenSees' default handler, stops at Run; choose Lagrange or Transformation. In a case with two or more preload cases that name different constraint handlers, the preload cases after the first did not use their own handler.

### Fixed

- **Copy takes every digit where a table's text is built in the model code.** Object Information, Typical Materials (list and preview), the applied loads of the Properties panel, the masonry conditions and joint reinforcement, the Check Model messages, and the lists of the Fiber Section Editor, the Section Designer and Constant time series showed three decimals and Ctrl+C copied them; it now copies every digit.
- **The influence line's axles keep every digit.** The case form wrote them with six significant digits into a field that is read back on OK, so an axle load of 123.456789 was saved as 123.457 when the case was edited.
- **HHT cases use their alpha.** OpenSeesPy 3.8 refused `integrator HHT alpha gamma` and the case ran as Newmark average acceleration; alpha is now sent alone and takes effect. A new case defaults to alpha 1.0 (the response such cases had). Recheck every transient case set to HHT: its results change unless alpha is 1.0, and alpha below 2/3 is outside HHT's range.
- **A static case no longer offers DisplacementControl or ArcLength, and no case offers the Penalty handler.** OpenSees refused them in the form a case could send them and ran LoadControl, or its default handler, instead. A file that still holds one stops at Run with that message: recheck such cases (switch to LoadControl, a Pushover case, Lagrange or Transformation); their earlier results were those of LoadControl or the default handler.
- **Every preload case gets the constraint handler it asks for.** With two or more preload cases OpenSees refused the second one's handler and kept the first one's. Recheck a case whose preload cases name different handlers.
- **A command OpenSees refuses stops the run and names it.** OpenSees prints a warning and goes on for a malformed test, algorithm, integrator or handler; the run, Check Stability and the Material Tester now stop with "OpenSees refused the command '...'" and what OpenSees printed. No example is affected.

## [0.0.86] - 2026-12-04

**Action needed.** This release fixes two defects that change results:

- Models saved with 0.0.85 after editing values in the footings' column sizes, the built-up shapes' plates, the pile soil layers, the influence line's axles, the stage durations or the joint pattern values may hold those values rounded (three decimals or six significant digits). Open those tables and check the values.
- Analyses that used the NormDispAndUnbalance or NormDispOrUnbalance convergence test in any version from 0.0.13 to 0.0.85 did not use that test: OpenSees refused it and checked convergence with its default test instead (NormUnbalance, tolerance 1e-6, 25 iterations), whatever tolerance and iterations the case set. Run those analyses again.

### Changed

- **The mouse wheel zooms towards the pointer**, as in SAP2000 and ETABS: the joint, member or working-plane point under the pointer stays where it is, in perspective and parallel projection, in every view and at every display scale. It zoomed towards the centre of the view. Zoom In, Zoom Out, Zoom Window and Zoom Extents are unchanged.

### Fixed

- **Every table copies full precision.** Ctrl+C in the Reactions panel, the design dialogs (steel, drift, concrete, footings, base plates, joint connections, design basis, auto select, member classification, built-up shapes), Seismic Loads, Masonry, Ground Motions, the response spectrum's modal table, the Project panel, Duplicates, the AISC library, Batch Run and Performance put the rounded text on the clipboard; each now copies the selected cells with every digit, as the Results panel does.
- **Table cells that are typed in keep every digit.** The footings' column sizes, the built-up shapes' plates, the pile soil layers, the influence line's axles, the stage durations and the joint pattern values showed three decimals or six significant digits, and that rounded text went back into the model when the dialog was accepted.
- **The batch runner and the stability check read a child's output in time proportional to its length.** They cut it one line at a time, which copies the rest once per line: 200 000 lines took 113 s here (229 s on Windows) and now take under a second, as Run All already did.
- **NormDispAndUnbalance and NormDispOrUnbalance are used as chosen.** OpenSeesPy 3.8 refuses them without a print flag ("failed to get max iter and print flag", "insufficient arguments") and the analysis ran with its default test, whatever the case's tolerance. They are now sent with the print flag.

## [0.0.85] - 2026-12-04

This also brings in marcel1983's fork from its release 0.0.83 to 0.0.85 (fork PRs
#329 to #342). Those numbers are the fork's own: its 0.0.83 and 0.0.84 are not the
0.0.83 and 0.0.84 below. Their entries are listed after this repository's own in
each group.

### Added

- **Quadrilateral fibre patches** (`patch quad`): a fibre section takes a patch of four corners, in the Fiber Section Editor with its preview, the file, the runner, the script export and the Tcl import; corners that turn clockwise, cross, enclose no area or make a re-entrant corner are refused with the reason.
- **Consistent mass for truss and corotational truss elements**: a Consistent mass tick in the Properties panel (`-cMass` in OpenSees); old files read as lumped and stay byte-identical.
- **IMKBilin**, the modified Ibarra-Medina-Krawinkler material with a bilinear hysteresis, in the Material Library, the runner, the script export and the Material Tester.
- **Two examples solved from Amir Hossein Namadchi's OpenSeesPy-Examples**: `double_layer_dome` (1410 corotational bars with consistent mass, modal and transient; identical to the original script) and `rc_frame_3d` (fibre frame with quadrilateral cover patches, gravity, modal, two pushovers and two time histories; 9.7e-12 or better).
- **The convergence test's norm can be chosen** (Analyze > Cases, under the test): the 2-norm (default), the max-norm or the 1-norm, for NormDispIncr, NormUnbalance and the three relative norm tests. `steel_mrf_2storey` now uses the max-norm its original script asks for, and its time history matches the script within 1.4e-14 instead of 2.6e-7.

- **Envelopes name what governs, and show their reactions.** For every
  maximum and minimum of an envelope combination the Results panel names the
  case or combination that gives it (*from* columns in the reactions, and *Max
  from* / *Min from* in the element forces); an envelope of envelopes names the
  combination underneath. The Reactions tab and Display → Reactions now work
  for a combination too: an envelope lists a Max and a Min row per support, with
  the governing combination in the tool tip of each value, and the arrows draw
  the maximum.

- **Design → Auto Select Sections.** Replaces the steel members that fail with
  the lightest shape of an *auto select list* that passes, as SAP2000 does. The
  window defines the lists (AISC shapes by family, tried lightest first), which
  list each section's members are chosen from (members that share a section and
  a list change together, so the model keeps as few sections), and
  **deflection limits** by code: RNC-07 Arto. 7 (span/240 + 0.5 cm, span/480 +
  0.3 cm with fragile non-structural elements, doubled for cantilevers), NSCM
  (span/240) and IBC Table 1604.3. **Propose Sections** shows, per section, the current ratio and
  deflection, the proposed shape with its ratio, deflection and change in
  weight, behind a progress bar with Cancel; **Apply** adds and assigns the
  ticked sections in one undo step and runs every case again so the next
  proposal sees the new forces. Scripts get the same through
  `services.auto_select.propose` and `auto_design`, which solves again until no
  section changes. A project that uses none of this saves byte-identical.
- **A progress bar with Cancel while the steel members are checked** (Steel
  Frame Check, Display Steel Ratios, the calculation memory and the auto select
  proposal).
- **A Report tab for the calculation report.** The ribbon has a **Report** tab
  (and the menu bar a Report menu) with Report Settings, Preview Report, Export
  Report and Calculation Memory. Report Settings is one window with a tab per
  concern: language and the **units of the results**; the chapters and tables
  with **Move Up / Move Down** to change their order (a chapter the program adds
  later keeps its place); a **Views** chapter with the structure in isometric,
  plan and the two elevations; the cover with its own **title and subtitle**;
  the **header and footer** texts, with `{project}`, `{company}`, `{author}`,
  `{date}` and `{program}`; and the **numbering** (contents, numbered headings,
  *Page 3 of 12*, *3 / 12* or *3*). The calculation memory's PDF takes the same
  header and footer.
- **Model Explorer right-click menu.** On joints and elements (or their whole
  branch): Select, Deselect, Isolate, Hide and Show, acting on every selected
  row of the branch together; hiding is per viewport, as View → Hide Selected.
  On a material, a section or an analysis case, Edit… opens its dialog on that
  row (Define… on the branch, and a double-click does the same); time series
  and load patterns offer the Add commands of the Define menu, and a pattern
  Show Loads.
- **View → Visibility → Section Labels.** The section of each frame member and
  shell, written at its centre (`B12: W10X30` with Element Labels on). Saved
  with the viewport only when ticked.
- **Right-click a member with the design ratios on the model to preview its
  design calculation.** With Design → Display Steel Ratios on Model (or the
  concrete check's *Show ratios on model*) on screen, a right-click on a frame
  member opens its sheet of the calculation memory on US Letter pages:
  properties, every limit state and its steps (AISC 360, AISI S100), or every
  ratio and clause (ACI 318), with a running header and page numbers, in English
  or Spanish. **Print…**, **Export PDF…** and **Export JPG…** (one image per
  page, `name.jpg`, `name-2.jpg`…) write what the preview shows.

### Changed

- **Lx and Ly can be entered in Design → Steel Frame Check.** The member
  overrides take the major- and minor-axis unbraced lengths besides Lb (0 =
  between the bracing points, as Lb, whose tool tip said "the member length").
  With several members selected, a length they do not share shows 0 and each
  member keeps its own unless another is typed.
- **Design → Member Classification shows the lengths the check uses.** A
  length a wizard or the overrides entered for a member wins over the bracing
  points there too, and is marked with an asterisk.
- **A stiffer member framed in holds a member up in the steel check.** A
  frame element that runs across a member, does not release its major-axis
  moment at the joint and is stiffer that way (`E I / L³` over its own physical
  member) is now a bracing point for the member's buckling along that
  direction: a girder under a beam that continues over it, a rafter under a roof
  stiffener. Before, only a member pointing along the direction (within 60
  degrees) counted, so such a beam or stiffener was checked with Lx over the
  whole run. Design → Member Classification shows the new lengths; a length
  entered as an override is unchanged.

- **Combinations of cases without loads are left out, not computed.** A
  static case whose patterns carry no load adds nothing, so a combination that
  uses it is either empty or, without it, the same as another one
  (*1.2D+1.6W+L* with no wind is *1.2D+L*). Define → Load Combinations shows
  such a combination in grey with the reason; Run All Cases does not run the
  empty cases (nor a static case equal to another once its empty patterns are
  left out, such as a direct analysis case whose wind is empty), and the design
  checks leave the combination out of their default load sets. Nothing is
  deleted: once the loads are assigned it counts again. Combinations that only
  look smaller than another (±E, ±e, 0.9D next to 1.4D) and the same factors
  under two limit states are all kept.
- **Generate from a design code no longer repeats itself.** Generating again
  adds only the combinations the project does not have, and **Create the
  missing load cases** is now off by default.

- **The report and the calculation memory name joints and members by their
  labels** (N4, B12, or the name given to them) instead of bare numbers.
- **The calculation memory's member sheet gives the lengths.** Next to the
  geometric properties, now each with its unit, a table gives the element
  length, the physical member length, the unbraced lengths Lx, Ly and Lb, Kx
  and Ky, and the effective lengths Kx Lx and Ky Ly and slenderness K L / r with
  the numbers that give them.
- **The Spanish calculation memory is all in Spanish.** The limit states,
  equation names, calculation steps and notes of the design checks are
  translated (`services/design_i18n.py`), and the memory uses the report's
  terms (Relación, Verificación, Nodo, Cartela, Riostra, Barra).
- **One label per joint and element.** A joint or element is shown by its
  name, or else by a letter for its kind and its id: N1 joints, B1 frame
  members and trusses (barras), S1 shells and plane quads, W walls, L links and
  bearings (`core.labels`). The viewport labels (frames used to read `E7`;
  shells had none), the Model Explorer, the hover text and Object Information
  all use it.

- **Numbers show at most three decimals, or scientific notation.** Fields,
  tables, panels, dialogs, the calculation memory and the reports print every
  number with one rule (`core.number_format`): up to three decimals from 0.1 to
  a million (`3.333`), scientific notation with three decimals in the mantissa
  for smaller or larger values (`1.235e-4`, `2e8`), and a value that needs no
  more digits as it is (`0.05`, `29000`). Only the text is shortened: the model
  and every calculation keep the full value. A numeric field whose value is
  rounded on show gets a slightly yellow background and a tool tip with the
  exact value; clicking into it shows every digit again, and leaving it without
  typing keeps the exact value. Described in the help page *Units and the
  solver*, now also in Spanish, together with *Calculation Memory*.

- **The steel frame check is several times faster, and runs once.** A
  member's strengths are computed once instead of at every station of every
  load set, the internal force diagrams of a case are read once for all
  components, every station of every load combination of a member is screened
  at once with arrays, and only the governing station writes the detailed
  calculation. On the warehouse examples Design → Steel Frame Check goes from
  35 s to 5 s (454 members), from 69 s to 8 s (1,067 members), from 62 s to
  5 s (the seismic one) and from 9 minutes to 11 s (the Eurocode one, with
  hundreds of combinations). Display Steel Ratios, the calculation memory and the report
  reuse the check already done on the same model, results and settings instead
  of running it again, and the calculation memory no longer recomputes the
  finite strips of cold-formed sections (2.8 s to 0.1 s). The ratios, governing
  checks and memory are the same as before, digit for digit.

### Deprecated

- **Bilin**: OpenSeesPy 3.8 replaces it by IMKBilin. Its form now says so; a project with a Bilin material still opens and runs unchanged, and nothing is converted.

### Fixed

- **Pick, snap and Zoom Window are exact on a scaled display.** At 125 or 150 percent the canvas flipped the pointer with the logical height times the scale (601 rows are 751.25 device pixels, the window has 751) and projected points rounded to a whole device pixel, so a snap marker or a picked point could sit up to half a device pixel off the pointer. Both now use the render window's own size and the unrounded projection; the six mouse-position GUI tests that failed at 125 percent mixed device and logical pixels and now pass at any scale.
- **A corotational truss reports its axial force.** Its static results held the global X component (3 kN on a bar carrying 4.65 kN), and a time history recorded no force for it at all.
- **The force diagram's colour bar reaches its largest value.** It took its range from the average of each member's ends, so a member in double curvature read about +-7.6 kN m beside labels of 251.
- **The Tcl import keeps the angles of a circular patch** (a half ring came in as a full ring) and reads `-rho` and `-cMass` of truss elements.
- **Run All keeps pace with the command line.** The window shows at most one progress update per 50 ms and reads the child's output once per chunk, so a case reporting 50 000 steps costs 4 updates instead of 50 000. The "more than ten minutes" of the steel frame example in 0.0.84 was the screenshot tool waiting on a run that had failed for a missing record file; it now copies the model's record files and stops on a failed run.
- **Elastic frame members are written with their properties inline** (A, E, I), as scripts write them, instead of through a section, whose last digit rounds differently; the curved arch example moves from 1.3e-8 to 4.5e-9 of its original script, and no other result changes.
- **An inline Path time series keeps its kind on load.** One that named the file its values came from turned into a ground-motion record when the project was opened, and the next save dropped its values.
- **Masonry comes before Help.** The Masonry menu and ribbon tab sat before Options and after Help; both now end with Masonry, Help, so Help is the last entry, also for existing users (nothing saves the order).
- **An envelope keeps the zero of a case without loads.** Run All leaves an empty case out; an envelope that read one (directly or through a combination of empty cases) lost its zero bound, so the envelope of D and a wind case with no wind gave D as both its maximum and its minimum. Such a case is computed again.
- **Copying from a results table keeps every digit.** Ctrl+C in the Results panel put the rounded text on the clipboard (three decimals by default); it now copies the selected cells at full precision, as Export CSV does.
- **Auto Select offers a passing member only a lighter shape.** With *Also offer a lighter shape to members that pass*, a group that passed and whose list had no lighter shape that passes was offered a heavier one (W16X31 to W14X90 on `steel_frame_design`).

- **Roof stiffeners brace the rafters in the steel check.** The Warehouse
  Wizard wrote the rafters' minor-axis and lateral-torsional unbraced lengths
  from the stabilising angles of the purlins only, so a warehouse with roof
  stiffeners (framed into the rafters, with the roof X braces ending there) and
  no angles was checked with Ly = Lb = the whole eave-to-ridge length. A
  stiffener line is now a bracing point of the rafter. A warehouse generated
  with 0.0.84 or earlier keeps its lengths: generate it again, or change them
  in the Steel Frame Check overrides. The stiffeners themselves now take the
  bay as their major-axis length (Lx): as one member from end wall to end wall
  they were checked with Lx = the whole length of the building.

## [0.0.84] - 2026-12-02

### Results changed

- **Span forces of members with span loads in tendon, staged and pushover cases were
  wrong before this version and must be recomputed.** The forces between a member's
  ends left out the tendon's pressure and friction, the loads of a construction
  stage, and the reference load of a pushover at each step; diagrams and reports of
  those cases made before 0.0.84 drew such members straight between their end forces.
  Run those cases again. A pushover result stored by an earlier version keeps
  opening, and now says so (see Fixed).

### Fixed

- **An old pushover result asks to be run again.** A pushover result stored before
  this version has no load factor per step, so its members with span loads were drawn
  straight with no hint. Opening such a result now puts a warning in the Results
  panel and once in the console, and the force diagram and the member diagram window
  say that the case must be run again for correct span forces.
- **A pushover reaches its target.** The number of steps was the target divided by the
  step, rounded down, so a push to 0.3 m in steps of 0.1 m (2.9999999999999996 steps)
  stopped at 0.2 m. A quotient within 1e-9 of a whole number now gives that number of
  steps. No example changes.
- **A model whose joints are all at one point is framed.** Springs between coincident
  joints have no size, and the view zoomed into the axis triad; it now fits one unit
  of length around them.
- **A warehouse stiffening truss stands on every platform.** Its verticals were
  pinned at both ends, so nothing held the bottom chord across the building: the
  chord and its webs could swing about the top chord, and the drift of a generated
  warehouse with a stiffening truss was whatever the solver's round-off made of it
  (0.13 m on Windows, 0.45 m on macOS for the same model). The vertical at each
  frame is now a post framed into the rafter and the chord. A member along global Y
  also keeps its local axes when round-off tilts it: such a member could turn a
  quarter turn about its axis after a change of its coordinates of 1e-9.
- **The ribbon tabs start at the left edge on macOS.** The macOS style centres a tab
  bar's tabs, and the ribbon's tab bar took the whole row, so the tabs sat 66 to
  134 px from the edge. The bar is now as wide as its tabs on every platform.
- **IFC import keeps the file's force unit.** The unit system was chosen from the
  length unit alone, so a model exported in kN and m came back as N and m with every
  force a thousand times larger in number, and kgf, tonf and lb came back as N or
  kip. The import now reads the length, force, mass, time and temperature units and
  picks the system with the file's length and force; a file with a mass unit and no
  force unit takes the force of that mass. Units the file does not declare (newtons,
  metres) are named in the dialog and in the import summary.
- **Example scripts and the analysis process no longer stop on the console
  encoding.** On a Turkish (cp1254), western (cp1252) or ASCII console, two example
  scripts stopped with `UnicodeEncodeError` on the Greek beta of a seismic summary,
  and under ASCII twelve more on a dash or a unit label. Every example script, the
  analysis child, the batch command and the tools now write UTF-8 to the console,
  and the text the analysis child prints reaches the application intact.

- **SAP2000 text import keeps the file's force unit.** A file in `KN, m` opened as SI
  (m, N) with every force a thousand times larger in number, and `KN, mm`, `lb, in`
  and `lb, ft` likewise opened in the N or kip system of their length. The project
  now gets the system with the file's force and length units; a pair no system has
  keeps the nearest one. A file without units (read as `KN, m, C`) and units that name
  no temperature are said in the import summary.
- **Span forces include tendon loads.** The pressure and friction of a post-tensioning
  tendon were left out of the forces between a member's ends, so its moment diagram
  was a straight line between the end moments. **Span forces of members with tendons
  shown or reported before this version were wrong (static, staged, pushover and
  transient cases); read them again from a new run.**
- **Span forces follow the loads of each stage.** A staged case drew every loaded
  member straight between its end forces; at each stage the loads of every stage up
  to it now act, and a stage's self weight weighs only what that stage builds. **Span
  forces of staged cases shown or reported before this version were wrong; read them
  again from a new run.**
- **Pushover span forces use the step's load factor.** The load factor of the
  reference patterns was not stored, so a pushover whose reference load sits on a span
  drew its members straight. Pushover results now store it per step. **Span forces of
  such pushover cases shown or reported before this version were wrong; run the case
  again.** A pushover result saved before keeps opening, with straight members,
  and says that the case must be run again.

### Added

- **Five examples solved from OpenSeesPy-Examples by Amir Hossein Namadchi** (MIT
  License): `elastoplastic_sdof` (Clough and Penzien), `bathe_model_problem` (Newmark
  and TRBDF2 under an imposed motion), `steel_mrf_2storey` (fibre columns, Bilin
  hinges, gravity, modal, pushover and a time history), `curved_arch` (corotational
  snap-through over 150 000 steps) and `steel_mrf_leaning_column` (fibre frame,
  leaning column, Northridge). Each is built again through the interface's commands
  and solved through the analysis command line against the original script: four
  match within 2.2e-13 or exactly; the steel frame's time history differs by 2.6e-7
  because the script's convergence test uses the max-norm, and the arch by 1.3e-8,
  round-off of the element's section form amplified by the snap-through. The
  comparison is in `examples/README.md`.
- **Force diagrams of pushover, staged and transient cases, step by step.** Display >
  Show Force Diagram draws them at the step of the View toolbar's step arrows and
  follows the arrows; it opens at the last step. Modal, response spectrum and
  influence-line results keep the command greyed out, with a tool tip that says why.
  A transient's recorder files keep 17 significant digits (6 before), so its member
  forces read back exactly.

### Changed

- **`rc_frame_earthquake` pins its peak.** Its test checks the peak roof
  displacement (1.644 in) and reruns the record changed by one part in 10^9, which
  must still run to the end with the same peak. No result changes.

## [0.0.83] - 2026-12-02

### Added

- **Example `rc_space_frame_3storey`.** Solved from the author's tutorial, with
  credit to Dr. Wahab
  ([Three-Dimensional-Structural-Analysis-with-OpenSeesPy](https://github.com/Dr-Wahab/Three-Dimensional-Structural-Analysis-with-OpenSeesPy));
  the model was rebuilt with our own API and the ground-motion record comes from
  the author's script. A three-storey concrete space frame in kN and m with rigid
  diaphragms and P-Delta columns, solved for gravity, modes, equivalent lateral
  force, response spectrum and a 30 s time history. An integration test compares it
  with the numbers the tutorial prints.
- **Application icon and logo.** The windows, the Windows taskbar (a group of its own
  instead of Python's), the splash, the About box and the packaged builds (`.ico`,
  `.icns`, AppImage) carry the new logo, and it replaces the old one in the README.
  `python tools/make_icons.py` regenerates every file from `docs/branding/LOGO.jpeg`.
- **The load pattern key is a small dropdown.** The top-left corner of the canvas reads
  `Patterns (3)` on one short line. Click it for the list of the patterns drawn, each
  with the colour of its arrows and a box that shows or hides its loads, with All and
  None at the top; a click outside or Escape closes it, and the canvas around it keeps
  its mouse wheel and drags. Hidden patterns are remembered per project for the
  session, and the others keep their colours.

### Fixed

- **Closing a window no longer leaves its 3D view to be destroyed later.** A closed
  main window or View window left its render window to Qt's deferred delete, which
  could run while another viewport was drawing and end the application with a
  segmentation fault. It is the crash of the Linux GUI test job. The render window is
  now released when the window closes.
- **The Project panel's Edit button works.** It did nothing (an error in the log). It
  now selects the joint or element of the row, so Properties shows it, and for the
  other categories opens their editor: Material Library, Section Library, Interactive
  Table Editing for load patterns, Analyze > Cases, Load Combinations and Connections
  by Joint.

- **The ribbon has the first row to itself.** The View toolbar shared its row and
  pushed the ribbon to the right half of the window, at any display scaling; only a
  layout where somebody had dragged the View toolbar down looked right. A window layout
  saved by an older build is ignored instead of restored half-way.
- **The interface is English until you pick another language.** The Project panel, its
  log lines and the profiler message had Spanish literals, and tool tips, results notes
  and help pages cited "Tabla", "Anexo" or "Tablo". The Spanish of the reports moved
  from the source to `data/i18n`, and two tests keep the source and the windows English.
- **Forces between the ends of a member with span loads.** They ignored the case's
  load factors and dropped the member loads of preload cases. Force diagrams, the
  member window, deformed span curves, Steel Frame Check and Concrete Design were
  affected, for members with span loads. Results of earlier versions for such members
  must be recomputed (details under Results changed).
- **The case name on the canvas is a small corner label.** One line in the interface
  font, the same size at any zoom, model size and display scaling: `Case: <name>`
  while results are on screen (otherwise the load pattern key shows there). The Color
  By key shares its style. View > Visibility > Show Case Label hides both, and the
  choice is remembered.
- **Every solved case stays selectable after Run All.** The Case list and Show Results
  Of left out modal, transient, pushover and influence line cases. Choosing a case now
  switches the panels and the open view; a view that cannot show that kind of case says
  so in one line instead of keeping the previous case's data.
- **Exported videos have one deformation scale.** The time-history export rescaled
  every frame, so amplitudes could not be compared. It now takes one scale from the
  largest response of the exported range, or the one typed in, and writes scale and time
  in every frame; the time range can be chosen. Mode shape animation and export, and the
  mechanisms of Check Model, jumped between two shapes for the same reason.
- **Tests leave `examples/` alone.** A full GUI run left
  `examples/cantilever_results.sqlite` behind: the report export tests opened the
  bundled cantilever in place, and a finished case records its results beside the
  project. They work on a copy under the test's temporary folder, and a guard in
  `tests/conftest.py` fails any test (unit, integration, tools or GUI) that adds,
  changes or removes a file in `examples/`.

### Changed

- **Questions go to this repository's Issues.** The README (English, Spanish),
  `CONTRIBUTING.md` and the issue chooser sent questions to the Discussions of another
  repository; they point to the Issues of ogunc/opensees-studio. The READMEs and
  `CONTRIBUTING.md` no longer describe this repository as a development lane merged
  into another one.
- **The macOS bundle id is `io.github.ogunc.opensees-studio`.** macOS treats a build
  with the new id as a new application: permissions granted to an older build are
  asked again.
- **The README screenshot is taken by a tool.** `tools/main_window_screenshot.py`
  retakes `docs/screenshots/main_window.png` (the same model and case) through a real
  event loop, so no stale "Properties | Project" tab bar shows over the Console; that
  bar was never in the application, only in screenshots taken by scripts.
- **The README screenshot shows a solved model.** The old image had the large "Load
  patterns" text over the canvas. The new one is the current ribbon with
  `examples/rc_space_frame_3storey.osmodel` solved and the bending moment diagram of
  1.2D + 1.6L + EQX on screen.

### Removed

- **Links to a contributor's personal website.** The "Step-by-step guide" link of the
  English and Spanish READMEs and the same entry of the issue chooser pointed to a
  personal site. The project's pages link only to the project's own GitHub pages,
  official documentation, dependencies and credited sources.

### Results changed

- **Forces between the ends of a member in a factored case.** A static case with
  pattern factors (1.2D + 1.6L) rebuilt the moments and shears inside a member from
  the unfactored span loads, while its end forces were right: a beam of the RC space
  frame read 65.01 kNm at midspan (70.97 kNm at its peak) instead of 42.95 kNm. The
  force diagram, the member window (forces, loads and deflection) and the deformed
  shape are corrected, and so are the two checks that read the demands along the
  member, Steel Frame Check and Concrete Design. The second-order cases of the
  direct analysis method carry pattern factors, so check their utilisations again.
  End forces, reactions, joint connections, tables and exports do not change.
- **Forces between the ends of a member in a preloaded case.** A static case with
  preload cases (EQX on top of 1.2D + 1.6L) dropped the span loads of the preload, so
  its diagrams were straight lines between the right end forces: the beam of the RC
  space frame read -60.26 kNm at midspan instead of 42.95 kNm. The preload stays on
  the member, as `loadConst` holds it, in the same views and checks as above: check
  the utilisations of preloaded cases again. The services do the same for pushover
  and transient cases with preloads, at any step of the results (the last recorded
  one unless told otherwise).

## [0.0.82] - 2026-12-01

### Added

- **Masonry → Simplified Check proposes horizontal reinforcement.** With
  *Propose horizontal reinforcement where the masonry falls short* ticked,
  every wall whose VmR is less than its share of the storey shear gets bars in
  its mortar joints per the NTC-Mampostería 2023 (MP-001 gives a confined wall
  no strength from them): the minimum of 6.5.3.3 (ph fyh ≥ 0.3 MPa, at most
  six courses and 450 mm, at most 5 % of the joint, bar from 3.5 mm to 3/4 of
  the joint) with the least steel, and VsR = 0.1 FR AT (solid pieces) or
  0.05 FR AT (hollow), 12.4.3.3.2. The Walls table shows VsR and the bars; the
  memory, in English or Spanish, adds a section with each wall's bars, ph fyh
  and its ratio without and with them, and names the walls where bars are not
  enough. The new data (`fyh_mpa`, `bar_diameter_mm`, `course_mm`,
  `joint_mm`) are left out of the file when unused.

## [0.0.81] - 2026-11-29

### Added

- **Masonry walls (scripting, first step of confined and reinforced masonry).**
  `core.masonry.MasonryWall` holds a wall with its doors and windows
  (`Project.masonry_walls`, saved as `"masonry_walls"`, left out when empty), and
  `core.masonry.plan_confinement` plans where its confining columns (castillos)
  and bond beams (dalas) go under Nicaragua's MP-001: wall ends and
  intersections, the edges of every opening, lintels and window sills, and the
  maximum spacings of 3.0 m and 2.5 m. Every element says which clause put it
  there, the piers between openings come with it, and it warns about the
  code's scope (2 storeys, 7.5 m), slender walls, missing transverse walls and
  load-bearing walls with nothing under them. Masonry codes are a registry
  (`core.masonry.codes.MASONRY_CODES`). See `docs/adr/ADR-0006-masonry.md`.
- **F1 over a dialog**: the help window it opens takes clicks and scrolling
  while the dialog stays open (it used to be blocked by the modal dialog).
  Help pages can be translated (`data/help/<language>/<topic>.md`); the
  Simplified Check page is in Spanish.
- **Masonry → Simplified Check**: the quick check of the walls with the
  simplified method of the NTC-Mampostería 2023 (12.3.2.4). The weight of each
  floor comes from the slab loads and the walls, the storey shears from the
  reduced coefficients of the RNC-07 simplified method (Art. 31, Tabla 3, by
  zone, soil, height and solid or hollow pieces), the static method of a
  seismic code, or a coefficient of your own, and
  each wall takes its share by effective area (FAE) against
  VmR = FR (0.5 v'm AT + 0.3 P) ≤ 1.5 FR v'm AT. It shows a table per storey and
  direction, every wall, and the conditions of the method with their clause
  (met, not met, or to confirm on the drawings); Save Report writes the memory
  in English or Spanish as PDF, HTML or Markdown, with the project's data, the
  plan of every storey with each wall coloured by its ratio, and the summary
  per storey and direction. The data are saved as `"masonry_check"`, left out
  while unused.
- **Masonry** menu and ribbon tab: Draw Wall, Select Walls, Masonry Walls,
  Select All Walls, Clear Wall Selection, Move Walls, Replicate Walls, Delete
  Walls, and the Masonry Walls and Wall Labels switches (also in View →
  Visibility).
- **Masonry → Draw Wall** draws masonry walls in plan, one after the other from
  click to click, on joints or grid intersections, on the level picked in the
  Level box of the Tools bar (level 0 or a storey; the working plane goes
  there). A wall reaches the next storey (2.70 m without one) and takes the
  last wall's thickness (15 cm for the first). The walls show on the canvas as
  translucent panels with the confining columns in red, the bond beams in blue
  and each wall's name.
- The snap marker of the draw tools now has a colour per snap: yellow a joint,
  magenta a grid intersection, orange a midpoint, blue a perpendicular foot,
  green a point on a member; Draw Wall shows it too.
- **Masonry → Masonry Walls** edits the walls, their doors and windows and the
  columns added by hand (`MasonryWall.extra_castillos`, saved only when there
  are some). A wall's top may slope (`MasonryWall.height_end`, the height at
  its end, saved only for a sloped wall): its columns reach the top, its top
  beam follows it. An elevation of the wall and a table show where the masonry
  code puts each column and beam, why, and the clause; the code's warnings show
  under them.
- **Masonry → Select Walls** picks walls in the viewport, and Move, Replicate
  and Delete Walls act on them with their doors and windows, one undo step each;
  Edit → Delete (Del) deletes the selected walls too.

## [0.0.80] - 2026-11-25

### Added

- **Section Library… on the Sections page of the warehouse and building
  wizards.** On a new project the lists offered only the default sections; the
  button opens Define → Section Library over the wizard (AISC shapes,
  cold-formed profiles, a section of your own) and what it adds is offered for
  every kind of member.
- **Tension-only members** (Assign → Frame → Tension Only…): a rod or a slender
  brace that goes slack in compression. It runs as a truss with the E and A of
  its section and next to no stiffness in compression, its self weight goes to
  its joints, and a static case of such a model is solved by Newton iteration.
  Saved as `"tension_only": true` on the element (left out when false).
- **The warehouse wizard asks whether the roof braces and the wall braces work
  in tension only**, each on its own (both ticked by default). They then become tension-only members, and since which
  diagonal of an X works depends on the whole load, **each combination is
  analysed as a case of its own** ("Comb: " and its name, its patterns with
  their factors, Newton): the combinations keep their names and read that
  case, so envelopes and the steel check work as before.
  `core.combination_cases.analysed_combinations` does it for any set of
  combinations of static cases.
- **A Bracing page in the warehouse wizard.** The roof and the side walls are
  braced in bays of their own (the whole roof, and only two bays of each wall),
  and the roof takes the number of X panels per slope (automatic: about as long
  as the bay). `WarehouseSpec` gains `wall_braced_bays`, `roof_bracing_panels`,
  `roof_tension_only` and `wall_tension_only`.
- **Eave overhangs (aleros) in the warehouse wizard.** Eave overhang and
  Overhang on (both side walls or one) on the Geometry page: a cantilever at each
  frame along the slope of the roof, with its own section (W8X18 by default)
  and group, and purlins on it up to the tip. The roof loads, snow, ash and the
  roof's mass reach it; under wind it takes the roof's pressure on top and the
  wall's underneath. `WarehouseSpec` gains `overhang` and `overhang_sides`; a
  warehouse without overhangs keeps its ids.
- **The warehouse wizard can leave the purlins or the girts out of the model**
  (Model the roof purlins, Model the wall girts, each on its own). Without
  purlins the roof loads, snow, ash, wind and the roof's mass go on the rafters
  (top chords, overhangs) of each frame, half the bay to either side, and roof
  struts tie the frames at the eaves, the ridge, the column lines and the nodes
  of the roof bracing; without girts the wind on the walls goes on the columns.
  `WarehouseSpec` gains `model_purlins` and `model_girts`.
- **Roof stiffeners and more kinds of wall bracing in the warehouse wizard**
  (Bracing page). Stiffening beams or trusses run along the building at
  mid-span of each nave and on more lines towards the columns, framed into the
  rafters, in place of the purlin on their line; the roof X braces are then cut
  at their lines. A braced bay of a side wall takes one X, a double X with a
  strut at mid-height, or a moment frame (its eave beam framed into the
  columns). `WarehouseSpec` gains `roof_stiffeners`, `stiffener_lines`,
  `stiffener_depth` and `wall_bracing_type`.
- **The earthquake of the warehouse wizard goes direction by direction.** Each
  direction has its own reduction factor (Q, Ro, R or q: Reduction factor
  along Y, the same as along X when left at 0), so its own seismic coefficient,
  and the coefficient can come from the design spectrum at the period of each
  direction (Seismic coefficient from): a period you type, or the code's
  empirical period of the system of that direction at the mean roof height
  (ASCE 7 and NSCM Ta, capped at Cu Ta; EN 1998-1 T1 = Ct H^(3/4) with the
  whole Type 1 spectrum; RNC-07 takes a typed period, Ec. 13). The plateau
  stays the default. `WarehouseSeismic` gains `reduction_y`, `period_method`,
  `period_x`, `period_y`, `system_x`, `system_y` and `sd1`; the earthquake
  lives in `core.warehouse_seismic`.
- **A Load combinations page in the warehouse wizard**, the last one: the
  combinations of the code on the load cases the warehouse gets, a column per
  case, before Finish. A factor can be changed, a combination unticked, renamed
  or added, and Restore the Code's Combinations takes the edits back; the
  envelopes are made over what is ticked. `WarehouseLoads` gains
  `edited_combinations` and `WarehousePlan` `code_combinations`
  (`core.warehouse_combinations.PlannedCombination`).
- **The AISC 360 direct analysis method in the warehouse wizard** (Loads
  page): every combination solved to second order under its factored loads
  (P-Delta, Newton), stiffness × 0.8 and the notional loads of C2.2b, 0.002 Yi
  in each direction of the gravity-only combinations (four `DAM … N±X/±Y`
  cases and their envelope) and 0.001 Yi for τb = 1 in every one; the steel
  check then takes K = 1. The **AISC 341 system across and along** the
  building goes to the design settings. `WarehouseLoads` gains
  `direct_analysis`, `seismic_system_x` and `seismic_system_y`
  (`core.warehouse_direct`).
- **The warehouse and building wizards group the members by kind and section**
  ("Columns W14X48", "Purlins C150X50X15X2.38"); a kind with two sections gets
  two groups. The examples' groups are renamed so; results do not change.

### Fixed

- **The direct analysis cases reduce the stiffness of sections made of a
  material.** The 0.8 of AISC 360 C2.3 was undone when the model was built,
  because such a section takes its E and G from its material again: every
  section linked to a material (the default ones, the sections of the
  generated warehouses and buildings) ran with its full stiffness. The copy a
  case runs on now keeps the reduced numbers. Results of direct analysis cases
  on such models change; no example has them.
- **Purlins, girts and braces of a generated warehouse stay one piece when Run
  auto-meshes the model.** The two diagonals of each X were cut where they
  cross, and the purlins and girts where a diagonal passes over them, joining
  members that are not joined. Those members now have Auto Mesh off
  (Assign → Frame → Auto Mesh): a purlin spans from rafter to rafter and a
  brace from corner to corner. Results of the analysis CLI do not change; the
  warehouse examples gain `"auto_mesh": false` on those members.

## [0.0.79] - 2026-11-24

### Added

- **Warehouse wizard.** Define → Create Warehouse (and File → New Model →
  Warehouse) builds a 3D steel warehouse from a few numbers, as one undo step
  and with a wireframe preview that follows every field: portal frames (gable,
  one slope or flat, one or several naves) repeated along the building, purlins
  and girts at a maximum spacing, X bracing of the roof and the side walls in
  the braced bays, fixed or pinned bases, a group per kind of member and a grid
  on the column lines. The roof dead load and the roof live load go on the
  purlins over their tributary width, and the gravity combinations of RNC-07,
  NSCM (Managua) or ASCE 7-16 are generated; the code sets the live load
  defaults (RNC-07 Art. 11: 10 kg/m² plus 200 kg at mid-span of each frame;
  ASCE 7-16: 20 psf). Sections the project lacks are created: W14X48 columns,
  W16X40 rafters, L3X3X1/4 braces and a cold-formed C 150 × 50 × 15 × 2.38 mm
  for purlins and girts. Purlins, girts and braces are pinned at both ends, and
  **a purlin braces the rafter only where it has a stabilising angle** (every
  n-th purlin, or none): the wizard writes the resulting minor-axis and
  lateral-torsional unbraced lengths of every rafter and side column for
  Design → Steel Frame Check, which would otherwise take every purlin as a
  bracing point. The same generator is `core.warehouse.plan_warehouse` for
  scripts; `examples/warehouse_gable.py` uses it.
- **Wind on the warehouse, and end wall columns.** The Warehouse Wizard has a
  **Wind** page: one load case per wind direction (+X, -X, +Y, -Y) with the net
  pressures of the main structure on the four walls and the roof, by **RNC-07
  Título IV** (regional velocity per wind zone and group, roughness R1 to R4,
  topography T1 to T5, the coefficients of Tabla 8 and the internal pressure of
  Art. 55) or by **ASCE 7-16** chapter 26 and the directional procedure of
  chapter 27 (exposure B, C or D, Kzt, Figure 27.3-1, enclosed or partially
  enclosed; two cases per direction, the largest uplift and the largest
  downward load). The roof pressure goes on the purlins, normal to the roof;
  a wall's on its girts, or on its columns when it has none. The code's
  combinations take each wind case with its own sign only. On the second page,
  **End wall column spacing** adds the columns of the two end walls (pinned,
  under a purlin line, web against the wind) and their girts, with the same
  stabilising-angle rule for their unbraced lengths. Not created: the local
  pressures of purlins, girts and cladding (RNC-07 Art. 58, ASCE 7 chapter 30).
  `core.wind` has the pressures for scripts; `examples/warehouse_wind.py` builds
  a warehouse with them.
- **Roof trusses in the warehouse.** On the first page of the Warehouse Wizard,
  **Roof structure** chooses rafters or roof trusses. A truss has its top chord
  on the roof line with a panel point under every purlin line, a bottom chord
  that is horizontal or parallel to the roof at the **truss depth**, a vertical
  under every purlin and Pratt, Howe or Warren diagonals. The chords are
  continuous and run into the columns, which go on up to the top chord, so the
  truss and its columns work as a frame; the web members are pinned. The bottom
  chord is tied to the next frame at the column lines, at the ridge and at
  every n-th panel point, with a vertical X between the chords in the braced
  bays, and the wizard writes the distance between tie lines as the bottom
  chord's unbraced length for the steel check (every purlin braces the top
  chord). Default sections: HSS6X6X1/4 chords, HSS3X3X3/16 web members and
  HSS4X4X3/16 ties. The loads and the wind cases are those of the same building
  on rafters. `examples/warehouse_truss.py` builds one.
- **Earthquake on the warehouse.** The Warehouse Wizard has a sixth page,
  **Earthquake**: one static load case per direction, `EQ X` and `EQ Y`, by
  **RNC-07 Art. 32** (a0, soil, group, Q and regularity), **NSCM Managua 8.2.1**
  (a0, site class, risk category, Ro) or **ASCE 7-16 12.8** (SDS, R, Ie). The
  base shear is the coefficient of the plateau of the spectrum (the period is
  not used) times the seismic weight: the steel, the roof dead load and the
  reduced roof live load (10 kg/m² by RNC-07 Art. 11 a, 0.3 CV by NSCM 9.6).
  It is shared between
  the joints by weight and height, as nodal loads. The combinations take the
  earthquake both ways, and by RNC-07 (Art. 32 f) and NSCM each direction with
  30 % of the other. Off
  by default; accidental torsion is not included. `examples/warehouse_seismic.py`
  builds a warehouse in Managua with it.
- **Volcanic ash and snow on the warehouse.** The Warehouse Wizard has a
  seventh page, **Ash and snow**: what settles on the roof, as a load per area
  of horizontal projection on the purlins. **Volcanic ash** by RNC-07 Art. 14
  and NSCM 7.3 is one case, `ASH`, of 20 kg/m² unless you have a local record;
  NSCM combines it as its own load (CCV), RNC-07 with the live load. **Snow**
  by **ASCE 7-16 chapter 7** (pf = 0.7 Ce Ct Is pg, the slope factor Cs, the
  minimum of 7.3.4) or **EN 1991-1-3** (s = μ Ce Ct sk) is the balanced case
  `SNOW` and the unbalanced ones the code asks for on that roof: `SNOW +X` and
  `SNOW -X` on a gable (the drift of ASCE 7.6.1, or half the snow on one slope
  by EN 5.3.3). A balanced and an unbalanced case never enter the same
  combination. Off by default. Not included: build-up against parapets and
  taller walls, sliding snow, ash gathered in gutters, and the snow ASCE 7
  counts as seismic weight. `examples/warehouse_ash.py` builds a warehouse in
  Masaya with the ash load.
- **Eurocodes in the warehouse.** The Warehouse Wizard has a fifth design
  code, **EN 1990**, with the recommended values of the Eurocodes (check them
  against your National Annex). Roof imposed load of EN 1991-1-1, category H
  (0.4 kN/m²). **Wind by EN 1991-1-4**: the peak velocity pressure of
  Expression 4.8 from the basic wind velocity, the terrain category and the
  orography factor, the walls of Table 7.1 with the zones A, B and C along the
  walls parallel to the wind, and the roof zones F to J of Tables 7.2 to 7.4,
  so the purlins and frames near the windward edge and its corners carry more.
  Where the tables give a negative and a positive value, each is a case: four
  per direction across the ridge of a duopitch roof (`WIND +X A` to `D`), two
  along it, with +0.2 and -0.3 inside, or 0.90 of the coefficient at a
  dominant wall. **Earthquake by EN 1998-1 4.3.3.2**: Sd = 2.5 ag S / q on the
  plateau, ground types A to E (Type 1 spectrum), importance classes I to IV.
  Snow by EN 1991-1-3 was already there. The **EN 1990 combinations** come
  with the favourable permanent action (the uplift) and the 100 % + 30 % rule,
  and the roof imposed load is not combined with the snow or the wind. Not
  included: cpe,1 for cladding, cs cd other than 1, the 0.85 factor of
  7.2.2 (3), friction, the Type 2 spectrum and a steel check by EN 1993 (the
  check stays AISC 360). `examples/warehouse_eurocode.py` builds one.
- **EN 1990 combinations: roof imposed load without snow or wind.** Define →
  Load Combinations → Generate from a design code has a new option for
  EN 1990, off by default: with it the roof imposed load (Lr), when it leads,
  is not accompanied by the snow or the wind (EN 1991-1-1 3.3.2 (1)).
- **Combination generators take alternative cases.** Called from a script with
  the option `alternative_roles` (`("S",)`), the cases of that role never act
  together: where a code adds "the snow" (ASCE 7 combination 5, NSCM), there is
  one combination per snow case instead of their sum. Without the option
  nothing changes.
- **Building wizard.** Define → Create Building (and File → New Model →
  Building) builds a regular multi-storey frame building into a 3D model, as
  one undo step and with a wireframe preview that follows every field. Four
  pages: the bays each way (equal, or a list of widths), the storeys with a
  first storey of its own height, the bases, a steel or a concrete frame, the
  way the columns are turned and a two-way or one-way slab; a section for the
  columns and for the beams each way (W14X90 and W18X50, or 500 × 500 and
  300 × 600 mm of concrete, are created when none is chosen); the floor and
  roof dead loads and the live loads of a **use** (residential, classrooms,
  hospital, offices, assembly) by RNC-07, NSCM or ASCE 7-16, with the part of
  each that counts as seismic weight; and the earthquake by the equivalent
  lateral force of RNC-07 Art. 32, NSCM 8.2.1 or ASCE 7-16 12.8, with the
  period of each direction, the accidental eccentricity and a reduction
  factor that starts at the value of an ordinary moment frame. The project
  gains the members in three groups, a grid, a storey and a rigid diaphragm
  per floor, the slab loads as floor panels, the mass source, the cases
  `DEAD`, `LIVE`, `ROOF LIVE` and `EQ X ±e`, `EQ Y ±e`, and the combinations
  of the code. Before you press Finish the last page plans the building as
  the fields stand and shows the seismic weight and the base shear of each
  direction, or why it cannot be built. It is the wizard of
  `core.building.plan_building`, described next.
- **Parametric building, for scripts.** `core.building.plan_building` makes a
  regular multi-storey building of a few numbers (bay widths along X and Y,
  storey heights, steel or concrete frame, fixed or pinned bases): columns and
  beams both ways in three groups, a grid, a storey per floor and a rigid
  diaphragm tied to a node at the centre of the floor's mass. The slab is not
  modelled: its weight and the live load are floor panels, two-way or one-way,
  in `DEAD`, `LIVE` and `ROOF LIVE`, with the live loads of a use by RNC-07
  Tabla 1, NSCM Tabla 7.1.1 or ASCE 7-16 Table 4.3-1. The mass source is the
  dead case plus the live load the code counts (the CVR of RNC-07, 0.15 CV by
  NSCM 9.6, none by ASCE 7), and the earthquake is the equivalent lateral force
  of **RNC-07 Art. 32**, **NSCM 8.2.1** or **ASCE 7-16 12.8** on the storeys,
  with the empirical period of the code (the plateau for RNC-07, which has
  none) or the one you give. Each direction has two cases, `EQ X +e` and `EQ X
  -e`: the storey forces at the centre of mass with the torque of the
  accidental eccentricity (0.1 b by RNC-07 Art. 32 d, 5 % by NSCM 9.8 and ASCE
  7) to either side. The combinations of the code follow, with the 100 % + 30 %
  rule between one case of each direction for RNC-07 and NSCM.
  `examples/building_office.py` builds a three-storey concrete office building
  in Managua with it. Not included: wind on the building, cracked stiffness,
  secondary beams, and the 1.5 amplification of the static eccentricity of
  RNC-07 Art. 32 d.
- **Combination generators know which way an earthquake case acts.** Called
  from a script with the option `earthquake_directions` (`{case id: "X"}`), the
  100 % + 30 % rule takes the cases of one direction as alternatives: each one
  at 100 % with one case of every other direction at 30 %, and never `EQ X +e`
  together with `EQ X -e`. Without the option nothing changes.
- **AISI S100-16 check of cold-formed members.** Design → Steel Frame Check
  now checks a member whose section comes from Section Library → Add
  Cold-Formed (AISI): a lipped channel, a plain channel or a lipped zee, by the
  **Direct Strength Method**, LRFD or ASD, in the same table, ratio view and
  calculation memory as the AISC members. The elastic local and distortional
  buckling loads come from the program's finite strip analysis of the section
  (where the signature curve has no distortional minimum, its value at the
  half-wavelength of the closed-form flange model). Limit states: tension (D2,
  D3), compression (E2 global with the section's own torsional properties, E3.2
  local, E4 distortional), flexure about both axes (F2 lateral-torsional with
  Cb, F3.2 local, F4 distortional), shear (G2.1), the H1.2 and H1.1
  interactions, H2 bending with shear, and the B1 amplification of C1.2.1.1. Fy
  and Fu are those of the section's material (A653 SS Gr. 33 or Gr. 50 in the
  default library). The 9CS2.5x059 flexure example of the AISI DSM Design Guide
  is reproduced within 1 %. **Not covered yet**: web crippling, hats, angles
  and the built-up pairs.
- **Sheeting and sag rods of purlins and girts.** A cold-formed member can
  have a **sheeting screwed to one flange** (Design → Steel Frame Check →
  member overrides → Sheeting on the flange). Where the moment compresses that
  flange (gravity on a purlin, pressure on a girt) the member is braced against
  lateral-torsional buckling; where it stretches it (uplift, suction) the
  strength is `R Mno` of AISI S100-16 I6.2.1 when the section is within the
  limits of that clause, and never less than lateral-torsional buckling over
  Lb. The Warehouse Wizard has **Sheeting screwed to the purlins and girts**
  (on by default) and **Sag rod lines per bay** for purlins (1 by default) and
  girts: the rods are not modelled, they set the minor-axis and
  lateral-torsional lengths of the steel check. With them the default purlin
  of `warehouse_gable` goes from 2.6 (bare, unbraced over its 6 m bay) to 0.48.
  Sheeting is not taken to hold a member under axial compression (I6.2.3), and
  the span, panels and fasteners of I6.2.1 are the designer's to check.
  `.osmodel`: an optional `sheeted_flange` (`"+"` or `"-"`) on a member's
  design overrides, left out when there is none.

### Changed

- **The cold-formed steel check was read against AISI S100-16.** Its equations,
  factors and limits were checked against the text of the specification
  (2016, reaffirmed 2020, with Supplement 2) and agree with it. Two things it
  lacked are added: a member outside the limits of **Table B4.1-1** (web h/t
  over 300, an edge-stiffened flange over 160, a lip or a plain channel's
  flange over 60, a bend radius over 20 t, a lip over 0.7 of the flange, Fy
  over 95 ksi) takes φ = 0.80 / Ω = 2.00 in compression, flexure and shear, as
  B4.2 (a) requires, and says why in its note; and the R factor of I6.2.1 is
  refused when Fu/Fy is below 1.08. Members within the limits, all the
  examples' among them, get the same ratios as before.
- **A purlin or girt of the Warehouse Wizard buckles about its major axis over
  its own span.** The members of a purlin line are pinned at every frame, and
  the steel check took the whole line as one member (30 m in the gable
  example). The wizard now writes each one's bay as its major-axis length. The
  six warehouse examples were regenerated: only their design overrides gained
  entries, and their pinned results did not move.
- **Apply in the Steel Frame Check dialog keeps what it does not show.**
  Applying overrides to the selected members replaced each member's whole
  record, so a role, a grade or the major- and minor-axis lengths written by a
  wizard were lost. They stay now; the fields of the dialog are applied as
  before.
- **Spanish: *cercha* in place of *celosía*.** A truss is a *cercha* everywhere
  in the Spanish interface: the truss element (Dibujar barra de cercha), the
  Truss Wizard (Asistente de cerchas), New 2D Truss and the roof trusses of the
  Warehouse Wizard.
- **Floor panels are fast on a real building.** Every consumer of a floor
  panel (the analysis, the mass source, the seismic loads, the drawing of the
  loads) looked for the beams under each of its four edges by asking every
  element of the model, one by one: a building of 6 × 6 bays and ten storeys
  took more than two minutes to weigh. The search now looks only at the
  members of the panel's level, in one pass; the same building takes about a
  second and a half to plan, and the loads are the same numbers as before.
- **The mass source counts distributed loads and floor panels.** A load pattern
  in Define → Mass Source gave mass for its nodal, uniform and point loads and
  its self weight; a distributed (trapezoidal) load and a floor panel (Assign →
  Area → Floor Load to Frames) weighed nothing, so a building whose slab was
  entered as floor panels had no slab mass. Both count now, each member load by
  its resultant on the member's two ends. A model whose mass source includes a
  pattern with such loads gets more mass than before; none of the bundled
  examples had one.
- **The load cases the Warehouse Wizard creates use the sparse solver
  UmfPack** instead of BandGeneral. On a warehouse (hundreds of pinned members,
  each with its own released rotations) the band solver takes tens of seconds
  per case, the sparse one a fraction of a second, for the same result. A case
  the project already had keeps its solver, and the log says so on a large
  model. `examples/warehouse_gable.osmodel` and `warehouse_wind.osmodel` were
  regenerated with it; their pinned results did not move.
- **A warehouse from the wizard is the same file on every machine.** The angle
  of the purlins, the loads on the members, the unbraced lengths and the
  properties of the default purlin are written with 12 significant digits, and a
  load component that is only round-off of its projection is zero. They come out
  of square roots, sines and dot products, whose last digit depends on the
  processor and on the C library, so the same warehouse used to save different
  bytes on two machines. The three warehouse examples were regenerated; their
  pinned results did not move.

### Fixed

- **A wizard that fails no longer leaves half a model behind.** Define → Create
  Portal Frame, Create Truss and the Beam and 3D Frame templates of File → New
  Model inserted their parts one by one, so when a later part could not be made
  the first ones stayed in the project, as a half-made undo step (for example
  the default section without its frame). What a wizard builds is now checked
  against the project first and goes in whole, as one undo step, or not at all.

## [0.0.78] - 2026-11-23

### Changed

- **Deformed members bend along their length.** Display → Deformed Shape, Display
  → Mode Shapes and the time-history animation drew each frame member as a
  straight line between its displaced joints, so a loaded beam whose joints do
  not move looked undeformed. Each beam-column is now drawn through its own
  deflected shape, as in SAP2000: the cubic of its end translations and
  rotations (a released end does not take the joint's rotation) and, for the
  results of a static case on an elastic section, the elastic curve of the
  span loads (the moment diagram integrated with `EI`, property modifiers
  included). Trusses, links and bearings stay straight. Picking a member
  follows the drawn curve.

- **Deformed shape and mode shapes: only joints show a tooltip.** Members no
  longer answer the pointer in Display → Deformed Shape and Display → Mode
  Shapes, and a joint answers from a little further away, so its displacement
  box is easy to reach.

## [0.0.77] - 2026-11-23

### Added

- **Joint displacements on hover in the deformed shape.** While Display →
  Deformed Shape is on screen, hovering a joint shows a box with its label and
  its displacements and rotations, per degree of freedom, in the case drawn
  (and the bound picked, for an envelope), in the display units. Display →
  Mode Shapes does the same with the mode on screen: the joint's label, the mode
  and its period, and its eigenvector component per degree of freedom.

### Changed

- **Support and spring symbols are coloured by axis.** Every part of a support
  takes the colour of the axis it holds, as the origin triad does: X red, Y
  green, Z blue (a rotation, the colour of the axis it turns about). A 2D model
  shows one textbook symbol (block, pin, roller, guide) instead of also drawing
  the Y-Z symbol seen edge-on. A 3D model draws one solid for the usual
  patterns (a box when fixed, a pyramid when pinned, a pyramid on balls or on
  rollers for a roller) and keeps the two elevation-plane symbols only for the
  rest. Joint springs are drawn along their own DOF, a zigzag per translation
  and a spiral per rotation, instead of one vertical zigzag for any spring.

## [0.0.76] - 2026-11-22

### Added

- **View → Zoom Window.** SAP2000's rubber-band zoom: switch it on (View menu,
  View toolbar or the ribbon's Zoom group), drag a rectangle with the left
  button and the view zooms so the rectangle fills it. It selects nothing,
  works while a draw tool is armed, and Esc cancels it.

### Changed

- **macOS: the download is now `OpenSeesStudio.app`.** The macOS zip used to
  hold a plain folder whose executable opened Terminal next to the window when
  double-clicked. It now unpacks to an application with its own icon that
  Finder starts like any other, and that can be dragged into Applications.
  Apple Silicon only (macOS 13 or later), since OpenSeesPy publishes no
  Intel Mac build. The bundle is still unsigned; the README says how to open
  it the first time.

### Fixed

- **View → Zoom Out raised an error and Zoom In did nothing useful.** The menu
  passed the action's `checked` flag (False) to the canvas as the zoom factor:
  Zoom Out divided by zero and Zoom In zoomed by 0. Both now zoom by the usual
  step, on the view that has the focus rather than always the main one.

## [0.0.75] - 2026-11-22

### Added

- **Arithmetic in numeric fields.** Every decimal field in the dialogs now takes
  basic arithmetic: `+`, `-`, `*`, `/` and parentheses, for example `6.5/2` or
  `(12 - 0.3)/4`. The expression is worked out on Enter or focus-out and the
  field shows the result; a plain number still keeps every digit you typed.
  The Display Options percentages and the Element Diagrams distance, which were
  the last fields without full precision, use the same field now.
- **Design → Footings (ACI 318-19, Soil).** An isolated spread footing under
  every support restrained in Uz, checked over every alternative of the load
  sets: the soil with the service (ASD) combinations (pressure against the
  allowable qa with one- or two-way eccentricity and partial contact, at least
  50 % in contact, overturning, sliding, uplift) and the concrete with the
  strength ones after ACI 318-19 (minimum depth, one-way shear with the size
  effect, punching with the column's moment, flexure at the 13.2.7.1 section,
  minimum steel, spacing, the short-direction band, bearing and development).
  A pedestal, an eccentric support, fill above the footing and a steel column's
  base plate are taken into account. **Size** finds the smallest plan,
  thickness and bars that pass. The footings are saved in `design.footings`
  (left out of the file while unused), edits are one undoable step and never
  ask to unlock the model, and the project report gets a Footings section.
- **Combined footings.** The Combined tab of Design → Footings puts one
  footing under two or more selected supports: the long direction is a beam on
  the soil pressure (sagging moment on the bottom bars, hogging on the optional
  top bars, one-way shear at d from the column faces), with a transverse band
  under each column and punching and bearing per column. **Size** keeps the
  length and grows the width, then the thickness, then the bars. Saved in
  `design.combined_footings` (left out of the file while unused).
- **Design → Footing Pressure Plan.** Every footing drawn to scale in plan,
  filled with the service soil pressure of its worst alternative on one colour
  scale, with the columns, each footing's q,max and a colour bar.
- **Footings in the model view.** Footings and pedestals are drawn as solids
  below the supports; View → Visibility → Footings turns them off.
- **Base plates take A2 from the footing.** With a footing at the support the
  bearing check of Design → Base Plates uses the pedestal top (or the footing
  plan) as A2, and anchor rods carrying both tension and shear are checked for
  the interaction of ACI 318-19 17.8.3.
- **Dashed preview while drawing.** Draw Frame, Draw Truss and Draw Shell show
  the element the next click would create as a dashed line (a closed dashed
  outline for a shell) from the points already placed to the snapped point
  under the cursor: a joint, a grid crossing, a member snap or the working
  plane. The hover marker now also highlights the joint a click would reuse,
  so the preview ends exactly where the member will. It disappears with Esc
  or when the tool is left.
- **Double-C boxes and back-to-back I sections.** Section Library → Add
  Cold-Formed (AISI) now offers two equal channels (CS or CU) joined toe to toe
  into a box or back to back into an I-shape, drawn as two sheets and named
  after the channel (`2-8CS2.5x070 box`, `2-8CS2.5x070 BtB`). Their A, Ix and
  Iy are the pair's; the box takes the closed cell's J (Bredt), the
  back-to-back pair the Cw of an I with the webs acting as one. `.osmodel`: an
  optional `assembly` on a `cold_formed` shape, left out for a single profile,
  so existing files save unchanged.
- **Steel Deck Slab Wizard.** Define → Steel Deck Slab Wizard models a concrete
  slab on a ribbed steel deck with a different stiffness in each direction. Pick
  a typical trapezoidal or re-entrant profile (or give the rib height, rib
  spacing, rib widths), the sheet gauge or thickness, the concrete above the
  ribs and the materials; it computes per unit width the uncracked composite
  EA and EI along the ribs, the topping's across them, the shears and the real
  weight and mass, shows the equivalent thicknesses and the stiffness ratio, and
  adds an orthotropic `LayeredShell` (three `PlateFiber` layers of the new
  `ElasticOrthotropic` nD material) calibrated to reproduce them exactly. The
  ribs follow each shell's local 1 axis, or local 2 on request.
- **Default 20 cm concrete slab.** A new 3D project starts with the plate
  section **Slab 20cm** (20 cm of the default 4000 psi concrete, with its self
  weight), and Draw Shell or Quick Draw Shell adds it to a project that has no
  plate section instead of refusing to start.
- **`ElasticOrthotropic` nD material** in the Material Library, for shell layers
  stiffer one way than the other.

- **Nicaraguan seismic codes: RNC-07 and NSCM Managua 2021.** Ground Motions →
  Target spectrum builds the RNC-07 spectrum (Art. 27: zone a0 or the map value,
  soil type I to III, group A to C, elastic or reduced by ΩQ' with the Art. 23
  irregularity factor) and the NSCM spectrum (Ec. 6.7-1: a0, site class A to D,
  risk category, elastic or reduced by Ro); soil IV and class E are refused
  because both codes ask for a site study. Define → Seismic Loads computes the
  equivalent lateral forces of both codes (RNC-07 Art. 32 Ec. 3 or Ec. 13; NSCM
  Cs with its minimum and the Cu·Ta cap, with a warning past the static method's
  height limit), checked against RNC-07 Anexo D example III. The combination
  generator adds RNC-07 Art. 15 and NSCM 7.5 / 7.6, and the storey drift check
  has RNC-07 Art. 34 and NSCM Tabla 5.5.1 presets.
- **Scale factor on response spectrum cases.** Multiplies the spectrum for the
  case, for the modal base-shear scaling the codes ask for (NSCM Ec. 8.2-14,
  ASCE 7 §12.9.1.4, RNC-07 Art. 33). A case that keeps 1 saves unchanged.
- **A report laid out like a calculation report.** File → Export → Report now
  opens an options window first: a **cover page** with the project block and an
  **isometric drawing of the structure** (elevation for a 2D model), a
  **table of contents** (with page numbers in the PDF, links in the HTML page),
  numbered chapters and subsections, a PDF **header and footer** (project,
  company, date and *Page N of M*), an option to start every chapter on a new
  page, and **tables kept off page breaks**: a table that fits on a page moves
  to the next one with its heading, and a longer one repeats its column headings
  on every page. A tree of the report's chapters and tables chooses what goes
  in; the choice is remembered for the next export.
- **The report in Spanish and in Word.** The same window chooses English or
  Spanish (headings, columns, notes, header and footer), and the report can be
  saved as a Word document (.docx) with the cover and its drawing, a table of
  contents Word fills in, numbered headings, repeated table headings, tables
  kept on one page and the header and footer with *Página N de M*.

### Fixed

- **Dialogs in Spanish no longer fall back to English.** With Options →
  Language set to Spanish, about 950 texts that still showed in English now
  follow the language: the labels, buttons and group titles of the assign,
  design, connection, grid, load and wizard dialogs, table headers, tool tips,
  placeholders, the choices of the drop-down lists, and the summaries that
  carry a count ("Apply to 3 selected node(s)"). The Properties panel, which
  rebuilds itself on every selection, is translated as it fills in. Some labels
  that ended in a colon or an ellipsis (Units:, Code:, Rename…, Measure…) were
  in the catalog but never matched; they do now. A unit test reads every fixed
  interface text in the views and fails when one has no Spanish translation.
- **Mode-1 Rayleigh damping no longer stalls large models.** The first-mode
  eigenvalue was always solved with the dense solver, whose time grows with the
  cube of the free DOF and memory with the square (several GB above about
  30 000 DOF). It now uses the same rule as a modal case: dense at or below
  500 free DOF, ARPACK above. A case with modal damping as well takes ω₁ from
  the modes it already computes, so it solves one eigen problem instead of two.
  Models at or below 500 free DOF give the same results as before.

- **Saving no longer makes the results stale.** Save writes the viewport into
  the project, and the viewport counted as part of the model: after a run,
  changing a display option and saving dropped the session's results from
  combinations, Display and the report, hid stored batch results on the next
  Open, and made the next free edit (a design setting, a combination) ask to
  unlock the model. RBS connections, gusset plates, column splices and
  Chapter J checks counted too, although only the design checks read them.
  None of them changes a result any more. Projects that do not use them keep
  their fingerprint, so stored batch results and the results database still
  match.

## [0.0.74] - 2026-11-21

### Added

- **Measure the offset from Move and Replicate.** Both windows now have a
  **Measure…** button: pick two joints in the viewport and their ΔX, ΔY, ΔZ
  fill the fields, with the measured distance shown in the window. The windows
  are modeless, so the viewport stays usable while they are open; closing one
  returns Measure Distance to its normal clipboard behaviour.
- **Measure Distance measures any snapped point, not just joints.** It now
  accepts grid intersections and member snaps (midpoint, perpendicular, on
  member) when their OSNAP is on, so the 3D distance can be taken against the
  grid. The joint a click would pick is highlighted in yellow; the first pick
  gets a red circle, and a thin dashed line with the length badge follows the
  point under the pointer. The transient graphics disappear when the
  measurement completes, is cancelled or the tool is left, and the status bar
  prints dX, dY and dZ beside the length.

### Changed

- **Support symbols use both elevation planes.** The X-Z symbol reads Ux/Uz
  and the Y-Z symbol reads Uy/Uz with the same vocabulary: a floor roller
  (only Z held), a wall roller (only X or Y held), a pin triangle (both held),
  and a fixed block when both are held with the plane's rotation — Ry in X-Z,
  Rx in Y-Z. A support pinned in X and Y shows two perpendicular triangles;
  one fixed in both shows two blocks. Rz, or a rotation whose plane is not
  fixed, adds a small square at the joint. The default support size rises to
  2.5 % so the line symbols read at a glance (Display Options → Support size).
  The X-Z symbol is orange, the Y-Z symbol blue, and the rotation lock purple,
  so the two elevation planes read apart. Everything is lines, never solid
  cubes, cones or cylinders; support springs keep their zigzag.

## [0.0.73] - 2026-11-21

### Fixed

- **Static cases run their preload cases.** A static case with preload cases
  (from a SAP2000 file whose `InitialCond` names another static case) ran from
  zero and said nothing, although the import summary promised a preload. The
  preloads now run first and are locked with `loadConst -time 0.0`; the case's
  results are the whole state, preload included, and the run log says so. A
  point or varying load in a preload pattern now also drops the shear areas of
  that member in the case. A preload with temperature loads is refused, and so
  is a preloaded case in the PyNite engine.

### Results changed

- A static case with preload cases now includes the preload in its results
  (see Fixed). None of the bundled examples uses one; their results are
  unchanged.

- **Shear deformation no longer depends on loads of other cases.** A member
  with shear areas that carries a point, partial or varying load is analysed
  with As2 = As3 = 0; the detection looked at every load pattern of the
  project, so adding such a load to one pattern also dropped the shear
  deformation in static cases that do not use that pattern. A static case now
  looks only at its own patterns (OpenSeesPy, PyNite and File → Export →
  OpenSeesPy Script); the other case types still look at every pattern.
- **Imported members keep their shear areas under point or varying loads.** The
  SAP2000 (`.s2k`) and PORTICO (`.s3d`) importers, and the subdivision of a
  nonprismatic member, removed the shear areas of a member carrying a point,
  partial or varying load, so it lost its shear deformation in every case. They
  now keep them, and each static case decides as above; the import summary no
  longer counts those members, the run log of the case does. Members with
  releases still lose their shear deformation on import.

## [0.0.72] - 2026-11-21

### Added

- **Auto-mesh of frames before Run.** Like SAP2000, Run first divides every
  frame or truss that another member ends on (a T-junction) or crosses, so no
  member lying on another is left unconnected. The pieces keep their
  assignments, end releases stay at the outer ends, loads and groups follow,
  and it is one undo step ("Auto-mesh frames"). Turn it off for the project
  with **Analyze → Auto-mesh Frames Before Run**, or per member with **Assign →
  Frame → Auto Mesh…**; both are saved with the project and left out of the file
  while on, so existing files save unchanged.

### Fixed

- **The Delete key deletes the selection on every ribbon tab.** With the ribbon
  on, Delete (and Ctrl+Z, Ctrl+Y, Ctrl+A, Esc) only worked while the Home tab
  was showing, so a selected frame stayed put. Deleting frames and joints
  together is now one undo step.

## [0.0.71] - 2026-11-20

### Added

- **Unit systems in kgf, tonf, kN and lb.** Seven coherent systems join the four
  there were: **Metric (m, kgf)**, **Metric (cm, kgf)** (f'c in kgf/cm²),
  **Metric (m, tonf)**, **SI (m, kN)**, **SI (mm, kN)**, **US (in, lb)** and
  **US (ft, lb)**, for the model (File → New Model) and for the display (the
  picker at the bottom right). Their mass is force·s²/length — with kgf, 1
  kgf·s²/m is 9.81 kg — so the solver still converts nothing; gravity, the
  default materials, the material library, IFC and S2K follow. A SAP2000 file in
  Kgf or Tonf opens in its own system instead of being converted to newtons.
  Load values on the canvas go from kgf to tonf (and lb to kip) at a thousand.

### Fixed

- **Base plates under uplift with a moment.** With a moment and zero or tensile
  axial force the check read only the uplift share of the rods (or nothing at
  all with no axial force), so a base could show OK under a combination it did
  not cover. It now solves the rod rows on a rigid plate with the concrete in
  compression only: both rows in tension while the moment is small (with a group
  breakout check of both rows), the far row slack and the concrete bearing at
  q,max once it is not (DG1 3.3.2 with a negative Pu). Each row's tension, the
  bearing force and the plate bending over the tension rods are reported; the
  sign of the moment picks the row (Design → Steel Connections → Base Plates and
  the Base Plate & Anchors calculator). An alternative the check cannot cover
  marks the base **Requires verification** (NG still wins) and Size tp leaves it.
  Pure uplift now also checks the plate bending over the rods.
- **PyNite refuses corotational trusses.** It solved a `CorotTruss` as a linear
  truss, so a large-displacement case gave the small-displacement answer (0.566 m
  instead of OpenSeesPy's 0.446 m on the reference bar). The run now stops with a
  message naming the element and pointing to OpenSeesPy with Newton, in the Run
  dialog, the command line and batch runs.
- Two AISC 360 Chapter J constants (the filler threshold of J5.2 and Cr of
  J10.4) fell back to inch values in a unit system other than the four built in;
  they now convert from the SI or US value.

## [0.0.70] - 2026-11-20

### Added

- **Start-up splash.** The logo and the version show about two seconds after a
  double-click, before the graphics libraries load, with the stage under way
  (*Loading the graphics engine…*, *Building the interface…*, in Spanish too)
  and a progress bar; it closes when the window appears. The analysis and batch
  command lines never show it.

### Changed

- **Faster start-up.** The ribbon, menu and toolbar icons are painted the first
  time they are shown instead of all ~400 while the window builds, and the DXF
  reader (`ezdxf`) loads only when a DXF is imported: the window is ready about
  a second sooner on a warm start (10.2 s → 8.9 s on the reference machine).
  Results and the file format are unchanged.

### Fixed

- **Dark viewport after opening a project.** Opening a file in dark mode no
  longer repaints the 3D view with the light background (which left the
  *Load patterns* heading unreadable); a background picked in View → Colors
  still wins.
- **Define → Groups and Define → Storeys refuse a removal again.** Removing a
  group a section cut uses, or a storey a diaphragm uses, shows the error and
  leaves the model as it was; the refusal had stopped reaching the dialog and an
  empty "Set groups" step landed on the undo stack.
- **Editing an older elastic section keeps its file unchanged.** A section saved
  without shear areas that is opened in the section form and left at 0 keeps
  As2 and As3 unset, so the project is saved as before instead of gaining
  `As2: 0.0` and `As3: 0.0` (both mean rigid in shear).

## [0.0.69] - 2026-11-19

### Added

- **Default materials.** File → New and New Model start every project with
  A36, A572 Gr. 50, A992, A500 Gr. B, the cold-formed sheet steels ASTM A653
  SS Gr. 33 and Gr. 50, normal-weight concrete of 3000 and 4000 psi
  (Ec = 57000 √f'c, ACI 318) and fully grouted block masonry of f'm 1500 psi
  (Em = 900 f'm, TMS 402), converted to the project's units. Define → Add
  Default Materials adds the ones an older project lacks. A572 Gr. 50 is the
  application's default material.
- **Elastic sections are made of a material.** The elastic section form and the
  AISC picker have a **Material** (A572 Gr. 50 when the project has it): E,
  G = E / 2(1 + ν) and the unit weight γ = ρ g are the material's, shown greyed
  out, and they follow the material when it is edited (undo included).
  *(no material)* keeps them typed in, as before. `.osmodel`: `material_id` on
  `ElasticSection`, left out when there is none.
- **Shear areas are required.** As2 and As3 must be given on an elastic section
  (0 = rigid in shear in that direction); the AISC picker and Built-Up Shapes
  fill them from the profile with common approximations (the web along the
  depth, 5/6 of the flanges across it), not yet checked against a published
  reference.
- **Point and partial loads on members with shear areas.** A positive shear
  area makes the member a Timoshenko beam, which OpenSees 3.8 loads with
  full-length uniform loads only (and PyNite not at all). A member that carries
  a point, partial or varying load in any pattern used to be refused; it is now
  analysed with As2 = As3 = 0 (Euler-Bernoulli), with a warning naming the
  members, in OpenSees and in PyNite alike.
- The default section of the draw tools and New Model is made of A572 Gr. 50,
  with As2 = As3 = 0.
- **Cold-formed sections (AISI).** Section Library → Add Cold-Formed (AISI)
  inserts lipped C purlins and studs (CS), tracks (CU), lipped Z purlins (ZS),
  hats (HU) and angles (LU): pick one of the sizes generated by formula
  (named the AISI way, `8CS2.5x070`) or type the dimensions. The gross
  properties come from the AISI linear method along the midline of the sheet,
  bends included: A, Ix, Iy, Ixy, J, Cw and the shear centre, checked against
  the closed forms of a channel. The section is made of A653 SS Gr. 50 sheet
  and gets the profile's shear areas. `.osmodel`: a `cold_formed` section shape.
- `ElasticIsotropic` materials can carry design data — `Fy`, `Fu` and `fc`
  (f'c, or f'm for masonry) — kept for the design checks and never sent to
  OpenSees; a material without them saves as before.

### Fixed

- **Dark mode contrast.** Text that was grey on grey in the dark theme is
  readable: the ribbon's group titles and other disabled labels, table headers
  and tabs (the dark theme now uses the Fusion style, which follows the
  palette; the light theme keeps the native one), links in the help, hints and
  error messages in the section, material, grid and results dialogs, the
  cold-formed profile drawing, the AISC preview, and the node, element,
  load-value and axis labels and legend headings of the 3D viewport. Every
  text colour of both themes meets WCAG AA (4.5:1; 3:1 for disabled text and
  icons), and a test checks it.

## [0.0.68] - 2026-11-18

### Added

- **Ribbon (Options → Use Ribbon).** The menu commands laid out in the order a
  model is built: **Home · Define · Draw · Select · Assign · Loads · Analyze ·
  Results · Design · View · Help**. Each group shows its main commands as large
  buttons and the rest in columns of small ones, all with their label; a submenu
  (Import, Export, Open Recent, Time Series, Color By, Language…) is one
  drop-down button. Every button is the menu action it replaces (same shortcut,
  state, dialog and help page), and every menu command has exactly one place.
  The classic menus stay: the ribbon's **Menus** button shows them, and *Use
  Ribbon* off brings them back for good. The preference is remembered.
- **An icon for every command.** About 250 SVG icons in
  `opensees_studio/data/icons`, one per command, drawn for what the command
  does (a fixed support, a trapezoidal load, a moment diagram, an IFC export…)
  and shared by the ribbon, the menus and the toolbars. They follow the light
  and the dark theme, and can be edited in any SVG editor.
- **Project dock (Árbol · Editar · Ayuda).** A right-hand dock with the project
  tree (entities by category, with counts), an entity table for the selected
  category (edit, delete, interactive table) and the help page of the current
  ribbon tab. It reads the project and never mutates it: editing goes through the
  existing dialogs.
- **Dark mode (Options → Dark Mode).** A dark palette for the whole interface and
  a matching 3D viewport (dark gradient, light members, amber joints). The choice
  is remembered; turning it off restores the light theme exactly.
- **Applied loads in the Properties panel.** Selecting a joint or a member shows
  **Cargas aplicadas**: every load on it, pattern by pattern (nodal, uniform,
  trapezoidal, point, surface, floor, temperature, imposed), read from the
  project's own patterns.

## [0.0.67] - 2026-11-17

### Added

- **Rename analysis cases from the case list.** Analyze → Cases now lets a row
  be renamed in place: double-click it, or select it and press **Rename** (F2).
  The form's **Name** field does the same. The name is a label, not a model
  input, so renaming a case keeps its results and the load combinations that
  use it — there is nothing to re-run, and the results picker, the viewport
  caption and the report all read the new name. One undo step per rename.
- **The model locks when it has results (Options → Lock Model).** As in SAP2000,
  an analysis with results locks the model, and the padlock at the right of the
  status bar reads *Locked*. A change the results depend on (a joint, a member,
  a section, a load, a case, or an Undo/Redo of one) asks **Unlock Model**:
  *Yes* unlocks, discards the results of the session and keeps the change; *No*
  takes the change back. Combinations, design settings, display units and view
  options stay free, and the results database is not touched. The lock can also
  be set by hand on a model without results.
- **Right-click → Object Information.** The first entry of the right-click menu
  on a joint or a member opens a window with **Location** (coordinates, joints,
  length, local axes), **Assignments** (section, material, releases, restraints,
  mass, groups) and **Loads** (every load on the object by pattern, with its
  value and position), in the display units.
- **The viewport says what it displays.** The caption now leads with the view:
  `Deformed Shape · DEAD · Static`, `Force Diagram M3 · …`, `Mode Shape 2 · …`.
- **View → Move Up / Move Down in List (Ctrl+Up, Ctrl+Down).** In a plan or an
  elevation, the ▲ and ▼ buttons next to the Level combo step to the storey
  above or below, or to the next grid line, and the view then shows only the
  objects on that level, as SAP2000's arrows do. View → Show All Objects brings
  the rest back.
- **Select → Intersecting Line.** Drag a line across the model and every member
  or shell it cuts is selected (Ctrl: deselected), such as the columns of one
  storey. A **Selection** toolbar on the left has SAP2000's side buttons:
  **all**, **ps** (previous selection), **clr** and **line**.
- **Options → Keyboard Shortcuts → SAP2000.** F6 shows the deformed shape and
  F7 the force diagram, as in SAP2000 (F5 runs and Ctrl+T opens the tables in
  both profiles). Check Model and Measure Distance then keep only their menu
  entries. The default keys do not change unless you pick the profile, and the
  choice is remembered.
- **File → New Model (Ctrl+N).** As in SAP2000, a new model starts from the
  units and a template: Blank, Grid Only (then the Grid Wizard), Beam
  (continuous spans on a pin and rollers), 2D Truss and 2D Frame (then their
  wizards) or 3D Frame (bays along X and Y, storeys, fixed column bases, beams
  both ways), each with its grid. The start page has the same button.

### Changed

- **Ctrl+N opens New Model.** The empty 3D model it used to create is the
  Blank template, and stays in the File menu as New Blank 3D Model.
- Editing a model that has results no longer leaves stale results on screen
  unnoticed: the edit asks first (see the model lock above).
- **The selection box follows SAP2000's direction.** Dragged left to right
  (solid blue) it takes only what is fully inside; right to left (dashed
  green) also what it touches. Before, the vertical direction decided it
  (downwards inside, upwards touching).

### Fixed

- **The View → Color By key fits long names.** The legend box had a fixed
  width and a long section, material or group name ran out of it on the right.
  The key is now a list of lines in each category's colour, aligned on the
  right edge of the view, as the load key is on the left.

## [0.0.66] - 2026-11-15

### Added

- **Display → Show Load Assigns.** Choose the load pattern the canvas draws, or
  all of them: then each pattern takes its own colour, a key at the top left
  names them, and the loads that share a member, a point of a member or a joint
  are stacked instead of drawn over one another (a partial load is no longer
  hidden under a uniform one). Joint, frame point, frame distributed and shell
  loads can each be hidden, to read a dense model one kind at a time, and
  **Show values** writes `50 kN`, `10 kN/m` or `0 to 15 kN/m` beside each load
  in the display units. Arrows are sized by magnitude: a 50 kN load is longer
  than a 20 kN one. The choice is per viewport and saved with the project's
  view settings (`load_pattern_id`, `show_joint_loads`,
  `show_frame_point_loads`, `show_frame_distributed_loads`, `show_shell_loads`,
  `show_load_values`, left out of the file at their defaults).
- **Example `simply_supported_load_patterns`.** A 6 m simply supported beam
  with one load pattern per kind of member load, its reactions and midspan
  moments checked by hand in the script.

### Security

- **Custom Python blocks need consent outside the window too.** A project's
  Define → Custom OpenSees Commands blocks run on this computer. The GUI already
  asked when a file was opened; the command line and batches did not. Now
  `python -m opensees_studio.run` refuses a project with enabled blocks (exit 3,
  with the reason) and a batch skips it, unless `--allow-custom-commands` is
  given or *Run custom Python blocks* is ticked in File → Run Batch. Analyses
  started from the window are unchanged.

### Fixed

- **Options → Solver on Windows with a Python other than 3.12** now says that
  OpenSeesPy 3.8.0.0 loads only on Python 3.12, instead of reporting the solver
  available and failing when the analysis starts.
- **The batch CLI no longer stops on a Windows console.** A message with an
  arrow or another character the console's code page lacks raised an error in
  the middle of the batch, before the summary was written; such characters are
  now replaced.
- The README install and release links and the package's Homepage / Issues
  point to this repository instead of the original one.

### Changed

- `pip install -e ".[dev]"` installs the GUI stack too (the test tools need
  it); `pandas`, which no module imports, is no longer installed.
- `tests/unit` runs without Qt and PyVista, checked by a new `headless` CI job;
  the four stray scratch files in the repository root are gone.

## [0.0.65] - 2026-11-15

### Added

- **Tools → Draw Shell (F8).** Click the corners of a shell on nodes or grid
  intersections: the fourth closes a quadrilateral (`ShellMITC4`, wound
  consistently whatever the click order), and the first again after three
  closes a triangle (`ShellDKGT`). The Tools toolbar shows the plate section
  the shells take. Before, a shell needed its joints drawn and selected first,
  then Define → Create Shell.
- **Tools → Quick Draw Frame and Quick Draw Shell.** One click on a grid line
  draws the member between the two grid crossings around it; one click inside
  a grid bay draws the shell on its four corners, on the working plane (plan or
  elevation), with the section of the Tools toolbar's Section box. A member or
  shell that is already there is not drawn twice.
- **Choose the section while drawing.** With Draw Frame armed, the Tools
  toolbar shows a Section box with the project's frame sections; the frames
  take the chosen one (a fibre section draws force-based frames) instead of
  always the first elastic section.
- **Restraints in one click.** A Restraints toolbar (also Assign → Joint →
  Quick Restraint) applies Fixed, Pinned, Roller or Free to the selected joints
  without opening the dialog, one undo step each. In a 2D model the Restraints
  dialog now shows only the plane's Ux, Uz and Ry.
- **Add, Replace or Delete existing loads.** The joint and frame load dialogs
  say what happens to the loads the selection already has in that pattern:
  added to (as before), replaced, or deleted. Assigning a load twice no longer
  has to double it, and Undo puts the replaced loads back. The value fields
  show their units (N/m, kip/ft, …).
- **Edit → Copy (Ctrl+C) and Paste (Ctrl+V).** Copy remembers the selected
  joints and members; Paste places a copy at an offset dX, dY, dZ (the last one
  is offered again), with its sections, restraints and loads, and selects it so
  a bay can be pasted again and again. One undo step per paste.
- **Edit → Extrude.** Selected joints sweep into frames (a column stack, one
  member per step) and selected frame members into `ShellMITC4` shells (a wall
  or a slab strip), along an offset repeated a number of times, with the
  section chosen in the dialog. A point that lands on an existing joint uses it.
- **Edit → Join Frames.** Selected members that continue each other in a
  straight line become one member, and the joints between them go, when those
  joints carry nothing (no other element, support, mass, nodal load or
  constraint) and the pieces share their properties and uniform loads. The log
  names every joint kept and why. Splitting where members cross was already in
  Edit → Divide Frames at Joints.
- **Cursor coordinates in the status bar.** The model point under the pointer
  (X, Y, Z, or X, Z in 2D, in the project's length unit) and where it comes
  from: the grid intersection or member snap a click would use while drawing,
  or the point on the working plane.
- **Hover information.** Pointing at a joint shows its coordinates, restraint,
  mass, members and nodal loads; pointing at a member shows its joints, length,
  section or material and its loads in each pattern, so the model can be read
  without selecting each object. Bearings keep their own summary.
- **Autosave recovery copy.** Every 5 minutes (Options → Autosave Recovery
  Copy: 2, 5, 10 or off) unsaved changes are written to the recovery copy a run
  already wrote, never to the project file. Opening the project after a crash
  offers to restore them, as before; a project that was never saved is offered
  on the start page (**Recover the unsaved project**).
- **The window remembers its layout.** Where each panel is docked, which ones
  are floating or closed, and where the toolbars are, are restored at the next
  launch (the window size already was). **View → Panels** shows or hides each
  panel, so one closed with its × comes back, and **View → Reset Window
  Layout** puts everything back where the first launch put it.
- **Linux AppImage.** Releases attach `OpenSeesStudio-<version>-x86_64.AppImage`
  next to the Linux zip: the same bundle as one runnable file (`chmod +x`, then
  run it), listed in `SHA256SUMS.txt`. It needs `fusermount` (fuse3), not
  `libfuse2`. OpenSeesPy installed from Options → Solver goes to the per-user
  data folder, never inside the read-only AppImage.

### Changed

- **A design ratio reads the same everywhere.** Design → Display Steel Ratios
  wrote two decimals (0.28) while the report printed five significant digits
  (0.28389) and the check's table three, so one number looked like two. The
  overlay, the Steel Frame Check table, the report's member table and the
  calculation memory now all print three decimals (0.284).
- **Draw Frame and Draw Truss draw in a chain.** Every click after the first
  closes a member and starts the next one at the same point, so a beam line or
  a column stack takes one click per member instead of two; Esc, or a second
  click on the last point, ends the chain.
- **Release files carry the version.** The downloads are named after the
  release tag, without its `v`: `OpenSeesStudio-0.0.65-linux.zip`,
  `OpenSeesStudio-0.0.65-windows.zip`, `OpenSeesStudio-0.0.65-macos.zip` and
  `OpenSeesStudio-0.0.65-x86_64.AppImage`, instead of the same name every
  release.

### Fixed

- **A frame load can go into any pattern.** Assign → Frame → Distributed,
  Point and Trapezoidal Load always put the load in the first Plain pattern
  (DEAD in a model generated from the design combinations), so a LIVE load on a
  beam could not be entered. Each dialog now has a **Pattern** list, and offers
  first the pattern used last.
- **The Linux bundle starts on Ubuntu 24.04 and Linux Mint 22.** It carried
  its own older `libstdc++`, which hid the system's copy: Mesa 25 (LLVM 20)
  could not load and the app aborted with `Could not initialize GLX`. The
  bundle now uses the system's C++ runtime, and the build fails if a private
  copy comes back (#188).

## [0.0.64] - 2026-11-14

### Added

- **Help → Keyboard Shortcuts** lists every key that runs a menu command, by
  menu.
- **Start page and File → Open Recent.** With no project open, the window shows
  New 3D Frame, New 2D Frame, New 2D Truss, Open, the recent projects and (in a
  source checkout) the bundled examples instead of an empty grey viewport.
  File → Open Recent lists the last ten projects opened or saved.

### Changed

- **The Run dialog no longer blocks the window.** While a case runs the model
  can be orbited, selected and inspected; F5 again brings the same dialog to the
  front, and its case list follows cases added or deleted meanwhile. A finished
  run ends the log with *Done: Tip-Load · Static* (not the result class name)
  and offers **Show Results**, which closes the dialog onto the results.
- **The Design menu follows the steel design.** Design Basis, Direct Analysis
  Method and Notional Loads; Member Classification and Built-Up Shapes; Steel
  Frame Check, Steel Ratios and Drift Check; then **Steel Connections** (by
  joint, base plates, AISC 358 connections, gussets, splices, Chapter J) and
  **Connection Calculators** (base plate and anchors, bolted connection) as
  submenus, and the concrete check last. Before, seventeen entries sat in one
  list. Like the other model menus, Design is disabled until a project is open.
- **Greyed-out commands say why.** A disabled command's tooltip and status-bar
  tip name what it waits for (*Select one or more elements first.*, *Run a Modal
  analysis first.*). Assign → Frame → Section, Material, Tendon and Pile Soil
  Springs, Assign → Area → Shell Formulation and Surface Load, Define → Create
  Shell (three or four joints) and the plain and uniform-excitation patterns (a
  time series) are now disabled until they can act, instead of opening a
  "Select … first" message.
- **More of the interface in Spanish.** Dock titles, the model explorer, the
  status bar, the analysis status strip and the fixed text of every message box
  (180 of them) now follow Options → Language; a test keeps new message boxes
  in the catalog. A translated sentence keeps its final period. The Spanish
  terms are now *barra* for a frame member (Dibujar barra, Asignar → Barra) and
  *pórtico* for a frame structure (Nuevo pórtico 2D, Verificación de pórticos
  de acero), in place of *marco*; Draw Truss is *Dibujar barra de celosía*.
- **Run All Cases and Run Selected Cases show their progress.** The status bar
  names the running case (*Running 'Dead' (2 of 5)*), shows a progress bar for
  its steps and offers **Cancel**; before, only a wait cursor said anything was
  running, and such a run could not be stopped. The wait cursor is gone during
  runs, and the Console says *Analysis complete: Dead · Static* instead of the
  result class name.

### Fixed

- **Menu labels.** Zero-Length Element and Generate Notional Loads (DAM) end in
  "…" like every entry that opens a dialog (they ended in "."); Define → Time
  Series → Constant... is now *Add Constant TimeSeries…*; Help Contents shows F1
  in the shortcut column instead of in its name; Cancel Stability Check appears
  only while a check runs; the Properties panel no longer opens so narrow that
  its title is cut. A test holds the punctuation.
- **Three shortcuts that did nothing.** Ctrl+N (New), Ctrl+Shift+S (Save As) and
  Ctrl+Shift+G (Assign to Group) were each bound to a second command, and Qt runs
  neither command of an ambiguous key. Define → Add Node no longer has a shortcut
  (F4 draws nodes), Section Library moves to **Ctrl+Shift+E** and Ground Motions
  to **Ctrl+Shift+W**. A test now fails on any shared shortcut.

## [0.0.63] - 2026-11-14

### Added

- **Global loads, local axes.** Frame distributed, point and trapezoidal loads
  are entered in global X/Y/Z by default and projected onto each member's local
  axes, with a **Use local axes** checkbox for direct wx/wy/wz entry. View →
  Show Local Axes (and Display Options) draws a red/green/blue x/y/z triad beside
  each member midpoint, using the analysis axes.

## [0.0.62] - 2026-11-13

### Added

- **Built-up I-shapes and plate girders.** Design → Built-Up Shapes defines
  doubly symmetric I-shapes welded from plates (d, bf, tf, tw, and the spacing
  of transverse web stiffeners), shows their properties and AISC classes, and
  adds their analysis sections. A section or member override naming one is
  checked with it, under the built-up rules of AISC 360: flange limits with kc
  (Table B4.1 cases 2 and 11, so E7 and F3 follow), F4 or F5 (Rpg) for
  noncompact or slender webs, and web shear without the rolled-shape exception
  and with the stiffeners' kv (G2.1). The plates take the new *Built-up I* grade
  family of the design basis (A572 Gr. 50 by default). `.osmodel`:
  `design.built_up`.
- **Distributed loads as line diagrams.** Uniform and trapezoidal/partial member
  loads are now drawn as a load diagram: short line shafts with V-shaped heads
  on the member, joined by a top line through their tails, offset against the
  load. The old row of 3D arrow glyphs is gone; the diagram follows the Load
  arrows size percentage and rebuilds on zoom.
- **Object snaps on members.** The left-hand icon bar toggles midpoint,
  perpendicular and nearest-point snaps for the draw tools. The hover marker is
  colour-coded (amber midpoint, blue perpendicular, green nearest point); after
  the first point of Draw Frame / Draw Truss, perpendicular snaps to the foot
  from that point to the member. The setting applies to every open viewport.
- **Connections by joint.** Design → Connections by Joint lists every member end
  of the frame and classifies it by what it frames into: beam to column flange
  or web (from the column's depth direction), beam to girder, brace, column
  splice, column base. It suggests the connection from the topology, the end
  release and the seismic system: a **shear tab** for a simple beam end, the
  AISC 358 RBS for a moment end in an SMF or IMF, a gusset for a brace, a splice,
  a base plate. **Shear tabs are checked** (AISC Manual Part 10, conventional
  configuration) under the largest end shear over the design load sets: bolt
  shear with the full eccentricity, bearing and tearout on plate and beam web,
  plate shear yielding, rupture and block shear, welds, w >= 5/8 tp and the
  ductility limit tp <= d/2 + 1/16 in; each is edited per end or for a
  selection. Bolts A325 / A490, threads included or excluded.
  `.osmodel`: `design.shear_tabs`.

## [0.0.61] - 2026-11-13

### Added

- **Base plates of every column base.** Design → Base Plates lists each support
  with a column on it (AISC I-shape, rectangular HSS or round HSS / pipe) and
  checks its plate and anchor rods (AISC Design Guide 1, ACI 318-19 Chapter 17)
  over every alternative of the design load sets: the direct analysis cases when
  they exist, else the combinations, so the largest compression, M / P, uplift
  and shear are all checked. The **support type** comes from the restraint: a
  pinned base is checked concentric, a fixed one with its reaction moment about
  the column's major axis (a minor-axis moment is reported, not combined). The
  plate's cantilevers follow the column kind (0.95 d / 0.8 bf for an I-shape,
  0.95 B for an HSS, 0.8 D for a round one). Plates are edited per base or for
  a selection, and **Size tp** picks the thinnest standard plate that passes.
  Anchor rods in F1554 Gr. 36, 55 or 105. `.osmodel`: `design.base_plates`.
  The single-plate calculator (Design → Base Plate & Anchors) stays.

### Fixed

- **The Linux bundle starts on Linux Mint 21 and Ubuntu 22.04 again.** It was
  built on Ubuntu 24.04 and so asked for glibc 2.38 or newer, which Mint 21 and
  Ubuntu 22.04 (glibc 2.35) do not have. It is now built on Ubuntu 22.04, and the
  release build fails if any file of the bundle asks for a glibc newer than 2.35
  (`tools/glibc_floor.py`). Supported: Ubuntu 22.04 and later, Linux Mint 21 and
  later, Debian 12, LMDE 6.

## [0.0.60] - 2026-11-13

### Added

- **Design basis (AISC).** Design → Design Basis is where a steel design
  starts: the method (LRFD or ASD), the stability design (Direct Analysis
  Method, Effective Length or First-Order), the lateral system of each direction
  (none, R = 3, OMF, IMF, SMF, OCBF, SCBF, EBF, BRBF) with R, Ω0 and Cd of ASCE 7
  Table 12.2-1, SDS, Ry, and the **steel grade of each shape family**: ASTM A36,
  A572 Gr. 50, A992, A588 Gr. 50, A500 Gr. B and C (with their own Fy for round
  sections), A1085 and A53 Gr. B, and a button for the AISC Manual Table 2-4
  defaults. The member check uses each member's grade (a member can still have
  its own). `.osmodel`: `design.stability_method`, `seismic_system_y`, `sds`,
  `steel_grades`, `members[].grade`.
- **Direct Analysis Method (AISC 360-16 Chapter C).** Design → Direct Analysis
  Method turns every ASCE 7-16 LRFD combination, the Ω0 overstrength ones
  included, into one second-order static case: a combination of separate
  results cannot be second order. The case runs with P-Delta in every frame,
  stiffness ×0.8 on elastic sections and truss materials (C2.3; τb = 1 with the
  additional notional load 0.001 α Yi of C2.3(c)), and the notional loads
  0.002 α Yi of its own factored gravity at every storey (in ±X, and ±Y in 3D,
  for the gravity combinations). Each lateral combination gets a first-order
  twin, and the dialog reports Δ2/Δ1 per storey; above 1.7 it regenerates with
  the notional loads in every combination (C2.2b(d)). The Steel Frame Check
  then reads these cases with K = 1 and B1 for P-delta. The model itself is
  never changed. Verified against the storey amplifier 1/(1 − PΔ/HL) on a
  portal frame. LRFD only (ASD needs the 1.6 scaling of C2.1(e)).
- **Static case options.** A static case can factor each pattern
  (`pattern_factors`), run every frame as P-Delta (`p_delta`), scale the
  elastic stiffness (`stiffness_factor`) and add notional loads
  (`notional_ratio`, `notional_direction`). The PyNite engine refuses them.
- **Member classification.** Design → Member Classification lists the physical
  members the steel check works on (collinear elements of one section, end to
  end), their role and the unbraced lengths Lx, Ly and Lb their bracing points
  give: a member, support, diaphragm or slab holding the member along one of its
  local axes. The role can be set by hand (a sloped rafter is a beam).
  `.osmodel`: `design.members[].role`.

### Changed

- **The steel check uses the unbraced length of the physical member, not of the
  analysis element.** A beam meshed into four elements was checked with a
  quarter of its span as Lb, Lx and Ly, which overestimates its buckling and
  lateral-torsional strength. Each element now takes the length between the
  bracing points of its member, and Cb comes from the moment diagram of that
  whole segment. **Steel check ratios of meshed members, and of members braced
  at fewer joints than their element ends, go up.** Lengths entered as overrides
  still win; brace slenderness and the SCBF expected brace strength use the same
  lengths.

### Fixed

- **Editing a static case no longer drops its preload cases.** Analyze → Cases
  rebuilt a static case from the fields the form shows, so OK on a case with
  preload cases removed them. The form now keeps everything it does not show
  (preloads, and the new pattern factors, P-Delta, stiffness factor and notional
  loads) and lists it under the form.

## [0.0.59] - 2026-11-13

### Fixed

- **Mode-1 damping goes on the committed stiffness.** A transient case with a
  *Mode-1 damping ratio* computed βK = 2ζ/ω₁ correctly but applied it to the
  current tangent stiffness, not the committed one of the OpenSees idiom
  `rayleigh 0 0 0 [expr 2*ζ/sqrt([eigen 1])]` it is documented to follow. On a
  softening non-linear model that damping changes inside every iteration: the
  Example 4 portal with fibre sections stopped at step 37 of 1000. **Projects
  that use mode-1 damping on a non-linear model give slightly different results
  after this update** (on the examples at most 0.1 % in displacement), and runs
  that stopped early may now complete.

### Results changed

- `ex4_portal2d_inelastic_fiber_section`, case 3: 1000 steps instead of 37,
  peak drift 2.29 in instead of 1.52 in (the old run had stopped before the
  peak).
- `ex4_portal2d_inelastic_section`, `ex2c_canti2d_inelastic_fiber_section`,
  `ex3_canti2d_inelastic_fiber_section`, case 3: displacements change by at most
  0.1 %; the peak element force of `ex4_portal2d_inelastic_section` by 1.9 %.
  Linear examples and the isolated portals do not change. See
  `docs/results-changes.md`.

## [0.0.58] - 2026-11-13

### Fixed

- **The Material Tester can no longer close the application.** It ran OpenSees
  in the application's own process, so an input that makes OpenSees end its
  process instead of raising took OpenSees Studio down with it. The test now
  runs in a child process like an analysis (the analysis CLI gained
  `--material-test ID --material-protocol JSON`); a dead child shows its exit
  code and the solver's last output in the dialog. Starting the process adds
  about a second per test.
- **The RC Frame Earthquake example runs to the end of its record.** It stopped
  at t = 0.99 s, 98 of 400 steps. Its Rayleigh damping was proportional to the
  current tangent stiffness instead of the committed one the OpenSees example
  uses; with the softening concrete fibres that damping changed inside every
  iteration and Newton never converged.
- **The transient case form no longer drops damping it did not show.** Analyze →
  Cases offered only βK on the current tangent, and OK rebuilt the case without
  βK on the initial and on the committed stiffness, so editing any case that
  used them silently removed its damping. The form now shows all three, with a
  note on which to prefer for a non-linear model. If your own non-linear
  transient cases stall, move their βK from *current tangent* to *committed*.

### Results changed

- `rc_frame_earthquake`, case 1: 400 steps instead of 98, peak drift at node 3
  1.644 in instead of 1.275 in (the old run had stopped before the peak). See
  `docs/results-changes.md`.

## [0.0.57] - 2026-11-13

### Added

- **Verification Manual: large rotations.** V-22 bends a cantilever of
  corotational members into a quarter circle with a tip moment and compares the
  tip with the elastica (within 0.05 %). With V-18 to V-21 and D-15 the manual
  now has 37 cases.
- **Interface in Spanish.** Options → Language switches menus, actions,
  dialog titles, labels, buttons and tabs between English and Spanish at once
  and remembers the choice; Qt's own dialogs follow. The catalog is
  `data/i18n/es.json`; a test keeps every menu action translated. Help pages
  and messages composed at run time stay in English.

- **Base plates and bolted connections.** Design → Base Plate & Anchors checks
  a column base after AISC Design Guide 1 (bearing, plate thickness for
  concentric, small and large eccentricity) and its anchor rods after ACI 318-19
  Chapter 17 (steel, concrete breakout, shear by friction or rods), with the
  demands read from a selected support's reaction. Design → Bolted Connection
  computes prying action (AISC Manual Part 9) and the most loaded bolt of an
  eccentric group (elastic method). Both are calculators, verified by hand.
- **Concrete Frame Check (ACI 318-19).** Design → Concrete Frame Check
  checks every reinforced concrete member — fibre sections of concrete and
  bars, or the elastic section the Concrete Section Wizard made next to one —
  at 25 stations over the steel check's load sets: P-M interaction by strain
  compatibility (stress block, φ by εt, φPn,max), biaxial bending by Bresler,
  shear with the stirrups given in the dialog, the torsion threshold, minimum
  steel and εt ≥ 0.004 in beams. Show ratios on model paints them. Verified
  against hand calculations of a beam and a column (Verification Manual D-15).
  `.osmodel`: `design.concrete`.
- **Pile soil springs (p-y, t-z, q-z).** Assign → Frame → Pile Soil Springs
  ties every joint of the selected pile below the ground to a fixed ground
  joint with `PySimple1` p-y springs (Matlock soft clay, API sand), a
  `TzSimple1` shaft spring (API α-method in clay, β-method in sand) and a
  `QzSimple1` tip spring (9 su, API Nq), from the diameter and a table of soil
  layers. Pushed down to failure the pile reaches the sum of its shaft and tip
  capacities (integration test). One undo step.
- **Creep and shrinkage (fib Model Code 2010).** Define → Concrete Creep &
  Shrinkage builds a `TDConcreteMC10` material from fcm, humidity, notional
  size, cement class and casting time, previewing φ(t, t0) and εcs. A staged
  construction case marked *time-dependent* runs in concrete age (days): each
  stage applies its loads at once and holds them for its duration with creep
  on. A column under sustained stress follows the Model Code within 2 % over
  10 000 days (Verification Manual V-21). `.osmodel`: material
  `TDConcreteMC10`; stage `duration`, `time_steps`; case `time_dependent`,
  `start_time`.
- **Post-tensioning tendons.** Assign → Frame → Tendon (Post-Tensioning)
  applies a tendon to each selected member as its equivalent loads: a
  parabola through three eccentricities, the jacking force from end i, end j
  or both, friction and wobble losses and a long-term loss fraction. The
  member carries the anchorage forces and the tendon's pressure along its
  curve. A straight tendon gives the camber `P e L² / 8EI` and a parabolic one
  balances `8 P f / L²` exactly (integration tests). `.osmodel`:
  `tendon_loads` in Plain patterns.
- **Staged construction.** A new analysis case type, *Staged construction*
  (Analyze → Cases): a table of stages, each building groups of elements,
  removing groups (shoring, formwork) and applying load patterns that then
  stay. New elements appear stress-free, new joints at their design position
  (a floor built level on the shortened storeys below) or following the
  deformed structure; removed elements give their forces back; a pattern's
  self weight weighs only what its stage builds. One result step per stage.
  Verification Manual V-20 (column shortening since built,
  `k (N − k + 1) P h / EA`) and the new example `staged_frame.osmodel`.
  `.osmodel`: case type `Staged` with `stages` and `new_joints`.
- **Shells: DKGQ, NLDKGQ and triangles.** Assign → Area → Shell Formulation
  switches the selected shells between `ShellMITC4`, `ShellDKGQ` (Discrete
  Kirchhoff plate with a drilling stiffness: thin slabs, walls framing into
  beams in their plane) and the geometrically nonlinear `ShellNLDKGQ`;
  triangles are `ShellDKGT`/`ShellNLDKGT`, built by Define → Create Shell from
  three selected nodes. Every formulation takes the same plate sections, loads,
  self-weight, contours and results; the Tcl importer reads them. New
  Verification Manual cases: the simply supported plate with DKGQ and DKGT
  (V-18) and the Scordelis-Lo roof (V-19, DKGQ within 0.6 % of 0.3024 on a
  16 × 16 mesh). `.osmodel`: element types `ShellDKGQ`, `ShellNLDKGQ`,
  `ShellDKGT`, `ShellNLDKGT`.
- **Mechanisms are named and shown.** Check Model (and the check Run performs
  on its way in) now describes each independent free motion on its own — the
  structure or a group of joints sliding or turning as a rigid body, a joint
  that rotates freely, a joint between members in line, a frame that sways —
  with the joints and elements involved and what to do (which support is
  missing, which release to remove, where to brace). Independent hinges come
  out one per motion instead of blended. **Show the motion** animates the
  chosen mechanism on the model in a *Mechanism* panel.

- **Results snapshots.** Every case of every example project is pinned by a
  fingerprint of its results (largest displacement per DOF, reaction sums,
  largest element force, norms, periods, step counts) in
  `tests/data/results_snapshots.json`, and CI fails when a number moves by more
  than 1e-5 relative. An intended change is pinned with
  `python tools/results_snapshot.py --write --reason "..."`, which writes the
  before and after to `docs/results-changes.md`; from now on such changes are
  announced in a **Results changed** section of these notes.

### Fixed

- **SRSS response spectra no longer depend on the platform.** Inside a group
  of repeated modes (a symmetric building's two sway modes) the eigen solver
  returns an arbitrary basis, and SRSS, unlike CQC, changed with it: the
  `space_frame_3d` largest Y displacement under an X spectrum was 0.0024 m on
  Linux and 0.00036 m on macOS, where the symmetric frame gives none. Each repeated group is now turned so one mode carries all of its
  participation in the spectrum's direction, which makes SRSS and CQC
  basis-independent. The SRSS warning for closely spaced modes stays.

### Results changed

- `space_frame_3d`, case 4 (response spectrum, SRSS, X direction): the values
  move to the basis-independent result, the same on every platform. Largest Y
  displacement 0.0024 m → 0 (the frame is symmetric), largest X displacement
  0.01383 → 0.01403 m, largest base moment 97.1 → 98.6 kN·m. See
  `docs/results-changes.md`.

## [0.0.56] - 2026-11-11

### Added

- **Member diagram window.** With a force diagram or a deformed shape on
  screen, right-clicking a frame member opens a window with axial force, shear
  V2, shear V3, torsion T, moment M2, moment M3, absolute and relative
  deformations, distributed loads and point loads in a **3 x 3 grid** (three
  rows, three columns). Each panel labels its extreme values; a Results picker
  switches between stored static cases and combinations without leaving the
  window, a Units picker changes the display system, and a Distance box places
  a vertical cursor on every panel and reports the value at that section.
  Without those views the right-click keeps its usual menu. An envelope
  combination draws both bounds; the relative deformation integrates the
  moment diagram with the section's EI when available.

## [0.0.55] - 2026-11-09

### Changed

- Documentation: the SAP2000 import status, README and in-app help now state
  that the S2K import maps the local-axis angle to the nearest section
  orientation and does not set `local_axis_angle`; the S2K export does write
  it, and IFC carries the exact angle.

## [0.0.54] - 2026-11-09

### Added

- **Frame local axes.** Assign → Frame → Local Axes rotates a 3D member's
  section about its longitudinal axis (degrees, right-hand rule about local
  x). The rotation is used by the runner, loads, diagrams, self weight,
  releases and IFC export/import; IFC writes it in the member placement and
  the `OpenSeesStudio_Frame` / `OpenSeesStudio_Member` property sets. 2D models
  keep their single in-plane bending axis and only allow 0°.

## [0.0.53] - 2026-11-08

### Changed

- Documentation: the in-app help for the calculation memory, report, steel
  check and Chapter J now lists the seismic joints, connections, gussets,
  splices and J10 records; the README, ADR-0004 and the tutorial index point
  to the AISC 341/358/Chapter J dialogs; the verification manual adds D-14 for
  J5-J8.

## [0.0.52] - 2026-11-08

### Added

- **AISC 360 Chapter J, J10.1–J10.5.** Flange local bending (`6.25 Fyf tf²`),
  web local yielding, web local crippling, web sidesway buckling and web
  compression buckling, with the 50% end reductions and the J10.4
  applicability limits. The Chapter J editor adds the five check types and
  the loaded flange/web dimensions; the report and the calculation memory
  show the nominal, available and ratio. J10.1/J10.4 cases that the
  Specification says need not be checked are reported as **not required**.
  J10.6 panel zone remains in the SMF joint table; J10.7–J10.9 stiffener and
  doubler-plate design is not modeled. The J10.4 `Cr` constants are converted
  for US, SI (mm) and SI (m) projects.

## [0.0.51] - 2026-11-08

### Added

- **AISC 360 Chapter J, J5–J9.** Fillers (J5.1 weld leg increase and J5.2
  bolt shear factor), groove-welded splices (J6), bearing strength (J7-1) and
  concrete bearing under a column base (J8-1/J8-2). The Chapter J editor adds
  the bearing, concrete and splice check types and the filler fields; anchor
  rods use the J3 bolt tension/shear checks and the ACI 318 embedment design
  is noted as out of scope. J10.6 panel zone remains in the SMF joint table.

## [0.0.50] - 2026-11-07

### Added

- **Design → Connection Checks (AISC 360 Chapter J).** A dialog lists, adds,
  edits and removes user-defined weld, bolt, bearing, slip-critical, plate
  shear and block-shear checks. The checks are stored in
  `Project.chapter_j_checks`, run with the project's LRFD/ASD method, and
  shown in the report and the calculation memory with nominal and available
  strengths, ratio, status and calculation steps.

## [0.0.49] - 2026-11-07

### Added

- **AISC 360 Chapter J connection engine.** `core.design.chapter_j` computes
  the J2.4 fillet weld, J3.1 bolt shear/tension, J3.6 bearing and tearout,
  J3.4 slip-critical, J4.3/J4.4 plate shear and J4.5 block shear with their
  nominal and available strengths, equations and calculation steps in LRFD
  and ASD. Verification manual D-12.

## [0.0.48] - 2026-11-07

### Added

- **AISC 358-22 RBS web connection (5.5).** The RBS entity stores the CJP or
  bolted single-plate web connection: plate thickness and height, bolt count,
  diameter and `Fnv`, and fillet weld leg and `Fexx`. The check covers the
  3/8 in. minimum plate, plate shear yielding and rupture, bolt shear, the
  `5/8 tp` minimum leg and the fillet weld; a CJP connection checks the
  backing plate and notes the demand-critical weld. The report and the
  calculation memory show the detailed checks and the remaining scope notes
  (one vertical bolt line, bearing, block shear and slip resistance).

## [0.0.47] - 2026-11-07

### Added

- **AISC 358-22 RBS beam checks.** Each connection reports the beam shear
  `Vh / (phi Vn)` of 5.7 step 9 and the clear span-to-depth prequalification
  of step 1 (7 for SMF, 5 for IMF), with notes for the Section 5.5 web
  connection, the 5.3(7) supplemental lateral bracing and the beam weight and
  flange-thickness limits that the shape table does not carry.

## [0.0.46] - 2026-11-07

### Added

- **OCBF F1.4b, F1.4c and F1.5a scope notes.** The OCBF report states that
  K-braced frames are not permitted (F1.4b), that the multi-tiered OCBF rules
  of F1.4c are not checked, and that braces use the moderately ductile D1.1
  limits of F1.5a.

## [0.0.45] - 2026-11-07

### Added

- **OCBF F1.4a, F1.5c and F1.6a scope checks.** The steel check now reports
  whether the O0 overstrength combinations are among the selected load sets
  (F1.5c), flags beams where a brace intersects away from a beam-column
  connection with the F1.4a continuity and lateral-bracing requirement, and
  states in the gusset notes that the connection demands are the F1.6a
  exception caps and that the overstrength seismic load may govern.

## [0.0.44] - 2026-11-07

### Added

- **AISC 341-22 OCBF brace slenderness (F1.5b).** With the OCBF system,
  diagonal braces check `Lc/r <= 4 sqrt(E/Fy)` and the member notes state
  that the limit is for V and inverted-V configurations, that the check
  applies it to every OCBF brace (conservative), and that beams (F1.5c) and
  brace connections (F1.6a) use the overstrength seismic load. The report
  carries the same scope note.

## [0.0.43] - 2026-11-07

### Added

- **AISC 341-22 SCBF column splices (F2.6d).** `Project.column_splices` stores
  the splice node, the top and bottom column elements and the clear height
  `Hc`; the check reports the required moment
  `0.5 min(Mp_top, Mp_bottom) / alpha_s` and the required shear
  `(Mp_top + Mp_bottom) / (alpha_s Hc)` with its calculation steps.
  **Design → Column Splices** lists, adds, edits and removes them as one
  undoable step, and the report and the calculation memory (HTML, Markdown,
  LaTeX, ODT; EN/ES) list each splice.

- **AISC 341-22 SCBF beam-to-column connections (F2.6b).** Every joint where
  a brace ends and a beam and a column frame in reports the required moment
  `min(1.1 Ry Fyb Zb / alpha_s, 1.1 Ry sum(Fyc Zc) / alpha_s)`. When an RBS
  connection is modelled at the joint, its `phi_d Mpe` gives the ratio and
  status; otherwise the joint is reported as a simple connection to verify
  (0.025 rad rotation, B3.4a). The report and the calculation memory list the
  joint, the members, both candidate moments, the required moment and the
  RBS ratio when available.

- **AISC 341-22 SCBF brace connections (F2.6c).** Each gusset reports the
  required tension `Ry Fy Ag / alpha_s`, the expected compression divided by
  `alpha_s` and the flexure `1.1 Ry Mp / alpha_s` about the critical buckling
  axis. An optional gusset-to-flange fillet weld checks F2.6c.4 per unit
  length against AISC 360 J2.4; the editor stores the leg, both sides and the
  electrode strength, and suggests `0.74 t` for A572 Gr. 50 and E70. The
  report and the calculation memory (HTML, Markdown, LaTeX, ODT; EN/ES) list
  the demands and the weld check.

## [0.0.42] - 2026-11-06

### Added

- **AISC 341-22 SCBF capacity design (F2.3).** With the SCBF system, the
  member check computes each brace's expected strength (tension `Ry Fy Ag`,
  compression the lesser of that and `(1/0.877) Fne Ag`), takes the largest
  `expected / analysis` ratio of the seismic terms of every load set and
  scales those terms by it. Gravity is not scaled and the factor is never
  below 1.0; every brace reaches at least its expected strength, which is
  conservative with respect to the two F2.3 analyses. The report and the
  calculation memory list the governing brace, state, forces and factor, and
  the capacity checks carry the `SCBF capacity` prefix.

- **Design → Gussets.** The gusset editor lists, adds, updates and removes the
  SCBF plates of the project, prefills `t`, `b`, `Lw` and `Lc` from the brace
  shape, refuses a brace without an AISC shape and stores the list as one
  undoable step. The action has its help page (`design.gussets`).

- **SCBF gusset entity, report and memory.** `Project.gussets` stores the
  brace, plate thickness, width, Whitmore length and free length; the steel
  check runs the Whitmore, yielding and buckling checks against the expected
  brace force `Ry Fy Ag` and reports the maximum ratio. The report and the
  calculation memory (HTML, Markdown, LaTeX, ODT; EN/ES) list the plates.

- **AISC 341-22 gusset-plate engine.** `core.design.gussets` computes the
  Whitmore width (`bw = 2 Lw tan 30 + t_brace`), gusset yielding
  (`Pn = Fy b t`) and plate buckling (`r = t/sqrt(12)`, `K = 0.65`) with their
  calculation steps, and returns the three `LimitStateCheck`s against the
  expected brace force `Ry Fy Ag`.

- **AISC 341-22 SCBF protected zones.** Each brace reports the centre quarter
  and the depth-long zones at its ends (F2.5c); a joint or support inside them
  flips the zone to `node inside` with the node and whether it is restrained.
  The report and the calculation memory list the zones.

## [0.0.41] - 2026-11-06

### Added

- **AISC 341-22 SCBF brace rules.** With `SCBF` selected, diagonal braces
  check `Lc/r <= 200` (F2.5b) and the effective net area `Ae >= Ag`
  (F2.5b(c), using the member's `An` and `U`); when `An` is missing the check
  says so instead of passing silently. The member notes carry the expected
  brace yield strength `Ry Fy Ag` for the connection design.

- **RBS in the joint checks and protected zones.** The SCWB ratio uses the
  reduced `Z_RBS` and `Mv = Vh Sh` when a connection exists, and the panel
  zone takes the beam face moment at `Sh` instead of `dc/2`. Each connection
  also reports whether the protected zone `0..a+b` contains a joint or a
  support.

- **Design → Connections: the RBS editor.** A dialog lists, adds, edits and
  removes the AISC 358-22 RBS connections, suggests the midpoints of the
  Section 5.7 limits from the beam shape, refuses an out-of-limit cut with the
  reason, and stores the list as one undoable step. The report and the
  calculation memory pick the connections up.

- **AISC 358-22 RBS connections in the report and the memory.** Each stored
  connection is validated against the Section 5.7 geometry and shown with its
  `Z_RBS`, `Sh = a + b/2`, `Mpr = Cpr Ry Fy Z_RBS`, the protected zone
  `0 to a+b` and a checked/invalid status with the reason. Invalid geometry is
  reported, never silently dropped.
- **RBS flexure at the column face (5.7-7).** Each connection reports
  `Mpe = Ry Fy Zb`, `Vh` (probable hinge shear), `Mf = Mpr + Vh Sh` and the
  `Mf/(phi_d Mpe)` ratio over the load sets, with an OK/NG status.

## [0.0.40] - 2026-11-05

### Added

- **AISC 341-22 E3.6f continuity plates at SMF joints.** The joint check now
  compares the column flange thickness with `tlim = 0.6 sqrt(bbf)` (E3-7),
  reports whether continuity plates are required by that condition or whether
  E3.6f.1(a) still has to be checked, and gives the minimum plate thickness
  (50% of the beam flange one-sided, 75% of the thicker two-sided). The joint
  table in the report carries `tcf/tlim`.

- **Calculation steps for every shape family.** Channels, tees, angles,
  rectangular HSS, round HSS and pipes now print `Fe`, the governing `Fcr`,
  the E7 effective area, `Pn`, and the steps of their flexure and shear checks
  (F7 to F10, G3 to G5) in the calculation memory.

- **Verification manual D-06: the calculation memory of the D-05 beam.** The
  memory is generated from the same end-to-end run and the case asserts that
  every limit state, every calculation step and the governing ratio are
  printed.

- **Member calculation memory (HTML, Markdown, LaTeX, ODT and PDF; English
  and Spanish).** File → Export → Calculation Memory writes the project cover
  (author, company, date, revisions), an index and one sheet per member:
  geometric properties, every `LimitStateCheck` with its demand, capacity,
  ratio and calculation steps, and the governing result. The seismic checks
  (D1.1 per member, E3.4a and panel zone per joint) are included. The dialog
  chooses the language, the format and the members (all, selection or NG).

- **Structured member calculation records.** `MemberCheck` and `MemberResult`
  now keep one `LimitStateCheck` per limit state (equation, demand, capacity,
  ratio, nominal/available steps and notes) for the governing station. This is
  the data the calculation-memory report prints.

- **Project information for the report cover.** File → Project Information
  edits the project name, author, company, date, description and the revision
  table (Rev, Date, By, Description). The values live in `Project.meta`, are
  undone as one step, and the report cover prints the company, the report date
  and the revisions.

- **AISC 358-22 RBS connections: entity and prequalified geometry.** Projects
  can store `RbsConnection`s (beam, column, `a`, `b`, `c`); `core.design.
  connections` checks the Section 5.7 limits, computes
  `Z_RBS = Zb - 2 c tbf (d - tbf)`, `Sh = a + b/2`, `Mpr = Cpr Ry Fy Z_RBS`,
  `Mf = Mpr + Vh Sh`, the cut radius and the protected zone. The SMF checks
  will consume the entity in the next increment.

- **AISC 341-22 E3.4a strong-column/weak-beam engine and joint check.**
  `core.design.aisc341` evaluates E3-1, E3-2 and E3-3:
  `M*pc = Zc(Fyc − αs Pr/Ag)`, `M*be = Mpr + αs Mv` with
  `Mpr = Cpr Ry Fy Zb` (AISC 358), and the `ΣM*pc/ΣM*be > 1.0` ratio. The
  SMF check now runs it at every beam-to-column joint of a 2D frame, taking
  `Pr` and the beam shear from each load set; the report adds a joint table
  with the smallest ratio. The E3.4a exception is not applied (conservative).
- **AISC 360-22 J10.6 panel zone.** The same joints get the panel-zone shear
  check with the beam face moments (`M_node − V·dc/2`), the column shear and
  the J10-11/J10-12 strength (column-flange contribution and the axial-force
  adjustment), `φ = 0.90` / `Ω = 1.67`. The report adds `Vr/φRn` per joint.
- **AISC 341-22 width-to-thickness engine (Tables D1.1a and D1.1b).**
  `core.design.aisc341` encodes the 18 cases of the seismic provisions,
  including the `Ca = Pr/(αs Ry Fy Ag)` ratio (`αs` = 1.0 LRFD, 1.5 ASD), the
  new case 11 for moment-frame webs and the two-branch case 13 for braced
  frames with its 1.56 floor. The steel check consumes it when a seismic
  system is chosen: SMF/IMF members are highly/moderately ductile, braces use
  Table D1.1a, columns and beams Table D1.1b, and the report carries the
  element ratio against its limit. `Ry` (1.1 by default) sets `Ry Fy` and
  `Ca = Pr/(αs Ry Fy Ag)`. Section D1.1 only; the system rules of Chapters E
  to H are not implied.

## [0.0.39] - 2026-11-05

### Added

- **ASCE 7-16 overstrength combinations.** The ASCE 7 LRFD and ASD generators
  can add the capacity-design pair of Sections 2.3.6 and 2.4.5 (`Ω0 E`, with
  `SDS` and `Ω0` in the dialog). They are named `Ω0: …` and are off by default,
  so existing combination sets do not change.

- **AISC 360-16 steel check: tension rupture and F4/F5 flexure.** The frame
  check now evaluates D2-2 tension rupture when a net area and shear-lag factor
  are given on a member (`Ae = U An`, with `Fu` in the design settings), and
  major-axis flexure follows F4 for a noncompact web and F5 for a slender web
  instead of falling back to F2. Both methods keep their LRFD and ASD factors,
  and the result still names the governing equation.
- **AISC 360-16 steel check: station-wise demands.** Every station is checked
  with its own axial force, moments and shears, so the H1 interaction uses
  forces that act at the same place; the report and the table also show the
  governing station.
- **AISC 360 Chapter C: notional loads for the Direct Analysis Method.**
  Design → Generate Notional Loads writes the C2-1 pattern `Ni = 0.002 α Yi`
  (α = 1.0 LRFD, 1.6 ASD) from the storey gravity weights, for X, Y or both, as
  one undoable step. `core.design.stability.tau_b` gives the C2-3 stiffness
  reduction factor, with the same α. The action does not run the analysis by
  itself.
- **AISC 360-16 C2.1b: optional B1 P-δ amplification.** The steel check can
  multiply the moments of members in compression by `B1 = 1/(1 - α Pr/Pe1)`
  (A-8-3 in the 2022 edition) with the conservative `Cm = 1.0` and `Pe1` on
  `0.8 τb EI` (C2.3), for analyses that include P-Δ but not the member's own
  curvature. The member note carries both B1 values; the setting is saved with
  the project and printed in the report.

## [0.0.38] - 2026-11-03

### Added

- **Line, edge and area springs.** Assign → Frame → Line Springs (a beam on an
  elastic foundation), Assign → Area → Edge Springs (per unit length along the
  shell edges whose two joints are selected) and Assign → Area → Area Springs (a
  Winkler bed under shells, per unit area). Each acts along a global axis, the
  shell normal or a member's local axis, with the supporting medium on a chosen
  side, and is linear, compression only or tension only; the stiffness reaches
  the nodes by tributary length or area. One-sided springs are an `Elastic`
  material with `Eneg = 0`, oriented so that each starts engaged: a case with
  the Linear algorithm is solved by Newton, and the log says which springs let go
  — or, when the load lifts the structure off its only support, why the case
  could not converge. Springs follow mesh (an edge spring to the edges on the
  original edge), replicate and delete, and draw as brown zigzags toward the
  medium. Checked with OpenSees: Hetényi's `P β / 2k` under a point load on a long
  beam, a raft's `q / k` settlement, partial lift-off on compression-only springs
  (no spring pulls) and a tension-only tie.
- **SAP2000 text: area and frame springs.** `AREA SPRING ASSIGNMENTS` (simple
  springs normal to the Top or Bottom face) and `FRAME SPRING ASSIGNMENTS` (simple
  springs along an object axis) are read and written, tension and compression,
  compression only or tension only; springs on an edge face and link-property
  springs are reported.

- **Surface loads by joint pattern (hydrostatic and earth pressure).** Define →
  Joint Patterns names a value per joint; Assign → Joint → Joint Pattern Values
  computes the selected joints' values the way SAP2000 does — `A·x + B·y + C·z +
  D`, or `w·(Z₀ - z) + q` from a free surface and a unit weight — with *zero
  negative values*, *zero positive values* or all values, adding to, replacing or
  deleting what the pattern held. Assign → Area → Surface Load on Shells gains a
  *By joint pattern* distribution: the pressure at each corner is the multiplier
  times the pattern's value there, bilinear over the shell, and reaches the
  solver as consistent nodal forces `Σ ∫N_i N_j dA · p_j`, so the resultant and
  its point of application are exact (checked with OpenSees: a meshed wall's
  base carries `½ γ H² B` and its moment at `H / 3`). The values follow the
  model: meshing a shell interpolates them on the new nodes, Replicate copies
  them, merging duplicates keeps them on the remaining node, deleting a joint
  deletes them, and every step undoes.
- **Shell loads are drawn** on the canvas, uniform or by joint pattern: nine
  arrows per shell, as long as the pressure under them.
- **SAP2000 text: joint patterns and area loads.** The import reads `JOINT
  PATTERN DEFINITIONS`, `AREA LOADS - UNIFORM` (global axis, gravity, local 3) and
  `AREA LOADS - SURFACE PRESSURE` (`Top`/`Bottom` face, by element or by
  `JtPattern`), which it used to skip; the export writes them, and a model goes
  out and back with the same nodal forces.
- **IFC export** writes a pressure by joint pattern as a `DISCRETE` planar action
  with its four corner values.

### Fixed

- **Analyze → Check Model ignored joint springs.** A model held only by support
  springs was called floating or unstable; joint, line, edge and area springs
  now count as supports, and the stability test includes them.

## [0.0.37] - 2026-11-03

### Added

- **File → Import → IFC.** An IFC file (IFC2x3 or IFC4, `.ifc` or `.ifczip`)
  becomes a new project, from its structural analysis model or, when it has
  none, from its physical model; the dialog says what the file holds before
  anything is imported and lets you pick the model and the unit system.
  - *Analytical model* (Tekla, Revit's analytical model, SAP2000, ETABS, our own
    export): point connections with their supports (fixed, free or a spring
    stiffness), curve members as elastic beam-columns (pin-jointed ones as
    trusses) with their end releases and partial fixity, four-cornered surface
    members as shells, and load cases — nodal forces and moments, imposed
    displacements, uniform and piecewise-linear member loads in global or local
    coordinates and true or projected length, point loads on members, surface
    pressures, self weight — each with a static case, and factored combinations.
  - *Physical model* (IfcColumn, IfcBeam, IfcMember, IfcSlab, IfcWall,
    IfcPlate): the members' axes, taken from their extrusions, are joined where
    they meet at faces — a beam end onto the column it stops at, a secondary beam
    onto its girder, which is split there, crossing members split at the
    crossing — and each slab or wall becomes one shell whose corners attach to
    the nearest member nodes (subdivide it with Edit → Mesh). The column bases
    at the lowest level can be fixed; a physical model has no loads.
  - Sections: a profile named after an AISC v16 shape (also as a Revit type name)
    takes the library's properties, any other profile its own (I, channel, tee,
    angle, rectangle, round and rectangular hollow, any closed polygon), or
    Pset_ProfileMechanical. A profile turned 90° from this application's local
    axes gets Iy and Iz exchanged. Materials: E, G and ν from
    Pset_MaterialMechanical, density from Pset_MaterialCommon, yield stress and
    concrete strength (added as Steel01 and Concrete01); a material that says
    nothing gets the defaults of its kind, and the log says so.
  - Units come from the file's unit assignment and are converted by dimension.
    A derived unit the file does not declare is derived from its length and
    force units, a modulus without one is read in the file's pressure unit
    (what "MPa" means in a kN-mm file), and a density without one in kg/m³.
  - The import runs Analyze → Check Model and logs what it finds, with what the
    file has and could not be carried.

### Changed

- **File → Export → IFC** writes each section's exact values (E, G, A, Iz, Iy,
  J, unit weight; E, ν, thickness for a shell) on its material in an
  `OpenSeesStudio_Section` property set, and a member's geometric
  transformation (P-Delta, corotational) in `OpenSeesStudio_Member`, so the file
  imports back to the model it came from. Checked on every exportable example:
  the same nodes, supports, members, section values, releases and loads, and the
  same displacements and reactions from OpenSees.

## [0.0.36] - 2026-11-03

### Added

- **Assign → Joint → Zero-Length Element.** A `zeroLength` element can now be
  created from the GUI: tick the global DOFs that carry a material and pick one
  uniaxial material per DOF, with the optional `-doRayleigh` flag. The dialog
  checks that the two selected joints are coincident and lists the model's own
  DOF names (Ux, Uz, Ry in 2D; the six DOFs in 3D). It is the general
  one-material-per-DOF element; Assign → Joint → Zero-Length Section remains the
  full-section variant.
- **Help page for the analysis constraint handlers.** Analyze → Cases now has a
  page explaining Plain, Lagrange, Penalty and Transformation, when the
  application switches Plain to Transformation, and what each handler does to
  the system. The bearing page now names the four OpenSees elements explicitly.

## [0.0.35] - 2026-11-02

### Fixed

- **Clicking a shell or quad face selects the element.** Only nodes and frame
  lines had a picking path; a click in the middle of a face fell through to
  empty space and selected nothing. Faces now use a point-in-polygon test
  (with a small edge tolerance), and overlapping faces take the one nearest the
  camera.

## [0.0.34] - 2026-11-02

### Fixed

- **Opening another project clears the previous results.** The new model was
  rendered, but the last results, the result tabs and charts, and the
  post-processing overlays (deformed shape, force diagrams, shell contours,
  design ratios) stayed from the old project. They are now dropped before the
  new file is shown; results stored for the new model are still offered
  afterwards. **Analyze → Delete All Results** also clears the panel title
  instead of showing "(unsupported result type)".
- **A new file is framed on its own model.** The camera kept the previous
  direction and distance: after a 2D file, a 3D file opened as a long, flat
  elevation, and the fit included the origin triad sized for the old model.
  A 3D file now opens isometric and a 2D one face-on, both fitted to the new
  model's joints.

## [0.0.33] - 2026-11-01

### Fixed

- **Select keeps the modifiers of the current click.** Every left press now
  records Ctrl/Shift, including the press that starts a selection box. A
  Ctrl+click made while a tool was armed no longer leaves Ctrl stuck, so the
  next plain click in Select adds the node again instead of behaving as a
  removal; Ctrl+click in Select now removes the picked item.
- **Single clicks pick again in the frozen desktop app.** Click picking imported
  the flat `vtk` shim, which the bundle excludes on purpose; it now uses the
  bundled `vtkmodules`. Box selection, the Model Explorer and the source run
  used other paths, so only a canvas click failed in the packaged build.
- **A tool follows the viewport you are working in.** Measure Distance and the
  draw tools now receive picks in a secondary View → New View window: the tool
  controller reconnects to the focused canvas, the cached tool is rebuilt for
  it, and switching views returns to Select. Measure Distance copies the
  distance in that window as it does in the main one.

## [0.0.32] - 2026-11-01

### Added

- **Tools → Measure Distance (F7).** Click the first node, then the second;
  the straight-line distance between them, in the project's length unit, is
  copied to the clipboard and shown in the status bar. The measurement changes
  nothing in the model, so it is not an undo step; both nodes stay selected and
  the tool stays armed for another measurement.

## [0.0.31] - 2026-11-01

### Added

- **File → Import → OpenSees Tcl Script (.tcl).** Reads the model-building part
  of an OpenSees Tcl script as a new project: `model`, nodes, restraints,
  masses, `equalDOF`/`rigidLink`/`rigidDiaphragm`, uniaxial and isotropic
  materials, elastic and fibre sections, plate sections, truss/elastic/frame
  elements, zero-length elements, quads, `ShellMITC4`, `block2D` meshes, plain
  patterns with nodal/uniform/point loads, and the time series they reference.
  Variables, `expr`, `foreach`, `if`, `proc`, `source` and `for` are interpreted
  (never executed) so the archived OpenSees examples import without a Tcl
  installation. Analysis commands and unsupported items are counted in the log;
  a script is never able to run a shell or file command.

## [0.0.30] - 2026-10-31

The integration release: the fork absorbs `upstream/main` (PRs #16-#18) and
ships the pre-run model check.

### Added

- **Analyze → Check Model (F6): review the model before it runs.** OpenSees does
  not explain a model it cannot solve — a node nobody connects, a member that
  points at a deleted node or a frame missing one support all end as a singular
  stiffness matrix and displacements that are really the load vector. The check
  reports, without running anything: free nodes that no element or constraint
  reaches (an error; a fully restrained one is a warning), elements that refer to
  a missing node, repeat a node or have zero length, zero-length elements whose
  nodes are apart, parts of the model with no support, several supported parts
  (with the pair of nodes sitting at the same point when there is one, since that
  is nearly always a node that was never merged), and **static instability** —
  groups of nodes that can move without deforming any element, reported with the
  nodes and the DOF (Ux, Rz …) that are free and the number of independent
  motions. Every finding can be selected in the canvas.
  Stability is decided on an idealised model, one unit-stiffness spring per
  deformation mode of each element (a bar has one, a 3D frame six, a shell
  eighteen), so the answer does not depend on units or on how stiff one member is
  next to another, and needs no OpenSees. It is a linear, small-displacement test:
  it does not see gaps, cables or sliders, and a part above 3000 free DOF is
  skipped with a note (`OPENSEES_STUDIO_STABILITY_MAX_DOF` raises the limit).
  **Run now does the same check on its way in**: errors stop at the list with
  *Run anyway* (Cancel is the default button), and warnings are written to the
  console without interrupting. Mechanism counts were checked against the rank of
  an independently built compatibility matrix on truss grids of up to 3280 free
  DOF, and all 31 shipped examples pass without a finding.
- **Constant time series** (Define → Time Series → Constant…). A single-value
  series for loads and support motions that do not change with time.
- **Initial-tangent algorithms.** Static, transient and pushover cases offer
  Newton and ModifiedNewton with `-initial`.
- **Preload cases for pushover and transient.** The case forms choose the
  static cases solved before the main analysis and their execution order.

### Changed

- **Upstream integration (PRs #16–#18).** `upstream/main` is merged into the
  fork: point loads inside frame elements, the correction solve that lets a
  force-based frame see its element loads in a Linear first step, the Newton
  increment-test fix, the 2D truss scratch-matrix fix and modal damping now
  share history with upstream. The fork already shipped these behaviours; the
  merge keeps its implementations, so saved models are unchanged.

## [0.0.29] - 2026-10-25

### Added

- **Isolate Selected** in the View menu and the model's right-click menu. It
  shows only the selected elements and their joints, or the selected joints
  when no element is selected. **Show All Objects** restores the viewport and
  is also offered in the selection menu while a filter is active.

### Fixed

- **A selection box no longer picks hidden objects.** Hidden nodes and elements
  are excluded from box selection, so a drag selects only what is actually
  drawn in that viewport.

## [0.0.28] - 2026-10-25

### Fixed

- **Stability check no longer rejects a valid PythonSparse CSR matrix.** Some
  OpenSees builds report the allocated `nnz` while the CSR `index_ptr` ends at
  the stored entries. The check now treats the pointer as authoritative, uses
  the corresponding prefix and reports the difference as a note instead of
  stopping with `invalid CSR index pointer`. OpenSees integer buffers are read
  as either 32-bit or 64-bit.
- **Ungrounded components are diagnosed quickly.** For a connected component
  with no restraint or grounded spring, the check verifies a rigid-body
  translation against `K`. If the residual is zero it reports the component as a
  mechanism and marks the report partial, because the remaining stiffness was
  not searched; it no longer spends minutes in a sparse eigensolver that cannot
  converge on the singular matrix.

## [0.0.27] - 2026-10-25

### Added

- **Stability check phases, cancellation and reproducible benchmarks.**
  `Analyze → Check Model Stability` streams `precheck`, `build`, `capture`,
  `diagnose` and `reconstruct` phases to the console, and **Analyze → Cancel
  Stability Check** stops the child. The GUI applies a soft 300 s limit and a
  hard parent deadline; the service also accepts a timeout and cancellation
  callback between phases and returns a `completion="cancelled"` report instead
  of calling the model unstable. Mechanism vectors are expanded from the
  independent DOFs back to constrained nodes for equalDOF, rigid links and
  diaphragms, so the selected joints include slave nodes. `tools/stability_bench.py`
  builds reproducible frame and truss grids (stable and mechanism variants) and
  reports equations, `nnz`, timings, method and memory.

## [0.0.26] - 2026-10-25

### Added

- **Scalable stability check.** `Analyze → Check Model Stability` now captures
  the initial stiffness as a sparse CSR matrix through OpenSees'
  `PythonSparse`, instead of assembling a dense matrix and reading it with
  `printA`. Models up to 1 200 equations still use a dense symmetric reference;
  larger models use a diagonally scaled, shifted sparse eigenvalue search. The
  report distinguishes complete, partial, unsupported and error runs, separates
  mechanisms from negative stiffness and ill-conditioning, reports `nnz`,
  scaling, tolerances, residuals, timings, memory estimates and the model
  fingerprint, and keeps old reports readable. The connectivity precheck only
  warns about components without a restraint or grounded spring; it never calls
  them unstable by itself. `scipy` is now part of the `opensees` extra (the
  desktop extra already used it for PyNite).

- **Opt-in performance diagnostics for large models.** Start with `--profile`,
  `OPENSEES_STUDIO_PERF=1` or **Help → Performance monitor**. The monitor times
  the SAP2000 importer (`s2k.*`), project I/O (`persistence.*`), analysis build
  and case (`analysis.*`), scene construction (`render.*`), undoable commands
  and UI imports, and reports count/last/total/p95/max per stage together with
  model gauges, process memory and Qt event-loop stalls. **Profile next action**
  runs the next operation under `cProfile`; **Save JSON** / **Copy JSON** export
  the report for an issue. `--perf-json PATH` writes it on exit. The monitor is
  off by default, so normal work pays only a boolean check per boundary.
- **`tools/perf_bench.py`** measures synthetic grid models from 32 to 4 000
  nodes end to end: project build, renderer build, save/load and an optional
  static solve, with `--profile`, `--cprofile` and `--json`. It complements the
  renderer-only budget in `tools/render_bench.py`.
- **`docs/performance-profiling.md`** explains the stage names, the JSON report,
  the benchmark and how to interpret a profile. The Help menu has a matching
  page.

- **Screen-relative model markers.** Node markers, supports, load arrows,
  reactions and joint masses are sized as a percentage of the viewport height,
  with the camera conversion applied so they keep the same on-screen size while
  zooming. The main viewport stores the percentages (`node_size_percent`,
  `support_size_percent`, `load_size_percent`, `reaction_size_percent`,
  `mass_size_percent`) and a separate `label_size_px` in `ViewSettings`; **Display
  → Display Options** edits them, and they travel with the project. Nodes are now
  one point per joint drawn as screen-space spheres (no per-node glyph
  geometry), so selection recolours the point cloud without rebuilding an actor.
  A camera-settled timer rebuilds only the support/load/reaction/mass overlays,
  not the whole scene. Joint masses are a new, off-by-default purple-diamond
  marker.
- **Faster load rendering on large models.** Building load arrows no longer
  scans the whole element and node lists for every member load (id maps are
  built once per render), and the batched arrow template uses a lower-resolution
  8-sided tip/shaft. On the benchmark's 1 568-node / 4 284-frame grid,
  `render.loads` drops from ~2.0 s to ~0.6 s and the whole `--size large` run
  from ~7.2 s to ~3.0 s. Camera refreshes also skip rebuilds below a 2 %
  screen-size change, so a wheel zoom does not rebuild every glyph burst.
- **Independent frame-release markers.** End releases are drawn as screen-space
  colored dots on the bar ends: violet for torsion, orange for M2, red for M3,
  and yellow for partial fixity. Multiple releases at one end are staggered
  along the member so each color is visible. **View → Visibility → Releases**
  toggles them without hiding the rigid offset bars, which stay under **Frame
  Assignments**. The dots are cheap points, not sphere glyphs.

## [0.0.25] - 2026-10-24

### Added

- **SAP2000 text import and export: rigid diaphragms.**
  `CONSTRAINT DEFINITIONS - DIAPHRAGM` and `JOINT CONSTRAINT ASSIGNMENTS`
  become `RigidDiaphragm`s, and the export writes both tables back. SAP2000's
  floating centre-of-mass joint (the one that usually carries the floor's added
  mass and has no element) is used as the retained node, so the runner fixes
  its out-of-plane DOFs automatically; choosing a real floor joint would leave
  that mass-only joint singular. Supports are left out of the floor (OpenSees
  would silently ignore them), and 2D, multi-level and out-of-plane cases are
  counted in the report. This unblocks SAP2000's 1-024/1-025: their modal
  periods now match to 3e-6 and 9e-7 relative, 1-024's CQC/SRSS peak
  translations to 5e-7 absolute (2.4e-5 relative) and its reactions to 3.5e-6
  absolute; both previously failed with a singular stiffness matrix.

- **SAP2000 text import and export: frame property modifiers.**
  `FRAME PROPERTY MODIFIERS` (`AMod`, `AS2Mod`, `AS3Mod`, `JMod`, `I22Mod`,
  `I33Mod`, `MassMod`, `WeightMod`) now reaches each frame's `FrameModifiers`,
  mapped to this program's local axes, and the export writes the table back.
  A shear-area multiplier of 0 is accepted and turns shear deformation off
  (Euler-Bernoulli instead of `ElasticTimoshenkoBeam`); zero A, J, I22 or I33
  is reported rather than turned into a mechanism. On a nonprismatic frame the
  segment sections' own shear areas govern, matching SAP2000's stored results
  for 1-006a/b (whose table asks for zero shear but whose results keep it).
  The 68-file example set still imports in full; the comparison no longer marks
  those two models incomplete for this table.

- **Nonprismatic (tapered) sections, in the Section Library and the SAP2000
  import.** A `NonprismaticSection` is a template of segments between prismatic
  elastic sections, each with an absolute or relative length and a linear,
  parabolic or cubic variation, plus a user-editable subdivision count (minimum
  and default 12). Assigning it subdivides each selected member into that many
  ordinary elastic beam-columns, interpolating the section at every piece
  (rectangle/I/pipe/tube dimensions are interpolated, so a depth taper follows
  its true cubic inertia), copying the member's end releases, offsets, insertion
  and modifiers, scaling its mass per length and splitting its uniform,
  trapezoidal, point and temperature loads. The Section Library edits the
  template and refreshes the pieces already built from it; a changed subdivision
  count keeps their existing piece count, so choose it before assigning. The
  SAP2000 import reads `FRAME SECTION PROPERTIES
  05 - NONPRISMATIC` in the file's segment order, asks for the piece count, and
  materialises the members. Validated locally against SAP2000's 1-006a/b: the
  tip displacements under the example loads agree to 0.05-2.8% with 12 pieces,
  where the previous "start section" approximation was 10-12% off.

- **SAP2000 text import: temperature loads, support settlements, frame added
  mass and preloaded static cases.**
  `FRAME LOADS - TEMPERATURE` becomes a `TemperatureLoad` with the material's
  `A1`: the uniform change, a joint-pattern variation along the member (its mean
  is used) and a gradient per unit length. `JOINT LOADS - GROUND DISPLACEMENT`
  becomes an `ImposedDisplacement` on a restrained DOF; on a free or
  spring-supported DOF it is counted in the report, because this program's
  support spring has a fixed ground end. `FRAME ADDED MASS ASSIGNMENTS` is added
  to the element's mass per length. A static case whose `InitialCond` names
  another imported static case gets it as `preload_case_ids` (a new additive
  field, omitted at its default, so existing files save unchanged) and the export
  writes the name back. Found in SAP2000's example set: the six 1-002 temperature
  cases match to 1e-16, the two restrained settlements (1-005a/c) to 5e-7 and
  1-021's modal periods exactly.

- **SAP2000 text import and export: response-spectrum cases.** A `LinRespSpec`
  case with a CQC or SRSS `ModalCombo` becomes a `ResponseSpectrumCase` on the
  file's first modal case, with its `U1..R3` direction, its `ConstDamp` and the
  tabulated `FUNCTION - RESPONSE SPECTRUM - USER` as a project spectrum.
  `TransAccSF` takes the ordinates to the project units and a `T = 0` point is
  read as `1e-6 s`; `ABS` and "10 Percent" combinations, more than one direction,
  a non-zero angle, accidental eccentricity and a second scale factor are counted
  in the report. The export writes the three tables back. The four example files
  with ten spectrum cases import (two of the ten are the ABS/10 Percent ones,
  reported instead of guessed); the 68-file set still imports in full.

- **SAP2000 text import and export: eigen modal cases.** A `LinModal` case whose
  `CASE - MODAL 1 - GENERAL` row is `ModeType=Eigen` becomes a modal case asking
  for its `MaxNumModes`, with the solver left on this program's automatic
  routing (dense at or below 500 free DOF, ARPACK above), and the export writes
  both tables back. Other modal types, and a modal case with no general row, are
  counted in the report. Sixteen files of SAP2000's 68-file example set carry an
  eigen modal case and now import it; the five that still have no runnable case
  hold spectral, buckling, history, staged or nonlinear ones.

- **SAP2000 text import and export: added joint masses and support springs.**
  `JOINT ADDED MASS ASSIGNMENTS` (`Mass1..3`, `MMI1..3`) and `JOINT SPRING
  ASSIGNMENTS 1 - UNCOUPLED` (`U1..3`, `R1..3`, springs to ground) now reach
  `Node.mass` and `Node.spring`, scaled by their dimension to the project units,
  and the export writes both tables back, so a mass-and-spring model round-trips.
  The file's `MASS SOURCE` decides whether added masses count, and is reported
  when it excludes element mass or asks for load mass; a 2D model keeps the
  in-plane components and reports the rest; a file with rotated joint local axes
  reports those rows instead of turning them silently. The export now also
  reports a project mass source, which it cannot write.

### Documentation

- **The SAP2000 text import remains a work in progress.** Its status, the
  tables it reads, the known approximations and the unsupported objects are
  documented in `docs/sap2000-import-status.md`, linked from both READMEs and
  from the in-application help. The import report on each file remains the
  authoritative list of what was left out.

### Fixed

- **SAP2000 text import: real-world section definitions no longer stop a file.**
  A 2D frame with `I22 = 0` and `J = 0` (the out-of-plane zeros SAP2000 writes)
  imports, with the in-plane inertia checked per member instead of demanding
  both; a 3D section whose torsional constant is 0 gets a small one, counted in
  the report, because OpenSees needs torsional stiffness; and a `Nonprismatic`
  section no longer stops the file (it is subdivided into elastic pieces, as
  described above). Found importing SAP2000's own `Example 1-006`, `1-021`,
  `1-022` and `1-024` models: 5 of 68 example files used to be refused, all 68
  now import.

- **SAP2000 text import: a damaged file is refused with a message that names the
  table and the line, not with a crash or a hang.** A joint or frame name that
  CPython cannot read as an integer (4 300+ digits, or a character such as `²`
  that `isdigit` accepts) is numbered instead of raising `ValueError`; an area
  whose `NumJoints` is not 4 no longer drives a billion-iteration loop; a file
  with no joints is refused instead of opened as an empty project; and a line
  inside a table that is not a `Key=Value` record is counted in the import
  report instead of disappearing. A truncated or corrupted file now always
  reaches the caller as `Sap2000TextError`, and exporting a project twice writes
  the same bytes; both are pinned by tests.

## [0.0.24] — 2026-10-23

Batch analysis and SAP2000 interoperability: File → Run Batch… solves many
projects unattended and keeps their results to open later, and SAP2000 text
files (.s2k / .$2k) can be imported and exported.

### Added

- **File → Run Batch…: solve many projects unattended and view the results
  later.** Add files or a folder, pick all cases or cases by name, choose how
  many files solve at the same time, and follow a progress row per file (with
  Cancel). Each project keeps its results beside it
  (`<project>_batch_results/` and `<project>_results.sqlite`), and File → Open
  offers to load them without running again while the model is unchanged. A
  summary with the status, time and error of each file is written as
  `batch_summary.json` and `batch_summary.csv`. The same from a terminal:
  `python -m opensees_studio.batch models/ --cases all --jobs 4` (`--batch` in a
  packaged build). The engine chosen in Options → Solver solves every file.
- **File → Import → SAP2000 Text (.s2k / .$2k) and File → Export → SAP2000
  Text.** Reads a model saved as SAP2000 text tables as a new project: joints and
  restraints, global grid lines, frames with their sections (rectangular, I,
  pipe, box/tube and general, with property modifiers), materials, local-axis
  angles, end releases and partial fixity, load patterns with their self weight,
  joint forces, distributed (uniform, trapezoidal, partial, projected) and point
  frame loads, linear static cases (a pattern used with a factor becomes a scaled
  copy), combinations, and four-node shells. Values are scaled from the file's
  `CurrUnits` to the nearest unit system, a frame in the X-Z plane with only UX,
  UZ and RY active becomes a 2D model, and SAP2000's local 2 and 3 are mapped
  onto OpenSees' axes per member. Tables it does not read are listed by name in
  the log. The export writes the same tables, so an exported file imports back
  to the same model, and reports what it leaves out. Written from the text
  format alone, without CSI software; SAP2000 is a trademark of Computers and
  Structures, Inc.

## [0.0.23] — 2026-10-23

Display and editing tools: the view rotates a step at a time or spins, members
and shells can be coloured by section, material or group, loads can be deleted
by type, and Show Extruded Sections draws each member's real cross section. New
modelling: reinforced concrete walls as MVLEM macro-elements and the ConcreteCM
(Chang-Mander) concrete law.

### Added

- **Edit → Delete Loads.** Removes loads by type — joint forces, imposed
  displacements, uniform, trapezoidal and point frame loads, temperature loads,
  shell pressures, floor loads, and the self weight — from the chosen load
  patterns, on the selection (through its joints and elements) or the whole
  model. Each type shows how many it would remove before you accept; one undo
  step brings them all back.
- **View → Color By: paint frames and shells by section, by material or by
  group.** Each category gets its own colour (groups keep the colour they were
  given in Define → Groups) and a legend in the viewport's corner names them.
  Material follows the section's fibres, so a reinforced-concrete member reads
  "concrete + steel"; members with no section, material or group keep the
  ordinary colour. The selection still shows on top. Saved with the project's
  view settings; a project that keeps a single colour saves byte-identical.
- **View → Rotate, and rotate buttons in the View toolbar.** Rotate Left / Right
  (Alt+Left / Alt+Right) turn the point of view 15° about the vertical axis, Tilt
  Up / Down (Alt+Up / Alt+Down) 15° about the horizontal screen axis, and Spin
  keeps it turning to present the model until switched off. Only the camera
  moves; turning it leaves a plan or elevation view, as Isometric does.
- **Assign → Frame → RC Wall (MVLEM).** The selected vertical members of a 2D
  model become OpenSees `MVLEM` reinforced concrete wall segments: vertical
  fibres of concrete and steel across the wall length (with optional boundary
  elements of their own steel ratio) and a shear spring, created per segment
  height with the stiffness `G L t / h` or taken from an existing material. A
  stack of segments converges to the elastic cantilever's flexure plus shear
  (40 segments: 1 %), and a reinforced wall softens once its boundary steel
  yields. `.osmodel`: a new element type `MVLEM`. gidopensees' `FiberInt`
  shear-flexure section, which this replaces in the gap analysis, does not
  exist in OpenSeesPy 3.8.
- **`ConcreteCM` (Chang-Mander) concrete.** In the Material Library, and as the
  Concrete Section Wizard's new **Concrete law** option: cover and core become
  `ConcreteCM`, the core with Mander's `f'cc`, `εcc` and the `r` that makes
  Tsai's envelope Mander's curve (pinned against the closed form to 0.2 %).

### Changed

- **View → Show Extruded Sections draws the real cross section** instead of a
  box: AISC shapes as their profile (I, channel, tee, rectangular and round
  tube, angle), fibre sections as their patches, a truss as the bar of its
  area, anything else as the rectangle with the same area and second moments.
  The section stands in the member's OpenSees local axes (an AISC beam in a 3D
  model used to lie on its side) and sits on its insertion point. An AISC section now stores its
  profile in project units (I, channel, tee and rectangular tube are new; an
  HSS was stored as a solid rectangle), so the member size used by insertion
  points, end offsets from connectivity and the IFC export is the real one.
- **`ElasticPPGap` refuses `Fy` and `gap` of opposite signs.** OpenSees accepts
  them with a warning and then follows neither the tension nor the compression
  gap law; a tension gap takes both positive, a compression gap both negative.
  The laws of `ElasticPPGap`, `Viscous` and `ViscousDamper` are now pinned by
  tests (a strain path for the gap, a damped oscillator for the dashpots), and
  the Material Library help says that a dashpot acts only in a transient case
  and how stiff a `ViscousDamper` spring can be before its integrator fails.

## [0.0.22] — 2026-10-22

A second engine ships with the application: PyNite (MIT) runs linear static
and P-Delta cases of elastic frames and trusses with no download, giving the
same results as OpenSeesPy on those models, and Options → Solver chooses which
engine runs the cases. Also fixed: a stale pre-run snapshot after New / Open,
and truss forces that leaked from one OpenSees model into the next one solved
in the same process.

### Added

- **PyNite, a second engine that ships with OpenSees Studio** (MIT, no
  download). Options → Solver → Engine → PyNite runs linear static cases of
  elastic frames and trusses — nodal, uniform, trapezoidal, floor and point
  loads, self weight, releases, support springs — and P-Delta when a member
  uses the PDelta transformation. Its results come back in the same layout as
  OpenSeesPy's and match them to rounding on those models (checked by the test
  suite); anything it does not model is refused with a message naming it. The
  bundle grows by about 140 MB (scipy).
- **Choose the engine that runs the analyses** (Options → Solver → Engine). The
  analysis process now runs the cases with the engine chosen there instead of
  always with OpenSeesPy, so an engine installed as a Python package (the
  `opensees_studio.engines` entry point) solves without changes to OpenSees
  Studio. A case of a type the engine does not run is refused before anything is
  solved, with a message naming what it does run. The stability check and the
  Material Tester keep using OpenSeesPy whatever the engine.

### Fixed

- **Opening another project no longer leaves a stale pre-run snapshot
  behind.** File → Open and File → New now remove the snapshot of the project
  they replace, as save and close already did, so reopening a project that was
  run and left with nothing unsaved no longer offers to restore it. Cancelling
  the unsaved-changes prompt or the file dialog, or a file that fails to load,
  keeps the snapshot.
- **A 2D frame model (three DOFs per node) with `truss` members no longer
  inherits forces from a 3D truss model solved earlier in the same process.**
  OpenSees' `truss` shares its force vector and stiffness matrix between 3D
  models with three DOFs and 2D models with three, and in 2D leaves their
  rotation rows untouched, so the earlier model's last bar force came back as
  moment reactions at truss joints and, where a frame joint is free to rotate,
  as a spurious moment and stiffness that changed the displacements. The
  runner now clears them before building such a model. A normal analysis runs
  one project per process, so it showed up mainly in scripts, tests, the
  in-process mode (`OPENSEES_STUDIO_IN_PROCESS=1`) and Check Stability.

## [0.0.21] — 2026-10-22

Models come in from PORTICO and go out designed: File → Import → PORTICO Model
reads `.s3d` files scaled to the project's units; the new Design menu checks
steel members against AISC 360-16 (I-shapes, channels, tees, angles, HSS and
pipes), paints them by their ratio and checks storey drifts; influence lines,
moving loads and temperature loads join the analyses; the Concrete Section
Wizard and the Section Designer build any section; and a generated Verification
Manual compares every result family with closed-form and published solutions.

### Added

- **Define → Section Designer.** Draw any cross-section with a command line —
  `rect`, `circle`, `poly`, `ishape`, `channel`, `tee`, `angle`, `tube`, `pipe`,
  `hole …`, `move`, `delete`, `center`, with Undo — or import the closed
  outlines of a DXF (polylines with arcs, circles, ellipses, splines; an outline
  inside another is a hole; scaled by `$INSUNITS` and centred). It shows the
  area, centroid, Iz, Iy, Iyz, principal moments and angle, elastic and plastic
  moduli and the Saint-Venant torsional constant, solved by finite differences
  on Prandtl's stress function with boundary-fitted coefficients (hollow shapes
  included), and warns when regions overlap. OK adds an elastic section (E, ν,
  editable J) or a fiber section of one uniaxial material.

- **Define → Concrete Section Wizard.** A rectangular, circular, T or L
  reinforced concrete section from its dimensions, clear cover, metric or US bar
  sizes and counts, ties and strengths, drawn as you type. It adds the cover and
  core concrete (`Concrete02`; the core confined after Mander, Priestley and Park
  when asked), the bars (`Steel02`), a fiber section and, optionally, an elastic
  section with the ACI 318-19 cracked inertia (0.70 Ig for columns, 0.35 Ig for
  beams), all in one undo step.

- **Steel frame check: channels, tees, angles, HSS and pipes.** Design → Steel
  Frame Check now covers C and MC channels (E4 flexural-torsional buckling, F2,
  F6, G2, G6), WT, MT and ST tees (F9, stem as an unstiffened element), equal-leg
  angles (E3 about z, E4, F10, G3), rectangular HSS (E7 walls, F7 with the
  effective section modulus and lateral-torsional buckling, G4) and round HSS and
  pipes (E7-6, F8, G5). Section names are matched whatever their case and
  whether they write `.` and `/` or the table's `_`. Unequal-leg angles stay not
  designed.

- **Design → Display Steel Ratios on Model.** Paints every frame member by its
  governing AISC 360-16 ratio (blue, teal, green, orange up to the limit, red
  above it, grey when not designed) with the ratio at mid-length, and a panel
  with the legend, the summary and Select failing members. The Steel Frame Check
  dialog gains **Show ratios on the model**. The calculation report (File →
  Export → Report) prints the steel check and the storey drifts when the project
  has design settings.

- **Temperature loads on frames** (Assign → Frame → Temperature Load). A uniform
  temperature change and a gradient across local y and z, with the coefficient of
  expansion α, on elastic members without releases or end offsets, in static
  cases. The members' fixed-end forces are applied to the joints with the
  opposite sign and added back to their end forces, so a free member grows α ΔT L
  or bends to α g with no force, and a held one carries EA α ΔT and EI α g
  (Verification Manual V-17). Mesh, Replicate and Merge Joints carry the loads;
  other case types refuse a pattern that has them. PORTICO member temperature
  loads are imported with their material's α. `.osmodel`: an optional
  `temperature_loads` list on plain patterns, absent when empty.

- **Influence lines and moving loads.** A new analysis case type,
  *InfluenceLine* (Analyze → Cases…), walks a load (a unit load downward by
  default) along a chain of frame members, stopping at equal intervals of each,
  and solves the model once per stop: the result keeps every displacement,
  reaction and member end force at every stop, through the analysis CLI and the
  result store like any case. **Display → Influence Line** plots any of them per
  unit load against the distance along the path and moves a vehicle — axle loads
  and their offsets, stored on the case — across it in both directions, reporting
  the largest and smallest effect and where the front axle stood. Verified
  against Müller-Breslau on a two-span continuous beam (Verification Manual
  V-16). New example `bridge_influence_line` (three-span girder, HL-93 truck).

- **Tutorials, in English and Spanish** (`docs/tutorials/`): designing a steel
  moment frame with the AISC check and the drift check, a building with rigid
  floors (modes, CQC spectrum, NCh433 drift), and importing a PORTICO model. Their
  dialog screenshots are generated from the current code by
  `tools/tutorial_screenshots.py`.
- **`README.es.md`**, a Spanish overview of the README, linked from it.
- **Example `steel_frame_design`**: a two-bay, two-storey frame of AISC W shapes
  with three combinations and design settings, for the steel check.
- **Design → Steel Frame Check (AISC 360-16).** LRFD or ASD ratios of every frame
  member whose section is an AISC W, M, S or HP shape (by its name, or named per
  member): tension yielding (D2), flexural and torsional buckling with the
  effective area of slender elements (E3, E4, E7), major-axis flexure with
  lateral-torsional buckling and flange local buckling (F2, F3), minor-axis
  flexure (F6), shear (G2.1, G6) and the H1-1 interaction. Demands come from the
  results already run in the session, at 25 stations per member with span loads;
  Linear Add and Envelope combinations are expanded into their cases and a
  response spectrum case enters as ± its peak. Cb comes from the moment diagram
  (F1-1) unless set; K, the unbraced length and Cb can be overridden per member.
  The table shows the governing ratio, check, equation and load set, and
  **Select failing members** selects them. Verified against the AISC Design
  Examples E.1A, F.1-1A, F.1-2A, G.1A and H.1A (Verification Manual D-01 to D-05).
- **Design → Storey Drift Check.** Storey drift ratios of the static and response
  spectrum results, times an amplification (Cd / Ie for ASCE 7), against an
  allowable ratio, with ASCE 7-22, NCh433 and Eurocode 8 presets.
- **`.osmodel`: `design`.** The check settings (method, Fy, load sets, member
  overrides, drift limit) are saved in an optional `design` object. A project that
  never opened the Design menu saves byte-identical, and editing the settings
  does not make results stale.

- **Verification Manual** (`docs/verification-manual.md`). Twenty-two cases with a
  closed-form or published reference — cantilevers, simply supported and
  fixed-fixed beams, a Timoshenko beam, 3D biaxial bending and torsion, a two-bar
  truss, a support settlement, P-Δ, SDOF and cantilever frequencies, a step load
  in time history, a response spectrum, a simply supported plate and the plastic
  moment of a fibre section, plus the AISC 360-16 design examples E.1A, F.1, G.1A
  and H.1A and an end-to-end beam check — each with the computed value, the reference, the
  relative error and its tolerance. It is generated from real runs by
  `tools/verification_manual.py`, and the integration suite fails when a case
  leaves its tolerance or the manual is out of date.

- **File → Import → PORTICO Model (.s3d).** Opens a model saved by PORTICO
  (`jpreyes/portico-core`) as a new, unsaved project. Nodes, supports, support
  springs, nodal masses, frame members, sections (with PORTICO's section
  modifiers applied), end releases and end springs, static load cases (nodal,
  uniform and trapezoidal loads, self weight), prescribed support
  displacements, combinations and grid lines come across. The dialog reads the
  file's unit system from its `units` label and scales **every** value to the
  project units you pick, by dimension: a `kN-m` file opened in SI metres has
  its forces in newtons and its densities in kg/m³. PORTICO gives a beam its
  local y up and OpenSees its local z, so each member's `Iz`/`Iy`, shear areas
  and bending releases are swapped where needed and distributed loads are
  re-projected onto the OpenSees axes. Quadrilateral areas become `ShellMITC4`,
  diaphragms become rigid diaphragms on PORTICO's master node (the floor mass
  spread over its nodes), rigid links become `rigidLink`s and the other links
  equalDOFs, the mass source comes along, and cable and compression-only
  members become trusses that go slack on the other side (their static cases
  run with Newton; SAP2000 Example 1-012 reproduced). Triangular areas, temperature
  loads and response spectrum cases are not imported yet; the dialog and the
  log count them. PORTICO's own verification models (support settlement, link
  offset, static portal, modal cantilever, Bathe–Wilson frame) solve to the same
  numbers as its published OpenSeesPy runs, to 1e-10.

### Fixed

- The README no longer says the desktop bundle includes OpenSees: since 0.0.20 the
  solver is installed from Options → Solver.

## [0.0.20] — 2026-10-21

The solver becomes a separate download, and the model gets connected and
weighed: OpenSeesPy is no longer shipped inside OpenSees Studio (it has its own
license) and is installed from Options → Solver; every member with a unit
weight carries its self weight; and Merge Joints and Divide Frames at Joints
repair a model that only looks connected.

### Changed

- **The solver is optional: OpenSeesPy is no longer a base dependency.** It is a
  separate program with its own license (free for research, education and
  internal use; commercial redistribution needs a license from its authors), so
  `pip install opensees-studio` now installs the modeller and
  `pip install opensees-studio[opensees]` adds the solver (`dev` includes it).
  Without a solver the application models, exports and reports; Run, the batch
  runs, Check Model Stability and the Material Tester are disabled and say why,
  and the log says at start which solver was found.
- **The desktop bundle no longer includes OpenSeesPy** (about 250 MB lighter
  unpacked on Linux). Install it once from Options → Solver.

### Added

- **Options → Solver.** Shows whether OpenSeesPy is available and which version,
  and points to it: the application's own environment, another Python 3.12 that
  has `openseespy` (the application asks that interpreter where it is, without
  starting OpenSees), or a folder holding the package. The choice is saved in
  `solver.json` in the application data directory. **Download OpenSeesPy from
  PyPI**: shows its license and downloads only after you accept it; fetches the
  two files published for the platform (Linux x86-64, Windows, macOS arm64),
  checks each against its pinned SHA256, unpacks into the application data
  folder and selects it, with progress and Cancel. Other solvers can register as
  Python packages (`opensees_studio.engines` entry point;
  `docs/adr/ADR-0003-solver-engines.md`).
- **Edit → Merge Joints.** Joints closer than a tolerance (a thousandth of the
  model's size to start with) become one: on the selected joints only or on the
  whole model. The lowest id stays; elements, loads, constraints and groups move
  to it, restraints are combined and different masses added, members that end up
  repeated are removed, and joints joined on purpose (zero-length element,
  equalDOF, rigid link, diaphragm) are left alone. The dialog says what will
  merge before you accept; one undo step.
- **Edit → Divide Frames at Joints.** Splits every frame and truss (or the
  selected ones) at the joints lying inside it, and optionally where members
  cross, so a column standing on a beam mid-span is connected to it. Loads follow
  the pieces. The dialog also reports loose joints and joints on a shell edge.
- **Select → Loose Joints, Joints Inside Members, Joints on Shell Edges.**
- **Self weight of every member with a unit weight.** Fiber sections have a unit
  weight applied to their gross area (patches, bars and loose fibres); an
  aggregator weighs what the section it wraps weighs; trusses and BeamWithHinges
  members carry their own unit weight (editable in the Properties panel, on one
  member or many). A truss bar sends half its weight to each joint. The truss
  wizard and Draw Truss give new bars steel's unit weight, and Assign → Frame →
  Hinge keeps the member's weight per length. Members without a unit weight save
  byte-identical.

### Fixed

- **Edit → Mesh could split a zero-length element, a bearing or a link** at a
  joint lying between its two nodes. Only frames and trusses are split now.
- **The fiber section editor dropped a section's loose fibres** when it was
  edited; they are kept.

## [0.0.19] — 2026-10-17

Selection and results, from the way you pick things to the way you read them: a
left-drag box, clicks that accumulate, transforming members instead of their
joints, the node reactions as a table and as a drawing, and a Case selector in
the toolbar so a run of four cases is four clicks away.

### Added

- **A Case selector in the toolbar.** Next to Level, it lists the cases that hold
  results for the model, with name and kind (`DEAD · Static`,
  `RSX-CQC · ResponseSpectrum`). Choosing one repoints the whole window — caption,
  panels, reactions and action states — so the deformed shape, the diagram and
  the overlay cannot disagree about the case.
  The step arrows (◀ ▶, `Step 12/40`) are in place but disabled until a layer
  registers how to redraw itself at another step.

- **The version, in the title bar.** The window is `OpenSees Studio v0.0.18`, so
  a screenshot says which build produced it — the same reason the console now
  prints the version on startup.
- **Node reactions, as a table and as a drawing.** The **Reactions** tab, next to
  Console and Results, lists Fx, Fy, Fz, Mx, My and Mz of every restrained node
  in the case on screen; *Display → Show Reactions* draws a force arrow and a
  moment circle at each of them, proportional to the largest value of that case,
  and *Display → Reactions Table* raises the tab. The table and the drawing
  share one function, so a number and the picture cannot disagree.

### Changed

- **Clicking accumulates, Ctrl removes.** A click used to replace the selection
  unless Ctrl was held; it now adds, so a selection is built by clicking, and
  Ctrl+click takes an item out. Clicking empty space still clears everything.
- **A left drag draws a selection box.** Dragged downwards it takes only what is
  fully inside (joints, members and shells whose joints are all inside); dragged
  upwards it also takes whatever the box touches, so a member that crosses it is
  picked. Ctrl+drag subtracts. The camera turns with a middle-button drag,
  because the left button is the box; the wheel still zooms.
- **Move, Replicate and Mirror accept a frame selection.** They required
  selected nodes, so the element-first workflow — select the members, transform
  them — found the three commands disabled. A member now brings its joints, and
  the actions enable on any selection. A joint shared with an unselected member
  moves too; that member follows its joint, as in a frame program.
- **Selecting a node no longer rebuilds the whole glyph.** `update_selection`
  re-ran the glyph filter over every node sphere on each click; it now writes
  the state array onto the existing glyph, repeated by its stride — 39 ms to
  0.2 ms on 4.840 nodes.
- **Load arrows batch into three actors.** A pattern that loads every joint and
  every member drew one actor per arrow — 1.374 draw calls and 2.1 s to build on
  a 108-node model. The arrows now go into three point clouds (nodal, element,
  point) that a single glyph places, rotates and scales: 8 actors and 54 ms.
  The geometry is pinned by tests on the resulting bounds, so a tip that stops
  landing on its joint fails the suite.

## [0.0.18] — 2026-10-17

A render performance pass, measured before it was optimised. A model of 1.5k
nodes and 4.3k members now builds in ~51 ms with 7 draw calls, down from 606 ms
and 202; a supported 500-node model went from 292 ms to 21 ms. The roadmap
target — 10k nodes / 20k frames at 30 fps — is not reached yet, and the roadmap
lists what is left.

### Added

- **`tools/render_bench.py` and a render budget.** The benchmark builds
  synthetic node/frame grids and measures the geometry build and the number of
  actors without opening a GPU context, so it runs in CI. `tools/render-budget.txt`
  records the ceilings and `tests/tools/test_render_budget.py` fails when one is
  exceeded: the actor count is exact, the time ceilings carry margin for a busy
  runner.

### Changed

- **Frame assignments no longer validate a pydantic model per member.**
  `_Options.is_default()` built a throwaway model and compared it with `==` —
  27k calls on a 13.6k-member model, 241 ms of the 269 ms base render. It now
  compares against a per-class cached field dict: 606 → 446 ms on 1.5k nodes /
  4.3k frames.
- **Supports and section extrusions batch their geometry.** One actor per
  support kind instead of one per restrained joint, and a single merged
  `UnstructuredGrid` for the extrusion overlay: 202 → 7 actors and 492 → 71 ms
  on the same model.
- **The joint marker is cached and lighter.** Its sphere template is built once
  per radius and drops from 8×8 to 6×6: 76 → 51 ms on the same model.

### Known limitations

- Loads still draw one actor per arrow, `update_selection` re-glyphs the whole
  node cloud on every selection change, and every edit rebuilds all categories.
  Those three are the next steps of the pass, listed in the roadmap.

## [0.0.17] — 2026-10-17

### Added

- **Wait cursor while the application works.** Starting the application, opening
  a project, running an analysis or the stability check, and exporting an
  animation now show the wait cursor until the window is ready again. The status
  bar says what is happening, and the cursor is restored even when the operation
  fails. Nested waits are counted, so one finishing early cannot clear it while
  another is still running.

### Fixed

- **Analyze → Run All Cases and Run Selected Cases came back disabled after a
  run.** The window refreshed its menus on the runner's `finished` signal, which
  fires while the run still reports itself as running; the flag only drops in
  the teardown that follows, and nothing listened to it. The menu state now
  refreshes on `runningChanged` too.

## [0.0.16] — 2026-10-17

### Added

- **Viewport caption.** Every 3D view shows, top-left, which results are on
  screen — the case name and kind, or the combination and whether it is an
  envelope — and nothing when the model itself is shown.
- **Analyze → Delete All Results…** clears the session's results and deletes the
  project's results database, after asking. The model and the cases are
  untouched.

### Changed

- **Re-running a case replaces its results.** The results database keeps one run
  per case instead of an append-only history, so the file always reflects the
  latest run; different cases still coexist.

## [0.0.15] — 2026-10-17

The view toolkit — a second viewport on the same model, per-viewport visibility
switches, hiding and inverting what is drawn, zoom and custom colours — plus a
queryable results database and batch run doors.

### Added

- **View → New View Window** (`Ctrl+Shift+N`): an independent viewport on the
  same model, in its own window, with its own camera, colours and visibility
  switches; the selection is shared, so a joint or element picked in one window
  is highlighted in every window at once.
- **View → Visibility**: one switch per category — grids, grid labels, nodes,
  frames, shells, restraints, constraints, frame assignments, loads, node and
  element labels, extruded sections. Hiding is per viewport and never removes
  anything from the model, so the tree, the analysis and the other windows are
  unaffected.
- **View → Hide Selected** (`Ctrl+H`) and **View → Invert Visible**, plus
  **Hide Selected Elements** in the model view's right-click menu.
- **View → Zoom In** (`Ctrl++`) and **Zoom Out** (`Ctrl+-`), next to Zoom
  Extents.
- **View → Colors…**: the background gradient, node, frame, shell and
  selection-highlight colours, per viewport.
- **Results database.** Every finished case is appended to
  `<project>_results.sqlite` beside the model: one row per node, element and
  step — displacements, reactions, local forces, shell resultants, storey shear,
  section cuts, modal eigenvalues and mode shapes — with an append-only `runs`
  history and indexes on the ids. Load combinations record their two bounds; a
  response spectrum records its peaks; a transient records its HDF5 path and
  indexes the node displacement history. A database that cannot be written is a
  warning, never a failed run.
- **Analyze → Run All Cases** (`Shift+F5`) and **Analyze → Run Selected
  Cases…**, which run the whole model or a ticked subset in one child process.
- The `.osmodel` payload records the primary viewport's display settings under
  `view`, omitted while they are the defaults, so an untouched project still
  saves byte-identical. Window geometry and the default viewport persist
  between sessions.

### Changed

- The menu bar enables only **File** and **Help** until a project is created or
  opened; the rest light up with the first New or Open.

### Fixed

- **Display → Export animation** no longer fails when the viewport height or
  width is odd. libx264 with the `yuv420p` pixel format needs both dimensions
  even, so a 1200×537 window aborted with "height not divisible by 2" and a
  broken pipe; frames are now padded by the one pixel needed.

## [0.0.14] — 2026-10-16

The grids release: radial (cylindrical) grids, a Grid Wizard, labels at the
ends of the grid lines, a Grid Line View that isolates the objects on one grid
line, and a right-click menu on the model view that follows the selection.
Projects that use none of it save exactly as before (schema 3 unchanged).

### Added

- **Radial (cylindrical) grids**: a coordinate system's grid can be Cylindrical —
  rings by radius, radial lines by angle and Z levels. Rings close into circles
  when the radial lines go all the way round; the draw tools and Add Node snap
  to the ring × radial-line crossings.
- **Define → Grid Wizard**: a whole Cartesian or radial grid from the number of
  lines, spacing, first position and naming style (A, B, C / 1, 2, 3 / X1, X2)
  per axis, with a preview; into a new system or replacing an existing grid,
  one undo step.
- **Grid labels** at the ends of the lines: ID, ID + coordinate or coordinate,
  with size and colour, at the Start, End or Both ends (per line, or for every
  line at once).
- **Add Row** in the grid table continues the grid: the new line goes one last
  spacing beyond the last line and takes the next id (X3 → X4, C → D).
- **View → Show Grids / Show Grid Labels** and a **right-click menu** on the
  model view with the same switches, a per-system grid toggle and the grid
  dialogs.
- **View → Grid Line View**: pick a grid line by its label and see only the
  joints within a window either side of it (50 mm by default, adjustable, in
  the model's unit) and the elements on them, face on with that line as the
  working plane; View → Show All Objects brings the rest back. Works for
  Cartesian lines, Z levels, rings and radial lines.
- The **right-click menu follows the selection**: with joints, frames or shells
  selected it lists their Assign options plus group, move, replicate, mirror,
  delete; with nothing selected, the grid and view options.

### Fixed

- **Hide All Grid Lines** (and a line's Visibility) now hide the grid: they were
  saved but the view still drew the lines, and the snap still used them.
- **Assign to Group** moves to Ctrl+Shift+G: it shared Ctrl+G with Coordinate
  System/Grids, so neither shortcut did anything.
- Editing a grid in the grid dialog no longer turns a hidden system visible.

## [0.0.13] — 2026-10-15

The OpenSees-coverage release: after a review of the whole OpenSeesPy manual,
the commands a structural model needs have a form — 24 more materials, links and
the triple friction pendulum, layered shells, formula time series and support
motion, every solver option that runs in OpenSeesPy 3.8 — and anything else can
go into a trusted custom command block. The F1 help gains a menu map and a
glossary of every OpenSeesPy command saying where it lives in the application.
Projects that use none of it save exactly as before (schema 3 unchanged).

### Added

- **24 more uniaxial materials** in the Material Library through one generic form
  in OpenSees order: ReinforcingSteel, Concrete06, Concrete07, ModIMKPeakOriented,
  ModIMKPinching, Bilin, Pinching4, ViscousDamper, BilinearOilDamper, Viscous,
  BoucWen, ElasticBilin, ElasticPPGap, MultiLinear, ElasticMultiLinear, PySimple1,
  TzSimple1, QzSimple1 and the wrappers Parallel, Series, MinMax,
  InitStrainMaterial, InitStressMaterial, Fatigue (emitted after what they wrap;
  the Material Tester runs them with it). Hysteretic and HystereticSM get a form.
  Each is built by the live solver in a test; the wrappers check by closed form.
- **Links** (Assign → Joint → Link): `twoNodeLink` with a material per local
  direction (dampers, gaps, hinge springs) and the **Triple Friction Pendulum**
  isolator (3D).
- **Layered shells**: LayeredShell and PlateFiber sections with the plate
  materials J2Plasticity, PlasticDamageConcretePlaneStress, PlateFiber,
  PlateFromPlaneStress and PlateRebar, checked against the elastic plate. **RC
  templates** (rectangular and circular) in the fibre section editor.
- **Time series and support motion**: Define → Add Function TimeSeries (Constant,
  Trig, Triangle, Rectangular, Pulse, checked against OpenSees' evaluation) and
  Define → Add Multi-Support Excitation for the selected supports.
- **Analysis options**: every system, algorithm, convergence test and integrator
  OpenSeesPy 3.8 runs (SparseSYM, NewtonLineSearch, SecantNewton, RaphsonNewton,
  PeriodicNewton, six more tests, MinUnbalDispNorm, GeneralizedAlpha), each run
  live on a cantilever; the transient parameter rows follow the integrator.
- **Help: menu map and command glossary.** F1 help gains a menu map (every menu
  entry in one page) and an annex, "Annex — OpenSees commands": every command
  family of the OpenSeesPy manual (model, elements, uniaxial and nD materials,
  sections, loads, analysis, output, utility, research families) with a line on
  what each does and where it lives in the application — a form, automatic, or a
  custom block.
- **Custom OpenSees commands** (Define → Custom OpenSees Commands): Python blocks
  with `ops` run after the materials or after the elements, with their own tag
  range; a file's blocks are disabled until you trust them, and the exported
  script carries them.

## [0.0.12] — 2026-10-14

The building-workflow release: groups, section cuts, spreadsheet editing,
support springs, modal damping and a calculation report, on top of code seismic
loads, area loads and IFC export. Every addition is optional in the file: a
project that does not use one saves exactly as before (schema 3 unchanged).

### Added

- **Modal damping for transient cases** (Analyze → Cases → Transient: modal
  damping ratio ζ and number of modes). OpenSees `modalDamping` gives each of the
  first N modes exactly ζ, on top of any Rayleigh damping. The eigen solve follows
  the eigen determinism rule (solver from `resolve_modal_solver`, a case routed to
  ARPACK runs in a fresh child). Checked against the logarithmic decrement of a
  damped SDOF. A case without it saves byte-identical to before.
- **Support springs** (Assign → Joint → Springs). Elastic springs to ground per
  DOF (soil springs, flexible bases, bearing pads): each sprung joint gets a fixed
  hidden node and a global `zeroLength`, and the spring force is reported as the
  joint's reaction. Drawn as a green zigzag, exported to IFC as stiffness values.
  Checked against closed forms (propped cantilever, rotational base spring, mass
  on springs). A project without springs saves byte-identical to before.
- **Calculation report** (File → Export → Report, PDF or HTML). The project,
  the model in numbers, materials, sections, load patterns, cases and
  combinations, then the results of every case run on the current model: peak
  displacements, support reactions with their sum, pushover curve, periods,
  storey table and section cuts. PDF is printed by Qt (A4), no extra dependency.

- **Section cuts** (Define → Section Cuts). The resultant force through a group:
  the end forces of the group's elements at the group's joints, with moments
  about their centroid or a typed point. Static cases report the six global
  components in a **Section cuts** tab of the Results panel (checked against
  hand statics of a 3D cantilever and a 2D portal). A group a cut uses cannot be
  removed.

- **Groups** (Define → Groups, Assign → Assign to Group (Ctrl+G), Select → By
  Group). Named, coloured sets of joints and elements, as in SAP2000 and ETABS:
  add the selection to a group, remove it or replace the members, and select a
  group again later. Deleting joints or elements takes them out of every group
  (Undo restores them) and Fix Duplicates moves a merged joint's membership to
  the joint it keeps. A project without groups saves byte-identical to before.
- **Interactive table editing** (Edit → Interactive Table Editing, Ctrl+T).
  Joints (coordinates, restraints, masses), elements (joints, section, material)
  and joint loads as spreadsheets: edit cells, copy and paste blocks from Excel,
  add and delete rows. Only the model's own DOFs are columns. OK validates every
  cell and reference, names a bad one by table, row and column, and applies the
  edit as one undo step.

- **IFC export** (File → Export → IFC). An IFC4 file with the physical model
  (columns, beams, members and slabs/walls/plates with their profiles — AISC I
  and channel shapes, rectangles, pipes, angles — materials and storeys) and the
  structural analysis model (point connections with supports, curve and surface
  members with releases and thickness, one load case per pattern with nodal,
  member, point, surface and imposed-displacement loads and the self weight, and
  load combinations by factor), each analytical member assigned to its physical
  element. Valid against the IFC4 schema for every bundled example. Adds
  `ifcopenshell` to the GUI dependencies (and to the packaged bundle).
- **Seismic loads by the equivalent lateral force method** (Define → Seismic
  Loads). ASCE/SEI 7-16 §12.8 or TBDY 2018 §4.7: base shear from the code
  formulas (with every cap and minimum, and the clause that governs named in the
  preview), shared between the storeys by weight and height (k exponent, or the
  TBDY ΔFN top force). The period is typed or approximated from the building
  height. One load pattern and static case per direction (`EQ X`, `EQ Y`, and
  `±e` cases with accidental eccentricity in 3D), applied at a diaphragm's
  retained node or shared by mass between the floor's joints; a pattern of the
  same name is refilled. One undo step.
- **Surface loads on shells** (Assign → Area → Surface Load on Shells): a
  uniform pressure along global X, Y, Z or the shell normal, sent to the solver
  as consistent nodal forces; it follows the shell through Mesh and Replicate.
- **Floor loads to frames** (Assign → Area → Floor Load to Frames): select a
  floor's joints and every rectangular bay framed by beams on four sides takes
  the load, two-way (45° yield lines: trapezoids and triangles) or one-way along
  X or Y, as trapezoidal member loads in each beam's local axes. Drawn on the
  canvas with the other member loads, and read by the diagrams and the runner
  like any trapezoidal load.
- **Imposed displacements** (Assign → Joint → Imposed Displacement): a static
  support settlement (`sp` in the pattern) on any DOF; the support's own
  constraint is removed first, and the case runs with Transformation even when
  set to Plain, which would ignore a nonzero value.

## [0.0.11] — 2026-10-13

The Z-up release: every model, 2D included, stands on Z as its elevation axis;
a stability check finds mechanisms before a run; the Properties panel edits a
whole selection at once; and the combination generator creates the loads a
model is missing. 2D projects saved by earlier builds are converted when they
are opened (file schema 3).

### Added

- **Edit several items at once in the Properties panel.** With more than one
  joint or element selected, the panel shows what they share and lets you change
  it: restraints and lumped masses of joints; type, section, material, area,
  geometric transformation, beam integration, end offsets and cardinal point of
  elements, each applied where the field exists. Differing values show
  `(varies)` and stay as they are unless changed; Apply is one undo step.

- **The code-combination generator creates the loads the model lacks.** With
  *Create the missing load cases* (on by default), every load the chosen code
  uses that no case carries gets an empty Plain pattern and static case of its
  own (LIVE, ROOF LIVE, SNOW, RAIN, WIND X/Y, EQ X/Y, and DEAD with the self
  weight), in the same undo step as the combinations. The dialog lists them
  before you accept.
- **Analyze → Check Model Stability.** Builds the model as an analysis would,
  assembles its stiffness matrix once and decomposes it into singular values:
  each zero is a mechanism, reported with the joints and DOFs that move in it
  (in global names, Ux/Uz/Ry in 2D), and those joints are selected in the view.
  Free DOFs no element stiffens are listed too. It runs in the analysis child
  process (`python -m opensees_studio.run --project P --check-stability`), so a
  model OpenSees cannot build does not take the window down.

### Changed

- **Z is the elevation axis of every model.** A 2D model now lives in the X-Z
  plane (nodes at y = 0, Z up) with the DOFs Ux, Uz and Ry, the way a 3D model
  stands; OpenSees still solves it in its own x-y plane, and the application
  translates coordinates, loads and results on the way (`core.plane`). Gravity
  is -Z in 2D and 3D; the portal frame and truss wizards, the DXF import and
  File → New 2D Frame / Truss build in XZ, and a 2D project opens face on with
  the XZ working plane. Result columns are named after the global axes (U1, U3,
  R2 for a 2D frame), and a 2D rotation or moment about Y is the OpenSees one
  with its sign changed.
- **File schema 3.** A 2D project saved by an earlier build (X-Y plane, Y up) is
  turned into the X-Z plane when it is opened — nodes, restraints, masses, nodal
  loads, bearing orientations and grid lines together, the same physical model —
  with a notice, and is saved as schema 3. 3D projects only change the number. A
  2D node off the X-Z plane is refused before a run. The wizards no longer offer
  the XY plane: a frame or truss stands in an elevation.

### Fixed

- The deformed shape of a 2D frame no longer moves the joints out of plane by
  their rotation (the third result column was read as a translation).
- The Roller (Z) support preset restrains a 2D model's vertical translation; it
  used to restrain nothing there.

## [0.0.10] — 2026-10-12

The building release: storeys, rigid diaphragms and a mass source for multi-storey
models, load combinations with envelopes and code generators, and the member-level
options a SAP2000 user expects on frames (releases, offsets, modifiers, trapezoidal
loads).

### Added

- **Storeys** (Define → Storeys…): named floor levels with an elevation, typed or
  taken from the Z grid lines of a coordinate system.
- **Rigid diaphragms** (Assign → Joint → Diaphragm…): OpenSees `rigidDiaphragm`
  over every joint of a storey (resolved at build time, supports in the plane
  left out) or over the selected joints, with the retained node either an
  existing joint or a new node at the centre of mass. A retained node no element
  touches gets its out-of-plane DOF fixed by the runner. Drawn on the canvas as
  spokes from the retained node; deleting the retained node deletes it.
- **Rigid links** (Assign → Joint → Rigid Link…): `rigidLink beam` or `bar`
  between two joints, drawn as a thick bar. Assign → Joint → Remove Constraints
  takes the selected joints out of every equalDOF, rigid link and diaphragm.
- **Mass source** (Define → Mass Source…): nodal mass as W / g of the element
  self weight and of chosen load patterns with factors (downward loads only,
  lumped on the element ends), on the lateral translations or also the vertical
  one, optionally lumped at each diaphragm's retained node with the floor's
  rotational inertia (only where that node is at the centre of mass, the case in
  which lumping is exact). Restrained DOF get no mass.
- **Storey table** in the Results panel (a Storeys tab, CSV at full precision):
  storey displacement, inter-storey drift ratio, storey shear and base shear for
  static cases (shear from the global end forces of the members cut above the
  level below, base shear from the reactions), mode shapes, pushovers and
  response spectrum cases (drift and shear combined mode by mode with SRSS or
  CQC, never derived from combined displacements).
- Example `building_3storey_diaphragm` (3 storeys, 2 × 2 bays), verified against
  a hand-built OpenSeesPy model with `rigidDiaphragm` (all periods) and with
  `equalDOF` (the X-sway periods) to 1e-9.

- **Load combinations** (Define → Load Combinations…). A combination includes
  Static and Response Spectrum cases, or other combinations, each with a scale
  factor, and is one of Linear Add, Envelope, Absolute Add or SRSS. Combining is
  post-processing on stored results, never a new solve: every result has a
  maximum and a minimum (a static case has one value, a spectrum peak counts as
  ±peak, a negative factor swaps them), and only what every included case
  provides is combined. Element forces are enveloped as internal
  forces, so the envelope's force diagram is the envelope of the case diagrams.
  A Linear Add, Absolute Add or SRSS that includes a case solved with an
  iterative algorithm, or a model with P-Delta or corotational transformations,
  is applied with a warning. Missing or non-combinable cases and combinations
  that include each other are refused; a case or combination another
  combination uses cannot be deleted. Every edit is one undo step, and a
  project without combinations saves byte-identical to before (schema 2).
- **Running and showing combinations.** Analyze → Run lists the combinations
  after the cases: running one runs only the cases it needs that have no
  current result, in one analysis process, then combines. Results stay current
  until the model changes (editing a combination does not make them stale).
  Display → Show Results Of… switches between stored case and combination
  results. Envelopes draw their max and min force diagrams together, the
  deformed shape has a Max/Min choice, shell contours show the maximum, and the
  results tables and CSV export list Max and Min.
- **ASCE 7-16 LRFD generator** (Generate ASCE 7-16 LRFD… in the combinations
  dialog): the Section 2.3.1 basic combinations from cases tagged Dead, Live,
  Roof live, Snow, Rain, Wind and Earthquake — the role is guessed from the case
  name — with wind and static earthquake in both signs, plus an envelope of
  them.
- **Code combination generators** (Generate from a design code… in the
  combinations dialog, a code picker replacing the LRFD button): ASCE 7-16 LRFD
  and ASD (Section 2.4.1), EN 1990 (ultimate equation 6.10 with each variable
  action leading, the seismic G + E + Σψ2Q, serviceability characteristic,
  frequent and quasi-permanent, ψ factors of Table A1.1 by imposed load
  category, snow altitude, optional favourable permanent action) and
  TS 500 / TBDY 2018 (1.4G+1.6Q, G+nQ±E with the live participation n, 0.9G±E,
  TS 500 wind). An option applies the 100% + 30% orthogonal rule to the
  earthquake cases (±Ex ± 0.3Ey, ±0.3Ex ± Ey). A generated set is ordinary
  editable combinations, one undo step, with an envelope per group (ultimate and
  serviceability states stay apart). The load role is still chosen per case in
  the generator dialog, not stored in the project, so tagging never makes
  results stale or changes a saved file.
- **Response spectrum forces and reactions.** A response spectrum result now
  carries peak reactions, element forces and shell resultants besides the
  displacements: the static response of the model to each mode's equivalent load
  (M·φ·Γ·Sa on the nodal mass), combined component by component with the case's
  SRSS or CQC rule and the same correlation as the displacements (one new
  `core.modal_combination.combine_modal_fields`, no second eigen solve). A
  combination uses them as ±peak, so a combination with a spectrum case has
  forces, reactions and force diagrams, and the "no forces" limitation is gone;
  the Results panel lists the peak reactions and element forces (CSV at full
  precision). A result stored by an earlier build still loads and gives
  displacements only, and a combination using it says to run the case again.

- **Automatic end offsets from connectivity** (Assign → Frame → End (Length)
  Offsets… → Automatic from connectivity): each end's rigid length is the
  largest half-extent, along the member, of the section of the other frame
  members that meet it at that joint (`core.frame_members.connectivity_offsets`).
  Worked out once on OK, stored as ordinary offsets, one undo step.
- **Shear areas on elastic sections** (`ElasticSection.As2` / `As3`, left out of
  the file while unset): a beam-column on such a section runs as an
  `ElasticTimoshenkoBeam`, so the As2 / As3 property modifiers now change a
  result. Verified against `P L³ / 3 E I + P L / G As` (tip load, 2D and 3D in
  both bending directions, modifiers) and `w L⁴ / 8 E I + w L² / 2 G As`
  (uniform load). OpenSees 3.8's Timoshenko element accepts only full-length
  uniform loads, so point, partial and trapezoidal loads on it are refused with
  a message instead of being silently dropped, and it takes no `-release` (a
  released end uses the hidden-node route).
- **Force diagrams with intermediate stations**: a member under uniform, point,
  trapezoidal or self-weight span loads draws its moment and shear from statics
  along the member (parabolic moment under a uniform load, a shear jump at a
  point load), and labels the peak between the ends. Checked against `w L² / 8`,
  `P a b / L`, the triangular-load moment and, with rigid end zones, the clear
  span `w c² / 24`. Static case results only; combinations and envelopes still
  draw straight lines.

### Fixed

- **AISC shapes in a 3D project put the strong axis on the wrong inertia.** The
  table's `Ix` became Iz, which a horizontal 3D beam (local z vertical) bends
  about only sideways, so a W14X90 under gravity deflected as its weak axis.
  The AISC library now takes the project's dimension: 3D gives Iy = Ix and
  Iz = Iy, and turns the fibre profile upright; 2D is unchanged. Sections
  inserted earlier into a 3D project keep the old values: re-insert them. A
  2D rectangle / angle shape hint is also drawn and inserted with its depth
  along local y.

### Changed

- A case left at the `Plain` constraint handler runs with `Transformation` when
  the model has a rigid diaphragm or a rigid link: Plain drops such a constraint
  with a warning and then solves a singular system while reporting success.
- The free DOF count behind the eigen solver routing leaves out the DOF a
  diaphragm eliminates and the ones fixed on a floating retained node.
- Projects without storeys, diaphragms, rigid links or a mass source save
  byte-identical to before.
- A joint a diaphragm constrains may not also retain an `equalDOF` or rigid
  link: the model check refuses it. OpenSees' Transformation handler cannot chain
  such constraints and solves them without an error into wrong results.
- **Frame end releases and partial fixity at diaphragm joints** work. The hidden
  node `equalDOF`'d to the joint would be such a chain (the example building
  with M3 released at one end of its X beams came out with T1 = 0.18 s instead
  of 0.69 s, with pinned beams 0.06 s instead of 1.02 s; Lagrange and Penalty chain
  correctly but get every eigen analysis wrong). At those joints an
  `elasticBeamColumn` with an elastic section is released inside the element
  (`-releasez` / `-releasey`, a zero `G J` for torsion), exactly, also at an
  offset end; any other member with elastic properties, or an elastic member
  with point / partial / trapezoidal loads, a consistent mass or partial fixity
  there, hangs the end off a hidden node held by penalty springs 1e5 times its
  own stiffness (about 1e-7 from exact). A fibre member released at a diaphragm
  joint, or a spring-held end there with an end offset, is refused with a
  remedy. Verified on the
  example building with released and with partially fixed beam ends against
  hand-built OpenSeesPy (element releases, `ModElasticBeam3d`, and hidden nodes
  under the Lagrange handler): 1e-9 and 1e-6.
- Chains of equalDOFs and rigid links are refused by the model check, with a
  remedy: a node that one constraint ties and that retains another (equalDOF
  2->3 plus equalDOF 3->5, or a rigid link whose retained node an equalDOF or
  rigid link constrains), a node constrained twice, a loop, and an equalDOF of a
  node to itself. OpenSees 3.8's Transformation handler, which every eigen
  analysis uses, keeps one constraint per constrained node and solves the rest
  without an error into wrong results (a probe against Lagrange: static
  displacements off by up to 85 %, periods by more). A chain through a node an
  equalDOF of every DOF constrains comes out right and is still accepted.

### Fixed

- A frame end release or partial fixity at a joint that is the constrained node
  of a user `equalDOF` or rigid link no longer hangs off a hidden node
  `equalDOF`'d to that joint. That is the same constraint chain as at a
  diaphragm joint, and OpenSees' Transformation handler, which every eigen
  analysis uses, solved it without an error into wrong results (a beam pinned at
  a joint tied to a column top in U1 and U2 only: the sway of its far end 92 %
  too small; hung off the column top by `rigidLink beam`: 2 % off; only an
  `equalDOF` of every DOF happened to come out right). Such an end now takes
  the diaphragm route: released inside an `elasticBeamColumn` (in 2D with
  `-release`), or held by penalty springs. The springs act in series with the
  member, so a mode the member's own axial stiffness governs comes out about
  1e-5 too soft. Fibre members and spring-held ends with an end offset there are
  refused with a remedy. A joint that only *retains* such a constraint plans as
  before. Verified in 2D and 3D, pinned and partially fixed, at an `equalDOF`
  and at a `rigidLink` joint against hand-built OpenSeesPy (element releases,
  `ModElasticBeam2d` / `3d`, hidden nodes under the Lagrange handler): 1e-9 for
  the pinned ends, 1e-6 (2e-5 for the eigenvalues) for the spring-held ones.

### Added — frame members

- **Frame end releases and partial fixity** (Assign → Frame → Releases/Partial
  Fixity…): T, M2 and M3 per end, each with an optional rotational spring.
  Realised with a hidden node per released end (`equalDOF` on the kept DOFs, a
  `zeroLength` for springs, a penalty spring only for a kept rotation about an
  axis skewed to the global axes), for every beam-column type. The joint's
  reaction includes the force that crosses the release.
- **End (length) offsets with a rigid-zone factor and cardinal-point insertion**
  (Assign → Frame → End (Length) Offsets… / Insertion Point…), as
  `geomTransf -jntOffset`. Loads on a rigid zone go to the joint, force
  diagrams are drawn along the flexible length, and a release at an offset end
  acts at the face through a `rigidLink` (the case then runs with the
  Transformation handler). A 3D Corotational transformation with offsets is
  refused: OpenSees 3.8 ignores them there.
- **Property modifiers** (Assign → Frame → Property Modifiers…) on A, As2, As3,
  J, I22, I33, mass and weight of members with an elastic section.
- **Trapezoidal and partial-span distributed loads** (Assign → Frame →
  Trapezoidal Load…), meshed, replicated and handed over with their member.
- Projects that use none of these save byte-identical to before.

## [0.0.9] — 2026-10-10

The modelling release: loads inside a member, the weight of the structure as a
load case from the first click, a truss in three pages, and a Select menu to
work on what was built.

### Added

- **Point loads inside frame elements** (Assign → Frame → Point Load…). A
  concentrated force (Px, Py, Pz in the element's local axes) at a distance from
  end i, given as a fraction of the length or as an absolute length, emitted as
  `eleLoad -beamPoint`. Only beam-column elements take it; trusses and other
  elements in the selection are skipped. The load is drawn on the canvas, is
  copied by Replicate, follows the piece it falls on when a member is meshed, and
  is handed over (measured from the right end) when a repeated member is
  removed. A pattern without point loads saves byte-identical to before.
- **Self weight and a DEAD case in every new model.** A section can carry a
  unit weight γ (force per volume; Section Library), and a Plain pattern a
  self-weight multiplier (Define → Add Plain Load Pattern): the pattern then
  loads every frame with γ·A per unit length, downward (-Z in 3D, -Y in 2D),
  split over the member's local axes. File → New (3D frame, 2D frame and 2D
  truss) starts with a `DEAD` time series, pattern and linear static case, and
  the default section is steel (γ = 77 kN/m³), so a frame drawn on a fresh model
  has a gravity result straight away. A plate section (shell) has a unit weight
  too: each ShellMITC4 takes γ·h per unit area as consistent nodal forces,
  integrated over the real quadrilateral (a rectangle gives a quarter to each
  corner). Fiber and aggregated sections, BeamWithHinges and trusses carry no
  self weight yet. Sections without a unit weight and patterns without a self
  weight save byte-identical.
- **Truss wizard** (Define → Create Truss…). A simply supported plane truss —
  Pratt, Howe, Warren or Warren with verticals — with parallel chords, a
  pitched top chord or closed at the supports (triangular), from the span, the
  number of panels and the depth; one material and an area for the chords and
  one for the web (a default steel is created when the project has none), in
  any plane, pinned at the left and on a roller at the right, as one undo step.
  In a frame model the rotations of the truss nodes are restrained.
- **Select menu.** Invert Selection (Ctrl+I), Get Previous Selection (Ctrl+P),
  all joints or all elements, by element type, by section, by material (also
  through the fibres of a section), by load pattern, supported joints, joints
  with mass, elements with self weight, the joints of the selected elements and
  the elements between the selected joints. Every query adds to the current
  selection.

### Fixed

- **Element loads on force-based frames lagged one step in a static case.** A
  `forceBeamColumn` or `beamWithHinges` only takes a uniform or point element
  load into its resisting force after the solve, so the first solve of a step
  moved nothing: the default Linear case stopped there, and Newton (or Modified
  / Krylov Newton) with NormDispIncr or EnergyIncr took the zero increment as
  convergence. Both reported the fixed-end reactions (8.42 / 1.58 instead of
  7.5 / 2.5 for a point load at a quarter span) and no end rotation. Such a step
  is now followed by a second solve at the same load with the case's own
  algorithm and test, which gives the converged answer (for Linear and elastic
  sections the exact one, with no tolerance involved). RelativeNormDispIncr
  cannot converge there past the first step and is refused with the reason.
  Cases without element loads on those elements, and Newton with NormUnbalance,
  run as before; no file changes.
- **An empty click on a grid placed a node wherever the pointer happened to
  be** (for example at (-0.0074, 1.9923)). With a visible grid, a click that
  hits no node and no intersection now lands on the nearest grid crossing, in
  the grid's own frame and on the working plane, and the hover preview follows
  the same rule. A project with no grid still places the point where the ray
  meets the plane.

## [0.0.8] — 2026-10-10

The release that makes the drawing tools work on a model that already has
members, and on a Wayland desktop at all.

### Fixed

- **Draw Node / Draw Frame did nothing on a project that already held a frame.**
  Every click near a column or a rafter hit the *member*: the canvas reported an
  element pick, the tools' base handler ignores that signal, and the click
  vanished — no node, no element, and no message, because the handler that would
  have spoken belongs to empty clicks. On a blank model it worked, which is why
  it read as a regression against 0.0.1/0.0.2: there was nothing to hit then. A
  member is now a pick target only for the select tool, while nodes stay
  pickable so an existing node is still reused as an endpoint.
- **Wayland sessions never delivered a mouse event to the 3D canvas.** The canvas
  is a VTK render widget — a native child window — and a native Wayland
  compositor does not route pointer events into it: no orbit, no selection and no
  drawing, with nothing in the log because the event never arrived. The
  application now asks for XWayland (`QT_QPA_PLATFORM=xcb`) when the session
  offers Wayland *and* an X server, which every Wayland desktop ships. An
  explicit `QT_QPA_PLATFORM` still wins.
- **Arming a draw tool threw the view to top.** Draw Node, Draw Frame and Draw
  Truss each called `canvas.view_xy()` on activation, so the camera jumped as
  soon as the tool was picked and the click that followed landed somewhere the
  user had not been looking. They no longer touch the camera; clicks are
  resolved in screen space, so they work in plan, elevation and isometric alike.
- **A click that drifted a few pixels was discarded as a camera drag.** The bound
  was 3 px, so a trackpad, an unsteady hand or a remote desktop lost the click
  silently. The decision now follows the *view*: a gesture is a click unless the
  camera actually turned (more than 3°) or panned, and an accepted click puts the
  camera back where it was so the drift leaves no trace.

### Added

- **The canvas explains itself.** A gesture taken as a drag while a tool is armed
  says so in the status bar ("that was a drag (the view moved), so nothing was
  placed"), a placed node says whether it snapped to the grid or landed on the
  working plane, and a click that cannot be resolved at all (the view ray
  parallel to the active level) is reported in the log instead of vanishing.
- A project without a grid no longer refuses to draw and no longer opens a modal:
  the tool arms, and its prompt says that clicks land on the working plane.
  Clicks near a grid intersection still snap to it.

## [0.0.7] — 2026-10-09

The release that paints what a shell is doing: a colour map of its deformations,
its internal forces and moments, and — for the membrane and bending tensors —
the principal values and the directions they act along.

### Added

- **Display → Show Shell Contours…**: pick a field and the shell faces are
  coloured with a legend. Deformations (`|u|`, `ux`, `uy`, `uz`) warp the mesh;
  membrane forces (`N11`, `N22`, `N12`), bending moments (`M11`, `M22`, `M12`),
  transverse shear (`V13`, `V23`, `V`), and the principals (`N1`, `N2`, `M1`,
  `M2`) are painted on the undeformed shape. A signed field gets a colour range
  symmetric about zero — a moment is read by its sign — and the legend names the
  field with its unit in the project's system (`N11 [kip/in]`).
- **Principal directions** as one segment per element, through its centroid and
  along its major principal axis, with a length proportional to the spread
  between the two principal values: where they are equal there is no direction
  and nothing is drawn. The principals come from Mohr's circle
  (`core/shell_results`), so they do not depend on the arbitrary local axes of
  the mesh — which is the point of contouring them rather than the components.
- **The section resultants now travel with the results.**
  `StaticResults.element_stresses` (and the pushover equivalent) records the
  eight resultants OpenSees reports per shell, averaged over its gauss points
  and in its own order (`N11, N22, N12, M11, M22, M12, V13, V23`, all per unit
  length); the result store writes and reads them, and a file written before the
  field existed still loads.
- A help page (`F1`) for the view: which fields exist, what the principals mean,
  and the limits — a frame model has nothing to paint, and the values are
  section resultants per unit length, not stresses.

### Fixed

- **A wrong belief about the solver, caught by the reference test.** An earlier
  probe concluded that a `Linear` static case reports no section resultants;
  what actually happens is that the response is only materialised when something
  queries the element state, and `ops.reactions()` — which the runner always
  calls before reading responses — does exactly that. A `Linear` case reports
  the same numbers as Newton, so no caveat belongs in the view. The finding, the
  correction and a test that pins it are in
  `reports/SHELL_CONTOURS_PLAN_2026-10-09.md`.
- Two mypy ratchet improvements while passing through: the runner's solver module
  is typed `Any` (it is duck-typed at runtime and a mock in the tests) and
  `MainWindow._post_dock` is typed `QDockWidget | None`, which between them took
  the budget from 367 to **237**.

### Verified

- **A plate strip with a tip moment**, the one bending case with no
  discretisation error in the moment: `M11` comes back as the applied moment per
  unit width element for element (500.0 N·m/m for 500 N·m/m), `V13` is zero, and
  the tip deflection is within 5 % of the cylindrical-bending value `M L² / 2D`
  (4.94e-5 m against 4.80e-5 m — the 3 % is the thick strip and the two-element
  span).
- **Uniform membrane tension** of 2000 N/m reads back as exactly 2000, with
  `N22 = 0` even at ν = 0.2, where the plate contracts freely.
- The principal maths against hand cases (uniaxial, compression, pure shear at
  ±45°, equibiaxial, the trace/determinant invariants, a tensor built from a
  known `(major, minor, 30°)`, and rotation-independence).

## [0.0.6] — 2026-10-09

The release that stops asking you to type numbers it could look up: a library of
typical construction materials, each row tied to the clause it comes from. It
also carries the two fixes the first full CI matrix on Windows turned up.

### Added

- **A library of typical construction materials** (Material Library → From
  library…): 23 named materials — specified concrete strengths from 17 MPa up,
  the reinforcing grades ACI permits (280, 420, 550 and ASTM A706's 690), the
  structural steels AISC tabulates (A992, A36, A572 Gr. 50, A500 Gr. B, plus a
  plain elastic steel) and masonry at its usual specified strengths (clay and
  concrete block, with `Em` = 700 f'm and 900 f'm). Each row names the clause
  its numbers come from, and the picker shows the published value beside the one
  that will be inserted, converted to the project's units — including a mass
  density, whose unit is the coherent `force·s²/length` of the project's system.
  The table is generated by `tools/build_typical_materials.py` from its
  published inputs, so no derived number is typed by hand; a drift check
  regenerates it, and the tests verify every value against its code equation
  (ACI's two `Ec` expressions, which agree at 2320 kg/m³), the exact
  psi/ksi/lb·ft³ conversions, and — through the real solver — the
  Kent-Scott-Park parabola of the library's concrete (0.585786 mm against a
  linear-`E0` 0.500000 mm) and the Menegotto-Pinto curve of its A992 steel
  (10.344830 mm against an elastic line of 1.896552 mm).

### Fixed

- **The exported OpenSees script could not be written on Windows.** The banner
  above the analysis block was ruled with U+2500 BOX DRAWINGS LIGHT HORIZONTAL,
  which cp1252 — the default encoding of `Path.write_text` there — has no byte
  for, so a tool or test that wrote the script with the platform default raised
  `UnicodeEncodeError`. The exporter emits ASCII now, the writer is explicit
  about UTF-8, and a regression test asserts the script stays ASCII. The
  application itself always wrote UTF-8, so no shipped model was affected.

## [0.0.5] — 2026-10-09

The release that works on the model rather than on the input file: a portal
frame wizard that writes its own grid, duplicate detection and repair, a DXF
import for bar layouts, contextual help on F1, a response spectrum built by hand
or from ASCE/SEI 7-16, automatic meshing of members and shells — and display
units that finally convert what they show, in every open view, without a re-run.

### Added

- **A portal frame wizard** (Define → Create Portal Frame): the geometry of a
  2D plane frame from bays and bay width, eave height, a roof of one slope, two
  slopes or none, a section per member group and fixed or pinned bases, in the
  XY, XZ or YZ plane and at a chosen origin. The roof is a line and the column
  tops sit on it, so an interior column is as tall as the roof above its base;
  a gable whose ridge falls mid-bay gets a crown node and a split rafter. The
  whole frame — including the default section, when the project has none — is
  one undoable step, and it arrives selected because the next thing most users
  do is copy it. The geometry is pure `core.frames`, so the wizard, the log line
  and the tests read the same specification.

### Added

- **A duplicate checker and repair** (Edit → Check Model for Duplicates):
  coincident nodes and elements that describe the same member twice, reported
  before anything is touched. The tolerance is one part per million of the
  model's extent, so the same numbers work in metres and in millimetres, and
  the deliberate coincidences — the two nodes of a zero-length element or a
  bearing, and nodes tied by an `equalDOF` constraint — are listed *with the
  reason* and left alone rather than merged, which would quietly delete every
  isolator in the model. Elements are compared by their whole definition, so
  two members over the same nodes with different sections are reported as
  parallel (information) instead of being removed as duplicates.
  The repair is one undoable step: restraints are combined (a support is never
  released by accident), masses that agree are kept once and masses that differ
  are added, and element nodes, `equalDOF` constraints, nodal loads and
  imposed-support lists follow the node that stays. Loads that were copies are
  dropped rather than doubled, an element whose ends merge into one node is
  removed for having no length left, and the element duplicates are recomputed
  *after* the node merge — merging two nodes can turn two members into the same
  member, which a report computed beforehand cannot see. Verified on a real
  solve: a cantilever copied whole shows the *same* tip deflection (the copy
  doubles stiffness and load together) while its supports carry 2000 N instead
  of the 1000 N the structure is meant to; after the repair both match
  `P L³/3EI` and `P`.

### Added

- **An X / Y / Z reference at the origin.** Small red, green and blue arrows
  with their labels, drawn as scene geometry at (0, 0, 0) rather than as a
  corner widget, because the question they answer — which way does +Y run in
  this model — is about the model, and the answer belongs next to the elements
  being looked at. Their length is 8 % of the model's extent, so they stay small
  next to a 100 m frame and visible next to a 100 mm one (an empty project falls
  back to its grid, and a completely empty one to a unit length), and they are
  not pickable: a reference is not part of the structure.

- **Importing a bar layout from a DXF drawing** (File → Import → DXF Drawing,
  `services/dxf_import.py`). `LINE`, `LWPOLYLINE` and `POLYLINE` entities become
  beam-column elements; everything else in the file — circles, text, hatches,
  blocks — is counted and reported, so a drawing that imports four members where
  the user expected two hundred says so instead of looking like a success.
  The dialog makes the three decisions the file cannot make visible before
  anything enters the model: **which layers** are structure (ticked in a list),
  **what a drawing unit is worth** (`$INSUNITS` is turned into a factor to the
  project's own unit, and a unitless file gets factor 1 with a note saying
  nothing was converted), and **which plane** the two-dimensional drawing is
  read as (plan, front or side elevation, or `3D` to keep the file's own axes),
  plus the level it sits at and the origin it starts from. Curved polyline
  segments are imported as straight chords and reported as such. Endpoints that
  land within a tolerance of each other become one node — drawings repeat
  coordinates instead of sharing vertices, and the model must not — with the
  tolerance scaled to the drawing and the number of merges shown. Holes are left
  to the user: everything arrives free, because a drawing cannot say what is
  fixed. The whole import, including the default section when the project has
  none, is one undo step.

- **Contextual help, on F1** (`core/help.py`, `views/help_window.py`). The
  manual ships with the application: **82 topics** in eleven groups, one per menu
  action plus the mechanics behind them. F1 opens it on whatever is on screen —
  the item under the cursor in a menu that is open, the dialog on top (the wizard
  and the DXF import declare their own page), or the contents page otherwise —
  and the topic tree, a filter and cross-reference links move between pages.
  The content is written for the questions that come up while modelling: how the
  command is used, what each parameter means, and the physics where it applies
  (what the roof slope changes and what it does not, why a copy doubles the
  reaction and not the deflection, when a CQC combination matters, what a merge
  tolerance merges). The action→topic table and the topics are tested: a menu
  action without help, a page nothing links to, or a cross-reference to a page
  that does not exist all fail the suite.

### Changed

- **F1 is the help**, so Tools → Draw Node moves to **F4** (F2 and F3 keep Draw
  Frame and Draw Truss). The help key is handled by an application event filter
  rather than a shortcut, because the interesting case — a menu is open and the
  popup owns the keyboard — is one only a filter sees.

- **A response spectrum defined by the user or by ASCE/SEI 7-16.** The Ground
  Motions dialog already built a TBDY 2018 target and read a user table; it now
  also builds the ASCE 7-16 design spectrum, from the mapped `Ss` and `S1` with a
  site class (Tables 11.4-1 and 11.4-2, straight-line interpolation as the tables
  require) or from `SDS`, `SD1` and `TL` directly, and a single button turns
  whatever the form describes into the **tabulated curve a response-spectrum case
  reads** (`target_to_case_spectrum`: sampled at the code's own corner periods so
  the plateau and both decay branches survive, and g converted to the project's
  acceleration unit — a user table is copied point for point, because resampling
  a table somebody typed changes the numbers they meant).
  Two rules of the standard are enforced rather than assumed: **Site Class F**
  (and class E beyond `Ss = 0.75` or `S1 = 0.1`) is a site-specific study
  (§11.4.8) and is refused by name, and where class **D is assumed** because the
  soil is unknown, §11.4.3's `Fa >= 1.2` floor is applied by an explicit
  checkbox. Both tables, the equations and the four branches are pinned by tests,
  and every value was checked against the standard's own text before being
  committed.

- **Meshing** (Edit → Mesh, `core/mesh.py`). Three operations a structural
  modeller expects to be automatic:
  - **members** longer than a target size are split into equal pieces that
    inherit the section, the material and the element's own fields, and whose
    distributed loads follow them (a bar cut in three carries the same `q` on each
    third, not a third of it);
  - **shells** larger than the target are subdivided `m x n` by bilinear
    interpolation in their own natural coordinates, so a general quadrilateral
    meshes without leaving its own edges, the winding a shell's normal depends on
    is preserved, the corners are the nodes that were already there, and two
    meshed shells share their common edge because every new node goes through one
    shared node table;
  - **the joins**: a bar is split at every node lying on it (a column whose top
    lands mid-span of a beam, a frame drawn across a slab edge) and at its
    crossings with other bars, so a crossing becomes a shared node instead of two
    members passing by. A new node created on a shell's *supported edge* inherits
    the DOFs both of that edge's corners have restrained — meshing a slab must not
    quietly unsupport the middle of its edge — while interior mesh nodes and
    crossing nodes stay free, because a crossing is not a support.
  The dialog takes the target size, the scope (selection or the whole model) and
  which of the four operations to run, and shows what the mesh will add and
  replace before it is applied. One command applies the plan in one undo step.
  Verified against closed forms rather than against itself: splitting a
  cantilever into eight pieces leaves its tip deflection unchanged to 1e-9, and a
  uniformly loaded beam split into sixteen keeps its mid-span deflection; meshing
  a 2x2 slab into 4x4 and rebuilding the pressure loads reproduces the
  hand-built 4x4 model to 1e-6 (and the 0.2169 mm of the plate convergence table).

### Fixed

- **The failure report of a run crashed the application when the report had
  already been closed.** The box is created with `WA_DeleteOnClose`, so once the
  user dismisses it Qt has destroyed the C++ object while the window still held
  the Python wrapper; the `finally:` of `Run Analysis` then asked a deleted
  object for its parent and raised inside a Qt slot. The reference is now
  validity-checked before it is touched and dropped as soon as the box
  finishes.
- **An unhandled error in the interface is now reported instead of only
  printed.** `sys.excepthook` puts the traceback in the Console dock, points the
  status bar at it and opens a non-modal dialog saying the model and any running
  analysis are unaffected, so a failure in a slot is visible and the work can be
  saved. The full traceback still goes to stderr, and the analysis child keeps
  the default hook: its JSON protocol and exit codes are what the parent parses.
- **Replicate copied the geometry but not the loads**, so a copied loaded bay
  came back empty: the nodes and elements were new, and nothing re-created the
  nodal and element loads that pointed at the old ids. The copy now carries
  them, and its undo removes exactly the loads it added (by identity, since two
  loads on one node can compare equal). Masses and restraints were already
  copied — they are node fields. Ground-motion and imposed-support patterns are
  deliberately left alone: copying a frame should not multiply a base motion.

### Changed

- **File → New 2D Frame now opens the portal frame wizard and leaves the grid
  the wizard used** (and carries the ellipsis a dialog-opening action should:
  `New 2D Frame…`). A 2D frame project on its own is an empty canvas, and the
  only plane it can build in is the wizard's XY, so the wizard is what turns the
  menu entry into a frame. `core.frames.frame_grid` then writes a grid with a
  line per column position (including the crown line when the ridge falls
  mid-bay), a line per distinct roof level and one on the plane, labelled the
  way every other grid in the application is (`X1`, `X2`…) and placed at the
  origin the user typed. Frame and grid are one undo step, and for a 2D project
  the view switches to the plane so the frame comes up face on with its heights
  in the level list. Define → Create Portal Frame is deliberately unchanged: it
  builds a frame into the project that is already open and touches nothing else.
  Cancelling the wizard still leaves the empty project, which is the right start
  for drawing by hand.

- **Set Display Units now converts the results instead of only relabelling
  them**, and every open view follows the change without a re-run. A project
  carries two systems: `meta.units`, the units its values were typed in, and
  `meta.display_units`, the units results are *shown* in (`null` — the default,
  and what every file written before the field means — is the model's own). The
  model is never rewritten, so changing what you look at can no longer
  re-interpret what you typed. Force diagrams read their colour bar and their end
  labels in the new system, with the unit in the colour-bar title, while the
  drawn ribbon keeps its size — the scale is a geometric multiplier on the model
  values, and converting it too would resize the diagram on every unit change.
  Result tables (displacements, reactions, element forces, pushover curve, node
  histories, response-spectrum peaks), the pushover, time-history, hysteresis and
  response-spectrum plots and the deformed shape's peak displacement all convert
  value and label from one converter, so the two cannot disagree. Rotations stay
  in rad and time in s; curvature, being the inverse of a length, converts the
  other way. Factors come from exact definitions (1 in = 25.4 mm,
  1 lbf = 4.4482216152605 N): 10 000 N·m reads as 88.51 kip·in, 6 mm as
  0.2362 in.

## [0.0.4] — 2026-10-06

The AISC v16 shape library and the shell element — and the crash that running
them turned up, where opening a force diagram over a model with shells closed
the application. It is also the first release whose layering import-linter
enforces, and the first whose archives ship with checksums.

### Added

- **An OpenSees coverage review** (`reports/OPENSEES_COVERAGE_2026-10-04.md`):
  what the application emits, measured against the installed build's 237
  commands (42 used), and what is missing, prioritised — rigid diaphragms and
  links, static imposed displacement, `twoNodeLink` with a rate-dependent
  damper, section-level output, convergence diagnostics, wrapper materials.
- **A bridge from the gidopensees catalog to the runtime**: `CatalogMaterial`
  puts one of the catalog's 58 materials into a project, `core/quantities.py`
  reads the numbers out of the schema's unit-carrying defaults, and the
  material emitters are now one registry shared by the analysis runner and the
  Material Tester instead of two copies of the same commands (which is how
  `HystereticSM` became testable in the tester). One type is wired —
  `Elastic`, verified against the solver — and the rest fail loudly, with the
  measurements that kept them out recorded in `services/catalog_emitters.py`.
- **Script export** (File → Export): the model, and optionally one analysis
  case with its setup and step protocol. The script is generated by running
  the real runner against a recorder, so it is the command sequence the solver
  itself receives rather than a parallel implementation;
  `tests/integration/test_script_parity.py` runs the exported script against
  real OpenSees and compares displacements and eigenvalues with the
  application's.
- **Layering enforced in CI** with import-linter (`[tool.importlinter]`):
  `views > commands > viewmodels > services > core`, plus "core imports no Qt
  and no OpenSeesPy", "services import no Qt except `services/qt_workers.py`"
  and "nobody outside `services/` imports OpenSeesPy directly".
- **Signing and notarization wired** into the bundle workflow, skipped unless
  the signing secrets exist, plus `SHA256SUMS.txt` for every release archive.
- `packaging/build.py --zip-only`, which is what makes signing possible at
  all: the bundle has to be signed before it is compressed.
- **An AISC v16 shape library** (`data/aisc_v16.csv`, `core/aisc.py`): 1,660
  shapes across 13 families, selected by name in Define → Section Library →
  "Add from AISC…" as an elastic or a fiber section. The values are the AISC
  *Steel Construction Manual* 16th ed. US-customary numbers taken from
  `steelpy` (Apache-2.0, vendored licence and regeneration command in
  `data/README.md`), and they were checked against `aiscpy` (GPL-3.0, 13th
  ed.) before being committed: 303/303 W, M, S and HP shapes agree on `Ix`
  within 1%. Nothing is converted silently — the dialog shows the published
  value next to the converted one, and E/G remain the material's choice.
- **`ShellMITC4` shell elements** — walls and slabs. OpenSees wants a plate
  *section* for a shell, not an nDMaterial, so `ElasticMembranePlateSection`
  (E, ν, h, ρ) joins the section union and the runner emits
  `section ElasticMembranePlateSection` before the elements.
  Define → Create Shell from 4 Nodes builds one from the selection and derives
  the counter-clockwise winding from the coordinates, because a click
  selection carries no order: a shell built from a scrambled list is inverted
  or twisted. Faces (shells *and* the quads that had never been drawn) now
  render as filled surfaces with the same picking, selection and deformed-shape
  behaviour as the line elements.

### Fixed

- **Opening a force diagram on a model with shells closed the application.**
  OpenSees returns 24 force components for a `ShellMITC4` where a beam returns
  12; the diagram read them through the beam index map and the renderer then
  unpacked the shell's four nodes into `n_i, n_j` inside a Qt slot, so the
  exception unwound the event loop and the process died with no dialog. Faces
  (shells and quads) are now skipped where the diagram is built *and* where it
  is drawn, and a model with no line results says so in the log instead of
  showing nothing. Found by running the application, not by the test suite;
  `tests/gui/test_force_diagram_shell.py` reproduces the click.
- The Material Tester had its own copy of every `uniaxialMaterial` command.
  It now shares the runner's emitters, so a material cannot behave one way in
  the tester and another way in an analysis.
- Quad and shell elements were never rendered: `QuadElement` was in the model
  but the canvas only drew line elements, so a mesh of quads looked like an
  empty model. Both now build a face polydata.

### Changed

- `docs/gap-analysis-gidopensees.md` re-reviewed at 0.0.3: the ground-motion
  record library row moves to ✅; every other ❌ row was re-verified against
  the code with the generated catalog excluded.

## [0.0.3] — 2026-10-04

The first release built entirely by CI: the 0.0.2 archives were correct only
after being repaired by hand, because of the naming bug below.

### Fixed

- **The macOS archive was named `OpenSeesStudio-linux.zip`** and replaced the
  Linux asset on the release, so what shipped as Linux was a Mach-O bundle no
  Linux machine could run. The name now comes from `sys.platform` (`os.name`
  is `"posix"` on both Linux and macOS), pinned by
  `tests/unit/test_packaging_build.py`.
- **One publisher instead of three**: each platform job attached its own
  archive to the same release, which races and silently overwrites on a name
  collision. A `publish` job now collects the artifacts and writes the
  release once.
- The redundant `verify-source` job (one unit test file, missing `libEGL` on
  Ubuntu) is gone; the main CI `test` job already covers it.

### Added

- **mypy ratchet** (`tools/typecheck.py`, `tools/mypy-budget.txt`): CI fails
  when the number of type errors grows above the recorded budget.
- **Codegen drift test**: the committed catalog is compared byte for byte
  against a fresh codegen run, so a hand edit or a stale regeneration fails.
- Coverage floor (75%, today 76%) and a coverage artifact on the Ubuntu job.
- Python 3.13 and 3.14 in the Linux test matrix.
- `.github/dependabot.yml` (pip and GitHub Actions; the OpenSees wheels are
  ignored because they are ABI-bound to the interpreter).

### Changed

- `-m "not slow"` removed from CI: nothing carried the marker. The CLI parity
  module is now marked `slow` for local runs.
- ADR-0001 moves to Accepted, with its units carve-out recorded.
- README "What works today" lists what actually shipped.

## [0.0.2] — 2026-10-04

The first release with a desktop bundle: download, unpack, run — no Python,
Qt, VTK or OpenSees to install. Built by
`.github/workflows/desktop.yml` for Linux, Windows and macOS.

### Added

- **Packaging for end users** (`packaging/`): a PyInstaller spec and a build
  script that produces `dist/OpenSeesStudio`, plus a smoke test that solves a
  bundled example through the frozen executable and starts the GUI before an
  artifact is published.
- **Frozen-bundle analysis child** (`child_cli.py`): a bundle has no
  `python -m`, so the executable re-enters itself as the analysis CLI. Both
  spawn sites use it; on Windows the child is created without a console
  window.
- **mypy ratchet** (`tools/typecheck.py`, `tools/mypy-budget.txt`): CI now
  fails when the number of type errors grows above the recorded budget.
- **Codegen drift test**: the committed catalog is compared byte for byte
  against a fresh codegen run, so a hand edit or a stale regeneration fails
  CI.
- Coverage floor (75%) and a coverage artifact on the Ubuntu job; Python
  3.13 and 3.14 in the Linux test matrix.
- `CHANGELOG.md`, `.github/dependabot.yml` (pip and GitHub Actions).

### Fixed

- **Not losing unsaved work**: closing, `File → New` and `File → Open` now
  confirm before discarding a modified project. Only a user-initiated close
  asks; a programmatic close during shutdown does not.
- **Draw tools on an empty project**: arming Draw Node / Frame / Truss with
  no grid defined now offers to define one instead of doing nothing.
- **Material Library crash**: a material with no registered form
  (`Hysteretic`, `HystereticSM`) showed a `KeyError`; it now gets a read-only
  placeholder, as the section forms already did.
- **Atomic saves**: `.osmodel` is written through a temporary file and a
  rename, so a failure mid-write no longer truncates the previous file.
- **Future schema refused**: a project written by a newer build is rejected
  with a clear message instead of being loaded and rewritten one version
  down.
- The About box said MIT; the licence is AGPL-3.0.
- The Run dialog is destroyed when it closes, instead of staying alive and
  appended to on every later run.
- Throwaway results directories of finished analyses are removed; transient
  results keep theirs.

### Changed

- The version lives in one place (`src/opensees_studio/__init__.py`);
  `pyproject.toml` reads it with `[tool.hatch.version]`.
- `.github/workflows/ci.yml.disabled`, a stale duplicate of `ci.yml`, is gone.
- `CONTRIBUTING.md` installs `.[gui,dev]`; `[dev]` alone has no Qt.
