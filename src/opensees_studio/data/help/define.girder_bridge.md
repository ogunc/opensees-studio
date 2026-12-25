---
title: Define → Create Girder Bridge
group: Define
summary: Continuous steel I-girders with a composite concrete deck, its permanent loads and influence lines for HL-93 (AASHTO LRFD 9th ed.).
see_also: design.girder_check, define.truss_bridge, define.footbridge, display.influence_line, options.ribbon
order: 953
---

Builds a straight bridge of steel I-girders under a concrete deck, for the
line-girder analysis of AASHTO LRFD 4.6.2.2: a girder is a continuous beam of
its own and the live load reaches it through the distribution factors.
Needs a 3D frame model. The bridge runs along +X; the girders stand at equal
spacing across Y. The defaults are the bridge of the Steel Bridge Design
Handbook (2022) Design Example 2B: two 90 ft spans, four W40X249 at 10 ft,
3.5 ft overhangs, a 34 ft roadway.

# The girders
- **Spans** of equal **Span length**, continuous over the piers.
- **Girders** (four or more), **Girder spacing**, the **Deck overhang** past
  the exterior girders and the **Barrier width**: the roadway is the deck
  between the inside faces of the barriers.
- **Cross-frame bays per span**: a joint at each cross-frame. The cross-frames
  are not members: they are the brace points of the bottom flange.
- **One girder line is modelled** along the bridge's axis: the girders are
  equal and share the permanent loads equally, so one continuous beam stands
  for all of them. The interior and exterior girders differ only in their
  distribution factors and effective deck width, which the girder check
  applies.
- Its first bearing is pinned (the first abutment), the others slide along
  the bridge.
- The **Girder section** is any I-shape of the project, or a new one.

# The deck and the loads
Each load is shared equally by the girders (4.6.2.2.1), per girder:
- **DEAD** (DC1, on the steel alone): the steel (self weight), the deck at its
  full **Deck thickness** over the whole width, the **Haunch** over each top
  flange, the overhang taper (a triangle of the haunch depth from the
  exterior flange tip to the edge of the deck), the **Stay-in-place forms**
  between the flanges and the **Cross-frames and details**.
- **DC2** (on the long-term composite section): the two barriers.
- **DW**: the **Future wearing surface** over the roadway.
- **Influence girder**: a unit load walking along the girder.

The deck for the girders' resistance is the deck less its **Integral wearing
surface**, with **Concrete f'c**, the **Modular ratio n** (3n for the
long-term section) and the **Longitudinal bars** (a share of the deck area,
two thirds on top; 6.10.1.7 asks for at least 1 % over the piers) at the
**Top layer depth** and **Bottom layer depth**. They are kept with the
project's design settings for **Design → Girder Bridge**.

# Combinations
**Strength I (DC, DW)**: 1.25 DC + 1.50 DW, and **Service I (DC, DW)**,
without the live load. **Design → Girder Bridge** puts the HL-93 load on the
influence line case, times the distribution factors of 4.6.2.2, and checks
the girders; Display → Influence Line shows one lane of it.

# What it does not do
Unequal spans, skew, curvature, hybrid or variable girders, the fatigue
truck, wind, temperature and earthquake. A prismatic girder's moments do not
depend on its stiffness, so the girders are the steel section alone;
deflections need the composite section.
