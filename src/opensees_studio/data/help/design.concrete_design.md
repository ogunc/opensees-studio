---
title: Design → Concrete Reinforcement Design (ACI 318-19)
group: Design
summary: Bars and stirrups of every RC beam and column, from the results.
see_also: design.bar_schedule, design.live_load_reduction, design.concrete_check, define.concrete_section
order: 481
---

Designs the reinforcement of every frame member whose section is a fibre
section of concrete and bars (the Concrete Section Wizard's, or its elastic
twin): beams that are a **rectangle, a T or an L**, and columns that are a
**rectangle or a circle**, with the demands of Design → Concrete Frame
Check: the same load sets (every combination, or what that dialog chose) at the
same 25 stations. Run the cases first. A horizontal member is a beam, a
vertical one a column; a sloping member is left alone.

Press **Design Reinforcement** to fill the table, then **OK** to keep the bars. They are
saved with the project per member, and Design → Concrete Frame Check, the
calculation memory and the drawings read them instead of the bars of the
section. The analysis does not change: the members keep their section and its
stiffness. Tick **Remove the designed bars** and press OK to go back to the
section's own bars.

# Beams
- Three zones: the quarter at each end (top bars over the support) and the
  middle half.
- Required steel of each face for the largest moment that puts it in tension,
  `As = 0.85 f'c b / fy (d − √(d² − 2 Mu / (φ 0.85 f'c b)))`, φ = 0.9, no less
  than As,min of 9.6.1.2 or 4/3 of the required (9.6.1.3), and at least two
  bars along each face.
- One bar size per face (φ12 to φ32, or #4 to #10), in one layer with the
  clear spacing of 25.2.1, max(25 mm, db); a second layer when one does not
  hold them (25.2.2). The least steel wins, then the fewest bars.
- Every zone is then checked by strain compatibility with both faces in place
  (the frame check's interaction curve): a bar is added until φMn ≥ Mu in both
  senses, εt ≥ 0.004 (9.3.3.1) and As ≥ As,min.
- A T or an L is as wide as its flange where the flange is compressed, and as its
  web for the shear, the minimum steel and the bars that fit. The flange is the
  one of the section: draw the effective width of Table 6.3.2.1.
- Stirrups (φ10 or φ12, two legs, then four): Vc = 0.17 λ √f'c bw d, Vs =
  Vu/φ − Vc with φ = 0.75, s ≤ d/2 and 600 mm (d/4 and 300 mm when Vs > 0.33
  √f'c bw d, 9.7.6.2.2), Av,min of 9.6.3.4, in steps of 25 mm. The end zones
  are 2 h long.

# Columns
- The wizard's layout: bars on each ±y face (corners included) and
  intermediate bars on each ±z face, with the clear spacing of 25.2.3,
  max(40 mm, 1.5 db), and 1 % ≤ ρ ≤ 4 % (10.6.1.1 allows 8 %; 4 % leaves room
  for the splices).
- The candidates go by steel area, each bar weighing a little more (fewer,
  larger bars are cheaper to place); the first that carries the axial force
  with biaxial bending at both ends and the middle of the column, for every
  load set, wins. It is checked as the frame check does (Bresler above 0.1
  f'c Ag).
- Ties: as for beams with Nu in Vc (22.5.6.1), and s ≤ 16 db, 48 dtie and the
  least dimension (25.7.2.1).
- **Circular**: a ring of six bars or more for the resultant moment, and the
  resultant shear with bw = D and d = 0.8 D (22.5.2.2). Circular ties follow the
  same limits. With *Transverse reinforcement: spiral* in the frame check the
  pitch follows 25.7.3: ρs ≥ 0.45 (Ag/Ach − 1) f'c/fyt and 25 to 75 mm clear.

# Torsion
Torsion under φTth (22.7.4.1) is neglected. Above it:
- the stirrups are closed, with 135° hooks (25.7.1.6), and each outer leg takes its
  share of the shear plus At/s = Tu / (φ 2 Ao fyt), Ao = 0.85 Aoh, at ph/8 and
  300 mm at most;
- Al = Tu ph / (φ 2 Ao fy), no less than 9.6.4.3, is added to the bars of bending.
  A beam gets bars on its side faces, at most 300 mm apart (9.7.5.1), and what
  is left goes half to the top and half to the bottom; a column adds it to all
  its bars, station by station;
- the section must satisfy 22.7.7.1, or the member is NG.

**Torsion** chooses *Equilibrium* (all of Tu, the default) or *Compatibility*
(Tu up to φTcr, 22.7.3.2). It is saved with the project and Design → Concrete
Frame Check uses the same choice.

# Slender columns
**Slenderness** magnifies the moments as the frame check does (6.6.4), with (EI)eff from
the concrete alone, 0.4 Ec Ig/(1 + βdns), because the bars are not known yet. A column over
0.75 Pc, over 1.4 times its first-order moment, or in a storey with δs > 1.5 is NG: it
needs a larger section or a stiffer frame, not more bars.

# Special moment frame (Chapter 18)
**Frame system** chooses the rules: *Ordinary* is the above; *Special moment
frame* (seismic design category D to F, for example Managua under the NSCM)
adds Chapter 18. It is saved with the project and Design → Concrete Frame
Check uses the same choice.
- Beams: bars of 16 mm or more and no larger than hc/20 of the columns they
  run through (18.8.2.3), ρ ≤ 0.025, Mn+ ≥ Mn−/2 at the faces and Mn ≥
  Mn,max/4 anywhere (18.6.3.2). End hoops over 2 h at s ≤ min(d/4, 6 db,
  150 mm) (18.6.4.4), sized for the capacity shear Ve = (Mpr,i + Mpr,j)/ln + Vg
  with Mpr at 1.25 fy and φ = 1 (18.6.5.1); Vc = 0 when the sway part is at
  least half of Ve (18.6.5.2).
- Columns: least side ≥ 300 mm, 1 % ≤ ρ ≤ 6 %, a tie leg on every bar so that
  hx ≤ 350 mm, or 200 mm when Pu > 0.3 Ag f'c (18.7.5.2), strong column ΣMnc ≥ 1.2 ΣMnb at each joint
  (18.7.3.2, the beams' strengths split over the columns at the joint; not at
  the roof), confined ends lo = max(h, ln/6, 450 mm) with s ≤ min(b/4, 6 db,
  so) and Ash of Table 18.7.5.4, and the capacity shear 2 Mpr/ln (18.7.6).

A member marked **NG** has no layout that works within these limits: enlarge
its section. Not designed here: development lengths and splices, crack
control, circular beams and T or L columns (these two are checked, not
designed), and the Chapter 18 rules of circular columns.
