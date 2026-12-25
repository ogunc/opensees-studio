---
title: Masonry → Reinforced Walls (TMS 402)
group: Design
summary: Strength design of the reinforced masonry walls with TMS 402-16: flexure and axial load, shear, capacity design of special walls, and the limits on the bars.
see_also: masonry.simplified_check, define.masonry_walls
order: 828
---

Checks every wall whose kind is **Reinforced** (Masonry → Masonry Walls) with
the strength design of TMS 402-16, chapter 9. The forces come from the
storeys of [Simplified Check](masonry.simplified_check): set the seismic code,
loads and floor areas there first. This dialog does not change them.

## Forces of each wall

- **Vu** is the wall's share of its storey's shear, by effective area, as in
  the simplified check.
- **Mu** is the same share of the overturning moment of the storey forces
  about the base of the storey (the wall is a cantilever from its base).
- **D** and **L** are the gravity loads above the wall's mid-height. The
  earthquake is checked with **0.9 D** (the least axial load; also the Pu of
  the masonry shear) and with **1.2 D + f1 L**, f1 the *Live load factor with E*
  (0.5 in ASCE 7 for ordinary live loads).

Each wall is taken over its full length and thickness. Doors and windows are
not deducted, as in the simplified check; check the piers between large
openings by hand.

## Data

- **Units**: concrete (εmu = 0.0025) or clay (εmu = 0.0035) masonry.
- **f'm** and **fy** in MPa (2000 psi = 13.8 MPa; Grade 60 = 414 MPa).
- **Shear wall class**: ordinary, intermediate or special reinforced
  (TMS 402 7.3.2). It sets the maximum reinforcement, the bar spacing and, for
  special walls, the capacity design of shear.
- **Grouting**: solid (γg = 1.0) or partial (γg = 0.75).
- **Count bars in compression**: the bars in compression add to the flexural
  strength. The worked examples count them; untick it to leave them out.
- **Bars of each wall**: the vertical bar and its spacing (the bars run from
  the cover to the other end at most that far apart), a different bar at the
  two ends if any (0 = the same), the horizontal bar and its spacing (bond
  beams), and the cover to the centre of the end bar. All in mm and mm².

## Checks

- **Flexure and axial load**: Mu ≤ φMn with φ = 0.9, Mn by strain
  compatibility (stress block 0.80 f'm over 0.80 c, bars elastic-plastic) at
  both axial loads and in both directions of bending.
- **Axial strength** (9.3.4.1.1): Pu ≤ φPn with the slenderness reduction;
  the effective height is twice the height for a wall whose top is free.
- **Shear** (9.3.4.1.2): Vn = (Vnm + Vns) γg, Vnm = [4.0 − 1.75 Mu/(Vu dv)] An
  √f'm + 0.25 Pu, Vns = 0.5 (Av/s) fy dv, with the upper limit of 6 to 4
  An √f'm γg; φ = 0.8, dv the length of the wall. For a **special** wall the
  design shear **Vu,d** is the shear of 1.25 Mn, at most 2.5 Vu
  (7.3.2.6.1.1).
- **Maximum flexural reinforcement** (9.3.3.2): with the masonry at εmu and
  the extreme bar at α εy, the wall must still hold D + 0.75 L. Where
  Mu/(Vu dv) ≥ 1, α is 1.5 for ordinary, 3 for intermediate and 4 for special
  walls (9.3.3.2.1 to 9.3.3.2.3); a squat wall takes 1.5 whatever its class,
  because a reinforced shear wall is designed with R > 1.5 (9.3.3.2.4).
- **Spacing**: 120 in. (3048 mm) both ways for ordinary walls (7.3.2.3.1);
  48 in. (1219 mm) for the vertical bars and 120 in. for the horizontal ones of
  intermediate walls (7.3.2.5); the least of L/3, H/3 and 48 in. both ways for
  special walls (7.3.2.6 a, b).
- **Special walls** (7.3.2.6 c): ρv and ρh at least 0.0007 each and 0.002
  together, and ρv at least a third of the horizontal ratio the shear needs.

The clauses were checked against the text of TMS 402-16. The formulas
reproduce the worked examples of Taly (2011, Examples 7.16 to 7.18) and
Klingner (2010, 6.4.3), written for the 2008 MSJC Code, whose equations
TMS 402-16 keeps.

**Save Report…** writes the memory (PDF, HTML or Markdown) in the interface
language: the data, the bars of each wall and every check.
