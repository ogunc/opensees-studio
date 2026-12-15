# Validation against the SEAOC Structural/Seismic Design Manual

The worked examples of the *2012 IBC SEAOC Structural/Seismic Design Manual*
(ASCE 7-10, AISC 341-10 / 358-10 / 360-10, ACI 318-11) rebuilt in OpenSees
Studio, with what the manual publishes beside what the program computes. Each
example is a script and its `.osmodel` in [`examples/`](../../examples/) (files `seaoc_*`)
and a test in `tests/integration/test_seaoc_*.py` that asserts the agreement
and pins each difference as an `xfail` with its reason.

Only numbers and page references of the manual are reproduced, never its text
or figures (it is copyrighted). The program implements later editions (ASCE 7-16
/ 7-22, AISC 341-16 / 358-22, ACI 318-19): where an edition changed a rule the
row says so instead of forcing agreement. Site parameters (SDS, SD1, S1, TL)
are entered as the manual gives them.

Status: ✓ agrees (within the manual's rounding) · ≈ differs for a known reason
(edition, rounding, an input the manual does not give) · ✗ the program computes
it differently and that looks wrong · — the program does not compute it.

## Vol. 4, Design Example 1: steel special moment frame (RBS)

Six-storey San Francisco office of Vol. 4 Appendix 1 (W = 7231 kips, SDS = 1.0,
SD1 = 0.6, SDC D). Models: `seaoc_v4_e1_smf` (the 3D building: four moment
frames, leaning gravity columns, rigid diaphragms) and `seaoc_v4_e1_smf_line1`
(the frame on line 1 in 2D). The AISC 341 joint checks run on both: in the 3D
building once per frame plane through each joint. Inputs the manual does not give and the models assume are listed in
the scripts' docstrings.

| Quantity | Manual | Program | | Note |
|---|---|---|---|---|
| Ta = 0.028 hn^0.8 | 0.86 s (p. 4) | 0.86 s | ✓ | |
| Cs | 0.087 (p. 8) | 0.0872 | ✓ | Eq. 12.8-3 governs in both |
| V | 631 kips (p. 8) | 630.6 kips | ✓ | |
| k | 1.18 (p. 10) | 1.18 | ✓ | |
| Fx, 2nd floor to roof | 27, 62, 101, 142, 185, 114 kips (Table 1-4) | 27.6, 62.5, 100.8, 141.6, 184.2, 114.0 | ✓ | the manual rounds |
| Tx, Ty of the model | 1.35 s, 1.64 s (p. 13) | 0.889 s, 1.073 s | ≈ | see *Why the periods and drifts differ* below |
| Drift ratio Cd Δe / h, largest | 0.016 X, 0.018 Y (Table 1-9) | 0.0099 X, 0.0122 Y | ≈ | the same reason; both < 0.020 |
| Seismic forces, 4th-storey column at C, line 1 | V = 66 kips, M = 5559 kip-in (p. 21) | V = 65.7 kips, M = 5180 kip-in (top) | ✓ | case `EQ X +e` (V = 631 kips); M differs 7 % (the manual's section is not stated exactly) |
| Seismic forces, 5th-floor beam C-D, line 1 | M = 3208 kip-in at the face, V = 17.8 kips (p. 17) | M = 3452 kip-in at the face (3812 at the centre line), V = 21.2 kips | ≈ | +8 % on M, +19 % on V |
| Stability coefficient θ, largest | 0.03 X, 0.04 Y (Table 1-9) | 0.025 X, 0.037 Y | ≈ | P = DEAD + LIVE of Appendix 1 (the manual does not say which load) |
| θmax = 0.5 / (β Cd) | 0.091 | 0.091 | ✓ | |
| Torsional irregularity 1a/1b | none, δmax/δavg ≤ 1.18 (Table 1-2) | none, 1.05 | ✓ | |
| Reentrant corner irregularity (type 2) | exists, 20 % and 25 % (p. 6) | — | — | plan types 2 to 5 are not evaluated |
| Redundancy ρ | 1.0 both ways (p. 9) | 1.0 | ✓ | 12.3.4.2 b |
| W30x132 φMp, φVn | 19,680 kip-in, 559 kips (pp. 19-20) | 559 kips (φVn) | ✓ | |
| b/2tf limit (highly ductile) | 5.27 ≤ 7.22 (AISC 341-10, p. 17) | ratio 0.76 | ≈ | the program's limit is 6.9 (it takes Ry Fy, a later edition) |
| RBS Sh = a + b/2 | 19 in (p. 22) | 19 in | ✓ | a = 7, b = 24, c = 2.38 in |
| Z_RBS | 298 in³ | 297.5 in³ | ✓ | |
| Mpr = Cpr Ry Fy Z_RBS | 18,849 kip-in | 18,819 kip-in | ✓ | the manual rounds Z_RBS |
| Mpe = Ry Fy Zx | 24,035 kip-in | 24,035 kip-in | ✓ | |
| Shear at the hinge V_RBS | 140 kips (p. 23) | 137.1 kips | ✓ | AISC 358 Eq. 2.4-3: 2 Mpr / Lh over the hinges' distance (288 in) plus the gravity shear of 1.2D + 0.5L at the hinge (the manual: 11.7 × 288 / 360 = 9.4 kips) |
| Mf = Mpr + V_RBS Sh | 21,509 kip-in | 21,425 kip-in | ✓ | |
| Continuity plates at C, 5th floor | required, tcf = 1.28 < 1.74 in (p. 25) | required | ✓ | the program's limit is 1.94 in (0.6 √bbf) and its plate 0.75 tbf two-sided (341-10: tbf); its limit formula is to be checked against the text |
| Strong column - weak beam ΣM*pc / ΣM*pb | 2.03 (p. 30) | 1.59 | ≈ | the manual projects the column moments to the beam centre line (the program does not); M*pb takes Mv = Vh (Sh + dc/2) in both; both > 1 |
| Panel zone strength φRv | 870 kips (p. 28) | 865 kips | ✓ | AISC 341 E3.6e, φv = 1.0; the manual rounds |
| Panel zone demand Ru | 1034 kips (p. 28) | 1158 kips, NG | ✓ | ΣMf projected from Mpr, Vc = ΣMf / 144 in. The manual's 1034 takes the second face moment as Mpr − 122 × 19 = 16,531 kip-in; the hinge shear adds to Mpr there as in its own M*pb (p. 30), so ΣMf = 21,509 + 21,167 and Ru = 1160 kips. Both need doubler plates |
| AISC 341 E3.4a / E3.6e in the 3D building, joint C1-4 (X) | Ru 1034, φRv 870 kips; ratio 2.03 | Ru 1158, φRv 865 kips; ratio 1.77 | ✓ | the panel zone is that of the 2D line (to 1e-4: the gravity shears); the column-beam ratio is higher than the line's 1.59 because the building's columns carry less axial force in the governing load set. Lines A and F are checked in Y |

### Why the periods and drifts differ

The forces agree and the displacements do not, by the same factor in both
directions. With the sizes of Figure 1-2, fixed bases and centre-line members
the model is about 2.3 times as stiff as the manual's:

- the manual's own drift table is consistent with its periods (a Rayleigh
  quotient of Table 1-9 with the storey weights gives Tx = 1.347 s), so its
  periods and drifts come from one model;
- dividing E by 2.3 in every member gives Tx = 1.348 s and Ty = 1.628 s, the
  manual's 1.35 s and 1.64 s; a uniform factor leaves the distribution of the
  forces unchanged, which is why the member forces above agree;
- pinned bases alone give 1.13 s and 1.37 s, and change the column moments.

So the manual's analysis model had some uniformly softer property that it
does not publish (member sizes on lines A and F "vary", p. 2; the model is
described only as "linear elastic"). The program's analysis is not what
differs: the same frame gives the manual's numbers once its stiffness is.

Not compared: member forces of the manual's computer model (pp. 17 and 21),
which depend on its unpublished gravity framing; the continuity-plate welds;
the lateral bracing of the beams.

## Vol. 4, Design Example 2: special concentrically braced frame (SCBF)

The braced frame on line 1 of the same building (three bays B-E, two-storey X
braces, round HSS braces, W18x50 beams, W12 columns), model
`seaoc_v4_e2_scbf` in 2D, loaded with the frame forces of Table 2-2. The
library has no HSS7.625x0.375, so storeys 1, 2 and 5 use HSS7.500x0.375 (1.5 %
less area). The braces' design length is the kL of Table 2-6 (about 16 ft of
the 19.2 ft work-point length).

| Quantity | Manual | Program | | Note |
|---|---|---|---|---|
| Brace force by storey, 1st to 6th | 208, 198, 176, 142, 191, 72 kips (Table 2-4) | 209, 198, 176, 144, 187, 76 (mean of the storey's braces) | ✓ | |
| Split between the two braces of an X | equal | e.g. 126 / 162 kips in storey 4 | ≈ | the continuous beam at the intersection takes part of the unbalanced vertical force; the manual assumes equal braces |
| Column forces with Ω0, storeys 1-2 (B/E, C/D) | 646, 316 kips (Table 2-10) | 639, 325 | ✓ | 2 × the analysis |
| The same at the base | 906, 576 kips | 907, 579 | ✓ | |
| The same, storeys 3-4 | 178, 152 kips | 157, 126 | ≈ | the manual sums equal brace forces (Table 2-4); the model's braces split unequally (row above) |
| φPn of HSS7x0.375, kL/r = 82 | 183 kips (Table 2-6) | 182.3 kips | ✓ | |
| Expected strengths of HSS7x0.375: Ry Fy Ag, 1.14 Fcre Ag | 429, 275 kips (Table 2-7) | 428.7, 274.2 kips | ✓ | `expected_brace_strength` with Fy = 42 ksi, Ry = 1.4 |
| Post-buckling strength, HSS7x0.375 | 72 kips (Table 2-7) | 82.3 kips | ≈ | 0.3 × 275 = 82 as the manual's own text says; its table prints 0.3 Fcre Ag |
| Ry Fy Ag used by the capacity design | 429 kips | 428.7 kips | ✓ | the brace's grade (A500 Gr. B round: 42 ksi, Ry 1.4) |
| Column B/1 seismic axial force, condition 1 and 2, storeys 1-2 | 647, 368 kips (Tables 2-8, 2-9) | 640, 380 kips | ✓ | by statics of the expected brace forces; the manual then caps B/1 at the Ω0 force (646, Table 2-11) |
| The same, storeys 3-4 | 172, 45 kips | 171, 51 kips | ✓ | |
| Beam axial force, third floor, condition 2 | 296 kips (p. 58) | 296 kips | ✓ | horizontal brace components, the diaphragm's share spread evenly along the beam line |
| Beam axial force, fifth floor, right end, condition 1 | 335 kips (p. 60) | 335 kips | ✓ | |
| Members with the manual's sizes | adequate | columns and braces as the manual; W18x50 at the 5th floor (B-C) and roof (D-E) NG in compression (3.07, 2.62) | ≈ | the manual takes constrained-axis buckling (top flange held by the slab, p. 59); the program has none (see Example 7) |
| Round HSS wall, D/t | 21.8 ≤ 0.038 E/Fy = 26.2 (p. 53) | ratio 0.77-0.82 | ✓ | AISC 341-22 D1.1a case 3: 0.053 E / (Ry Fy) = 26.1 |
| Column flanges b/2tf, W12x45 and W12x40 | not checked | 7.0 and 7.8 against 6.89, NG | ≈ | the program's limit takes Ry Fy (later edition); 341-10 gives 0.30 √(E/Fy) = 7.22, which W12x40 exceeds too |

Not compared: the unbalanced vertical brace force on the beams (pp. 55-58; the
program does not add it), the brace-to-gusset connection (pp. 63-71); the program's gusset check needs the
gusset geometry, which the example takes from its own figures.

## Vol. 4, Design Example 3: buckling-restrained braced frames (BRBF)

The same building with seven one- and two-bay inverted-V BRB frames
(Figure 3-1), model `seaoc_v4_e3_brbf` in 3D: the braced frames only, on rigid
diaphragms, with the BRBs as trusses of area Keff Asc (Keff = 1.43, p. 91) and
the core areas of line 4 in every frame (Table 3-9). Beams W18x65 at every
level and the columns of Table 3-11; joints fixed, bases pinned (p. 91).

| Quantity | Manual | Program | | Note |
|---|---|---|---|---|
| Cs, V, k | 0.101, 730 kips, 1.12 (pp. 78-80) | 0.1014, 732.9 kips, 1.12 | ✓ | Ta = 0.74 s |
| Fx, 2nd floor to roof | 35, 75, 118, 164, 210, 128 kips (Table 3-4) | 34.7, 75.5, 118.9, 164.1, 210.7, 128.9 | ✓ | |
| Displacement at line 1, EQ X +e, 2nd floor to roof | 0.18, 0.36, 0.55, 0.76, 0.97, 1.10 in (Table 3-2) | 0.20, 0.41, 0.62, 0.86, 1.08, 1.22 | ≈ | +8 to +13 % |
| Displacement at line 5, the same | 0.22, 0.44, 0.68, 0.94, 1.19, 1.35 in | 0.24, 0.49, 0.75, 1.03, 1.30, 1.46 | ≈ | +8 to +11 % |
| δmax / δavg at the roof | 1.10 | 1.09 | ✓ | no torsional irregularity |
| Elastic storey drift, line 4, 1st to 6th | 0.23, 0.26, 0.26, 0.28, 0.27, 0.17 in (Table 3-12) | 0.23, 0.24, 0.25, 0.27, 0.26, 0.15 | ✓ | |
| Brace force, line 4, 1st to 6th | 159, 151, 135, 109, 72, 30 kips (Table 3-13) | 165, 151, 136, 107, 71, 27 | ✓ | |
| Tx, Ty | 0.97 s, 0.87 s (p. 76) | 0.868 s, 0.725 s | ≈ | see below |
| Largest drift ratio Cd δ / h | 1.4 / 144 = 0.010 (p. 92) | 0.009 | ✓ | |
| Redundancy ρ | 1.0 both ways (12.3.4.2 a, Table 3-3) | 1.3 in X, 1.0 in Y | ≈ | the program checks only 12.3.4.2 b (two perimeter bays), and X has one braced bay per side; (a) needs the brace-removal analysis the manual made. The ρ override sets 1.0 |
| Reentrant corner irregularity | exists (p. 76) | — | — | plan types 2 to 5 are not evaluated |
| Adjusted strengths ωRyPysc, βωRyPysc, 1st storey | 354.2, 368.4 kips (pp. 86, 88) | 354.2, 368.4 | ✓ | Design → BRB Braces, Ry Fysc = 46 ksi |
| φPysc, 1st storey | 0.9 × 38 × 5 = 171 kips (p. 84) | 171 | ✓ | |
| 2Δbm at 2 × design drift or 2 %, line 4, 1st to 6th | 2.17, 1.93, 1.83, 1.75, 1.69, 1.39 in (Table 3-14) | 2.25, 2.06, 1.93, 1.83, 1.76, 1.39 | ✓ | within 7 %: brace forces and drifts of the model |
| Column axial force by capacity (Emh), line 4, 1st to 6th | 785, 560, 357, 200, 88, −2 kips (Table 3-10: ΣβωRyPysc sin θ less the unbalanced-load reactions) | 785.5, 559.8, 357.1, 200.0, 88.1, −1.8 | ✓ | Steel Frame Check, F4.3 statics (`BRBF capacity`); the frames along Y do not yield in EQ X |
| Largest core strain | 1.3 % (Table 3-13) | 1.39 % | ≈ | the manual's own 1st storey value is 1.1 % × 1.23 = 1.35 %, printed as 1.3 %; the program flags it against the 1.3 % of the tests (strict xfail) |

**Periods.** The displacements agree within about 10 % and the model is, if
anything, the more flexible of the two, yet its periods are shorter than the
manual's. The manual's periods do not follow from its own displacements: a
Rayleigh quotient of Table 3-2 (average of lines 1 and 5) with the floor
weights and the forces of Table 3-4 gives T = 0.83 s in X, not 0.97 s, and the
same quotient on the model's displacements gives its own 0.87 s. The manual
says its periods are those of the "final design"; they cannot be reproduced
from the data it gives.

Not compared yet: the beam checks (pp. 85-88: the moment of the unbalanced
load is not added) and the column ratios (the model has no gravity cases);
the brace connections.

## Vol. 4, Design Example 4: special plate shear wall (SPSW)

Wall 5D (one bay of 15 ft, storeys of 12 ft 8 in) as the 2D tension-strip
model the manual uses for its deflections (p. 133), model `seaoc_v4_e4_spsw`:
ten 45° strips per panel of area 20.75 in × t_eff (perforated plates, Eq. F5-4),
the VBEs and HBEs of Figure 4-15, fixed joints and bases, loaded with the
wall's storey forces of Table 4-5. Only the strips in tension under the load
are modelled (the strip model gives compression strips no stiffness).

| Quantity | Manual | Program | | Note |
|---|---|---|---|---|
| Base shear on wall 5D | 207 kips (Table 4-5) | 206 kips | ✓ | the table rounds the storey forces |
| Elastic deflection, 2nd floor to roof | 0.28, 0.64, 1.06, 1.49, 1.92, 2.26 in (Table 4-13) | 0.22, 0.54, 0.90, 1.28, 1.64, 1.92 | ≈ | the model is 15 to 22 % stiffer; see below |
| Largest drift Cd δxe | 2.58 in ≤ 3.04 (p. 134) | 2.22 in | ✓ | both within 0.020 hsx |
| T of the final design | 0.92 s (p. 105) | 0.909 s | ✓ | a quarter of the floor mass on the wall |
| Web plate φVn, storeys 1-6, perforated plates of Table 4-6 (Design → SPSW Panels) | 250, 200, 179, 156, 99, 83 kips (Table 4-6) | 250, 200, 179, 157, 101, 84 | ✓ | the program takes the VBE depth of the model (15.0 in above storey 3) for Lcf, the manual 17 in |
| Web plate Vu (storey shear of the wall) | 207, 197, 175, 140, 93, 33 kips | 206, 196, 174, 140, 93, 33 | ✓ | Table 4-5 forces sum to 206 |
| Tension field on the VBE, F = Ry Fy tw (1 − 0.7 D/Sdiag) | 5.27, 4.22, 3.78, 3.28, 2.10, 1.76 kip/in (Table 4-7) | 5.27, 4.22, 3.78, 3.28, 2.10, 1.76 | ✓ | at 45° the VBE and HBE each take F/2 |
| HBE and VBE member design (Tables 4-8 to 4-12) | | — | — | not compared: the program gives the F5.3b loads (w, P(VBE), P(web), M(web)) and F5.5c (a) on the HBE, not the full combined member check of the manual |

**Deflections.** The manual does not publish its strip model beyond the strip
width, angle and effective thicknesses: the end conditions of the strips and of
the VBE bases, and whether it took clear or centre-line dimensions, are not
given. Its deflections are also not those of its period: a Rayleigh quotient
of Table 4-13 with a quarter of the floor weights gives 0.99 s, against the
0.92 s it reports (the program's model gives 0.91 s both ways). Pinned VBE
bases bring the 1st storey drift to 0.30 in (manual 0.28) and the roof to
2.01 in, with T = 0.94 s.

## Vol. 4, Design Examples 8 and 9: column base plates

Models `seaoc_v4_e8_smf_base` and `seaoc_v4_e9_brbf_base`: a W14x211 column
with the base plate of each example saved in Design → Base Plates, and static
cases whose base reactions are the manual's factored demands. The program's
check is AISC Design Guide 1 with ACI 318-19 Chapter 17 anchors.

**Example 8, SMF base** (Pu = 142 kips, Mu = 1155 kip-ft, Vu = 358 kips;
plate 32 × 32 × 2 3/4 in, eight 2 in F1554 Gr. 55 rods at f = 12 in).

| Quantity | Manual | Program | | Note |
|---|---|---|---|---|
| fp(max) with A2/A1 = 2.25 | 3.315 ksi (p. 259) | 3.315 ksi | ✓ | |
| e, Y, Tu (DG1 large moment) | 97.6 in, 5.85 in, 478.62 kips (pp. 259-260) | 97.6 in, 5.85 in, 478.7 kips | ✓ | |
| Rod tension / φRn | 120 / 133 kips (p. 261) | 0.903 | ✓ | |
| tp, compression side | 3.42 in (p. 262) | 3.416 in | ✓ | |
| tp, tension side | 2.56 in (p. 262) | 2.46 in | ≈ | DG1 3rd ed.: x = f − 0.95 d / 2 (program); the manual takes f − d/2 + tf/2 |
| Plate 2 3/4 in | adopted: tension side only, from tests (p. 262) | ratio 1.24 | ≈ | the program follows DG1, which takes the larger side |
| Shear 358 kips | friction (μ = 0.45) + rods, and a shear lug (pp. 264-269) | — | — | the program checks friction (μ = 0.55) or the rods; no shear lug |
| Anchorage | strut-and-tie with anchor plates (pp. 272-278) | ACI breakout NG | — | the program has only the ACI 318 Chapter 17 breakout of cast-in rods, without anchor reinforcement |

**Example 9, BRBF base** (pinned; compression 1656 kips, uplift 802 kips;
plate 28 × 22 × 2 1/2 in, six 1 1/2 in F1554 Gr. 105 rods at f = 10 in).

| Quantity | Manual | Program | | Note |
|---|---|---|---|---|
| tp under 1656 kips (concentric) | 2.26 in (p. 287) | 2.261 in | ✓ | |
| Rod tension | 802 / 6 = 133.6 kips (p. 292) | 401 kips per row of three | ✓ | |
| Plate bending over the rods | σ = 25 < 50 ksi (p. 292) | tp,req 2.03 in < 2.5 | ✓ | |
| Rod strength, 1 1/2 in Gr. 105 | 0.9 Fy As = 133 kips (p. 292) | φNsa = 124 kips, ratio 1.08 | ≈ | ACI 318 17.6.1 (0.75 × 0.75 Ab × futa); the manual's 0.9 Fy As is not the ACI rule |
| Breakout | not applicable: reinforcement engages the rods; punching 1245 > 802 kips (p. 294) | ratio 2.0 | — | anchor reinforcement is not modelled |
| Horizontal force 288 kips | HSS strut and slab dowels (p. 290) | — | — | not a base-plate check |

## Vol. 4, Design Example 7: steel deck diaphragms

Design → Deck Diaphragms computes the diaphragm forces Fpx of ASCE 7-16
12.10.1 from the ELF case and the level weights of the model, the shear,
chord and collector forces of a simple-span diaphragm, and the deck strength
and stiffness by the equations of the SDI Diaphragm Design Manual (4th ed.,
AISI S310). Its formulas reproduce DDM4 Example 17 and the control values of
DDM4 Table 11-5 (`tests/unit/test_deck_diaphragm.py`), and Fpx on the
Appendix 1 building follows Eq. 12.10-1 to 12.10-3
(`tests/integration/test_deck_diaphragms.py`). Example 7A (bare roof deck,
flexible) is compared below; Example 7B (concrete-filled deck, rigid, forces
from the manual's ETABS model) is outside the program, which has no filled
deck. The program also computes the strength of
the collector W18x46 on grid 4 at the 2nd floor of Example 7B (no example
model; `tests/unit/test_seaoc_v4_e7_collector.py`).

DDM4 Example 17 prints a plate buckling strength of 11,032 plf: it takes the
inertia `I` instead of `I³` inside Eq. 2.3-2, which gives 4,821 plf (the
manual's own tables use `I³`). It does not change the example, which the
connections govern.

| Quantity | Manual | Program | | Note |
|---|---|---|---|---|
| Composite φMn, b = 90 in, ΣQn = 264 kips | a = 1.15 in, 549.6 kip-ft (p. 253) | 1.15 in, 538.4 kip-ft | ✓ | the manual interpolates AISC Manual Table 3-19 |
| Axial φPn, braced at mid-span | 262 kips, constrained-axis torsional buckling (p. 252) | 157 kips, minor-axis buckling over 15 ft | ≈ | the program has no constrained-axis buckling (top flange held by the deck), so it is conservative |
| H1-1a with Pu = 82.5 kips, Mu = 141.6 kip-ft | 0.54 (p. 253) | 0.76 | ≈ | from φPn above |
| Fpx, Eq. 12.10-1, 2nd to roof, from the Fx of Table 7A-1 | 132, 153, 176, 200, 227, 130 kips (Table 7A-2) | 132, 153, 176, 200, 227, 130 | ✓ | `tests/unit/test_deck_diaphragm.py` |
| Fpx,des (limits 0.2 / 0.4 SDS Ie wpx) | 263 at every floor, 131 at the roof | 263, 131 | ✓ | the lower limit governs (R = 8) |
| Fpx from the program's own ELF case (`seaoc_v4_e1_smf`) | | 0.87 × the values above, same Fpx,des | ≈ | that model's ELF base shear is 631 kips (its own period and R); Example 7A takes Ta = 0.74 s, V = 723 kips |
| Collector level force, Ω0 = 2.5, 2nd to roof | 330, 383, 440, 500, 526, 262 kips (Table 7A-4) | 330, 383, 440, 500, 526, 262 | ✓ | max(Ω0 Fx, Ω0 Fpx, Fpx,min) ≤ Fpx,max |
| Roof N-S: end shear on grids A and F | 65.5 kips (Fig. 7A-5) | 65.5 | ✓ | Fpx/2 |
| Roof N-S: unit shear on grid A (D = 60 ft) | 1201 plf (Table 7A-3) | 1092 plf | ≈ | the manual adds 10 % for accidental torsion, which ASCE 7 does not require for a flexible diaphragm |
| Roof N-S: chord force on grids 1 and 5 (D = 120 ft) | 22.3 kips (M = 2676.5 kip-ft) | 20.5 kips (M = 2456) | ≈ | the program spreads Fpx uniformly over the span; the manual loads the 60 ft deep ends with half the 120 ft middle (tributary depth), 8 % more moment |
| Deck capacity | evaluation report value, 1500 plf (ASD) | — | — | the manual takes a manufacturer's report (top seam welds), not the SDI equations; not compared |

## Vol. 4, Design Example 5: eccentrically braced frames (EBF)

The Appendix 1 building with two EBF elevations, analysed as the manual does
(p. 168): each elevation alone as a 2D frame with the preliminary sizes of
Figure 5-8, loaded with 0.52 Fi (Table 5-3). Models `seaoc_v4_e5_ebf` (the
inverted V of grid A, a link at every floor) and `seaoc_v4_e5_ebf_x` (the
two-storey X of grid 1, links at the 2nd, 4th and 6th floors); built-up
links of Table 5-8 as I sections; link lengths e of Table 5-20; joints fixed,
braces pinned at the columns, bases pinned; every member deforms in shear;
half of each floor's weight on each frame (so each model's ELF is half the
building's). No gravity: the comparison is of
QE.

| Quantity | Manual | Program | | Note |
|---|---|---|---|---|
| Cs, V, k with T = Tmax = 1.04 s | 0.072, 521 kips, 1.27 (pp. 154-155) | 0.0721, 521.5 kips, 1.27 | ✓ | Eq. 12.8-3 |
| Fx, 2nd floor to roof | 20, 49, 81, 117, 156, 98 kips (Table 5-1) | 20.2, 48.7, 81.4, 117.4, 155.8, 98.0 | ✓ | |
| Frame share 0.52 Fi | Tables 5-2, 5-3 | — | — | the manual's hand distribution on a rigid diaphragm; the model applies it as given |
| Periods, inverted V / two-storey X | 1.16 s / 1.25 s (p. 168) | 1.224 s / 1.157 s | ≈ | the same pair, swapped: see below |
| Design storey drift Cd δxe, inverted V, storeys 1-6 | 1.39, 1.60, 1.66, 1.88, 1.66, 1.04 in (Table 5-13) | 1.19, 1.34, 1.39, 1.80, 1.47, 0.87 | ≈ | the manual's are 4 to 20 % larger: see below |
| The same, two-storey X | 1.09, 1.61, 1.44, 1.66, 1.85, 1.57 in | 0.95, 1.36, 1.22, 1.38, 1.39, 1.12 | ≈ | 14 to 40 % larger in the manual |
| δxe, inverted V, 1st storey | 0.348 in (p. 168) | 0.296 in | ≈ | |
| Drift limit 0.020 hsx = 2.88 in | met (Table 5-13) | met, 1.80 in largest | ✓ | |
| Link rotation γp, 2nd floor | 0.05 rad (p. 171) | 0.046 rad | ✓ | (L/e)(δx − δxe)/h from the program's drift |
| Link, 2nd floor, QE: V, M | 102 kips, 216 kip-ft (Table 5-15) | 107.2 kips, 214.4 kip-ft | ✓ | V 5 % higher |
| Beam outside the link, QE: P, V, M | 138 kips, 11.6 kips, 115 kip-ft (Table 5-16) | 137.4 kips, 12.7 kips, 125 kip-ft | ≈ | V and M 9 % higher |
| Brace BR-1, QE: P, V, M | 182 kips, 5.0 kips, 101 kip-ft (Table 5-17) | 182.3 kips, 5.0 kips, 89.3 kip-ft | ≈ | the link end moment (214 kip-ft) splits 42 % / 58 % between brace and beam, the manual's 47 % / 53 % |
| Column C-1, QE: P, V, M | 339 kips, 3.0 kips, 38 kip-ft (Table 5-18) | 337.3 kips, 1.8 kips, 21.5 kip-ft | ≈ | P agrees; the moment depends on how the joints are modelled, which the manual does not say (its own p. 177 says 15 % of the link moment, 50.4 kip-ft) |
| W10x77 brace, Lb = 17 ft: φPn, φMnx | 649 kips, 335 kip-ft (p = 1.54e-3, bx = 2.65e-3, p. 176) | 651.3 kips, 335.6 kip-ft | ✓ | AISC 360 E3, F2 |
| W12x96 column, Lb = 11 ft: φPn, φMnx | 1110 kips, 552 kip-ft (p = 0.901e-3, bx = 1.61e-3, p. 178) | 1110.5 kips, 550.8 kip-ft | ✓ | |
| Link, 2nd floor (W10x68, e = 48 in): Vp, Vmh = 1.25 Ry Vp | 125 kips, 172 kips (pp. 165, 170) | 124.9 kips, 171.8 kips | ✓ | Design → EBF Links (F3.5b, F3.3) |
| Amplification α = Vmh / VQE, 2nd-floor link | 1.69 (p. 174), 1.48 with 0.88 (p. 172) | 1.60, 1.41 with 0.88 | ≈ | the link shear VQE: 107 kips in the model, 102 in the manual |
| Brace BR-1 by capacity, PEmh | 1.69 × 182 = 308 kips (p. 174) | 292 kips | ≈ | Steel Frame Check, `EBF capacity`: the 5 % of α |
| Beam outside the link by capacity, PEmh | 1.48 × 138 = 204 kips (p. 172) | 194 kips | ≈ | 0.88 α (F3.3 exception (a)) |
| Column C-1 by capacity, PEmh, 1st storey | 0.88 × 603.5 = 531 kips (p. 165) | 591 kips | ✓ | Σ Vmh / Σ VQE of the links above times the analysis force; AISC 341-22 has no 0.88 for columns (341-10 F3.3 did), so 591 compares with 603.5 |
| Stability coefficient θ | 0.05 to 0.07 (Table 5-14) | — | — | the model carries no gravity |

**Periods and drifts.** The member forces agree within a few percent and the
two periods are the manual's pair, but the manual gives 1.16 s to the inverted
V and 1.25 s to the X, and the program the opposite. A Rayleigh quotient of
the manual's own drifts (Table 5-13 divided by Cd, the loads 0.52 Fi of Table
5-1 and half of each floor's weight) gives 1.31 s for the inverted V and
1.26 s for the X: the inverted V is the more flexible in the manual too, so
the two periods of p. 168 look swapped. The same quotient also shows that the
manual's drifts do not follow from its periods (1.31 s against 1.16 s): they
are about 15 to 18 % larger than a model with those periods gives. The
program's drifts and periods agree with each other (Rayleigh 1.218 s and
1.146 s against eigenvalues 1.224 s and 1.157 s). Something in the manual's
drift analysis, which it does not describe, made it softer than its modal
analysis; the program's analysis of the published frames is consistent.

## Vol. 4, Design Example 6: multi-panel ordinary concentrically braced frame (OCBF)

A one-storey warehouse (not the Appendix 1 office): 200 × 300 ft, 60 ft high,
W = 1770 kips, R = 3.25, Ω0 = 2. Model `seaoc_v4_e6_ocbf` in 2D: braced frame
BF-1 with its final sizes (Figure 6-11: W30x211 columns, HSS6x6x3/8 beams, X
braces HSS4-1/2x4-1/2x1/2 in the two lower panels and x3/8 in the top one),
braces pinned at the ends and continuous at the crossing, beams pinned, bases
pinned; `seaoc_v4_e6_ocbf_cantilever` is the same frame without the braces of
the critical (top) panel, for the cantilever analysis of p. 205. The frame carries W/4 as mass, so the
program's ELF is the frame's force.

| Quantity | Manual | Program | | Note |
|---|---|---|---|---|
| V and the frame's share | 545 kips (Eq. 12.14-11), 136.2 kips per frame (p. 196) | Cs = 0.308, 136.15 kips | ✓ | the program has no Simplified procedure (12.14); on the plateau the ELF gives the same SDS / R |
| Period | Tmax = 0.60 s recommended, "verify later" (p. 195) | 0.595 s | ✓ | below Ts = 0.60 s: Sa = SDS holds |
| Brace force, QE | 68.1 √2 = 96.3 kips (p. 197) | 93.0 to 98.6 | ✓ | the continuous columns take a little shear |
| Column axial force, QE | 408.6 kips (p. 198) | 408.5 kips | ✓ | base reaction |
| 1.4D + 0.5L + Ω0 QE, 0.7D − Ω0 QE | 856.7, −798.4 kips (p. 198) | 856.4, −798.2 | ✓ | |
| Brace HSS4-1/2x4-1/2x3/8, KL = 14.1 ft: Pu / φcPn | 96.3 / 114.4 = 0.84 (p. 198) | 0.83 | ✓ | steel frame check, combinations with ρ = 1 |
| Beam HSS6x6x3/8: φMn | 54.6 kip-ft (p. 202) | 54.5 kip-ft | ✓ | |
| Beam axial force with the compression braces left out | 136.2 kips (p. 201) | 134.8 kips | ✓ | with both braces the beams carry nothing |
| Cantilever column (top-panel braces out), 1.4(D + SW) + 0.5L + Ω0 QE: M, P | 2750 kip-ft, 46 kips (p. 206) | 2724 kip-ft, 45.8 kips | ✓ | |
| The same, lower down | "only 200 k-ft" (p. 206) | 244 kip-ft at the first panel point | ≈ | |
| W30x211: φMn, H1-1b | 2820 kip-ft, 0.99 (p. 206) | 2816 kip-ft, 0.98 | ✓ | |
| W30x211: φPn | 2530 kips (strong axis, KL = 40 ft, p. 206) | 1984 kips | ≈ | the model braces the weak axis at the panel points (20 ft), which governs; braced at 10.8 ft or less the program gives 2534 kips. The manual says the column "will be braced out of plane" without the spacing |
| δxe at the panel points | 0.7, 1.5, 2.58 in (Table 6-3) | 0.28, 0.63, 1.06 | ≈ | see below |
| OCBF brace slenderness | KL/r = 101 < 200 (p. 198) | F1.5b not applied (X braces) | ✓ | AISC 341 F1.5b limits braces in V or inverted-V frames only; the program finds V braces from the joints (a brace meeting a beam away from the columns, braces from one side) |
| Multi-tiered OCBF provisions | not in AISC 341-10 | noted, not checked | — | AISC 341-16 F1.4c; the program's report says it does not check them |
| Critical panel, column moments from brace yielding | pp. 202-206 | — | — | needs a nonlinear analysis |

**Drifts.** With both braces of every X the frame is 2.4 times as stiff as
Table 6-3. The manual's displacements are those of the frame without the
compression braces: leaving out the brace of each X that is in compression
gives 0.68, 1.41 and 2.20 in with the final W30x211 columns, and 0.71, 1.56
and 2.53 in with the preliminary W21x111 turned weak axis in the plane (p. 200)
— within 5 % of the manual's 0.7, 1.5 and 2.58 in. That is the assumption the
manual makes for the beams (p. 201), and its drift run seems to have kept it,
on the preliminary columns. The program's analysis of the frame as drawn is
not what differs.

## Vol. 3, Design Example 1: special reinforced concrete wall

An eight-storey cantilever wall, 30 ft 6 in × 20 in, f'c = 5 ksi, fy = 60 ksi,
with the forces of Table 1-1 (p. 3) from a linear analysis the manual gives.
Model `seaoc_v3_e1_wall`: the wall as a stack of eight frame members in 2D
(storey heights from the moments of Table 1-1: 17.9 ft at the bottom, 11.07 ft
above), the dead, live and storey loads of Table 1-1, the combinations of p. 4
(1.41D + 0.5L ± E, 0.686D ± E) and the wall saved with the design settings:
fifteen #11 at each end (three at 3 in, then two at 12 to 57 in, p. 9), 27 #8
per curtain at 9 in, horizontal #7 at 6 in each face (the bottom storey of
Table 1-7) and δu = Cd δe = 5 × 1.55 in (p. 22). The manual follows ACI 318-11
and the SEAOC Blue Book; the program ACI 318-19, which made the Blue Book's
shear amplification part of the code (18.10.3) and changed the boundary
element trigger (18.10.6.2).

| Quantity | Manual | Program | | Note |
|---|---|---|---|---|
| Base actions Pu, Mu, Vu | 1060 kips, 73,000 kip-ft, 1420 kips (p. 4) | 1056, 73,340, 1420 | ✓ | storey heights rebuilt from the moments |
| Web ratio ρℓ | 0.0088 (p. 6) | 0.00878 | ✓ | |
| Neutral axis depth at Pn = 1180 kips | 57.6 in (p. 10) | 57.7 in at Pu = 1060 | ✓ | |
| φMn at the base | 77,900 kip-ft by hand, 78,100 by spreadsheet (pp. 10-11) | 77,150 kip-ft | ✓ | the hand calculation takes every bar as yielding |
| ωv | 1.3 + 8/30 = 1.57 (p. 19) | 1.567 | ✓ | ACI 318-19 18.10.3.1.3 (ns ≥ 0.007 hwcs = 8.0) |
| Mpr at Pu = 2320 kips (1.25 fy) | 120,000 kip-ft (Table 1-6) | 111,900 kip-ft | ≈ | strain compatibility on the section of Figure 1-3; the manual's value needs about 3300 kips. So Ωv = 1.53, not 1.64 |
| Amplified shear at the base | Vu* = 3670 kips (p. 19) | Ve = Ωv ωv Vu = 3394 kips | ≈ | from Mpr above |
| φVn with #7 at 6 in | 4070 kips (Table 1-7) | 3086 kips | ✗ (manual) | the manual's own cap of p. 18, Vn ≤ 8 √f'c Acv = 4140 kips, is left out of Table 1-7; with it, φVn = 0.75 × 4140 = 3105 kips and #7 at 6 in does not carry 3394 or 3670 kips |
| Special boundary elements | not required: c = 80 in < ℓw / (600 δu/hw) = 87.1 in (p. 22) | required: c = 71.3 in > ℓw / (600 · 1.5 δu/hwcs) = 60.1 in | ≈ | ACI 318-19 multiplies δu by 1.5 (and takes δu/hwcs ≥ 0.005, not 0.007). Under ACI 318-11 the program's c is not beyond 87.1 in either. The manual's c = 80 in at Pu = 2320 kips does not follow from its section (71.3 in; 78.5 in with 1.25 fy) |
| Boundary element extent | c − 0.1ℓw = 43.4 in with c = 80 (p. 23) | max(c − 0.1ℓw, c/2) = 35.7 in, over ℓw = 366 in up | ≈ | from c |
| Ties where special elements are not required | ρ = 0.010 > 400/fy, ties at 8 in (p. 23) | ties needed, s ≤ 8 in above the boundary element | ✓ | Table 18.10.6.5(b) |
| Sliding shear | φVn = 0.75 × 6430 kips (p. 21) | 0.75 × 6430 | ✓ | 22.9 with μ = 1.0 and Nu = 0.686 PD |
| Bar cut-offs and lap splices | Part 5 | — | — | development and splice lengths are not computed |

## Vol. 3, Design Example 2: wall with coupling beams

A six-storey wall of three piers on grid lines C, D and E (26 ft apart) joined
by nine diagonally reinforced coupling beams, 72 in clear, 16 in wide, 72 in
deep (120 in at the 2nd floor), f'c = 4 ksi, fy = 60 ksi (Figure 2-1, p. 30).
Model `seaoc_v3_e2_coupled_wall`: a wide-column frame in 2D, the piers on their
centroids (10 ft piers with a 24 in column on the grid line: centroid 4.13 ft
from it, as the eccentricities of Table 2-3; the 20 ft D pier below the 4th
floor, a 10 ft D pier above it and no E pier there), the beams on their axes
below each floor with stiff offsets to the piers, 0.3 EI of the piers and 0.1
of the beams (flexure and shear, p. 29), the floors tying the piers in X, the
lateral forces of Figure 2-1 and the coupling beams saved with the diagonal
bars of Table 2-1 and the whole-section confinement of Part 9.4. The manual's
analysis is an ETABS model that is not published; gravity is added by hand
there and is left out here.

| Quantity | Manual | Program | Agrees | Note |
|---|---|---|---|---|
| Storey displacements, QE | 0.176, 0.358, 0.556, 0.912, 1.30, 1.66 in (Figure 2-2) | 0.135, 0.333, 0.550, 0.888, 1.258, 1.567 in | ✓ | within 8 % from the 3rd floor up; the 2nd floor 23 % lower |
| Earthquake axial force of pier C, Σ Vu of the C-D beams | 1600 kips (Figure 2-2) | 1904 kips | ≈ | the wide-column model couples the piers 19 % more |
| Vu of each coupling beam | 151 to 454 kips (Table 2-1) | 254 to 421 kips | ✗ | the distribution depends on the model (beam flexibility inside the piers, rigid offsets): within ±25 %, the roof beam 265 vs 151 kips; xfail |
| Diagonal bars required (18.10.7.2) | 4 of 9 beams, Vu > 4√f'c Acw (Table 2-1) | the same four with the manual's Vu | ✓ | 0.33λ√f'c Acw in MPa is 4√f'c Acw in psi |
| Vn = 2 Avd fy sin α ≤ 10√f'c Acw | φVn = 175 to 495 kips (Table 2-1) | Vn × 0.75 within 1 % | ✓ | the manual takes φ = 0.75; ACI 318-19 21.2.4.4 (and 318-11 9.3.4) take 0.85, so the program's φVn is 13 % higher |
| φVn / Vu with the manual's Vu | 0.99 to 1.23 | 1.12 to 1.39 | ✓ | from φ; with the program's own Vu four beams exceed 1.0 (roof 1.34) |
| Whole-section confinement Ash (Part 9.4) | 0.336 and 2.83 in² at s = 4 in (p. 67) | 0.336 and 2.83 in² | ✓ | 18.10.7.4(d); legs at 7.9 in ≤ 200 mm |
| Confinement of each diagonal group (Part 9.3) | 0.216 and 0.348 in² (p. 64) | 0.216 and 0.348 in² | ✓ | 18.10.7.4(c), unit test |
| Wall piers: P-M, Mpr, plastic mechanism, shear | Parts 5 to 8 | — | — | the piers are flanged sections (a column at one end); the wall check takes rectangular sections only |
| Development of the diagonals (1.25 ld) | Part 9.1 | — | — | not computed |

## Vol. 3, Design Example 5: cast-in-place piles

A 16 in drilled pile, 48 ft long, six #6 bars and a #3 spiral at 4 in, f'c = 5
ksi, fy = 60 ksi, Site Class D, SDC D (pp. 105-112). The manual's lateral
analysis is LPILE on soil properties it does not publish, so there is no
`.osmodel` of the example: the section quantities are compared in
`tests/unit/test_aci318_piles.py`, and `tests/integration/test_concrete_piles.py`
runs the same pile on assumed 50 pci springs with the head fixed against
rotation and the Table 5-6 load of 240 kips and 18.2 kips, to check the chain
from the forces along the pile to Table 18.13.5.7.1 (Design → Concrete Piles).

| Quantity | Manual | Program | Agrees | Note |
|---|---|---|---|---|
| Bar circle radius | 4.25 in (Figure 5-6) | 4.25 in | ✓ | 3 in clear to the spiral |
| φPn,max | 521 kips (p. 109) | 521 kips | ✓ | the 3.6 in clear pitch exceeds 75 mm (25.7.3.1), so tied factors |
| P-M design points of Table 5-6 | inside the diagram (Figure 5-4) | inside | ✓ | fibre interaction diagram |
| φVn, Nu = 0 | 53.4 kips (p. 111) | 53.9 kips | ✓ | d = 0.8D; 1 % |
| 0.4 Mcr (flexural length) | 85 kip-in (p. 111) | 85.3 kip-in | ✓ | 0.62λ√f'c Sm |
| Transverse ρs and spacing | 0.011 ≥ 0.005, s ≤ 4 in (Table 5-8) | the same | ✓ | SDC D: half of 0.12 f'c/fyt |
| Minimum reinforced length | 24 ft = L/2 (p. 108) | 288 in | ✓ | L/2 governs over 3D, 3.5 m and the flexural length |
| Moments and shears along the pile | LPILE (Table 5-6) | — | — | soil not published; springs assumed in the integration test |
| Development length of the bars | Part 7 | — | — | not computed |

## Vol. 1 in short

Thirteen code-application examples of Volume 1 (ASCE 7-10 chapter 12) are rebuilt as
models whose analysis produces the manual's quantities: where the manual only
gives displacements or rigidities, the storey or wall stiffnesses are solved so
that the program's own ELF and ±e cases reproduce them, and the program's
storey checks then run on the result. Forces and displacements agree with the
manual in every example. Three differences found by the validation are fixed
(algebraic average of the two ends for Ax and the 1a/1b ratio, Example 12; the
case spectrum past TL, Example 2; the scale check with Ie/R in the case's scale
factor, Example 37), and the tests now assert the manual's values.

- — Not computed: the drift limit divided by ρ (Example 44, typed by hand),
  the removal analysis of 12.3.4.2 a for ρ (Example 26), Ax applied to the
  eccentricity (Example 33, typed by hand), a base level above the lowest node
  for hn (Example 31), drift scaling of 12.9.4 (Example 37).
- ≈ Edition: ASCE 7-16 scales a response spectrum to 100 % of V, ASCE 7-10 to
  85 % (Example 37: 1.215 / 1.362 = 1.03 / 1.16 ÷ 0.85).
- Manual: the Example 34 table (p. 97) is not consistent with the centres of
  mass of p. 96; the model moves the centres of mass to reproduce the table.

## Vol. 1, Design Example 2: design response spectrum

ASCE 7 design spectrum with SDS = 0.55 g, SD1 = 0.34 g, TL = 8 s (pp. 3-5).
Model `seaoc_v1_e2_spectrum`: the spectrum as an ASCE 7-16 target spectrum, the
case spectrum the program makes from it, and ten independent one-degree-of-freedom
oscillators (100 kips each, stiffness chosen for T = 0.05, 0.12, 0.62, 0.75, 1,
1.5, 2, 4, 8 and 10 s) under a modal response spectrum case, so each
oscillator's peak displacement must be Sa g / ω² and its base shear W Sa. The
manual gives no structure; the oscillators are the model's assumption (a ground beam between their
fixed bases makes it one structure for Check Model and carries nothing).

| Quantity | Manual | Program | | Note |
|---|---|---|---|---|
| T0 = 0.2 SD1 / SDS | 0.12 s (p. 3) | 0.1236 s | ✓ | |
| Ts = SD1 / SDS | 0.62 s (p. 3) | 0.618 s | ✓ | |
| Sa at T = 0, 0.62, 0.75, 1, 1.5, 2, 4, 8 s | 0.22, 0.55, 0.45, 0.34, 0.23, 0.17, 0.09, 0.04 g (p. 4) | 0.220, 0.548, 0.453, 0.340, 0.227, 0.170, 0.085, 0.0425 g | ✓ | target spectrum, Eqs. 11.4-5 to 11.4-7 |
| Sa at T = 0.12 s | 0.55 g (p. 4) | 0.540 g | ≈ | 0.12 s is just below the exact T0 = 0.1236 s, on the rising branch; the manual rounds T0 |
| Sa at T = 10 s (target spectrum) | 0.03 g (p. 4) | 0.0272 g | ✓ | Eq. 11.4-7 |
| Oscillators up to TL: peak displacement, base shear | — | Sa g / ω² and W Sa within 0.1 % | ✓ | e.g. T = 1 s: 3.325 in, 34.0 kips |
| Response spectrum case at T = 10 s (beyond TL) | 0.03 g (p. 4) | 0.0272 g (base shear 2.72 kips) | ✓ | see below |

### The spectrum case beyond TL

A response spectrum case clamps Sa beyond the last period of its table. The
table made from an ASCE 7 target (`target_to_case_spectrum`) used to stop at
TL, so a mode with T > TL got Sa(TL), 56 % too much at 10 s here. It now goes
on along SD1 TL / T² to 4 TL, and the 10 s oscillator gets the manual's value.

## Vol. 1, Design Example 12: torsional irregularity 1a / 1b

The example gives only the elastic displacements of the two ends of a
three-storey SMF building under the design forces with accidental torsion
(p. 32). Model `seaoc_v1_e12_torsional_irregularity`: rigid floors on two
moment-frame lines L and R 100 ft apart, each a storey spring (a column held
against rotation at the floors, `k = 12 E I / h³`); the program generates the
ASCE 7 forces (`EQ X`, `EQ X ±e`, ±5 ft) and the stiffness of each line is set
so that `EQ X +e` drifts 1.00 / 1.20 in (L / R) in storey 1 and 0.20 / 0.70 in
in storey 2. Weights, storey heights, the spectrum and the third storey are
assumed (script docstring). SDC D, Cd = 5.5.

| Quantity | Manual | Program | | Note |
|---|---|---|---|---|
| δL,1, δR,1, δL,2, δR,2 (`EQ X +e`) | 1.00, 1.20, 1.20, 1.90 in (p. 32) | 1.00, 1.20, 1.20, 1.90 in | ✓ | by construction of the model |
| Δmax / Δavg, second storey | 0.70 / 0.45 = 1.55 (p. 33) | 1.556 | ✓ | |
| Irregularity, second storey | Types 1a and 1b (p. 34) | H1b | ✓ | |
| A2 = (δmax / 1.2 δavg)² | 1.04 (p. 34) | 1.043 | ✓ | |
| A1 | — (not computed) | 1.0 | | (1.20 / 1.32)² < 1, not less than 1.0 |
| δavg with ends moving opposite ways | algebraic, 0.70 in for δL = -0.40, δR = 1.80 in (commentary, p. 35) | 0.70 in, Ax = 3.0 | ✓ | see below |
| ρ | — | 1.3 | ✓ | 12.3.4.2: extreme torsional irregularity |

The storey checks also flag storey 1 as an extreme soft storey (V1b): that
follows from the example's displacements (storey 1 drifts more than twice
storey 2) and is not discussed by the example.

### δavg when the ends move opposite ways

The manual's commentary says that when one end moves backwards the average of
Eq. 12.8-14 and Table 12.3-1 is algebraic: for δL = -0.40 and δR = 1.80 in,
δavg = 0.70 in, so A = (1.80 / 0.84)² = 4.6, capped at 3.0. The program took
the mean of the absolute values (1.10 in, A = 1.86, unconservative) until the
validation; it now takes the algebraic average (a pure rotation, average zero,
is an unbounded ratio: extreme torsional irregularity).

## Vol. 1, Design Example 18: soft storey, vertical irregularity types 1a and 1b

Five-storey concrete SMF in SDC D, first storey 12 ft, the others 10 ft, with
the elastic floor displacements under the ELF forces 0.71, 1.08, 1.45, 1.75 and
2.02 in (Figure 18-1, p. 44). Model `seaoc_v1_e18_soft_storey`: a shear stick
whose ELF case gives those displacements exactly. The manual gives neither the
weights nor the forces, only a triangular pattern, so the model assumes 1000
kips per floor and the program's ELF with T = 0.5 s (k = 1, forces proportional
to height); each storey's stiffness is the ELF storey shear over the manual's
storey drift. Design → Storey Seismic Checks then runs on it (Cd = 5.5).

| Quantity | Manual | Program | | Note |
|---|---|---|---|---|
| Floor displacements δxe | 0.71, 1.08, 1.45, 1.75, 2.02 in (Fig. 18-1) | 0.71, 1.08, 1.45, 1.75, 2.02 in | ✓ | by construction of the model |
| Storey drift ratios, 1st to 5th | 0.00493, 0.00308, 0.00308, 0.00250, 0.00225 (Table 18-1) | the same | ✓ | |
| Exception 1 (drift ratio > 130 % of the storey above) | 1.60, does not apply (p. 46) | 1.60, does not apply | ✓ | |
| First storey against the storey above | drift ratios: 0.625 (1a yes, 1b no) | stiffness: K1/K2 = 0.563 (1a and 1b) | ≈ | see below |
| First storey against the three above | drift ratios: 0.586 (1a and 1b) | stiffness: 0.642 (1a and 1b) | ≈ | |
| Verdict, first storey | extreme soft storey, 1b (pp. 46-47) | V1b | ✓ | |
| Storeys 2 to 5 | regular (Tables 18-1, 18-2) | regular | ✓ | |
| Redundancy ρ | — | 1.3 | — | not part of the example; a 2D stick has no perimeter bays |

### Why the ratios differ but the verdict does not

Table 12.3-2 defines the soft storey by storey **stiffness**. The manual uses
the drift-ratio comparison it describes as equivalent (pp. 44-45); the program
computes the stiffness V/Δe of every storey from the ELF case. The two are the
same only when adjacent storeys carry the same shear. Here the first storey
carries 625 kips against 578 in the second, so its stiffness ratio (0.563) is
lower than its drift ratio (0.625) and it fails the 60 % test as well. Both
methods find an extreme soft first storey (1b), permitted in SDC D and
requiring a modal analysis by Table 12.6-1.

## Vol. 1, Design Example 26: redundancy factor ρ

One-storey concrete shear wall building, eight equal walls, two on each side
of a square plan (pp. 67-71). Models `seaoc_v1_e26_redundancy` and
`seaoc_v1_e26_redundancy_wall_c_removed` (the removal of 12.3.4.2 a): each wall
a storey spring of the same stiffness, in its own plane only, under the
program's ELF along Y with ±5 % eccentricity. Plan size (60 ft), stiffness
and weight are assumed; the percentages do not depend on them. SDC D.

| Quantity | Manual | Program | | Note |
|---|---|---|---|---|
| Wall shares, all walls | 26.25 % / 23.75 % per wall, 1.25 % across (Fig. 26-2 a) | 26.25 / 23.75 / 1.25 % | ✓ | `EQ Y +e` |
| Line share, all walls | 52.5 % (p. 69) | 52.5 % | ✓ | |
| Wall shares, wall C removed | 42 % on D, 29 % on A and B, 6.5 % across (Fig. 26-2 b) | 42.0 / 29.0 / 6.5 % | ✓ | `EQ Y +e` |
| Stronger line, wall C removed | 62 % (p. 69) | 62.0 % | ✓ | the `-e` case |
| Increase on the worst wall, loss of strength (elastic method) | 1.6, 37.5 % (p. 69) | 1.600, 37.5 % | ✓ | from the two models' wall shears |
| Extreme torsional irregularity with C removed | none, 0.325 Rn / Ka extra at the edge (plastic mechanism, p. 71) | none, Δmax / Δavg = 1.18 | ✓ | different measures (plastic vs elastic with ±e), same verdict |
| Perimeter bays, 12.3.4.2 b | fewer than two (wall length 15 ft < height 18 ft) | 0 per side | ✓ | both fail condition b; the program does not count wall length / height |
| ρ | 1.0 by 12.3.4.2 a (p. 71) | 1.3 | ≈ | the program does not run the removal analysis of 12.3.4.2 a; its note asks the engineer to show Table 12.3-3 holds and set ρ = 1.0 in the settings, which the second model allows |

## Vol. 1, Design Example 30: seismic base shear

Five-storey steel SMF, SDC D, SDS = 0.45 g, SD1 = 0.28 g, Ie = 1, R = 8,
W = 1626 kips, hn = 60 ft, TL = 8 s, S1 = 0.21 g (pp. 80-82). Model
`seaoc_v1_e30_base_shear`: a cantilever storey stick (five storeys of 12 ft,
the weight shared equally between the floors, both assumptions) with the ELF
case the program computes, T being the program's approximate period for the
model's height. The stick is statically determinate, so the base shear it
carries does not depend on its notional section.

| Quantity | Manual | Program | | Note |
|---|---|---|---|---|
| Ta = Ct hn^x | 0.74 s (p. 81) | 0.7404 s | ✓ | Ct = 0.0724 for metres |
| Cs, Eq. 12.8-2 | 0.0562 (p. 81) | 0.05625 | ✓ | |
| Cs, Eq. 12.8-5 minimum | 0.0198 (p. 81) | 0.0198 | ✓ | |
| Cs (Eq. 12.8-3 governs) | 0.047 (p. 81) | 0.0473 | ✓ | |
| V = Cs W | 76.4 kips (p. 82) | 76.9 kips (ELF) and as base reaction of the analysis | ✓ | the manual rounds Cs to 0.047 |
| k, storey forces | — | k = 1.12; 4.4, 9.6, 15.1, 20.9, 26.8 kips | — | not in the example |

## Vol. 1, Design Example 31: approximate fundamental period

Ta = Ct hn^x for five structures (pp. 83-86). The program's Ct are ASCE 7-16's
for hn in metres (0.0724, 0.0466, 0.0731, 0.0488), the manual's are for feet
(0.028, 0.016, 0.030, 0.020): the program converts the height, not Ct. Model
`seaoc_v1_e31_approximate_period`: structure 1 (steel SMF, 96 ft above grade,
22 ft basement) as a storey stick with its basement, eight storeys of 12 ft
assumed; the other four need only a height and a system.

| Quantity | Manual | Program | | Note |
|---|---|---|---|---|
| 1. Steel SMF, hn = 96 ft | 1.08 s (p. 83) | 1.078 s | ✓ | with hn typed in |
| 2. Concrete SMF, hn = 33 ft | 0.37 s (p. 84) | 0.372 s | ✓ | |
| 3. Steel EBF, hn = 44 ft | 0.51 s (p. 85) | 0.512 s | ✓ | |
| 4. Masonry shear walls, hn = 29 ft ("all other") | 0.25 s (p. 85) | 0.250 s | ✓ | |
| 5. Tilt-up, hn = 20 ft ("all other") | 0.19 s (p. 86) | 0.189 s | ✓ | |
| hn read off the model with its basement | 96 ft, base at grade (p. 84) | 118 ft, Ta = 1.27 s | ≈ | see below |

### Why the model's own height differs

The *Approximate* button of Define → Seismic Loads takes hn as the highest node
minus the lowest (`building_height`), and the ELF heights hx are also measured
from the lowest node (`base_elevation`). A model that includes a basement whose
walls the engineer takes as rigid therefore gets hn = 118 ft and Ta = 1.27 s
instead of 1.08 s; there is no setting for a base level above the lowest node.
The workaround is to type T (and so Ta) in the dialog, or model the
superstructure from grade. The same applies to a penthouse, which the manual
leaves out of hn (p. 84) but the program would count. Pinned as an `xfail`.

## Vol. 1, Design Example 32: vertical distribution of seismic forces

Nine-storey steel moment frame, W = 3762 kips, Cs = 0.062, R = 8, Ie = 1,
T = 1.06 s, level 1 at 20 ft and 12 ft storeys above, storey weights of
Figure 32-1 (pp. 87-90). Model `seaoc_v1_e32_vertical_distribution`: a
cantilever storey stick with those weights and the program's ELF case. The
program computes Cs from SDS and SD1, so SD1 = Cs T R / Ie = 0.52576 g (with
SDS = 1.0 g) reproduces the given Cs. The storey shears are the program's storey
cuts and the overturning moments the stick's bending moment at each level; the
manual prints neither, so they are compared with the sums of its Fx.

| Quantity | Manual | Program | | Note |
|---|---|---|---|---|
| V = Cs W | 233.2 kips (p. 88) | 233.2 kips | ✓ | |
| k | 1.28 (p. 89) | 1.28 | ✓ | |
| hx^k, Cvx | table p. 89 | within 0.5 ft and 0.0006 | ✓ | the manual rounds hx^k to integers and Cvx to 3 decimals (its Cvx add up to 1.002) |
| Fx, level 1 to 9 | 6.3, 10.7, 15.6, 21.2, 37.6, 32.0, 38.3, 44.8, 27.3 kips (p. 89) | 6.23, 10.75, 15.51, 21.11, 37.46, 31.99, 38.25, 44.75, 27.19 kips | ✓ | within 0.15 kips |
| Storey shear, storey 1 to 9 (Σ Fx above) | 233.8, 227.5, 216.8, 201.2, 180.0, 142.4, 110.4, 72.1, 27.3 kips | 233.2, 227.0, 216.3, 200.8, 179.6, 142.2, 110.2, 71.9, 27.2 kips | ✓ | the manual's rounded Fx add up to 233.8, not 233.2 |
| Overturning moment at the base and at levels 1 to 8 (Σ Fx (hi − hx)) | 18,808, 14,132, 11,402, 8,801, 6,386, 4,226, 2,518, 1,193, 328 kip-ft | 18,767, 14,102, 11,378, 8,783, 6,374, 4,218, 2,512, 1,190, 326 kip-ft | ✓ | within 0.5 %; the base one is also the analysis's base reaction |

## Vol. 1, Design Example 33: horizontal distribution of forces

One-storey building, rigid roof, walls RA = 300, RB = 100, RC = RD = 200
kip/in, centre of mass (40, 20) ft, V = 100 kips north-south (pp. 91-95).
Model `seaoc_v1_e33_horizontal_distribution`: each wall a storey spring of its
rigidity; the program's ELF with Cs = 0.10 on an assumed 1000 kips gives the
100 kips, its eccentricity ±0.05 x 80 ft = ±4 ft (`EQ Y ±e`), and `EQ Y ±e Ax`
the eccentricity amplified by the example's Ax = 1.47 (ratio 0.0735, as the
Seismic Loads dialog takes it).

| Quantity | Manual | Program | | Note |
|---|---|---|---|---|
| xR, e = xm - xR | 20 ft, 20 ft (p. 92) | es = 20.0 ft | ✓ | the storey checks' static eccentricity from the rotations of the ±e cases (listed only in the RNC-07 table) |
| J about the CR | 64 x 10⁴ kip-ft²/in (p. 92) | — | — | not reported; the analysis uses it implicitly |
| Direct shear VD,A, VD,B | 75.0, 25.0 kips (p. 93) | 75.0, 25.0 kips | ✓ | wall shears of the ±e cases interpolated to the force at the CR |
| V'A, V'B (e + eacc) | 52.5, 47.5 kips (p. 94) | 52.5, 47.5 kips | ✓ | `EQ Y +e` |
| δA, δB, δavg | 0.18, 0.48, 0.33 in (p. 94) | 0.175, 0.475, 0.325 in | ✓ | the manual rounds |
| δmax / δavg | 1.46 > 1.4, Type 1b (p. 94) | 1.462, H1b | ✓ | |
| Ax | 1.47 (p. 94) | 1.483 | ✓ | the manual's 1.47 comes from the rounded δ |
| VT,A, VT,B with Ax eacc | 13.24, 24.3 kips (p. 95) | 13.24, 24.26 kips | ✓ | |
| Design shears VA, VB | 61.8, 49.3 kips (p. 95) | 61.76, 49.26 kips | ✓ | `EQ Y -e Ax`, `EQ Y +e Ax` |

The program does not apply Ax by itself: it reports Ax per storey and the
engineer enters the amplified eccentricity (one ratio for all floors) in
Define → Seismic Loads. In VT,B the manual prints 20 - 1.47 x 4 in the
formula but computes with 20 + 1.47 x 4, as it says in the text above it.

## Vol. 1, Design Example 34: amplification of accidental torsion

Five-storey shear wall building, storey forces Fx = 23.0 to 110.0 kips,
Lx = 80 ft, eacc = ±4 ft, and a table of the second storey's wall shears,
drifts and displacements from the example's computer analysis (pp. 96-99).
Model `seaoc_v1_e34_accidental_torsion`: rigid floors; walls A and B (lines 1
and 5) and two east-west walls as storey springs; `EQ Y`, `EQ Y ±e`: the
example's forces through the program's eccentricity. The stiffness of the
first two storeys is solved from the table (kA = 185 / 0.35, kB = 115 / 0.62
kip/in, the east-west walls from the change of rotation between the centred
and eccentric cases, storey 1 from δ - Δ); storeys 3 to 5 and the storey
heights are assumed.

| Quantity | Manual | Program | | Note |
|---|---|---|---|---|
| VA, VB (CM / -eacc / +eacc) | 185 / 196 / 174, 115 / 104 / 126 kips (p. 97) | 185.0 / 196.0 / 174.0, 115.0 / 104.0 / 126.0 | ✓ | |
| ΔA, ΔB | 0.35 / 0.37 / 0.33, 0.62 / 0.56 / 0.68 in | 0.350 / 0.371 / 0.329, 0.620 / 0.561 / 0.679 | ✓ | |
| δA, δB (Level 2) | 0.80 / 0.85 / 0.75, 1.31 / 1.18 / 1.44 in | 0.800 / 0.850 / 0.750, 1.310 / 1.180 / 1.440 | ✓ | |
| Maximum VA, VB | 196, 126 kips (p. 97) | 196.0, 126.0 kips | ✓ | |
| Δmax / Δavg, second storey | 1.33, Type 1a (p. 98) | 1.347, H1a | ✓ | the manual rounds Δavg to 0.51 in |
| A2 | 1.19 (p. 98) | 1.201 | ✓ | the manual rounds δavg to 1.10 in |
| New eacc = A2 x 4 ft | 4.76 ft (p. 98) | 4.80 ft | ✓ | the same rounding |
| Centres of mass x̄ | 31.5, 30.3, 27.8, 25.1, 24.2 ft (p. 96) | 16.40, 38.48, 35.98, 33.28, 32.38 ft | ≈ | see below |

### Why the centres of mass are moved

The example states that the centre of mass of the second level is at the
centre of rigidity (no inherent torsion), but its table is not consistent
with that: the centred drifts at A and B are 0.35 and 0.62 in, and with
these walls the resultant of the forces above the second storey must act
34.3 ft from line 1 to produce them, not at the 26.1 ft the x̄ column gives.
With the forces at the published x̄, the walls that reproduce the table take
VA = 196.5 and VB = 103.5 kips with +eacc instead of 174 and 126 (pinned as an
`xfail`). The model keeps the forces and the ±4 ft and moves the centres of
mass so that the table, which is what the example's checks use, is
reproduced exactly. Everything the example derives (irregularity, A2, eacc)
depends only on the table.

## Vol. 1, Design Example 35: storey drift

Four-storey SMF, h = 12 ft, Cd = 5.5, Ie = 1.0, T = 0.60 s, elastic
displacements δxe = 0.30, 0.63, 1.03, 1.51 in (pp. 100-102). Model
`seaoc_v1_e35_storey_drift`: a 2D shear-type stick whose storey stiffness is
the program's ELF storey shear over the example's elastic drift, so `EQ X`
returns δxe; weights and SDS / SD1 are assumed (they change the stiffness, not
δxe). Design settings: drift amplification 5.5, allowable ratio 0.025.

| Quantity | Manual | Program | | Note |
|---|---|---|---|---|
| δxe, Levels 1 to 4 | 0.30, 0.63, 1.03, 1.51 in (p. 101) | 0.30, 0.63, 1.03, 1.51 in | ✓ | by construction |
| δx = Cd δxe / Ie | 1.65, 3.47, 5.67, 8.31 in (p. 102) | 1.65, 3.465, 5.665, 8.305 in | ✓ | sum of the drift check's amplified drifts; the manual rounds |
| Δ3 | 2.20 in (p. 102) | 2.20 in | ✓ | |
| Limit 0.025 h3 | 3.60 in | 3.60 in, ratio 0.611 | ✓ | the 0.025 h of Table 12.12-1 (four storeys or fewer) is typed in the settings; the presets list only 0.020 |

## Vol. 1, Design Example 36: P-delta effects

Fifteen-storey SMF, first storey h1 = 20 ft, W = 8643 kips, live 3850 kips,
V = 0.042 W = 363.0 kips, δ1e = 0.72 in, Cd = 5.5, β = 0.80 (pp. 103-107).
Model `seaoc_v1_e36_p_delta`: a 2D shear-type stick with the example's first
storey; storeys above (13 ft, the same 0.003 h elastic drift), the equal share
of the loads per floor, and SDS = 0.9, SD1 = 0.672, T = 2.0 s (chosen so the
program's Eq. 12.8-3 gives Cs = 0.042) are assumed. `DEAD` and `LIVE` give P;
`EQ X P-Delta` is `EQ X` with the P-delta geometric stiffness of the gravity
load (preload case), the rational analysis that 12.8.7 allows.

| Quantity | Manual | Program | | Note |
|---|---|---|---|---|
| V | 363.0 kips (p. 104) | 363.0 kips | ✓ | ELF, Cs = 0.042 |
| δ1e, Δ = Cd δ1e / I | 0.72, 3.96 in (p. 104) | 0.72, 3.96 in | ✓ | |
| P1 = D + L | 12,493 kips (p. 105) | 12,493 kips | ✓ | vertical cut of `DEAD` + `LIVE` |
| θ1 | 0.103 > 0.10 (p. 105) | 0.1032 | ✓ | the program's verdict: amplify by 1/(1 - θ) |
| θmax = 0.5 / (β Cd) | 0.1136 (p. 105) | 0.1136 | ✓ | β = 0.80 in the settings |
| ad = 1 / (1 - θ) | 1.115 (p. 106) | — (1.115 from the P-delta analysis) | ≈ | the program does not print ad; the P-delta case gives 0.803 / 0.72 = 1.115 |
| Final drift ad Δ | 4.415 in (p. 106) | 4.416 in | ✓ | `EQ X P-Delta` x Cd |
| Final storey shear ad V1 | 404.7 kips (p. 106) | 404.8 kips | ✓ | shear in the first-storey spring of `EQ X P-Delta` |
| Limit 0.020 h1 | 4.80 in, OK (p. 106) | 4.80 in, ratio 0.92 | ✓ | |

## Vol. 1, Design Example 37: scaling of modal response spectrum results

R = 8, Cd = 5, Ie = 1.5, Tx = 0.95 s, Ty = 0.70 s, Ta = 0.61 s, Cu = 1.4,
W = 86,050 kips, the DBE spectrum of Table 37-1, SDS = 0.935 g, SD1 = 0.401 g,
S1 = 0.601 g, and the modal base shears of the manual's (unpublished) building,
32,867 and 36,049 kips with R = Ie = 1 (pp. 108-111). Model
`seaoc_v1_e37_rs_scaling`: one storey carrying all of W, with stiffnesses giving
exactly Tx and Ty, ELF cases with T = min(T, Cu Ta), and response spectrum cases
on Table 37-1 divided by R / Ie; Design → Storey Seismic Checks computes the
scale factors. All of the model's mass is in its two modes, so its Vt is
Sa(T) W Ie / R, more than the manual's building gives; the manual's own Vt is
also fed to the same check (`core.storey_checks.scale_check`).

| Quantity | Manual | Program | | Note |
|---|---|---|---|---|
| Vt = VMODAL / (R / Ie) | 6163 kips X, 6759 kips Y (p. 109) | 6163, 6759 | ✓ | |
| ELF period X = Cu Ta | 0.86 s (p. 110) | 0.854 s (typed: the program does not apply Cu for ASCE 7) | ≈ | the manual rounds 1.4 × 0.61 up |
| ELF V, X | 7486 kips (p. 110) | 7576 kips | ≈ | +1.2 %: T = 0.854 s and Cs not rounded to 0.087 |
| ELF V, Y | 9207 kips (p. 110) | 9243 kips | ✓ | the manual rounds Cs to 0.107 |
| Force scale factor with the manual's Vt, X | 1.03 (0.85 V / Vt, p. 110) | 1.215 (V / Vt) = 1.03 / 0.85 | ≈ | ASCE 7-16 §12.9.1.4.1 scales to 100 % of V, 7-10 §12.9.4.1 to 85 % |
| Force scale factor with the manual's Vt, Y | 1.16 (p. 110) | 1.362 = 1.16 / 0.85 | ≈ | the same |
| Model: Vt, factor X | — | 7125 kips, 1.063 (7-10 would need none: 0.85 V = 6440 < Vt) | — | the manual's building is not given |
| Model: Vt, factor Y | — | 10,400 kips, 1.0 | — | |
| Drift scaling Cd / Ie and the 0.85 Cs W floor (Eq. 12.8-6) | 3.33, no extra factor (pp. 110-111) | — | — | the program does not scale modal drifts; the manual prints 0.55 S1 (Cs = 0.0620) where Eq. 12.8-6 has 0.5 S1 (0.0563): no effect on the result |
| Scale factor check when the case's scale factor holds Ie / R | 0.1875 × 1.063 | 0.199 | ✓ | see below |

### Why the factors are the manual's over 0.85

ASCE 7-10 §12.9.4.1 raised the modal base shear to 85 % of the ELF one;
ASCE 7-16 §12.9.1.4.1, which the program follows, raises it to 100 %. With the
manual's V and Vt the program's factors are 1.215 and 1.362, and 0.85 times
them is 1.03 and 1.16, the manual's. Its slightly different V along X comes
from the period: the program takes T exactly as typed (Cu Ta = 0.854 s), the
manual rounds it to 0.86 s and Cs to 0.087.

### The scale factor convention

`scale_check` multiplies the case's scale factor by max(1, V / Vt), so
whatever the factor already holds stays in it. With the design spectrum (R / Ie
already applied) that is the plain code factor; with the elastic spectrum and
Ie / R = 0.1875 typed as the scale factor (the note of p. 109) it is
0.1875 × 1.063 = 0.199. Before the validation the check took the case's factor
as the code scaling only and asked for 1.0 in the second case, which **Apply
scale factors** would have written into the case, dropping R / Ie.

## Vol. 1, Design Example 44: storey drift limit with ρ

Four-storey SMF (16 ft, then 12 ft), Cd = 5.5, Ie = 1.0, ρ = 1.3, SDC D,
δxe = 0.65, 1.13, 1.62, 2.08 in (pp. 134-136). Model
`seaoc_v1_e44_drift_limit`: a 2D stick built like Example 35's. Design
settings: amplification 5.5 and allowable ratio 0.025 / 1.3 = 0.01923.

| Quantity | Manual | Program | | Note |
|---|---|---|---|---|
| δx = 5.5 δxe | 3.58, 6.22, 8.91, 11.44 in (Table 44-1) | 3.575, 6.215, 8.91, 11.44 in | ✓ | the manual rounds |
| Δ, storeys 1 to 4 | 3.58, 2.64, 2.69, 2.53 in | 3.575, 2.64, 2.695, 2.53 in | ✓ | |
| Limit Δa / ρ = 0.0192 h | 3.69 (Table: 3.68), 2.76 in | 3.692, 2.769 in | ✓ | with 0.025 / 1.3 typed in the settings |
| Status | all OK | ratios 0.97, 0.95, 0.97, 0.91 | ✓ | |
| Division of Δa by ρ (12.12.1.1) | applied for SMF in SDC D-F | not applied by the program | — | the drift check uses the allowable ratio as typed and does not read ρ, even though the storey checks compute it (1.3 here); left at 0.025 the check would compare with 3.60 / 4.80 in |

In 2D the storey checks' ρ is always 1.3 (no perimeter bays can be counted);
that agrees with the ρ the example gives, and ρ does not affect drift by
itself (12.3.4.1 item 2).

## Vol. 5, Design Example 1: seismically isolated building (LR and FP)

Six-storey SCBF office on 32 isolators, W = 11,770 kips, SDS = 1.0, SD1 = 0.6,
SM1 = 0.9 (Appendix, pp. 139-143). The program has isolator elements
(`elastomericBearingPlasticity`, `singleFPBearing`) but not the ASCE 7 Chapter
17 procedure (the damping coefficients B, the iteration on DD and DM, the
minimum forces and their reductions), and the manual's response history
analyses use seven PEER records whose scaled files it does not publish. So
what is compared is what the program can compute from the data the example
gives: the bearings' hysteresis loops and the linear isolation system of the
code-minimum calculation. The superstructure's members are not published
either; the models are a rigid floor on the bearings (its fixed-base period,
0.53 s on p. 44, is a fifth of the isolated one). Models: `seaoc_v5_e1_lrb`
(lead-rubber), `seaoc_v5_e1_fp` (friction pendulum) and `seaoc_v5_e1_effective`
(the lead-rubber system with each bearing's effective stiffness).

| Quantity | Manual | Program | | Note |
|---|---|---|---|---|
| LR composite at Δ = 17 in: Keff, EDC | 160.0 k/in, 41,456 k-in (Table 1-1) | 159.8 k/in, 41,440 k-in | ✓ | cycle of the floor through ±17 in on 8 LRB + 24 NR |
| LR effective damping at 17 in | — | 14.3 % | | EDC / (2π Keff Δ²) of the composite; the manual's 15 % is the target |
| LR upper bound at 13.5 in: Keff, EDC | 213 k/in, 36,304 k-in (Table 1-9) | 213.4 k/in, 36,308 k-in | ✓ | |
| LR lower bound at 13.5 in: Keff, EDC | 145 k/in, 24,768 k-in (Table 1-10) | 145.1 k/in, 24,781 k-in | ✓ | |
| FP test loop, μ 0.084 at DD = 8 in: F/W, k, ED | 0.128, 0.0160 k/in, 2.40 k-in per kip (Fig. 1-12, p. 47) | 0.1285, 0.01606, 2.38 | ✓ | equal-area bilinear TFP of pp. 20-21, 37-38 |
| FP test loop, μ 0.076 at 8 in | 0.120, 0.0150, 2.20 | 0.1209, 0.01511, 2.18 | ✓ | |
| FP test loop, μ 0.084 at DM = 15 in | 0.170, 0.0113, 4.64 (Fig. 1-13) | 0.1722, 0.01148, 4.63 | ≈ | force +1.3 %: see below |
| FP test loop, μ 0.076 at 15 in | 0.162, 0.0108, 4.23 | 0.1645, 0.01097, 4.22 | ≈ | +1.5 % |
| FP kDmax of the system | 189 k/in (p. 47) | 190.1 k/in | ✓ | 0.0160 x 370 x 32 |
| Bispec sample bearing: μ, u*EQ | 0.0417, 0.718 in (p. 21) | 0.0417, 0.718 in | ✓ | the example script's formulas |
| Bispec sample: V at 21.1 in | 0.168 W (p. 22) | 0.172 W | ≈ | +2.2 %: see below |
| ETABS FP inputs (upper, lower): μ, initial stiffness | 0.097 / 0.069, 52 / 64 k/in (Table 1-18) | 0.097 / 0.069, 52 / 65 k/in | ✓ | the model's own elastic stiffness is μ W / u*EQ (OpenSees adds W / R in parallel) |
| TD with kDmin = 172.8 k/in | 2.60 s (p. 46) | 2.64 s | ✓ | Eq. 17.5-2 with these kDmin and W gives 2.64 s: the manual rounds |
| DD (spectrum / BD = 1.38) | 11.3 in (p. 46) | 11.22 in | ✓ | response spectrum along X |
| TM, DM (kMmin = 150.2, BM = 1.20, SM1 = 0.9) | 2.8 s, 20.8 in | 2.83 s, 20.77 in | ✓ | |
| Base shear at DD | Vb = kDmax DD x 0.9 = 1942 kips (p. 47) | 1940 kips | ≈ | the spectrum analysis gives kDmin DD; Eq. 17.5-7 takes kDmax DD (2158 kips) and §17.6.4.1 reduces it by 10 % |
| Torsion DTD / DD at a corner, e = 90 in | 1.15 (Eq. 17.5-5, 12.8 / 11.1, p. 47) | 1.10 | ≈ | the equation spreads the stiffness over a b x d rectangle; the model has 32 bearings in a cross, the lead-rubber ones at the perimeter |
| Response history results (Tables 1-19 to 1-27: isolator loads, displacements, base shears, uplift) | | | — | the scaled records are not published |
| Isolator gravity loads (1.4D: 634, 316 kips) | | | — | the superstructure's framing weight is not published |

### The Chapter 17 procedure of ASCE 7-16 (Design → Isolation System)

Design → Isolation System works §17.5 of ASCE 7-16, where the design
earthquake is gone and everything is at the MCER displacement DM, once with
the upper and once with the lower bound loops (`core/design/asce7_isolation.py`,
`tests/unit/test_asce7_isolation.py`). The manual's system (Table 1-1: 8 LRB
with Qd 81.1 kips, K2 3.5 k/in, K1 82.2 k/in; 24 NR at 3.9 k/in) with its ±5 %
bounds of p. 41:

| Quantity | Manual (ASCE 7-10 practice) | Program (ASCE 7-16) | | Note |
|---|---|---|---|---|
| TM, DM with the manual's kMmin = 150.2 k/in and βM = 10 % | 2.8 s, 20.8 in (p. 42) | 2.83 s, 20.76 in | ✓ | the same Eqs. 17.5-1/17.5-2 and Table 17.5-1 |
| Isolators From Model on `seaoc_v5_e1_lrb` | 8 LRB, 24 NR, Keff 160.0 k/in at 17 in (Table 1-1) | the same, 160.0 k/in | ✓ | `tests/unit/test_isolation_from_model.py` |
| Lower bound DM, converged | 20.8 in | 19.3 in | ≈ | 7-16 §17.2.8.6 takes βM with the same bound's kM (13.5 %); the manual takes it with kMmax (10 %) and its composite loop, which dissipates 6 % less than 4 Qd (D - Dy) |
| Upper bound DM, kM | — | 17.8 in, 166 k/in | | the manual's kMmax at 20.8 in is 166.0 k/in |
| Vb, Vs, F1, Fx | at DD (7-10) | at DM (7-16) | — | not comparable: 7-10 designs the structure for DD and the isolators for DM |

### Why the friction pendulum forces are slightly higher

The manual's bilinear loop is a straight line after sliding, F = (μ + D / R) W.
OpenSees' `singleFPBearing` gives 0.6 % more at 8 in, 1.5 % more at 15 in and
2.2 % more at 21 in: the excess grows with the displacement. A bare openseespy
script with the same element gives the same force to the last digit, so it is
the element's formulation, not the program's model; the energy per cycle, which
the effective damping comes from, agrees within 1 %.

## Vol. 5, Design Example 2: SMF with viscous dampers

The six-storey 120 x 150 ft office of Vol. 4 with a strength-only steel SMF
(Tables 2-4 and 2-5) and four linear fluid viscous dampers per storey and
direction (Tables 2-8 and 2-9); seismic weights of Table 2-2 (6826 kips). Model
`seaoc_v5_e2_smf_dampers`: centre-line frames fixed at the base, rigid
diaphragms, dampers as trusses with a `Viscous` material (no stiffness). The
analyses are compared for the same frame and dampers; the hand calculation of
Section 6 (first and residual mode, B factors) is repeated with Design → Damped
Structure below. The response history analyses of Section 7 are not
compared: the manual's three spectrum-matched record pairs are not published.

| Quantity | Manual | Program | | Note |
|---|---|---|---|---|
| ELF: T, k, V | 1.20 s, 1.35, 320 kips (pp. 64-66) | 1.20 s, 1.35, 320 kips | ✓ | V = 0.75 Cs W (Eq. 18.2-2) entered as R / 0.75 |
| Fx, 2nd floor to roof | 11, 29, 49, 72, 97, 62 kips (Table 2-2) | 11.4, 28.6, 49.0, 72.0, 96.9, 62.0 | ✓ | |
| Deflection under fi (1 kip at the roof), roof (X, Y) | 0.123, 0.054 in (Table 2-11) | 0.118, 0.053 in with P-Delta; 0.102, 0.050 in without | ✓ | with P-Delta every floor is within 4 % or the manual's last digit: the manual's model includes P-Delta under the seismic weight |
| T1 by Eq. 18.5-5 (X, Y) | 3.12 s, 2.05 s (Table 2-11) | 3.11 s, 2.05 s (with P-Delta); 2.88 s, 1.98 s (without) | ✓ | |
| Modal periods (X, Y) | 3.14 s, 2.07 s (p. 90) | 2.89 s, 1.99 s | ≈ | the program's modal analysis has no geometric stiffness |
| First mode shape, 2nd floor to roof | 0.09, 0.27, 0.49, 0.71, 0.88, 1.00 (Table 2-12) | 0.094, 0.281, 0.494, 0.709, 0.883, 1.000 | ✓ | |
| First-mode damping of the dampers (X, Y) | 25 %, 12 % (Table 2-14) | 24.9 %, 12.4 % | ✓ | free vibration from the fi shape, no inherent damping, logarithmic decrement over one period |
| Design roof displacement D1D (X, Y) | 15.0 in, 12.8 in (Table 2-19) | 12.9 in, 11.6 in | ≈ | design spectrum / B1E (1.81, 1.40); Eq. 18.4-12 takes the linear mode of Eq. 18.5-3 (Γ1 φroof = 1.48) and the P-Delta period; the computed modes give Γ1 φroof = 1.40 (X) and 1.39 (Y) and the first-order periods, which together are the 14 % and 9 % |
| Largest design drift ratio (X, Y) | 1.98 %, 1.68 % (Table 2-21) | 1.91 %, 1.73 % | ✓ | from the peak floor displacements; the manual's largest is at the 2nd storey (residual mode), the program's at the 3rd |
| Torsion δmax / δavg along Y | 1.06 (p. 64) | 1.10 | ≈ | the program's is static (the ELF with a 5 % torque); the manual's comes from its dynamic analysis with the mass shifted 5 %; both below 1.2 |
| NLRHA drift ratios and member DCRs (Tables 2-35 to 2-39) | | | — | records not published |

### The equivalent lateral force procedure of Chapter 18 (Design → Damped Structure)

Inputs as in Section 6 of the manual: the six seismic weights at 12 ft
intervals with the linear shape of Table 2-13, SDS 1.0, SD1 0.6, SMS 1.5,
SM1 0.9, R 8, Cd 5.5, Ω0 3, βI 5 %, T1 3.122 s (X) and 2.055 s (Y), βV1 25 %
and 12 %, βVR 118 % and 59 %, μD 1.5, μM 2.5, and the 12.8 period 1.20 s
(V = 425 kips). The manual follows ASCE 7-10 18.5, which is 7-16 18.7.2 with
the same equations. Kips and inches, g = 386.1 in/s²
(`tests/unit/test_asce7_dampers.py`).

| Quantity (X / Y) | Manual | Program | | Note |
|---|---|---|---|---|
| W1, Γ1, WR | 5495 kips, 1.48, 1331 kips | 5495, 1.483, 1331 | ✓ | |
| βHD, β1D | 0.10, 0.46 / 0.29 | 0.100, 0.455 / 0.289 | ✓ | |
| B1D, B1M, B1E | 2.28, 2.79, 1.81 / 1.77, 2.13, 1.40 | 2.26, 2.77, 1.80 / 1.79, 2.15, 1.41 | ✓ | the manual rounds β to two decimals before Table 18.7-1 |
| BR | 4.00 / 3.11 | 4.00 / 2.82 | ≈ | the manual adds βHD = 0.10 to the residual mode; 7-16 18.7.3.2 takes μ = 1 there, so no hysteretic term |
| Cs1, CSR | 0.033, 0.12 / 0.065, 0.16 | 0.0336, 0.121 / 0.0647, 0.172 | ✓ | CSR in Y follows BR |
| V1, VR, V | 183, 161, 244 / 359, 207, 414 kips | 185, 161, 245 / 356, 229, 423 | ✓ | |
| Vmin, design V (X) | 320 kips, Vmin governs | 320, Vmin governs | ✓ | 0.75 V of 12.8 (Eq. 18.2-2) |
| D1D, DY, μD = D1D/DY | 14.98, 9.73 in, 1.54 / 12.76, 8.23 in | 15.10, 9.80, 1.54 / 12.68, 8.18 | ✓ | the elastic floor with B1E governs D1D in X, as in the manual |
| D1M | 23.11 / 19.86 in | 23.29 / 19.73 | ✓ | |
| DRD | -0.88 / -0.74 in | -0.89 / -0.83 | ≈ | BR in Y |
| Design drift ratios, X | 1.76 to 1.98 % (Table 2-21) | 1.78 to 1.99 % | ✓ | largest at the 2nd storey in both |
| βV1, βVR from the dampers (Tables 2-14, 2-16) | 25 %, 118 % / 12 %, 59 % | 25.3 %, 117 % / 11.6 %, 58.7 % | ✓ | four dampers per storey at 22°, C 15 and 8 (X), 12 and 4 (Y) kip-s/in |
| Damper axial drift, X, 2nd / upper storeys (Table 2-26) | 2.65 / 2.36 in | 2.65 / 2.36 | ✓ | |
| Damper axial velocity, X (Table 2-27) | 7.5 / 4.3 in/s | 7.48 / 4.36 | ✓ | |
| Damper force, design earthquake, X (Table 2-28) | 112, 65, 35 kips | 112, 65, 35 | ✓ | |
| Damper force, MCER, X (Table 2-31) | 169, 100, 53 kips | 170, 100, 53 | ✓ | velocity with T1D in Eq. 18.7-41, as §18.7.2.3.5 reads (only the roof displacement changes) |
| Damper force, design earthquake, Y | 115, 67, 22 kips | 125, 69, 23 | ≈ | larger residual mode (BR above) at the 2nd storey |

## Vol. 3, Design Example 3: reinforced concrete special moment frame

Example: `examples/seaoc_v3_e3_rc_smf.py` (`seaoc_v3_e3_rc_smf.osmodel`), test:
`tests/integration/test_seaoc_v3_e3_rc_smf.py`. Page numbers are those of Vol. 3.

Seven-storey office (SS = 1.5, S1 = 0.60, Site Class D, SDS = 1.0, SD1 = 0.60,
R = 8, Cd = 5.5, W = 11,945 kips). The example analyses the frame on line A
in 2D with 52 % of the base shear (Table 3-4), cracked properties (0.70 Ig
columns, 0.35 Ig beams) and gives its displacements (Table 3-5), beam moments
(Table 3-7) and column forces (Tables 3-10 and 3-11). The model keeps the
example's joint and member numbers (N1-N48, M1-M82 of Figure 3-4), so the
tables can be compared member by member.

Three things the example's analysis used can only be read from its results;
the script's docstring gives the evidence and `build_frame()` can build each
alternative:

- the beams are the designed sizes of Table 3-9 (40x24 at floors 2-4, 36x24 at
  5, 34x18 at 6-roof), not the labels of Figure 3-5 (40x24, 34x24, 30x18), which
  make storeys 4 to 7 17-42 % more flexible than Table 3-5;
- the first-storey columns are 15 ft long: in Tables 3-10 and 3-11
  (Mbottom + Mtop) / V = 15 ft for all six of them (12 ft for the storeys above),
  so the grade beam axis is 1 ft below the first floor;
- the lateral load is about 3.6 % larger than Table 3-4: the column shears of
  Tables 3-10 and 3-11 add up to 1.035-1.04 times the storey shears of Table
  3-4 in every storey (the 1.04 torsion factor applied once more on the 52 %).

The rows below marked "with the example's load" scale `EQ X` (Table 3-4 as
printed) by that 1.036.

| Quantity | Manual | Program | | Note |
|---|---|---|---|---|
| Fa, Fv (Site Class D) | 1.0, 1.5 (p. 75) | 1.0, 1.7 | ≈ | ASCE 7-16 Table 11.4-2 raised Fv for S1 ≥ 0.6; the example's SDS = 1.0, SD1 = 0.60 are entered as given |
| Ta = 0.016 hn^0.9 | 0.88 s (p. 75) | 0.881 s | ✓ | |
| Cs | 0.0852 (p. 78) | 0.0852 | ✓ | Eq. 12.8-3 governs |
| V | 1018 kips (p. 78) | 1018 kips | ✓ | |
| k | 1.19 (p. 78) | 1.19 | ✓ | |
| Fx, 2nd floor to roof | 33, 70, 110, 152, 182, 225, 246 kips (Table 3-2) | 33, 70, 110, 152, 182, 225, 246 | ✓ | |
| Frame base shear (52 % V) | 529.4 kips (Table 3-4) | 529.4 kips | ✓ | |
| δxe 2nd floor to roof | 0.444, 0.85, 1.245, 1.637, 2.034, 2.376, 2.608 in (Table 3-5) | 0.437, 0.839, 1.230, 1.619, 2.015, 2.358, 2.590 | ✓ | with the example's load, -0.7 % to -1.6 % |
| δxe under Table 3-4 as printed | same | 0.422 … 2.500 in | ≈ | -4 % to -5 %: the 3.6 % load difference |
| Drift DCR Cd Δ / 0.020 h, floors 2-roof | 0.73, 0.78, 0.75, 0.75, 0.76, 0.65, 0.44 (Table 3-5) | 0.71, 0.77, 0.75, 0.74, 0.76, 0.66, 0.44 | ✓ | with the example's load |
| Beam end moments, Table 3-7 (35 negative, 29 positive) | e.g. M48: -790 / +705 kip-ft | M48: -806 / +699 | ✓ | mean +2.3 % (negative) and +1.3 % (positive), largest 9 % at the roof beams; with the example's load |
| Column shears Vu, Tables 3-10/3-11 | e.g. M8: 111 / -113 kips | 112 / -113 | ✓ | mean -0.5 %, 31 of 34 within 5 %; with the example's load |
| Column moments Mu bottom / top | e.g. M8: 1076 / -596 kip-ft (comb. 5) | 1079 / -600 | ✓ | mean -0.4 % to -0.8 %, the largest differences (15-30 %) on small moments of roof and corner columns; with the example's load |
| Axial Pu of the interior columns, comb. 5 | M8, M15, M22: 598, 596, 595 kips | 610, 616, 616 | ✓ | +2 % to +3.5 % |
| Axial Pu of M1, M29, M36 | 17 and 554 (comb. 5), -137 (comb. 7) | 66, 621, -100 | ≈ | see below (xfail) |
| φMn of beams, column P-M diagrams, Mpr, Ve, joint shear | Tables 3-7 to 3-16 | — | — | not compared: the program designs to ACI 318-19 (Design → Concrete Frame Check); this example only validates the analysis |

**Why the axial loads of some columns differ.** Adding the two combinations of
Tables 3-10 and 3-11 removes the earthquake: Σ(P5 + P7) - 0.5 L over the six
base columns gives D = 1867 kips, while the beam loads of Table 3-3 over the
120 ft frame are 1991 kips (6 % more). The example also gives the columns next
to the ends ±22 kips of overturning axial force (M8, M29) where a centre-line
frame gives ±4, and the corner columns ±265 where it gives ±239. Interior
columns, whose axial load is mostly gravity, agree within 3.5 %; the axial
loads that are a small difference of gravity and overturning (M1 under
combination 5, M36 under combination 7) differ by tens of kips. The example
does not say which gravity loads reached its columns (live load reduction, the
grade beam's own weight); the moments and shears, which govern the design, are
not affected.

Edition notes: the example uses ASCE 7-10 and ACI 318-11. The ELF formulas used
here (Eq. 12.8-2 to 12.8-6, k, Ct = 0.016, x = 0.9) are unchanged in ASCE 7-16;
only the site coefficient Fv for S1 ≥ 0.6 changed (1.5 to 1.7, or a
site-specific study), which does not enter because SDS and SD1 are given.

## Vol. 3, Design Example 6: concrete diaphragm with a large opening

Example: `examples/seaoc_v3_e6_diaphragm.py` (`seaoc_v3_e6_diaphragm.osmodel`),
test: `tests/integration/test_seaoc_v3_e6_diaphragm.py`. Page numbers are those
of Vol. 3.

The manual analyses a four-storey building with a penthouse (Pasadena, special
reinforced concrete walls, R = 5, Ie = 1.5) in ETABS and then studies the
third-floor diaphragm, which has a 48 ft by 21.83 ft opening between grid lines
3 and 5 and A and B. The whole building cannot be rebuilt from the book: the
wall lengths, openings and penthouse are only drawn (Figures 6-1 to 6-6), the
member sizes are not given, and the storey weights are the program's output
(p. 196). So the comparison is limited to what is checkable:

- the ELF storey forces (Table 6-1), with the book's weights on a stick;
- the beam model of the diaphragm (Figure 6-10), with the book's loads;
- the semi-rigid model of the third-floor slab alone (Section 6), as
  `ShellMITC4` elements 7¼ in thick (E = 3605 ksi, ν = 0.2, no modifier,
  out-of-plane restrained, as p. 213 says), with the walls on A and D as rigid
  line supports in the direction of the load and the beam model's trapezoidal
  load (w1 = 14.21 klf at A, w2 = 2.41 klf at D, i.e. RA = 256, RD = 158
  kips with +5 % eccentricity) spread over the slab present at each y. The
  chord forces are section cuts through the 6 ft (grid lines 1, 8) and 4 ft
  (beside the opening, grid lines 3, 5) strips of Figure 6-23. The cut forces
  change by less than 1 % between 4 ft, 2 ft and 1 ft elements.

Book values of Section 6 are the integrated F22 of the cut before the Υ = 1.27
factor of Table 6-2.

| Quantity | Manual | Program | | Note |
|---|---|---|---|---|
| Cs (Eq. 12.8-2, SDS 1.285, R/Ie = 5/1.5) | 0.3855 (p. 197) | 0.3855 | ✓ | ASCE 7-16 has the same Cs formulas as ASCE 7-10 |
| V = Cs W, W = 4541.5 kips | 1751 kips | 1751 kips | ✓ | |
| Fx PH / 4th / 3rd / 2nd / 1st (k = 1) | 381 / 516 / 411 / 296 / 148 (Table 6-1) | 381 / 516 / 411 / 296 / 148 | ✓ | within 1 kip |
| Fpx, Υ = Fpx / Fx (Table 6-2, Eq. 12.10-1) | 381 … 407 kips; Υ 1.00 … 2.75 | — | — | the program does not compute diaphragm forces Fpx (§12.10.1.1); ASCE 7-16/22 also offer §12.10.3, not in the book |
| Beam model reactions RA / RD | 256 / 158 kips (p. 202) | 256.1 / 158.1 | ✓ | frame with trapezoidal load, 1 ft elements |
| Beam model Mmax | 2614 k-ft (p. 204) | 2615 k-ft | ✓ | |
| Location of Mmax from A | 20 ft (p. 204) | 22 ft | ≈ | the shear of the book's own load is zero 22.1 ft from A; 20 ft is a slip in the book (xfail) |
| Beam model M at grid line C | 1961 k-ft (p. 207) | 1966 k-ft | ✓ | 0.3 % |
| Beam model without opening RA / RD / Mmax | 298 / 164 kips, 2936 k-ft at 21 ft (p. 213) | 298 / 164, 2935 k-ft at 22 ft | ✓ | |
| Shell slab, wall reactions A / D | 256 / 158 kips | 255.8 / 158.3 | ✓ | by construction (statics of the imposed load) |
| Shell slab without opening, chord at 1, 30 ft from A, 6 ft strip (Case 1) | 17.6 kips (p. 212) | 18.1 kips | ✓ | 3 %; the book gives no load for Case 1, the Case 2 beam load (RA 298, RD 164) is used |
| With opening, cut 1-1 (grid 1, 22 ft from A) | 17.6 T (p. 214) | 24.1 T | ≈ | see below; the book prints the same 17.6 as Case 1 |
| With opening, cut 2-2 (beside the opening at 3) | 39.0 C (p. 215) | 23.3 C | ≈ | see below |
| With opening, cut 3-3 (beside the opening at 5) | 28.6 T (p. 215) | 9.6 T | ≈ | see below |
| With opening, cut 4-4 (grid 8, 22 ft from A) | 11.1 C (p. 215) | 23.4 C | ≈ | see below |
| Signs of the four chords (T at 1 and 5, C at 3 and 8) | Figure 6-23 | same | ✓ | asserted |
| Chord at 1/C (6 ft strip) | 14.0 kips (p. 216, probably after Υ) | 17.7 kips (22.5 with Υ) | ≈ | not tested: the book does not say whether 14.0 includes Υ |

**Why the chord forces beside the opening differ.** The program's numbers are
those of the slab alone, supported on rigid wall lines, under a load whose
resultant is the book's (256 / 158 kips). In that model the slab still works
mainly as one deep beam spanning A to D: the chords at grid lines 1 and 8 carry
the same ~24 kips and the strips beside the opening bend less (23 and 10 kips
at 3 and 5). The manual's numbers come from the whole ETABS building, where the
third-floor slab also exchanges forces with walls that are continuous over the
storeys (the wall on A runs from 1 to 4, under the opening, and the walls on
grid lines 1 and 8 hold the chords at B-D), and its accidental torsion is the
building's. None of those walls are given with enough detail to model them. The
model is mesh-converged, so the difference is the boundary conditions, not the
discretisation. As a bound: holding grid lines 1 and 8 between B and D in Y
(rigid N-S walls) halves the chord forces at 1 and 8 (11-13 kips) and moves
about 37 kips from wall A to wall D, which shows how strongly these cut forces
depend on the walls the slab is attached to. The book's own conclusion (p. 216)
is the same: the hand calculation is conservative and the semi-rigid results
depend on the model; the program reproduces the hand calculation (beam model)
exactly.

Edition notes: the book uses ASCE 7-10 and ACI 318-08. The ELF formulas used
here (Eq. 12.8-2 to 12.8-6, k) are unchanged in ASCE 7-16. The diaphragm force
Fpx of §12.10.1.1 (and the alternative §12.10.3 of ASCE 7-16/22) is not
computed by the program.
