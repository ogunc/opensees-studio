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
(the frame on line 1 in 2D, because the AISC 341 joint checks run on 2D
frames). Inputs the manual does not give and the models assume are listed in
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
| Shear at the hinge V_RBS | 140 kips (p. 23) | 116.9 kips | ✗ | the program divides 2 Mpr by L − 2 Sh (centre line, 322 in); AISC 358 uses the distance between hinges L − dc − 2 Sh (288 in) and adds the gravity shear |
| Mf = Mpr + V_RBS Sh | 21,509 kip-in | 21,040 kip-in | ✗ | from the shear above |
| Continuity plates at C, 5th floor | required, tcf = 1.28 < 1.74 in (p. 25) | required | ✓ | the program's limit is 1.94 in (0.6 √bbf) and its plate 0.75 tbf two-sided (341-10: tbf); its limit formula is to be checked against the text |
| Strong column - weak beam ΣM*pc / ΣM*pb | 2.03 (p. 30) | 1.80 | ≈ | the manual projects the column moments to the beam centre line; both > 1 |
| Panel zone strength φRv | 870 kips (p. 28) | 778.6 kips | ✗ | the program uses φ = 0.90 (AISC 360 J10.6); AISC 341 E3.6e takes φv = 1.0 (778.6 / 0.9 = 865) |
| Panel zone demand Ru | 1034 kips (p. 28) | 180 kips | ✗ | the program takes the analysis moments at the faces; AISC 341 E3.6e takes ΣMf projected from Mpr. The manual needs doubler plates; the program says OK |
| AISC 341 E3.4a / E3.6e in a 3D model | — | — | — | the joint checks run on 2D frames only |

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
| Ry Fy Ag used by the capacity design | 429 kips | 401 kips | ✗ | the capacity design takes Fy and Ry of the global design settings (50 ksi, 1.1), not those of the brace's grade (A500 Gr. B: 42 ksi, 1.4). The member check itself does use Fy = 42 |
| Capacity-design forces of columns and beams | two mechanism conditions, Tables 2-8 to 2-11 (column B/1: 646 kips, design 903 with gravity) | every seismic force × 5.31 | ✗ | the program amplifies the whole seismic case by the largest Ry Fy Ag / analysis force of any brace (here the lightly loaded 6th-storey brace). It is conservative: exterior columns of storeys 1-2 and four beams come out NG (ratios up to 4.4) where the manual's sizes work |
| Round HSS wall, D/t | 21.8 ≤ 0.038 E/Fy = 26.2 (p. 53) | ratio 21-23, NG | ✗ | the limit of D1.1a case 3 is linear in E/(Ry Fy); the program applies 0.038 √(E/(Ry Fy)) = 0.95 |
| Column flanges b/2tf, W12x45 and W12x40 | not checked | 7.0 and 7.8 against 6.89, NG | ≈ | the program's limit takes Ry Fy (later edition); 341-10 gives 0.30 √(E/Fy) = 7.22, which W12x40 exceeds too |

Not compared: beam design under the unbalanced brace forces (pp. 55-58), the
brace-to-gusset connection (pp. 63-71); the program's gusset check needs the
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
| BRB core area, adjusted strengths ω, β, core strain | Tables 3-9, 3-10, 3-13 | — | — | the program has no BRB design (only R, Ω0, Cd) |

**Periods.** The displacements agree within about 10 % and the model is, if
anything, the more flexible of the two, yet its periods are shorter than the
manual's. The manual's periods do not follow from its own displacements: a
Rayleigh quotient of Table 3-2 (average of lines 1 and 5) with the floor
weights and the forces of Table 3-4 gives T = 0.83 s in X, not 0.97 s, and the
same quotient on the model's displacements gives its own 0.87 s. The manual
says its periods are those of the "final design"; they cannot be reproduced
from the data it gives.

Not compared: the beam and column checks (pp. 85-91), which use capacity forces
from the BRB adjusted strengths; the brace connections.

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
| Web plates, HBE and VBE capacity design (Tables 4-6 to 4-12) | | — | — | the program has no SPSW design |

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

Most of Example 7 is outside the program: the diaphragm forces Fpx of ASCE 7
12.10.1 (Tables 7A-2 and 7B-1), the diaphragm shears, chord and collector
forces worked by hand on the floor plan, and the deck and fastener capacities
of the SDI tables. What the program does compute is the strength of the
collector W18x46 on grid 4 at the 2nd floor of Example 7B (no example model;
`tests/unit/test_seaoc_v4_e7_collector.py`).

| Quantity | Manual | Program | | Note |
|---|---|---|---|---|
| Composite φMn, b = 90 in, ΣQn = 264 kips | a = 1.15 in, 549.6 kip-ft (p. 253) | 1.15 in, 538.4 kip-ft | ✓ | the manual interpolates AISC Manual Table 3-19 |
| Axial φPn, braced at mid-span | 262 kips, constrained-axis torsional buckling (p. 252) | 157 kips, minor-axis buckling over 15 ft | ≈ | the program has no constrained-axis buckling (top flange held by the deck), so it is conservative |
| H1-1a with Pu = 82.5 kips, Mu = 141.6 kip-ft | 0.54 (p. 253) | 0.76 | ≈ | from φPn above |
| Fpx, diaphragm shear, chords, deck capacity | Tables 7A-2, 7B-1 and the SDI tables | — | — | not computed by the program |
