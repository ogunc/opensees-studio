---
title: Design → Girder Bridge (AASHTO LRFD)
group: Design
summary: Strength I flexure and shear and Service II flange stresses of the interior and exterior girder of a girder bridge (AASHTO LRFD 9th ed. 6.10).
see_also: define.girder_bridge, design.bridge_live_load, display.influence_line
order: 517
---

Checks the girders of a bridge made with **Define → Create Girder Bridge**,
at every joint (the cross-frames and the bearings), at the tenth points of
every span and at the middle of every member. Run the **DEAD** (DC1), **DC2**,
**DW** and **Influence girder** cases first; the check reads the cases kept
in the project's design settings.

# The demands
- **Permanent loads**: DC1 acts on the steel alone, DC2 and DW on the
  long-term composite section (`3n`).
- **Live load**: HL-93 on the influence line (one lane, IM 33 % on the
  truck and tandem, the rear axle spacing swept from 14 to 30 ft). Between
  the points where the DC1 moment changes sign around a pier, the negative
  moment also takes 90 % of two trucks and of the lane (3.6.1.3.1).
- **Distribution factors** (4.6.2.2, `m` included): the interior girder by
  Tables 4.6.2.2.2b-1 and 4.6.2.2.3a-1, the exterior one by the lever rule,
  `e g` and the rigid cross-section with cross-frames. `L` is the span for
  positive moment and shear, and the average of the two spans next to a pier
  for its negative moment (Table 4.6.2.2.1-2).
- **Strength I**: `γp DC + γp DW + 1.75 (LL + IM)`, `γp` 1.25 or 0.90 for DC
  and 1.50 or 0.65 for DW, each where it is worse.
- **Service II**: `DC + DW + 1.30 (LL + IM)`.

# The resistances
The effective deck width (4.6.2.6.1) is the girder spacing for the interior
girder and half of it plus the overhang for the exterior one, with the bars
of the design settings over that width.
- **Positive flexure** (6.10.7): `Mu ≤ φf Mn` of a compact composite section,
  `Mn` from the plastic moment (bars left out), at most `1.3 My` in a
  continuous span, and `Dp ≤ 0.42 Dt`. `My` adds the factored DC1, DC2 and DW
  moments on their own sections (D6.2.2).
- **Negative flexure**: Appendix A6 when A6.1 allows it (`Mnc` with flange
  local and lateral-torsional buckling, `Mnt`), otherwise 6.10.8 in stresses.
  The section is the steel and the bars. The bottom flange is braced at the
  cross-frames; `Cb` comes from the Strength I moments at both ends and at
  the middle of the member (A6.3.3).
- **Shear** (6.10.9): an unstiffened web, `C Vp`.
- **Service II** (6.10.4.2.2): flange stresses within `0.95 Fy`. Where the
  moment is negative and the deck's tensile stress passes `2 fr`
  (`fr = 0.24 √f'c`), the steel and the bars carry DC2, DW and the live load.
  The compression flange of a section in negative flexure stays within the
  web's bend-buckling stress `Fcrw` (6.10.1.9.1).

`φf = φv = 1.0`. The columns are the Strength I moments, their resistances
(a dash where a ratio in stresses applies), `Cb`, the shear and its
resistance, the Service II ratio and the largest ratio with what governs.
**Select Failing Members** selects the members with a failing station.

# What it does not check
Constructibility (6.10.3, the deck casting sequence), fatigue (6.6.1), the
shear connectors, stiffeners, live-load deflection and hybrid girders.
Rolled I-shapes only: the web depth is `d - 2tf`.
