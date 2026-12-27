---
title: Define → Create Pedestrian Bridge
group: Define
summary: A steel half-through truss for pedestrians with the loads and wind of the AASHTO Guide Specifications for Pedestrian Bridges.
see_also: define.truss_bridge, design.bridge_live_load, design.bridge_check, display.influence_line, options.ribbon
order: 951
---

Builds a simply supported steel half-through (pony) truss for pedestrians,
its loads and combinations, after the AASHTO LRFD Guide Specifications for
the Design of Pedestrian Bridges (2009, with the 2015 interim). Needs a 3D
frame model. The bridge runs along +X; the trusses stand at `y = ∓ width/2`.
The defaults are the Guide's own design example (72 ft span, 12 panels of
6 ft, 5 ft deep, trusses 10.5 ft apart, a 10 ft deck, HSS members).

# The structure
- A **Pratt truss with vertical end posts**: the top chord over every panel
  point, diagonals sloping down towards mid-span, pinned at both ends.
- **No overhead bracing**: each vertical is rigid with its floor beam, so a
  vertical, the floor beam and the vertical across form a **U-frame** that
  holds the top chords sideways (Art. 7.1).
- **Stringers** on the floor beams, each panel a simple span, and **X
  bracing** under the deck, joined where its diagonals cross.
- One end on pinned bearings, the other free to slide along the bridge.

**Truss members** sets how the chords, end posts, verticals and diagonals
stand. By default their **wider side runs across the bridge**, as in the
Guide's Design Example (local axis turned 90°): the verticals bend about their
strong axis in the U-frames, the chords buckle sideways about it, and the wind
sees the narrow face. **Depth in the truss plane** keeps the sections as they
come (local axis 0°): the deep side in the truss's plane faces the wind and
the U-frames bend the verticals about their weak axis.

# The loads
- **DEAD**: the steel (self weight), the **Deck and floor** over the width
  between trusses (the example's 25 psf) on the stringers, and the
  **Railing weight** on each bottom chord.
- **PL**: the **Pedestrian load**, 90 psf (Art. 3.1, no impact) on the whole
  clear deck. The Guide patterns it for the worst effect: the influence lines
  are there for that.
- **WS +Y** and **WS -Y** (Art. 3.4): the wind of AASHTO Signs,
  `Pz = 0.00256 Kz G V² Ir Cd` psf (V in mph), with **Ir** 1.15 unless the
  owner says otherwise and **G** at least 1.14. `Kz` (Signs Table 3-5) and
  `Cd` (Signs Table 3-6) are yours: the example takes 1.00 and 2.0. It acts
  on the face of every member of both trusses (the side of a tube that stands in
  the truss's plane)
  and on the **Deck depth**; with it the vertical 0.020 ksf on the deck width
  at its windward quarter point, upward, shared between the trusses by
  statics.
- **Influence stringer 1, 2 …**: a unit load walking along each line of
  stringers.

# Combinations
Art. 3.7: the rows of AASHTO LRFD Table 3.4.1-1 without Strength II, IV and
V, with the factors of the Guide's example: **Strength I** 1.25 DC + 1.75 PL,
**Strength III** 1.25 or 0.90 DC + 1.40 WS, **Service I** DC + PL, and
DC + PL + 0.30 WS, and the envelope of the strength combinations.

# What to check
- Deflection (Art. 5): L/360 under PL, L/220 for a cantilever, L/360
  sideways under the wind.
- Vibration (Art. 6): the first vertical mode above 3.0 Hz and the first
  lateral one above 1.3 Hz (run a modal case). Otherwise
  `f ≥ 2.86 ln(180/W)` or `W ≥ 180 e^(-0.35 f)`, W the dead weight in kips.
- The top chords (Art. 7.1.2): K from Table 7.1.2-1 with the U-frame
  stiffness, and the lateral force of Art. 7.1.1 on the verticals
  (`0.01/K` of the chord force, at least 0.003) and 1 % of the axial force at
  the top of each end post. `core.bridges.pedestrian` has these formulas.

The geometry page names the maintenance vehicle of Table 3.2-1 (H5 for a
deck of 7 to 10 ft, H10 over 10 ft). It applies only where vehicles are not
kept off, never with PL, Strength I only. It is no static case: run the
**Influence stringer** cases and pick it in **Design → Bridge Live Load**,
which moves one truck along and across the deck and adds it to DC in
Strength I.

Not generated either: fatigue (Art. 3.5), temperature and earthquake. The
steel checks of the Design menu follow AISC 360, not AASHTO Section 6.
