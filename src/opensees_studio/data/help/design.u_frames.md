---
title: Design → U-Frames (Pedestrian Bridges)
group: Design
summary: Art. 7.1 of the AASHTO pedestrian bridge Guide on a half-through truss: K of the top chords from the U-frames, the lateral force at the top of each vertical and 1 % on the end posts.
see_also: define.footbridge, design.bridge_check, design.bridge_live_load
order: 518
---

The top chords of a half-through (pony) truss have no lateral bracing: the
U-frames, each vertical pair with its floor beam, hold them sideways. This
dialog applies Art. 7.1 of the AASHTO LRFD Guide Specifications for the
Design of Pedestrian Bridges to a bridge from **Define → Create Pedestrian
Bridge**, over the combinations of this session's results (run the static
cases first).

# What it computes
- **C**, the U-frame stiffness, by the formula the Guide's example takes from
  Galambos (1968): `C = E / (h² (h / 3 Ic + b / 2 Ib))`. `Ic` and `Ib` are the
  inertias of the vertical and the floor beam about their axis along the
  bridge (the bridge runs along X), as the members are oriented in the model;
  `b` is the distance between the trusses.
- **K** of each top chord member from Table 7.1.2-1 against `C L / Pc` and
  the number of panels `n`, `L` the member's length and `Pc` 1.33 times its
  largest factored compression.
- **Hf** at the top of each vertical (Art. 7.1.1): `0.01 / K`, at least 0.003,
  times the largest average factored compression of the two top chord members
  beside it, with the combination that gives it. Where the two have different
  K, the smaller K is used. The vertical carries it as a cantilever from the
  floor beam: **Hf h**. Apply it together with the loads of that combination
  (compression plus bending of the vertical, and the floor beam's end moment).
- **End posts**: a cantilever with 1 % of the axial load at the top.

**Effective height of the verticals** is `h`: by default the vertical's
length joint to joint; the Guide's example takes 54 in., from the floor beam
to the chord's centre, for a truss 60 in. deep. **Panels n** comes from the
number of top chord members.

The members are found by their groups' names (top chords, verticals, end
posts, floor beams), as the wizard writes them. The strength checks of the
verticals and chords themselves are in **Design → Bridge Members**.
