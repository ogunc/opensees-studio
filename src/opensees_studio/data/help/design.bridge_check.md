---
title: Design → Bridge Members (AASHTO LRFD)
group: Design
summary: The axial check of a truss bridge's chords, end posts, verticals, diagonals and bracing to AASHTO LRFD 9th ed. 6.8 and 6.9.
see_also: define.truss_bridge, define.footbridge, design.bridge_live_load, define.load_combinations
order: 516
---

Checks the members of the groups that **Define → Create Truss Bridge** and
**Create Pedestrian Bridge** write, with the largest compression and tension
each one takes over the load combinations whose cases have results (each static
case on its own when the project has no combination). Run the cases first.

- **Primary members** (6.8.4, 6.9.3): top and bottom chords, end posts,
  verticals and diagonals. `Kℓ/r ≤ 120` in compression, `ℓ/r ≤ 200` in tension.
- **Secondary members**: top and bottom lateral bracing and struts. `Kℓ/r ≤ 140`,
  `ℓ/r ≤ 240`.
- Floor beams and stringers are flexural members and are not checked here, and
  neither is the bending of the continuous chords (6.9.2.2).
- The top chords of a half-through (pony) truss, which has no top lateral
  bracing, buckle out of the truss plane against the U-frames (Pedestrian Guide
  Specification 7.1.2, a `K` well above 1). The check takes the same `K` in both
  planes and says so in its notes: check that buckling with the Guide's `K`.

**Compression** is `φc Pn` with `φc = 0.95` (6.5.4.2). `Pn` follows 6.9.4.1.1:
`0.658^(Po/Pe) Po` while `Po/Pe ≤ 2.25`, else `0.877 Pe`, with `Po = Fy Ag` and
`Pe = π² E Ag/(Kℓ/r)²`. The check takes the least `r`, and `ℓ` is the member's
length from joint to joint. **K** comes from 4.6.2.5: 0.750 for bolted or
welded ends, 0.875 for pinned ends.

A cross-section with a slender element (Table 6.9.4.2.1-1) takes `Pn = Fcr Aeff`
of 6.9.4.2.2. Each element is entered as follows:

| Shape | Elements | `λr` |
|---|---|---|
| W shape | half flanges `bf/2` | `0.56 √(E/Fy)` |
| W shape | web `d - 2tf` | `1.49 √(E/Fy)` |
| Rectangular HSS | walls `B - 3t` and `H - 3t`, taken as cold formed | `1.28 √(E/Fy)` |
| Angle | legs | `0.45 √(E/Fy)` |

Round HSS and pipes follow 6.9.4.2.2c up to `D/t = 0.45 E/Fy`. HSS and pipe
walls are taken at `0.93 t` (6.12.1.2.4).

A single angle follows 6.9.4.4. It must be connected by one leg. Its
effective slenderness is `72 + 0.75 ℓ/rx` up to `ℓ/rx = 80` and
`32 + 1.25 ℓ/rx` beyond, and its actual `ℓ/rz` is held to the limit.

**Tension** is the smaller of `φy Fy Ag` (`φy = 0.95`) and `φu Fu An Rp U`
(`φu = 0.80`) of 6.8.2.1. The model has no holes, so you enter the
connection's details yourself:

- **An/Ag**: the net over the gross area.
- **Rp**: 1.0 for drilled or reamed holes, 0.90 for holes punched full size.
- **U**: the shear lag factor of 6.8.2.2, 1.0 when every element is connected.

`Fy` and `Fu` come from the member's material, otherwise from the design
settings (50 and 65 ksi).

The ratio is the larger of compression over `φc Pn` and tension over `Pr`. A
member fails when that ratio is above 1 or when its slenderness passes the
limit. **Select Failing Members** selects them on the model.
