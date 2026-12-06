---
title: Design → Concrete Frame Check (ACI 318-19)
group: Design
summary: Reinforced concrete members: axial force and bending, shear, torsion, minimum steel.
see_also: define.concrete_section, design.steel_check
order: 480
---

Checks every frame member whose section is a **fibre section of concrete and
bars** — the Concrete Section Wizard's, the Section Designer's or any other — or
the elastic section the wizard made next to it (`<name> (elastic, …)`): the
reinforcement is read from the fibres, so the analysis can run on the cracked
elastic section while the design uses the bars. Stations, load sets and
combinations are those of Design → Steel Frame Check (25 stations, every
combination or every static case).

# What it checks (ACI 318-19, SI expressions in consistent units)
- **Axial force and bending**: strain compatibility, εcu = 0.003 and the
  0.85 f'c stress block over a = β1 c (22.2), bars elastic-perfectly plastic,
  for a sweep of neutral-axis depths: the interaction curve about each axis. φ
  goes from 0.65 (tied) or 0.75 (spiral) to 0.90 with the net tensile strain
  (Table 21.2.2), and φPn,max = 0.80 φP0 (tied) or 0.85 φP0 (spiral). Each
  station's Mu is compared with φMn at its Pu, using the bars on the side the
  moment puts in tension.
- **The section's own shape**: the concrete is the patches the fibres come from
  (rectangles and quadrilaterals as polygons, a circular patch as an annular
  sector of 1024 chords per turn), so the depths are measured from the real face
  and the stress block covers exactly the concrete within a of it, whatever the
  fibre mesh. φMn and the interaction surface are found at each Pu by solving
  for the neutral axis between the sampled points, not read off a chord: within
  0.1 % of the closed forms for rectangles, T sections and circles, never above
  them by more. A fibre given on its own (an imported section) stays a point.
- **Biaxial bending**: Bresler's reciprocal load method above 0.1 f'c Ag, the
  linear load contour below.
- **Shear**: Vc = (0.17 λ √f'c + Nu/(6 Ag)) bw d when the stirrups reach
  Av,min = max(0.062 √f'c, 0.35) bw s / fyt (9.6.3.4), otherwise
  Vc = (0.66 λ λs ρw^(1/3) √f'c + Nu/(6 Ag)) bw d with the size effect λs
  (Table 22.5.5.1, √f'c ≤ 8.3 MPa there), Nu/(6 Ag) ≤ 0.05 f'c; Vs = Av fyt d / s
  (fyt ≤ 420 MPa, 22.5.3.3) with the
  stirrups given here (the same for every member), Vs ≤ 0.66 √f'c bw d, φ = 0.75.
  bw is the gross area over the depth: exact for rectangles, conservative for
  circles, but wider than the web of a T, L or hollow section, which the
  member's notes then say (check that web's shear by hand).
- **Torsion threshold**: φ 0.083 λ √f'c Acp²/pcp, times √(1 + Nu/(0.33 Ag λ √f'c))
  with an axial force Nu (Table 22.7.4.1(a), √f'c ≤ 8.3 MPa); above it the
  member is flagged for torsion design, which is not done here.
- **Beams** (Pu < 0.1 f'c Ag in every load set): As,min (9.6.1.2) and
  εt ≥ 0.004 (9.3.3.1), for each sense of bending with bars on its tension side.
- **Columns** (the others): 0.01 Ag ≤ Ast ≤ 0.08 Ag (10.6.1.1).

**One set of formulas.** The limits are evaluated with the code's SI formulas in
every unit system (√f'c in MPa, 420 MPa, 8.3 MPa), so a ratio never depends on the
unit system; the inch-pound formulas of ACI 318 give values that differ by a percent
or two. The check's notes say so.

Not checked: slenderness (6.6.4: run P-Delta or a buckling analysis), crack
control, development and splices, and the seismic detailing of special moment
frames. **Show ratios on model** paints the members by their governing ratio;
right-click a member there to preview, print or export its design calculation
(see Display Steel Ratios on Model).
Verified on a simply supported beam (flexure and shear by hand, Verification
Manual D-12) and the balanced point of a column (unit tests).
