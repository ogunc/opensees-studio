---
title: Define → Create Telecom Tower
group: Define
summary: A self-supporting lattice telecom tower: legs, bracing, antennas, TIA-222-H wind and combinations.
see_also: define.monopole, define.guyed, design.tower_check, define.section_library, define.sign, define.load_combinations, design.steel_check
order: 944
---

Builds a self-supporting lattice tower (torre autosoportada) into the open 3D
frame model as one undoable step: the legs, the bracing of every face, the
horizontals, a group per kind of member and section, the weight of the
antennas and feed lines, one TIA-222-H wind case per direction and the
combinations. The tower stands on the origin with Z up; face 1 is the face on
the -Y side. The project switches to the **Tower** workspace, whose tab
gathers the wizard, the cases, Run, the steel check and the report.

The wizard needs a 3D frame model (ndm = 3, ndf = 6).

# Tower geometry
- **Legs** — 3 (a triangle in plan) or 4 (a square).
- **Tower height**, **base width** and **top width** — widths of a face
  between leg centres. The tower narrows linearly from the base up to **Taper
  ends at**, and is straight above; zero there makes it straight from the
  base (then both widths are equal).
- **Panels** — panels of equal height from the base to the top.
- **Bracing** — X (the diagonals are joined where they cross), a single
  diagonal alternating from panel to panel, K down, K up or diamond.
- **Horizontals at every level** — otherwise there is a horizontal only
  where the bracing needs one and at the top.
- **Fixed base** — the legs are pinned at their base otherwise (anchor bolts).

Legs are continuous; diagonals and horizontals are pinned to the legs.

# Sections
One section for the legs, one for the diagonals and one for the horizontals.
The first entry of each list creates a default AISC angle with the tower
(L4×4×3/8 legs, L2×2×3/16 diagonals and horizontals). The wind takes the
width of each member facing it from its shape, so choose angles, pipes or
tubes from the library: a pipe is a round member (its Rr applies), the others
are flat.

# Appurtenances
One row per kind of appurtenance at one elevation: its **elevation** above
the base, how many (**count**), the **EPA** of one facing the wind (front) and
edgewise (side), in m², its **weight** in kN, the **azimuth** it faces (degrees
from the normal to face 1 towards +X) and **Ka** (1.0 exposed; 0.8 for three
or more mounts at one level that do not stand out of the top). For a wind at
angle θ to its front its EPA is `Ka (EPA_N cos²θ + EPA_T sin²θ)`. Its weight
and its wind go to the legs of the nearest level. The last three columns,
**EPA front with ice**, **EPA side with ice** and **ice weight each**, are
used only with ice.

**Feed lines** — the coax, waveguides and ladder from the base to the highest
appurtenance: their EPA and their weight per metre of tower, and with ice
their EPA with ice and the weight of the ice per metre. Zero for none.

# Wind (TIA-222-H)
- **Basic wind speed** — V of TIA-222-H, the 3-second gust at 10 m for the
  risk category of the structure.
- **Exposure** B, C or D, **topographic category** 1 to 4 and, for 2 to 4,
  the **crest height**; the **site elevation** above sea level gives Ke.
- **Service wind cases** — the same wind with the service speed (60 mph,
  26.8 m/s, unless the owner gives another), for the deflections and the
  twist of the antennas.
- **Pattern loads (TIA-222-H 3.7)** — on a tower whose legs change slope,
  one more wind case per direction with the mean pressure (0.55, 0.60 or 0.65
  of the wind for exposure B, C or D) above the change of slope, and one with
  it below; each only with `1.2 D`. On a guyed mast with three spans or more,
  one of the top three longer than 80 ft (24.4 m), one case per each of those
  spans (the cantilever counts as one), the guys keeping their full wind.

# Ice (TIA-222-H)
Tick **Ice cases** and give the **ice thickness** ti of the map, the **wind
speed with ice** Vi and the **risk category** (I to IV). The design thickness
at a height is `ti Ii Kiz Kzt^0.35`, with `Kiz = (z/33 ft)^0.10` (at most 1.4)
and the importance factor Ii of table 2-3 (no ice in category I, 1.0 in II,
1.15 in III, 1.25 in IV). The plan adds:

- a case **ICE** (Di): the weight of the ice, 56 lb/ft³ (8.8 kN/m³), on every
  member (`π ti (w + ti)` per length, half to each end), plus the **ice
  weight** of each appurtenance and of the feed lines;
- a **WIND ICE** case per direction at Vi, with every member `2 ti` wider, the
  round members subcritical, and the **EPA with ice** of the appurtenances
  (empty: their EPA without ice) and of the feed lines;
- the combination `1.2 D + 1.0 Di + 1.0 Wi` per direction.

# Earthquake (TIA-222-H 2.7)
Tick **Earthquake cases** and give **Ss** and **S1** of the map, the **site
class** (A to E; class D taken without soil data has Fa at least 1.2), **TL**
and, if known, the **period** (zero: the plan computes it). The **risk
category** gives Ie (1.0, 1.25 in III, 1.5 in IV). The equivalent lateral
force of 2.7.7.1: `SDS = 2/3 Fa Ss`, `SD1 = 2/3 Fv S1`,
`Cs = SDS Ie / R` (R = 3.0 for a lattice, 1.5 for a pole) bounded by
`SD1 Ie / (T R)` and at least `0.044 SDS Ie` and 0.03, `Vs = Cs W` with W the
weight of the members, appurtenances, feed lines and half of every guy, shared
as `W z^ke / Σ W z^ke` (ke from 1 at 0.5 s to 2 at 2.5 s). One case **EQ**
per wind direction; the combinations are `(1.2 + 0.2 SDS) D + 1.0 E` and
`(0.9 - 0.2 SDS) D + 1.0 E`. The period is the formula of 2.7.7.1.3.2 for a
self-supporting lattice, `h^0.75 / 122` (h in ft) for a guyed mast, and
Rayleigh's quotient of the pole as a cantilever for a monopole. The
coefficients are a port of openXtorre, pinned against its own results.

# How the wind is applied
Every panel is a section of TIA-222-H 2.6.11: its solidity ε is the projected
area of the members of one face (both legs, its diagonals and the horizontal
above it) over its gross area; `qz = 0.00256 Kz Kzt Ke Kd V²` (psf, V in mph)
with Kd = 0.85 at its mid-height; `CF = 4ε² − 5.9ε + 4` (square) or
`3.4ε² − 4.7ε + 3.4` (triangular); `(EPA)S = CF (Df ΣAf + Dr ΣAr Rr)` with the
direction factors of table 2-7 and Rr of the round members; and the force
`qz Gh (EPA)S` with the gust factor Gh (0.85 to 1.0 by the height). Half of it
goes to the legs at each end of the panel. The feed lines add their EPA to the
panels they run along. The directions are 0° and 45° for a square tower, 0°,
60° and 90° for a triangular one.

The combinations are TIA-222-H 2.3.2: `1.2 D + 1.0 W` and `0.9 D + 1.0 W` for
every direction, `1.2 D + 1.0 Di + 1.0 Wi` with ice, `(1.2 ± 0.2 SDS) D +
1.0 E` with the earthquake, `1.0 D + 1.0 Ws` with the service wind, and an
envelope of each group.

Not generated yet: the modal procedure of 2.7.7.2; a monopole is Define → Create Monopole and a guyed mast Define → Create
Guyed Mast. Design → Tower Members checks the members to TIA-222-H chapter 4. The wind functions
are a port of openXtorre and are pinned against its own results.
