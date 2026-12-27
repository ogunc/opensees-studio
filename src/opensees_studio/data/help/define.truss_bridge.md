---
title: Define → Create Truss Bridge
group: Define
summary: A simply supported steel through-truss road bridge with the deck, the wind of AASHTO LRFD and influence lines for HL-93.
see_also: design.bridge_live_load, design.bridge_check, display.influence_line, define.truss, define.load_combinations, options.ribbon
order: 949
---

Builds a simply supported steel through-truss road bridge, its permanent
loads, the wind of AASHTO LRFD Bridge Design Specifications (9th edition,
2020) and one influence line case per line of stringers, with its
combinations. Needs a 3D frame model. The bridge runs along +X; the two
trusses stand at `y = ± width / 2`.

# Trusses and floor
- **Truss type** — **Pratt**: a vertical at every inner panel point and
  diagonals sloping down towards mid-span (both diagonals of the middle panel
  when the count is odd, not joined); **Warren**: no verticals, the top joints
  over the middle of the panels. Both have inclined end posts (Art. 6.14.2.1).
- **Span**, **Panels** and **Truss depth** — between the bearings, equal
  panels, between the chords' working lines.
- **Width between trusses** and **Roadway width** — the roadway is centred and
  gives the design lanes of Art. 3.6.1.1.1 (`INT(w / 12 ft)`, two half lanes
  from 20 to 24 ft) and the multiple presence factor `m`, shown on the last
  page.
- **Stringer lines** — equally spaced over the roadway.

Under the fields the page warns, without refusing, when the geometry falls
outside the usual limits: less than 17.5 ft (5.33 m) from the roadway to the
overhead bracing (Art. 2.3.3.2, measured here to the top chord's working line,
so the real clearance is smaller), a depth under 0.100 L (Table 2.5.2.6.3-1,
optional), and diagonals outside 40° to 60° from the horizontal (Steel Bridge
Design Handbook 2022, chapter 5).

What it builds: continuous chords and end posts; verticals and diagonals pinned
at both ends; a floor beam at every bottom panel point, pinned to the trusses;
the stringers, a simple span per panel; top and bottom lateral bracing, an X
in every panel joined where its diagonals cross (Art. 6.7.5.4) and pinned at
the chords; a strut at every top joint, pinned, except the two portal struts,
rigid with the end posts (Art. 6.14.2.7.2). One end sits on pinned bearings;
at the other end the bearings slide along the bridge and one of them is held
across.

# Sections
AISC wide flanges for the chords, end posts, web members, floor beams,
stringers and struts, and angles for the bracing, unless you pick sections of
the project. They are a starting point for a 50 to 70 m span, not a design.

# Loads
- **DC** (the project's self-weight case) — the steel, the **Slab thickness**
  over the whole width between the trusses at 0.145 kcf (22.8 kN/m³, Table
  3.5.1-1) on the stringers, and the **Barrier weight** of each side on the
  bottom chords.
- **DW** — the **Wearing surface** over the roadway at 0.140 kcf (22.0 kN/m³),
  on the stringers.
- **WS +Y** and **WS -Y** — the Strength III wind across the bridge (Art. 3.8):
  `PZ = 2.56e-6 V² KZ G CD` ksf, V in mph, with the **Wind speed** of the map,
  `KZ` of Eqs. 3.8.1.2.1-2 to -4 for the **Exposure** at the height of the
  top of the trusses (**Height above ground** plus the depth, at least 33 ft)
  and G = 1.0. Every member of both trusses takes it on its width times its
  length, with `CD` 2.0 on the windward truss and 1.0 on the leeward one (1.0
  and 0.5 for round members, Table 3.8.1.2.1-2); the floor system (slab,
  stringer depth and **Barrier height**) takes `CD` 1.3 at the windward bottom
  panel points. The vertical wind of Art. 3.8.2, 0.020 ksf on the width
  between trusses, acts upward at the windward quarter point: three quarters
  on the windward truss, one quarter on the leeward one.
- **Influence stringer 1, 2 …** — a unit load walking along each line of
  stringers (**Influence line stops per stringer** stops in each panel).
  **Design → Bridge Live Load** places the HL-93 lanes across the roadway on
  them and adds DC and DW for every member; Display → Influence Line puts
  HL-93 on any one response of them.

# Combinations
From Tables 3.4.1-1 and 3.4.1-2, without the live load: **Strength I (DC,
DW)** at 1.25 DC + 1.50 DW, **Strength III** with each wind and the permanent
loads at their maximum (1.25, 1.50) and minimum (0.90, 0.65) factors, **Service
I (DC, DW)**, and their envelope. **Design → Bridge Live Load** gives
Strength I and Service I with the HL-93 lanes for the axial force of every
member.

Not generated yet: the live load as static cases, braking (BR), the wind on
the live load (WL) and with it Strength V, the Service I wind, skewed wind,
the wind on the bracing, struts and floor beams, fatigue, temperature and
earthquake. The steel checks of the Design menu follow AISC 360, not AASHTO
Section 6.
