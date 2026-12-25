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
| `steel_frame_design.osmodel` | 9 | 10 | Static × 3, combinations × 3 | Design → Steel Frame Check (AISC 360) on W shapes from the Section Library, member overrides (Lb = 2 m on the beams), storeys for the drift check; walked through in [Tutorial 1](../docs/tutorials/01-steel-frame-design.md) |
| `coupled_shell_wall.osmodel` | 495 | 420 | Static × 3, Modal, Response spectrum (CQC), combinations × 8 | A five-storey concrete wall of shells with a door per storey, its shells labelled as piers P1 and P2 and spandrel S1 (Assign → Area → Pier and Spandrel Labels): the Piers and spandrels results tab gives the axial force, shear and moment of each one in every storey, and Design → Concrete Walls checks them as special walls (ACI 318-19 18.10) |
| `seaoc_v3_e1_wall.osmodel` | 9 | 8 | Static × 3, combinations × 4 | SEAOC 2012 IBC SSDM Vol. 3 Design Example 1, an eight-storey special reinforced concrete wall as a stack of frame members with the forces of the manual, and the wall (end bars, curtains, ties) saved for the special wall check (ACI 318-19 18.10); the comparison is in [docs/validation/seaoc.md](../docs/validation/seaoc.md) |
| `seaoc_v3_e2_coupled_wall.osmodel` | 52 | 58 | Static × 1 | SEAOC 2012 IBC SSDM Vol. 3 Design Example 2, a six-storey wall of three piers joined by nine diagonally reinforced coupling beams as a wide-column frame (cracked stiffness, floors tying the piers), the lateral forces of the manual and the coupling beams saved for the coupling beam check (ACI 318-19 18.10.7); the comparison is in [docs/validation/seaoc.md](../docs/validation/seaoc.md) |
| `seaoc_v4_e1_smf.osmodel`, `seaoc_v4_e1_smf_line1.osmodel` | 188 / 28 | 216 / 42 | Static × 10 / 3, Modal, combinations × 17 / 5 | SEAOC 2012 IBC SSDM Vol. 4 Design Example 1, a six-storey steel SMF with RBS connections, rebuilt to compare the manual's numbers with the program's (each script lists the data it takes from the manual, with page numbers, and what it assumes; the comparison is in [docs/validation/seaoc.md](../docs/validation/seaoc.md)) |
| `seaoc_v4_e2_scbf.osmodel` | 33 | 67 | Static, combination × 1 | SEAOC 2012 IBC SSDM Vol. 4 Design Example 2, the six-storey special concentrically braced frame (two-storey X braces of round HSS) on line 1 of the same building, in 2D with the manual's frame forces; the comparison is in [docs/validation/seaoc.md](../docs/validation/seaoc.md) |
| `seaoc_v4_e3_brbf.osmodel` | 132 | 240 | Static × 4, Modal | SEAOC 2012 IBC SSDM Vol. 4 Design Example 3, the same building with buckling-restrained braced frames in 3D (BRBs as trusses of area Keff Asc), to compare storey displacements, brace forces and periods; the comparison is in [docs/validation/seaoc.md](../docs/validation/seaoc.md) |
| `seaoc_v4_e4_spsw.osmodel` | 134 | 193 | Static, Modal | SEAOC 2012 IBC SSDM Vol. 4 Design Example 4, special plate shear wall 5D as a 2D tension-strip model (ten 45° strips per panel), to compare the storey deflections and the period; the comparison is in [docs/validation/seaoc.md](../docs/validation/seaoc.md) |
| `seaoc_v4_e8_smf_base.osmodel`, `seaoc_v4_e9_brbf_base.osmodel` | 2 / 2 | 1 / 1 | Static × 2 | SEAOC 2012 IBC SSDM Vol. 4 Design Examples 8 and 9, a column with the SMF or the BRBF base plate saved in Design → Base Plates, with cases whose reactions are the manual's demands; the comparison is in [docs/validation/seaoc.md](../docs/validation/seaoc.md) |
| `seaoc_v5_e1_lrb.osmodel`, `seaoc_v5_e1_fp.osmodel`, `seaoc_v5_e1_effective.osmodel` | 65 | 32 | Static × 2 (cycles) / Static × 3 (weight, cycles) / Static, Modal, Response spectrum | SEAOC 2012 IBC SSDM Vol. 5 Design Example 1, the isolation system of a seismically isolated building: 32 lead-rubber and plain rubber bearings, or 32 friction pendulum bearings (equal-area bilinear model), under a rigid floor driven through displacement cycles (imposed displacement on a `Path` series) to compare the loops' effective stiffness and energy with the manual's; and the same lead-rubber system with each bearing's effective stiffness for the code-minimum period, displacement DD and torsion. The comparison is in [docs/validation/seaoc.md](../docs/validation/seaoc.md) |
| `seaoc_v5_e2_smf_dampers.osmodel` | 146 | 252 | Static × 8, Modal, Response spectrum × 2, Transient × 2 (free vibration) | SEAOC 2012 IBC SSDM Vol. 5 Design Example 2, a six-storey steel SMF with linear fluid viscous dampers (trusses with a `Viscous` material): ELF, P-Delta deflections and periods, mode shape, the damped design spectrum, and the dampers' damping ratio from a free vibration; the comparison is in [docs/validation/seaoc.md](../docs/validation/seaoc.md) |
| `seaoc_v3_e3_rc_smf.osmodel` | 48 | 82 | Static × 3, combinations × 4 | SEAOC 2012 IBC SSDM Vol. 3 Design Example 3, the seven-storey reinforced concrete special moment frame on line A in 2D (cracked 0.70 / 0.35 Ig, grade beams), with the example's joint and member numbers, rebuilt to compare its displacements and member forces with the manual's ([docs/validation/seaoc.md](../docs/validation/seaoc.md)) |
| `seaoc_v3_e6_diaphragm.osmodel` | 552 | 492 | Static × 1 | SEAOC 2012 IBC SSDM Vol. 3 Design Example 6: the third-floor slab of a concrete wall building with a 48 × 21.8 ft opening, as shells on rigid wall lines under the manual's diaphragm load, with section cuts through the chord strips |
| `warehouse_gable.osmodel` | 138 | 261 | Static × 2, combinations × 3 | What Define → Create Warehouse builds: a 20 × 30 m gable warehouse of six pinned-base portal frames, purlins and girts at 1.5 m, X bracing in the end bays, groups per kind of member, the RNC-07 light-roof loads on the purlins and the unbraced lengths for the Steel Frame Check (every second purlin has a stabilising angle; the cold-formed purlins and girts, checked by AISI S100-16, have the sheeting screwed to their outer flange and the purlins a line of sag rods at mid-bay) |
| `warehouse_wind.osmodel` | 239 | 454 | Static × 6, combinations × 11 | The Warehouse Wizard's wind page and end walls: a 24 × 36 m gable warehouse with end wall columns and their girts, stabilising angles on every second purlin and girt, and the four RNC-07 Título IV wind cases (zone 2, Group B, terrain R2) as pressures on the purlins, the girts and the end rafters, combined by RNC-07 Art. 15 with each wind in its own sign |
| `warehouse_truss.osmodel` | 440 | 1067 | Static × 6, combinations × 11 | The Warehouse Wizard with roof trusses: a 30 × 36 m gable warehouse of seven frames, each a Pratt truss (HSS chords, 1 m deep at the columns and 3.25 m at the ridge, a panel point under every purlin) on two pinned-base columns; bottom chord ties at the columns, the ridge and every fourth panel point with sway bracing in the braced bays, end wall columns that are the verticals of the end trusses, and the RNC-07 wind cases. Every case uses the sparse solver UmfPack |
| `warehouse_seismic.osmodel` | 158 | 301 | Static × 8, combinations × 31 | The Warehouse Wizard's earthquake page: an 18 × 30 m gable warehouse in Managua with the static NSCM 8.2.1 cases `EQ X` and `EQ Y` (a0 = 0.36667 g, site class C, risk category II, Ro = 2: c = 0.572 of the steel, the roof dead load and 0.3 of the roof live load, shared between the joints by weight and height), the four RNC-07 wind cases of zone 1, and the NSCM LRFD combinations with the earthquake both ways and the 100 % + 30 % rule |
| `warehouse_ash.osmodel` | 138 | 261 | Static × 3, combinations × 4 | The Warehouse Wizard's ash and snow page: a 20 × 30 m gable warehouse in Masaya with the volcanic ash load of NSCM 7.3 and RNC-07 Art. 14 (20 kg/m² of wet ash on the plan of the roof) in the case `ASH`, on the purlins, and the NSCM LRFD combinations, where the ash is a load of its own (CCV) |
| `warehouse_eurocode.osmodel` | 168 | 319 | Static × 17, combinations × 286 | The Warehouse Wizard with the design code EN 1990: a 20 × 30 m gable warehouse at 1 in 5 with the roof imposed load of EN 1991-1-1 (category H), the wind of EN 1991-1-4 (26 m/s, terrain II: wall zones A to E and roof zones F to J, four cases across the ridge and two along it per direction), the snow of EN 1991-1-3 (balanced and the two drifted arrangements) and the EN 1990 combinations, with the favourable permanent action for the uplift |
| `sign_billboard.osmodel` | 23 | 34 | Static × 7, combinations × 14 | What `core.signs.plan_sign` (the planner behind Define → Create Sign) makes of a few numbers: an 8 × 4 m billboard 5 m above the ground on two fixed Pipe 8 STD posts, three rails through the posts and studs pinned to them, 0.25 kPa of panel on the rails, and the ASCE 7-22 Chapter 29 wind (V = 50 m/s, exposure C: Cases A and C of Figure 29.3-1, each along +Y and -Y, the posts as round chimneys) with the ASCE 7-16 LRFD combinations |
| `stair_u.osmodel` | 52 | 72 | Static × 2, combinations × 3 | What `core.stairs.plan_stair` (the planner behind Define → Create Stair) makes of a few numbers: a U steel stair of 20 risers (3.4 m floor to floor, 0.28 m treads) in two flights 1.2 m wide, C10x15.3 stringers with a C4x5.4 tread at every step, a 1.3 m landing on four pinned HSS posts, 0.5 kPa of grating and the ASCE 7-22 Table 4.3-1 stair live load (4.79 kPa) on the plan, with the ASCE 7-16 LRFD combinations |
| `tower_lattice_30m.osmodel` | 63 | 153 | Static × 7, combinations × 11 | What `core.towers.plan_tower` (the planner behind Define → Create Telecom Tower) makes of a few numbers: a 30 m triangular self-supporting tower (4.5 m base, 1.5 m top from 24 m, ten X-braced panels of L4x4 legs and L2x2 bracing), six panel antennas at 29.5 m and feed lines, the TIA-222-H wind (45 m/s, exposure C) at 0°, 60° and 90° and the 60 mph service wind, with the TIA-222-H combinations |
| `monopole_30m.osmodel` | 23 | 22 | Static × 11, combinations × 8 | What `core.towers.monopole.plan_monopole` (the planner behind Define → Create Monopole) makes of a few numbers: a 30.9 m twelve-sided pole of three slip-jointed shafts (900 to 400 mm across flats), six panel antennas and feed lines, the TIA-222-H wind (45 m/s, exposure C) along +Y and +X and the service wind, every combination a Newton case with P-Delta |
| `guyed_mast_30m.osmodel` | 126 | 309 | Static × 16, combinations × 11 | What `core.towers.guyed.plan_guyed` (the planner behind Define → Create Guyed Mast) makes of a few numbers: a straight 30 m triangular lattice mast with guys at 15 m (EHS 3/8) and at the top (EHS 1/2) to three anchors 18 m away, pretensioned to 10 % of the breaking strength, tension only with the Ernst modulus, the TIA-222-H wind on the mast and the guys, every combination a Newton case |
| `elevated_tank_200m3.osmodel` | 19 | 54 | Static × 28, combinations × 18 | What `core.tanks.elevated.plan_elevated_tank` (the planner behind Define → Create Elevated Tank) makes of a few numbers: a 212 m³ steel water tank (7 m across, 5.5 m of water, 100 kN empty) on four battered Pipe12STD columns 20 m high, three panels with Pipe5STD struts and crossing tension-only rods of 1 in, the AWWA D100-21 wind (45 m/s, exposure C) and earthquake (Ss = 1.0, S1 = 0.4, site class D, risk category IV) from four directions, every ASD combination a Newton case |
| `concrete_tank_2cells.osmodel` | 422 | 432 | Static × 4, combinations × 16 | What `core.tanks.concrete.plan_concrete_tank` (the planner behind Define → Create Concrete Tank) makes of a few numbers: a 12 × 8 m reinforced concrete water tank of two cells, walls 4 m high with 3.5 m of water (336 m³), walls, partition and slabs as ShellMITC4 meshed at 1 m on a 20,000 kN/m³ spring bed, the water of each cell as its own case, and the ACI 350-20 9.2.1 combinations (tank full, empty and one cell full) with their service ones |
| `building_office.osmodel` | 67 | 120 | Static × 7, combinations × 68 | What `core.building.plan_building` (the generator behind Define → Create Building) makes of a few numbers: an 18 × 15 m concrete office building of three storeys in Managua (500 × 500 columns, 300 × 600 beams), a storey and a rigid diaphragm per floor with its retained node at the centre of mass, the slab and the NSCM office live load as two-way floor panels, the mass source D + 0.15 L, the NSCM 8.2.1 equivalent lateral force (a0 = 0.36667 g, site class C, Ro = 8, empirical period: Cs = 0.143) as `EQ X ±e` and `EQ Y ±e` with the 5 % accidental eccentricity, and the NSCM LRFD combinations with the 100 % + 30 % rule |
| `rnc07_ejemplo_iii.osmodel` | 49 | 84 | Static × 13, Modal, Response spectrum (SRSS) × 2, 149 combinations | The worked Examples III and IV of RNC-07 Anexo D (pp. 139-156): a four-storey concrete flat building in Managua (2 × 6 m by 2 × 5 m, 2.7 m storeys, C-1 55 × 55 columns, T-1 30 × 60 and T-2 25 × 60 beams), a rigid diaphragm per floor carrying the example's weights (131.57 t per floor, 101.95 t on the roof), the RNC-07 Art. 32 static forces (zone C, soil II, Q = 2, a0 = 0.31 g) without the period (`EQ X`, `EQ Y`) and reduced with it with ±0.1 b eccentricity (`EQ X T ±e`, `EQ Y T ±e`: 155.90 t, as on p. 148), and the modal spectral analysis on the RNC-07 reduced spectrum (base shear 128.1 t and 129.6 t against the code's 126.11 t and 127.46 t). The example gives no f'c: the frame takes 280 kg/cm² and the gross sections, as Concrete Section Wizard sections with bars (C-1 16 φ25, T-2 8 φ28, T-1 10 φ28, φ10 ties at 100 mm) that pass Design → Concrete Frame Check under the RNC-07 combinations (DEAD, LIVE and ROOF LIVE as floor panels with the example's 200 kg/m² on the floors and the roof, the period cases with both eccentricities, 100 % + 30 %, and the wind of Managua `WIND ±X`, `WIND ±Y`: zone 1, VR = 30 m/s, terrain R3, topography T3, closed building, 1.6 Pz), plus the elastic set of Art. 15 b (`ASD:`) for the soil; starting footings under every column on an assumed soil (qa = 2 kg/cm², Df = 1.5 m) that Design → Footings sizes from the results; `tests/unit` and `tests/integration/test_rnc07_ejemplo_iii.py` compare it with the code's tables |
| `nscm_ejemplo_iii.osmodel` | 49 | 84 | Static × 11, Modal, Response spectrum (CQC) × 2, 193 combinations | The same building as `rnc07_ejemplo_iii` with the seismic action of the NSCM (Managua): W = CM + 0.15 CV (125.22 t per floor, 100.57 t roof), a0 = 0.36667 g, site class C, risk category II; seismic design category D allows only a special concrete moment frame (Tabla 5.5.1 C.5: Ro = 8, Cd = 5.5, drift 0.020), so Cs = 0.143 with Ta = 0.397 s and the base shear is 68.1 t against RNC-07's 155.9 t; `EQ X ±e` and `EQ Y ±e` with 5 % eccentricity, and the CQC modal cases scaled to 100 % of the static base shear (Ec. 8.2-14); the same reinforced sections and gravity loads with the NSCM LRFD combinations (Ev = 0.2 a0 Fas CM); its design settings choose the special moment frame, so Design → Concrete Reinforcement Design and Concrete Frame Check apply ACI 318 Chapter 18 (capacity shear, confinement, strong column, joints); the RNC-07 wind cases of `rnc07_ejemplo_iii` act as V with the NSCM factors; the same assumed soil and starting footings, the soil with the NSCM ASD set and the column bars hooked in tension into the footing (ACI 318-19 18.13.2.2) |
| `rnc07_ejemplo_iii_fundacion.osmodel` | 67 | 114 | Static × 13, Modal, Response spectrum (SRSS) × 2, 149 combinations | `rnc07_ejemplo_iii` on its foundation: tie beams `VF-1 30x60` join the column bases along every axis at z = 0 (their weight in `DEAD`); pedestals `P-{axis}` (the column section) go down to the underside of each footing (Df = 1.5 m), which stands on its soil springs, a zero-length element to a fixed ground node `{axis}-G` (vertical ks A with the assumed ks = 40 FS qa = 2.4 kg/cm³, stiff horizontally and in torsion, no rocking spring: the tie beams take the whole base moment, the column's and the pedestal's, and hand it to the neighbouring footings as vertical shear). The footings (1.9 to 3.05 m, *Joined by tie beams*, support at the underside, the corner ones with top bars) are the ones Design → Footings sizes on this model; under every ASD combination each footing presses on the soil with its weight, so the linear springs are the soil, which only pushes. The corner columns pull up under 0.9 CM − Fs, 0.9 × the footing's weight holds them and the top bars carry the slab; `tests/integration/test_rnc07_fundacion.py` checks it |
| `truss_bridge_60m.osmodel` | 82 | 198 | Static × 4, influence line × 4, combinations × 7 | What `core.bridges.truss.plan_truss_bridge` (the planner behind Define → Create Truss Bridge) makes of a few numbers: a 60 m Pratt through truss in eight 7.5 m panels, 7.5 m deep and 9 m between trusses, W36X150 floor beams and four lines of W21X62 stringers under a 7.4 m roadway, X bracing, struts and portals; DC (200 mm slab, 5 kN/m barriers), DW (50 mm asphalt), the AASHTO LRFD Strength III wind (45 m/s, exposure C) across the bridge with the vertical wind, an influence line case per stringer line for HL-93, and the Strength I, III and Service I combinations |
| `footbridge_72ft.osmodel` | 103 | 234 | Static × 4, influence line × 3, combinations × 9 | The pedestrian bridge of the design example of the AASHTO Guide Specifications for Pedestrian Bridges (Sec. 9) by `core.bridges.footbridge.plan_footbridge` (Define → Create Pedestrian Bridge): a 72 ft half-through Pratt truss in twelve 6 ft panels, 5 ft deep, HSS members, verticals rigid with W8X10 floor beams as U-frames, X bracing under the deck; DC (25 psf deck), PL 90 psf, the wind of Art. 3.4 (100 mph) with the vertical wind, an influence line case per stringer line, and the Strength I, III and Service I combinations of Art. 3.7 |
| `girder_bridge_2span.osmodel` | 13 | 12 | Static × 3, influence line × 1, combinations × 2 | The two-span rolled-beam bridge of Steel Bridge Design Handbook (2022) Design Example 2B by `core.bridges.girder.plan_girder_bridge` (Define → Create Girder Bridge): four W40X249 at 10 ft, two 90 ft spans, cross-frames every 15 ft, an 8.5 in. deck; DC1, DC2 (barriers) and DW per girder on one girder line that stands for the four (line-girder analysis), its influence line case, Strength I and Service I with the permanent loads, and the deck kept for the girder check |
| `transmission_mop74.osmodel` | 64 | 162 | Static × 5, combinations × 4 | The latticed suspension tower of ASCE MOP 74 (4th ed.) section 5.0 by `core.towers.transmission.plan_transmission_tower` (Define → Create Transmission Tower): a square body with the manual's heights (21 ft 2 in. base, conductor arms at 74 ft, shield wire arms at 89 ft), the Rail conductor and shield wire loads computed by `core.towers.mop74` (wind 90 mph, wind span 1500 ft, weight span 1800 ft, 5° line angle; ice 0.25 in. with 40 mph), a broken-wire hypothesis from Table 5-2, and the MOP 74 wind on the steel |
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
| `seaoc_v4_e5_ebf.osmodel`, `seaoc_v4_e5_ebf_x.osmodel` | 26 / 20 | 42 / 36 | Static, Modal | SEAOC 2012 IBC SSDM Vol. 4 Design Example 5, the inverted-V and two-storey X eccentrically braced frames of the Appendix 1 building as 2D frames (links as beam segments of length e, built-up links as I sections), to compare periods, drifts and link, beam, brace and column forces; the comparison is in [docs/validation/seaoc.md](../docs/validation/seaoc.md) |
| `seaoc_v4_e6_ocbf.osmodel`, `seaoc_v4_e6_ocbf_cantilever.osmodel` | 11 / 10 | 21 / 17 | Static × 4, Modal, combinations × 7 | SEAOC 2012 IBC SSDM Vol. 4 Design Example 6, a three-panel ordinary concentrically braced frame of a one-storey warehouse, as designed and with the critical panel's braces taken out (the cantilever columns of the example); the comparison is in [docs/validation/seaoc.md](../docs/validation/seaoc.md) |
| `seaoc_v1_e2_spectrum.osmodel` | 20 | 19 | Modal, Response spectrum | SEAOC 2012 IBC SSDM Vol. 1 Example 2: ASCE 7 design spectrum (SDS 0.55, SD1 0.34, TL 8 s) as a target and case spectrum, read by ten one-degree-of-freedom oscillators under a response spectrum case |
| `seaoc_v1_e12_torsional_irregularity.osmodel` | 11 | 6 | Static × 3 | SEAOC Vol. 1 Example 12: three storeys on two frame lines whose ELF ±e displacements are the example's; the storey checks find Types 1a/1b and A2 = 1.04 |
| `seaoc_v1_e18_soft_storey.osmodel` | 6 | 5 | Static | SEAOC Vol. 1 Example 18: five-storey shear stick whose ELF displacements are the example's, for the soft-storey checks 1a / 1b of Design → Storey Seismic Checks |
| `seaoc_v1_e26_redundancy.osmodel` | 17 | 8 | Static × 6 | SEAOC Vol. 1 Example 26: one-storey building on eight equal shear walls; wall shares of the base shear with accidental torsion and the program's ρ |
| `seaoc_v1_e26_redundancy_wall_c_removed.osmodel` | 15 | 7 | Static × 6 | The same without wall C (ASCE 7 12.3.4.2 a): 42 % / 29 % / 6.5 % shares and the torsion ratio with a wall removed |
| `seaoc_v1_e30_base_shear.osmodel` | 6 | 5 | Static | SEAOC Vol. 1 Example 30: five-storey steel SMF, W = 1626 kips, as a storey stick with the program's ASCE 7 ELF case (Ta, Cs, V) |
| `seaoc_v1_e31_approximate_period.osmodel` | 10 | 9 | none (geometry only) | SEAOC Vol. 1 Example 31: steel SMF 96 ft above grade over a 22 ft basement, the height the program reads for Ta |
| `seaoc_v1_e32_vertical_distribution.osmodel` | 10 | 9 | Static | SEAOC Vol. 1 Example 32: nine-storey steel moment frame, W = 3762 kips, as a storey stick with the program's ELF case: Fx, storey shears and overturning moments |
| `seaoc_v1_e33_horizontal_distribution.osmodel` | 9 | 4 | Static × 7 | SEAOC Vol. 1 Example 33: rigid roof on four walls of given rigidity, V = 100 kips with ±e and ±Ax e; direct and torsional wall shears, Type 1b, Ax = 1.48 |
| `seaoc_v1_e34_accidental_torsion.osmodel` | 29 | 20 | Static × 3 | SEAOC Vol. 1 Example 34: five storeys whose second storey reproduces the example's wall shears, drifts and displacements; Type 1a, A2 = 1.20 |
| `seaoc_v1_e35_storey_drift.osmodel` | 5 | 4 | Static | SEAOC Vol. 1 Example 35: four-storey SMF stick with the example's δxe; Storey Drift with Cd = 5.5 against 0.025 h |
| `seaoc_v1_e36_p_delta.osmodel` | 16 | 15 | Static × 5 (one P-delta with gravity preload) | SEAOC Vol. 1 Example 36: fifteen-storey SMF stick; θ = 0.103, θmax = 0.1136 and the P-delta drift 4.415 in |
| `seaoc_v1_e37_rs_scaling.osmodel` | 2 | 1 | Static × 2, Modal, Response spectrum × 2 | SEAOC Vol. 1 Example 37: one storey with W = 86,050 kips, Tx = 0.95 s, Ty = 0.70 s, ELF and response spectrum cases on Table 37-1, for the spectrum scale check |
| `seaoc_v1_e44_drift_limit.osmodel` | 5 | 4 | Static | SEAOC Vol. 1 Example 44: four-storey SMF stick with the example's δxe; drifts against Δa / ρ = 0.0192 h |

## Verification models

[`verification/`](verification) holds the models of the
[Verification Manual](../docs/verification-manual.md), one file per model, named
by its case (`V-01_…`, `V-25a_…` when a case has several). Open one, press Run and
compare with the manual: the case says where to read each quantity, and the same
text is in File → Project Information. They are written by
`python tools/verification_manual.py --write`, not by a script of this folder.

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
python examples/rnc07_ejemplo_iii.py
python examples/nscm_ejemplo_iii.py
python examples/rnc07_ejemplo_iii_fundacion.py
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
