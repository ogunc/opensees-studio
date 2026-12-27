---
title: Define → Create Monopole
group: Define
summary: A tapered round or polygonal steel pole: shafts, antennas, TIA-222-H wind and P-Delta combinations.
see_also: define.tower, define.guyed, design.tower_check, define.load_combinations, analyze.run
order: 946
---

Builds a monopole into the open 3D frame model as one undoable step: the pole
fixed at its base, cut into members with the section of their mid-height
diameter, the weight of the antennas and feed lines, the TIA-222-H wind along
+Y and +X and the combinations, each solved as a case of its own with P-Delta.
The pole stands on the origin; the project switches to the **Tower**
workspace.

The wizard needs a 3D frame model (ndm = 3, ndf = 6).

# Pole
- **Cross-section** — 8, 12, 16 or 18 sides, or round.
- **Segments** — one row per shaft from the base up: its **length**, its
  **bottom** and **top diameter** (across flats for a polygon) and its **wall
  thickness**, in the project's length unit. **Lap** is how far the shaft slips
  over the one below (0 for the bottom one): the pole is the sum of the lengths
  less the laps, and each shaft shows from the top of the one below.
- **Member length** — the pole is cut into members no longer than this; each
  has an elastic section at its mid-height: `A = n s t`,
  `I = n t (a² s + s³/12)/2` with the mid-wall apothem `a = (d − t)/2` and side
  `s = 2a tan(π/n)`, or a tube when round, made of the project's default steel.
  The section keeps its shape (a regular polygon or a pipe), which the 3D view
  draws and Design → Tower Members checks.

# Appurtenances
The same table as the telecom tower: elevation, count, EPA facing the wind and
edgewise (m²), weight (kN), azimuth and Ka, and the feed lines from the base to
the highest appurtenance (EPA and weight per metre, outside the pole). See
Define → Create Telecom Tower.

# Wind (TIA-222-H)
The same fields as the telecom tower. On every member the force is
`qz Gh CF D L` with Kd = 0.95, Gh = 1.10 and CF of TIA-222-H tables 2-8a (with
feed lines outside the pole) or 2-8b by `C = √(Kzt Kz Ke) V D`; half goes to
each end. Feed lines add their EPA along the members they run by; an
appurtenance adds `qz Gh Ka EPA` at the nearest joint. The wind blows along +Y
(0°) and along +X (90°), with service cases when ticked.

# Combinations
TIA-222-H 2.3.2: `1.2 D + 1.0 W` and `0.9 D + 1.0 W` per direction,
`1.2 D + 1.0 Di + 1.0 Wi` with ice, `1.0 D + 1.0 Ws` with the service wind. Each one is a static case of its own (`Comb:
…`), solved by Newton iteration with the P-Delta transformation of the pole,
so the second-order effects TIA-222-H asks for are in every result; the
combinations read those cases.

The strength of the shaft (TIA-222-H 4.8.2) is Design → Tower Members; the
steel frame check does not check these sections, which are not AISC shapes.

# Ice
With **Ice cases** ticked (as in Define → Create Telecom Tower: thickness ti
of the map, wind speed with ice Vi, risk category) the case **ICE** carries
the weight of the ice on the pole (`π ti (D + ti)` per length, ti growing with
the height), the appurtenances and the feed lines, and a **WIND ICE** case per
direction blows at Vi on the pole `2 ti` wider, with the subcritical CF.

# Earthquake
With **Earthquake cases** ticked (as in Define → Create Telecom Tower) the
pole gets the equivalent lateral force of TIA-222-H 2.7 with R = 1.5, along +Y
(EQ 0°) and +X (EQ 90°); its period is Rayleigh's quotient of the pole as a
cantilever (bending only) under its weights applied sideways, unless given.

Not generated yet: flanges and slip joints, and the twist limits of the
antennas.
