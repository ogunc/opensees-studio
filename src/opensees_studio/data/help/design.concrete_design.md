---
title: Design → Concrete Reinforcement Design (ACI 318-19)
group: Design
summary: Bars and stirrups of every rectangular RC beam and column, from the results.
see_also: design.concrete_check, define.concrete_section
order: 481
---

Designs the reinforcement of every frame member whose section is a
**rectangular** fibre section of concrete and bars (the Concrete Section
Wizard's, or its elastic twin), with the demands of Design → Concrete Frame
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

A member marked **NG** has no layout that works within these limits: enlarge
its section. Not designed here: the special moment frame detailing of
Chapter 18 (confinement, strong column, capacity shear), development lengths
and splices, crack control and torsion reinforcement.
