---
title: Define → Create Guyed Mast
group: Define
summary: A straight lattice mast held by tension-only guys with their initial tension, with TIA-222-H wind.
see_also: define.tower, define.monopole, design.tower_check, define.load_combinations
order: 947
---

Builds a guyed telecom mast: a straight lattice mast, its levels of guys out
to anchors in the ground, its antennas and feed lines, and the wind of
TIA-222-H. The pages are those of **Define → Create Telecom Tower** (geometry,
sections, appurtenances, wind) plus **Guys**; the geometry starts straight
(no taper, the same width at the base and the top), as a guyed mast must be.

# Guys
One row per level of guys:

- **Elevation** — where the guys hold the mast; they take the leg joints of
  the level nearest it.
- **Anchor radius** and **Anchor elevation** — where the anchors stand,
  measured from the mast's axis and its base. Each leg has its guy, out in the
  direction of that leg; guys of several levels that reach the same point share
  one anchor (a fixed joint).
- **Strand** — extra-high-strength 7-wire strand (EHS 1/4 to EHS 1), with its
  diameter, breaking strength and weight; its metallic area is `0.60 d²`.
- **Initial tension** — a percentage of the breaking strength (10 % is usual).

A guy is a co-rotational truss that works in tension only, with its initial
tension in its material (`InitStressMaterial` on `Elastic E 0 0`), so it acts in
every case and the guy goes slack when the mast moves towards it. `E` is
Ernst's equivalent modulus at the initial tension,
`E / (1 + (w Lh)² A E / (12 T0³))` with `E` = 23,000 ksi, the weight `w` and
the horizontal projection `Lh`: the stiffness lost to the sag.

# Loads
The mast takes the wind of the telecom tower with the gust factor of a guyed
mast, `Gh = 0.85`. On every guy, `qz Gh 1.2 D L |wn| (wn · w)` along the wind,
with `qz` at the guy's mid height and `wn` the part of the wind's direction
normal to the guy; half goes to the mast and half to the anchor. Half of each
guy's weight goes to the mast in the dead load.

# Analysis
The guys do not superpose: every case runs by Newton iteration in 10 load
steps, and every combination (`1.2 D + 1.0 W`, `0.9 D + 1.0 W`, `1.0 D + 1.0
Ws`) is a case of its own (`Comb: …`). The guys go in groups named after their
strand (**Guys EHS 1/2**); Design → Tower Members checks their tension against
`0.6` times the breaking strength, and the mast's members as those of a
telecom tower.

With ice (Ice cases on the Wind page) half the weight of the ice on each guy
hangs on the mast in the case ICE, and the wind on ice blows on guys `2 ti`
wider.

With **Earthquake cases** the weight is the mast's, its appurtenances' and
feed lines', and half of every guy, and the period is `h^0.75 / 122` (h in ft,
TIA-222-H 2.7.7.1.3.4) unless given.

**Pattern loads** (on the Wind page) give a mast with three spans or more,
one of the top three longer than 80 ft, a case per direction with the mean
pressure in each of those spans; the guys keep their full wind.

Not generated yet: a guy breaking (TIA-222-H Annex E: its dynamic force needs
the stiffness of the mast, which openXtorre takes from its own model), and the
temperature change of the guys (openXtorre lowers it 50 °F with ice).
