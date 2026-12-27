---
title: Design → Steel Frame Check (AISC 360)
group: Design
summary: Demand/capacity ratios of steel members over the results of this session.
see_also: design.live_load_reduction, design.double_angles, design.steel_ratios, design.drift_check, design.connections, design.gussets, design.column_splices, design.chapter_j, define.load_combinations
order: 490
---

Checks every frame member whose section is an AISC shape of a covered family
against ANSI/AISC 360-22 (or 360-16, see Edition), by LRFD or ASD: **W, M, S, HP** (I-shapes), **C, MC**
(channels), **WT, MT, ST** (tees), **L** (equal and unequal legs), **rectangular and
square HSS**, **round HSS** and **pipes**. The section's **name** says which shape it is
(sections from Define → Section Library are named that way); type another shape
in the overrides to check a member with it.

Only **steel members** are checked. A member whose section is made of a
concrete or masonry material (a concrete model, or a material with f'c and no
Fy, such as the default 3000Psi, 4000Psi and CMU materials) is left out with a
note, even when its section carries an AISC name or the overrides name a shape.
A material that says nothing (an elastic material without Fy or f'c) leaves the
member to its section's name, as before.

While the members are checked a progress bar counts them; **Cancel** stops the
check and keeps the table as it was. Display Steel Ratios and the calculation
memory show the same bar.

# What is checked
- **Tension** D2-1 yielding of the gross section and, when you give a net area,
  D2-2 rupture of the effective net section `Ae = U An`.
- **Compression** E3 flexural buckling about both axes, E4 torsional buckling
  (E4-2, or E4-10 when the braces are offset, see **Bracing offset ya**),
  and the E7 effective area when the flange or the web is slender.
- **Major-axis flexure** F2 yielding and lateral-torsional buckling (with Lp, Lr
  and Cb) and F3 flange local buckling for a compact web; F4 for a noncompact
  web; F5 for a slender web.
- **Minor-axis flexure** F6, **shear** G2.1 along the web and G6 along the flanges.
- **Interaction** H1-1a / H1-1b of the axial force and both moments.

The other families use their own sections of the Specification:
- **Channels**: E4 flexural-torsional buckling about the axis of symmetry, F2
  with c from F2-8b, F6, G2.1(b) and G6 with the full flange width.
- **Tees**: E4 flexural-torsional buckling, the stem as an unstiffened element
  (E7), F9 yielding, lateral-torsional buckling, flange and stem local buckling.
  The sign of the moment is not tracked, so the strength is the smaller of the
  stem in tension and the stem in compression. G3 along the stem (Cv2 with
  kv = 1.2), G6 along the flange. Chapter F has no section for a tee bent about
  the axis of its stem: F6 is applied to the flange by analogy, and the report
  says so.
- **Equal-leg angles**: E3 about the minor principal axis z (E7 with that
  stress when a leg is slender), E4 only when b/t > 0.71 √(E/Fy) (E5), F10
  about the geometric axes without lateral-torsional restraint (0.8 My, toe in
  compression), G3.
- **Unequal-leg angles**: E3 about z, or the E4-4 cubic of an unsymmetric
  member when b/t > 0.71 √(E/Fy), E7 with both legs; F10 about the principal
  axes w and z (Mcr of F10-4 with the negative βw and Cb at most 1.5, leg local
  buckling of the long leg); G3 on the weaker leg. The moments about the
  geometric axes become moments about w and z as the sum of both contributions
  (either orientation of the legs), and the interaction is H2-1, the sum of the
  three ratios. The principal axes and βw come from the plate dimensions.
- **Double angles** (2L, Design → Double Angles): back to back, in contact or
  with a gap; E4 with the E6 slenderness of the stitches, F9 in the plane of
  symmetry, G3. See that page.
- **Rectangular HSS**: E7 walls, F7 flange and web local buckling (the effective
  section modulus of F7-3 for a slender flange) and lateral-torsional buckling
  of a deep tube, G4. **Round HSS and pipes**: E7-7, F8, G5 with Lv half the
  member length.

HSS walls use the design thickness 0.93 tnom. **Fy and Fu** of a hot-rolled
member are the member's own grade, else the grade of its shape's family, else
those of its **section's steel material** (A36, A572Gr50, A992, A500GrB of the
default materials, or a Steel01/Steel02 material; Fu the dialog's when the
material has none), else the dialog's values (50 and 65 ksi by default; A500
Grade C round HSS is 46 ksi, A53 pipe 35 ksi). The report's Grade column names
the material that gave them. Torsion (H3) is checked only for HSS under AISC
360-22; the report of a channel, tee, angle, or an HSS under 360-16 says it is
not. The base member check does not by itself satisfy
the seismic provisions of AISC 341 or the connection provisions of Chapter J:
the **Seismic system** field adds the AISC 341 checks described below, and the
connection checks live in their own dialogs.

The clear web height is taken as `d - 2 tf` (the table has no `k`), which is
slightly conservative.

# Cold-formed members (AISI S100-16)
A member whose section comes from Section Library → Add Cold-Formed (AISI) is
checked by **AISI S100-16** with the **Direct Strength Method**, LRFD or ASD, in
place of AISC 360: a **lipped channel**, a **plain channel** or a **lipped zee**.
Hats, angles and the box and back-to-back pairs are reported as not checked. Fy
and Fu are those of the **section's material** (the A653 sheet steels of the
default materials carry them), unless the member has a grade of its own; a
material without Fy takes the dialog's values, and the member note says so.

- **Elastic buckling.** The local and distortional buckling loads (Pcrl, Pcrd,
  Mcrl, Mcrd) come from the finite strip signature curve of the section
  (Appendix 2 allows a rational analysis). When the curve has no distortional
  minimum, its value at the half-wavelength Lcrd of the closed-form flange
  model is taken, and the member note says so.
- **Tension** D2 yielding and, with a net area, D3 rupture.
- **Compression** E2 global buckling (flexural, torsional or flexural-torsional,
  with the section's own xo, ro, J and Cw), E3.2 local buckling interacting with
  it and E4 distortional buckling. Twisting takes the minor-axis unbraced length.
- **Flexure** F2 lateral-torsional buckling with Cb (a zee as held to bend about
  the axis perpendicular to its web), F3.2 local and F4 distortional buckling,
  about both axes. The sign of a minor-axis moment is not tracked: the strength
  is the lower of the flange tips and the web in compression.
- **Shear** G2.1 of a web without stiffeners (kv = 5.34).
- **Interaction** H1.2 `P/Pa + Mx/Max + My/May`, H1.1 with tension, and H2
  bending with shear, `sqrt((M/Mao)² + (V/Va)²)`.
- **P-δ (B1)** follows C1.2.1.1, with `Pe1` on `0.90 τb EI`.

The factors are φ = 0.90 / Ω = 1.67 in tension and flexure, 0.85 / 1.80 in
compression, 0.95 / 1.60 in shear and 0.75 / 2.00 in rupture. They hold within
the limits of **B4.1** (Table B4.1-1, Direct Strength Method): flat width to
thickness of the web up to 300, of an edge-stiffened flange up to 160 and of a
lip or a plain channel's flange up to 60, inside bend radius up to 20 times the
thickness, lip up to 0.7 of the flange width (out to out) and Fy up to 95 ksi
(655 MPa). A member outside them takes φ = 0.80 / Ω = 2.00 in compression,
flexure and shear (A1.2 (c), as B4.2 (a) allows), and its note says which
limit it misses; tension keeps its factors. The equations, factors and limits
were checked against the text of S100-16 (reaffirmed 2020, with Supplement 2).

**Sheeting.** A purlin or girt with a sheeting screwed to one flange gets
**Sheeting on the flange** in the member overrides: the + or the - side of the
local axis the member bends along about its major axis (local z in a 3D model;
View → Show Local Axes draws it, z in blue). Where the moment puts that flange in
compression (gravity on a purlin, pressure on a girt) the member is braced
against lateral-torsional buckling along its length. Where it puts it in
tension (uplift, suction) the free flange is the one in compression: the
strength is `R Mno` of **I6.2.1** (R = 0.70, 0.65, or 0.40 for a channel and
0.50 for a zee, by depth, simple span) when the section is within the limits of
that clause, and never less than lateral-torsional buckling over Lb; outside
them it is lateral-torsional buckling over Lb, and the member note says which
limit is not met. With the material's Fu, Fu/Fy must also be at least 1.08.
The span (33 ft), the panels, their fasteners and the laps of I6.2.1 are not
checked, and R is taken without insulation: with a glass fibre blanket of
thickness ti on a simple span it is R times `1 - 0.01 ti` (ti in inches). Sheeting does not hold a member under
**axial compression** here (I6.2.3 is not applied): the minor-axis length is
what the sag rods or the model give. Without the setting, a sheeting is not a
brace. The Warehouse Wizard sets the flange and the sag rod lengths of its
purlins and girts, and gives each one its own span as the major-axis length.

**Not checked**: web crippling (G5, H3), holes, the inelastic reserve, and the
seismic provisions (the Seismic system field does not act on a cold-formed
member).

# Where the demands come from
The dialog uses the results of the cases already **run in this session**; it runs
nothing. Tick the load sets to envelope (by default every combination, or every
static case when there is none). A combination is expanded into sums of cases:
Linear Add adds its terms, Envelope keeps each term, and a response spectrum
case enters as plus and minus its peak. Absolute Add and SRSS combinations have
no signed demands and are skipped with a note.

Each member is read at 25 stations along its length, span loads included. Every
station is checked with its own axial force, moments and shears, so the interaction
uses forces that act at the same place; the governing station is reported. Cb comes
from the major-axis moment diagram (F1-1) of the whole laterally unbraced
segment unless you set it. A segment that ends at a free end (a cantilever or
overhang tip: nothing frames in there and nothing supports it) takes Cb = 1.0,
as F1 requires, since F1-1 assumes both ends of the segment are braced.

# Members and unbraced lengths
The check works on **physical members**, not analysis elements: collinear
elements of one section, end to end, are one member (Design → Member
Classification lists them). Lx and Ly run between the joints that hold the
member along each of its local axes, and Lb is the minor-axis one; see that page
for what counts as a brace. A beam meshed into four elements is therefore
checked with its whole unbraced length, not a quarter of it.

# The values the dialog asks for
- **Method** LRFD (φ) or ASD (Ω); **Fy** and **Fu** (50 and 65 ksi by default,
  in the project's stress unit) for a member with no grade and no steel
  material; **ratio limit** above which a member is
  reported **NG**.
- **Edition**: **AISC 360-22**, the one of new projects, or AISC 360-16. A project
  saved with 360-16 keeps it until you change it here; a file that never stored
  design settings takes 360-22. Most member equations of Chapters D to H are the
  same in both. What 360-22 changes here:
  - minor-axis bending of an I-shape or channel with slender flanges: `Fcr = 0.70 E /
    (b/tf)²` (F6-4), 0.69 before;
  - rectangular HSS with noncompact walls: the exact interpolation between λp and
    λr (F7-2, F7-6) in place of its rounded form, a difference under 0.1 %;
  - columns whose minor-axis braces do not hold the twist: E4-10, with the
    **Bracing offset ya** of the overrides;
  - **H3 torsion of round and rectangular HSS**: the
  torsional strength `Tn = Fcr C` (H3-1, φ 0.90, Ω 1.67, `Fcr` by H3-2 to H3-5,
  `C` of the User Note) gives a **Torsion** ratio, and when `Tr > 0.2 Tc` the
  **P-M-V-T interaction** of H3-6 (`Pr/Pc + Mrx/Mcx + Mry/Mcy + (Vr/Vc + Tr/Tc)²`,
  the larger shear ratio of the two axes). An HSS under 360-22 is checked
  station by station, so it takes a little longer. Other shapes ignore torsion
  in both editions. The tension field of end panels (G2.3 of 360-22) is not counted,
  as the interior panels' (G2.2) is not: the web strength stays on the safe side.

  **EN 1993-1-1:2022** (Eurocode 3, second generation) checks the members by
  the Eurocode instead. It covers I and H shapes (rolled, or welded when built
  up), rectangular and circular hollow sections; any other shape is left
  **not designed** with a note. Each station gets:
  - the **section class** of 7.5.2 under its own axial force and moments (the
    root radius of a rolled shape comes from its tabulated area). A class 4
    section is reported as not covered: its effective section needs
    EN 1993-1-5;
  - tension, compression, bending about each axis and shear (8.2.3 to 8.2.6),
    with the moment reduced for shear above 0.5 Vpl,Rd (8.2.8), and bending
    with axial force: MN,Rd and Eq. 8.56 for class 1 and 2, the sum of elastic
    stresses for class 3 (8.2.9);
  - flexural buckling about both axes, with the curves of Table 8.3 (an AISC
    HSS is cold formed, curve c; a pipe is hot finished), torsional buckling of
    I shapes (8.3.1);
  - lateral-torsional buckling of I shapes with fork supports (8.3.2.3): Mcr
    of a doubly symmetric I with C1 taken as the Cb of the moment diagram over
    **Lb**, and fM = 1;
  - bending and compression, Eq. 8.88 and 8.89, with the interaction factors of
    Table 8.7 and Cm = CmLT = 1 (the uniform-moment value, on the safe side).

  **Partial factors** γM0, γM1, γM2 are the recommended 1.00, 1.00 and 1.25
  (8.1); change them for a National Annex. The method (LRFD/ASD), Ry, the P-δ
  amplification and the AISC 341 seismic system do not apply under the
  Eurocode. Fy and Fu are the member's grade as for AISC: give the section an
  S275 or S355 material to check it with that steel.
- **Overrides for the selected members**: the AISC shape, K about each axis, the
  unbraced lengths **Lx** (major-axis buckling), **Ly** (minor-axis buckling)
  and **Lb** (the compression flange, lateral-torsional buckling), each 0 =
  between the bracing points, **Lz** (I-shapes: between the points braced against
  twist, for E4; 0 = Ly) and the **Bracing offset ya**, Cb (0 = from the diagram), the net area An (0 = D2-2 rupture
  unchecked) and the shear-lag factor U in `Ae = U An`. The buckling lengths are
  the unbraced lengths times K. **Sheeting on the flange** is for cold-formed
  members (see below); **Unchanged** leaves each member's as it is. Apply keeps
  what the dialog does not show (a member's role and its grade), and a length
  left as it was shown: with several members selected a length they do not
  share shows 0, and each keeps its own (the one a wizard wrote) unless you
  type another.
- **Bracing offset ya** (I-shapes, AISC 360-22 E4(d)): girts or purlins on one flange
  stop a column from moving sideways but not from twisting. Give the distance from
  the centre of the section to them, along the web, and the check takes the
  torsional buckling about that point (E4-10) with **Lz**, or with the whole member
  when Lz is 0. Leave it at 0 when flange braces or a deep connection hold the
  twist. Braces offset along the major axis (E4-12) are not covered.
- **Amplify P-δ (B1)**: multiplies the moments of members in compression by
  `B1 = 1 / (1 - α Pr / Pe1) >= 1` (Appendix 8, A-8-3) with the conservative `Cm = 1.0` and `Pe1` on `0.8 τb EI` (C2.3).
  Use it when the analysis includes P-Δ but not the member's own curvature
  (P-δ); leave it off for a full second-order analysis, which already captures
  both. The member note shows the two B1 values.
- **Second-order effects**: B2 of Appendix 8 is not computed, so P-Δ has to come
  from the analysis: a static case with P-Delta (Design → Direct Analysis
  Method makes them), a static case on a P-Delta preload's stiffness, or a
  response spectrum on a modal case with a P-Delta preload. When no load set
  has any of these the report says so (AISC 360 C1).
- **Seismic system** (AISC 341-22): `none` leaves the AISC 360 check alone. With
  SMF or IMF the webs of I-shapes and channels use case 11; with SCBF or OCBF
  they use case 13; braces use Table D1.1a (the walls of round HSS, cases 3,
  6, 16 and 18, are linear in `E/(Ry Fy)`). Members are classified by their
  direction (column within 20% of vertical, beam within 20% of horizontal,
  otherwise a brace). The **Ry** field (1.1 default) gives the expected yield
  stress `Ry Fy` of the limits of a member without a grade (one with a grade
  takes its grade's Ry, Table A3.1) and of `Ca = αs Pr/(Ry Fy Ag)`, with `αs` 1.0
  LRFD / 1.5 ASD. With **SMF**, each beam-to-column joint is also checked for
  E3.4a (in a 3D model once per vertical frame plane through the joint, listed
  with its direction X, Y or an angle: the columns bend about the axis that
  plane gives them, Zx and their depth when the beams frame into their flanges,
  Zy and their web otherwise; a beam pinned for its strong-axis moment at the
  joint takes no part; panel zone and continuity plates only where the beams
  frame into the flanges): the report shows `ΣM*pc/ΣM*be`, which must be greater
  than 1.0, with `Pr` from each load set, `Mpr = Cpr Ry Fy Zb` (`Z_RBS` at an
  RBS) and `Mv = Vh (Sh + dc/2)`. The shear at the hinge is AISC 358 Eq. 2.4-3,
  `Vh = 2 Mpr / Lh + Vgravity`: `Lh` is the distance between the hinges (the
  span less half the depth of each column and `2 Sh`; `Sh = 0` without an RBS)
  and `Vgravity` the shear at the hinge under `1.2D + 0.5L + 0.2S`, read from
  the static cases whose names say DEAD, LIVE or SNOW. The E3.4a exception for
  light top-story columns is not applied (conservative). The same joints get
  the **panel-zone** check of AISC 341-22 E3.6e: `Ru = ΣMf/(db - tbf) - Vc`,
  with the face moments `Mf = Mpr + Vh Sh` projected from the hinges (not the
  analysis moments), both ways of sway, `Vc = 2 ΣMf / (ht + hb)` the column
  shear that balances them, and `φv Rn` of AISC 360 J10.6 (J10-11/J10-12, the
  inelastic case) with `φv = 1.00` (`Ωv = 1.50`):
  `Rn = 0.60Fy dc tw (1 + 3bcf tcf²/(db dc tw))` adjusted for column
  axial force. The joint table also reports the **continuity-plate** condition
  of E3.6f (`tcf` against `tlim = 0.6 sqrt(bbf)`). With **SCBF**, diagonal
  braces also check `Lc/r <= 200` (F2.5b) and `Ae >= Ag` (F2.5b(c)); the notes
  give the expected brace strength `Ry Fy Ag` for the connections.
  The check also runs the **F2.3 capacity design** for columns and beams: when
  a load set contains a case named as an earthquake (`E`, `EQ`, `EX`, ...), it
  computes each brace's expected strength with the Fy and Ry of the brace's
  own grade (A500 Gr. B round: 42 ksi, 1.4): tension `Ry Fy Ag`, compression
  the lesser of that and `(1/0.877) Fne Ag`, post-buckling 0.3 of it. The two
  analyses of F2.3, (a) every brace at its expected strength and (b) the
  compression braces at post-buckling, are solved by statics: each brace
  pushes or pulls the joints at its ends with its expected force; a column's
  axial force is the sum of the vertical components reaching its column line
  at and above it (a component at a beam joint, a chevron or two-storey X,
  reaches the columns at the ends of the beam line by the lever rule), and a
  beam line's axial force collects the horizontal components while the
  diaphragm takes their sum back spread evenly along it. Column moments and
  shears keep the analysis value (F2.3 exception (a)); beam moments and shears
  take the largest `expected / analysis` ratio of the braces at their joints.
  The unbalanced vertical load of a V or inverted-V beam under (b) is not
  added. Gravity terms are not scaled. With a response spectrum case, which
  has no signs, every seismic force takes the largest ratio. The report and
  the memory show the governing brace (largest ratio), its state, the
  analysis and expected forces and the ratio; the capacity checks appear in
  the member ratios with the `SCBF capacity` prefix. With **buckling-restrained
  braces** (Design → BRB Braces) the same statics run with each brace at its
  adjusted strength (F4.3): `ω Ry Pysc` in tension, `β ω Ry Pysc` in
  compression, as the analysis loads it. Only the braces of the frames along
  the most used brace (plan within 45°) yield in a load set; the others keep
  their analysis force. Moments and shears keep the analysis value (F4.3
  exception (a)); the capacity checks appear with the `BRBF capacity` prefix.
  With **EBF links** (Design → EBF Links) each link has `α = 1.25 Ry Vn / VE`,
  `VE` its shear from the earthquake terms of the load set (F3.3): the braces
  at its ends take α on all their forces, the beams outside it `0.88 α`
  (exception (a)), and a column, on its axial force, `Σ 1.25 Ry Vn / Σ VE` of
  the links whose beam reaches its column line at or above its top; column
  moments and shears keep the analysis (exception (b)). No factor is below 1.
  These checks appear with the `EBF capacity` prefix, braces included.
  Each
  joint where a brace ends and at least one beam and one column frame in also
  reports the **F2.6b** required moment: the lesser of `1.1 Ry Mp` of the beam
  and `1.1 Σ Ry Fy Z` of the columns, divided by `αs`. When an RBS connection
  is modelled at the joint its `φd Mpe` gives the ratio; otherwise the joint
  is reported as a simple connection to verify (0.025 rad rotation, B3.4a).
  The connection design of Chapter J and AISC 358 is not implied.
  With **OCBF**, braces in a V or inverted-V configuration check
  `Lc/r <= 4 sqrt(E/Fy)` (F1.5b): a brace is one when an end meets a beam away
  from the columns and every brace meeting there comes from the same side of
  the beam (an X across one storey meets no beam; a two-storey X has braces
  above and below). The member note says whether the limit applied. The check also reports whether the **O0 overstrength
  combinations** are among the selected load sets (F1.5c): when they are, the
  beam and connection ratios envelope them; when they are not, the note says
  the beam is not checked for F1.5c. Beams with a brace framing in away from
  a beam-column connection are flagged with the F1.4a continuity and lateral
  bracing requirement. The gusset notes state that the connection demands
  are the F1.6a exception caps (`Ry Fy Ag/alpha_s` tension and expected
  compression/`alpha_s`) and that the overstrength seismic load may govern.
  The check does not create the overstrength combinations and does not
  verify the beam continuity or the lateral brace of F1.4a. K-braced frames
  are not permitted (F1.4b) and the multi-tiered OCBF rules of F1.4c are not
  checked; the braces use the moderately ductile D1.1 limits of F1.5a.

Results: one row per member with its governing ratio, the check and equation
that govern and the load set that produced them; **Select failing members**
closes the dialog with them selected, and **Show ratios on the model** closes it
and paints every member by its ratio (Design → Display Steel Ratios on Model).
The settings are saved with the project, and File → Export → Report and File →
Export → Calculation Memory print the check when they are.
