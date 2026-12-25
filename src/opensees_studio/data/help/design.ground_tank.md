---
title: Design → Ground Tank (AWWA D100-21)
group: Design
summary: AWWA D100-21 calculator for a ground-supported flat-bottom steel water tank: shell courses, wind, earthquake, anchorage and freeboard.
see_also: design.tank_check, define.elevated_tank
order: 514
---

A reservoir or standpipe that stands on its bottom plate is sized by the
formulas of AWWA D100-21, not by a frame model, so this command is a
calculator: it does not touch the project. Fill in the tank on the left; the
report on the right follows every field. Units are SI whatever the project's
units (m, mm, MPa, kN, m/s).

**The tank.** Diameter, water depth (the maximum water level, also taken as
the maximum operating level), and the shell courses from the bottom up, each
with its height and thickness. The bottom plate, an optional butt-welded
bottom annulus (0 takes the bottom plate), the yield stresses, the corrosion
allowance, the joint efficiency of Table 11, the roof weight (framing and
permanent loads, no live load), the share of it the shell carries (1 when
the roof has no interior columns) and the appurtenances on the shell. Tick
**Mechanically anchored** to give the anchors: number, bolt diameter, Fy
and Fu.

**What it checks.**

* Each course against Eq 3-37 (head from the water level to the bottom of
  the course, 15 ksi of Table 5 times the joint efficiency) plus the
  corrosion allowance, at least the thickness of Table 12.
* Wind (Sec. 3.1.6): `pw` of Eq 3-5 up the shell, base shear and overturning
  moment, and the uplift per anchor of Eq 3-39; a self-anchored tank whose
  shell would lift is told to be anchored. The roof's own wind is not
  included.
* Earthquake (Sec. 13.5): `Ai` with `Sai = SDS` (Eq 13-13, `Ri` 2.5
  self-anchored or 3.0 anchored), the sloshing period `Tc` (Eq 13-18) and
  `Ac` (Eqs 13-8, 13-9, 13-14, `Rc` 1.5), the impulsive and convective
  weights and heights (Eqs 13-20 to 13-26), `Ms` (Eq 13-19) and `Vf`
  (Eq 13-27).
* Self-anchored tanks: the overturning ratio `J` (Eq 13-32) with the
  bottom annulus resistance `wL` (Eq 13-33), the annulus width (Eq 13-34),
  and the shell compression (Eqs 13-35 and 13-36) against the seismic
  allowable with the pressure increase (Eqs 13-43, 13-45 to 13-47).
  Anchored tanks: Eq 13-35 against Eq 13-44, and the uplift per anchor
  `PS` (Eq 3-40) and `Pab` (Eq 3-38).
* The hydrodynamic hoop stress of every course (Eqs 13-38a and 13-38b, the
  larger) added to the hydrostatic one, against `4/3 s E`.
* Sliding (Eq 13-48) and the freeboard of Table 25 from the sloshing wave
  (Eqs 13-49 to 13-53).
* Anchors: at least 6, no farther apart than 3.05 m, at least 25.4 mm, and
  the stress on 0.75 of the gross area against Table 5 plus one third for
  wind, and Sec. 3.3.3.2 for earthquake.

Two equations of the printed standard carry a typo, corrected here and said
in the notes: the heading of Eq 13-26 reads `Xi` (it is `Xc`), and Eq 13-47
is printed for `P/E (R/t)² ≤ 0.064` (it is the branch above, where it meets
Eq 13-46).

The same calculation is `opensees_studio.core.tanks.ground.ground_tank_report`
for a script.
