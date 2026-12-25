---
title: Design → SPSW Panels
group: Design
summary: Web plates of special plate shear walls by AISC 341-22 F5: panel shear, the tension-field angle, the stiffness of the boundary elements and the tension field on the HBE and VBE.
see_also: design.steel_check, design.ebf_links, design.brb_braces, design.basis
order: 528
---

In a **special plate shear wall** (SPSW) a thin steel web plate fills each
storey of a frame and yields in tension along a diagonal field; the
horizontal and vertical boundary elements around it (HBE, VBE) stay elastic,
except for hinges at the ends of the HBE. This dialog lists the web plates of
the model, holds what the model cannot tell about each one and checks them
against AISC 341-22 Section F5.

**How the plate is modelled.** As **tension strips** (AISC Design Guide 20,
3.3.1): at least ten truss elements per panel, parallel to the tension field,
each with the area `(L cos α + h sin α) tw / n`, that reach the boundary
elements. The check takes the extent of the strips as the panel: the vertical
frame members on its left and right sides are the VBE, the horizontal ones
on its bottom and top the HBE (I-shaped sections). Walls lie in the X-Z plane
of a 2D model.

**Panels tab.** Select the strips of one panel in the model and press **Add
Panel From Selected Strips**; then type the plate thickness `tw`, its `Fy`
(0 = 36 ksi, A36) and `Ry` (1.3 for A36), the angle α (0 = computed) and, for
a perforated web (F5.7a), the hole diameter `D` and the diagonal spacing
`Sdiag`.

**Check tab.** Per panel:

- **Angle** α from the vertical: given; 45° with perforations (F5.7a); or
  AISC 341-05 Eq. 17-2 (Design Guide 20 Eq. 3-17) from the HBE above (its
  area), the VBE (area and in-plane `I`), `tw`, `L` and `h`. AISC 341-22 lets
  α be taken as 45°. The check warns when the strips of the model are more
  than 5° away from it.
- **Shear** (F5.5b, F5.7a.3): `Vn = 0.42 Fy tw Lcf sin 2α`, times
  `1 − 0.7 D/Sdiag` for a perforated web, `Lcf` the clear distance between
  the VBE flanges; `φ = 0.90`, `Ω = 1.67`. The demand is the shear of the
  storey the panel is in (F5.3a: the web takes 100 % of the frame's shear),
  the largest of the strength load sets with an earthquake; it is the storey
  shear the run reports for the project's storeys (Define → Storeys), or,
  without storeys, the horizontal components of the strip forces.
- **Stiffness** (F5.4a): `Ic ≥ 0.0031 tw h⁴/L` for each VBE and
  `Ib ≥ 0.0031 L⁴/h` times the difference of the webs below and above for the
  HBE on top of the panel.
- **Tension field** (F5.3b, F5.7a.4, Design Guide 20 3.5.2), with the
  expected stress `Ry Fy` (times `1 − 0.7 D/Sdiag` when perforated): on the
  HBE above, the net vertical load `w = Ry Fy (tw cos²α below − above)` and
  the axial forces `P(VBE) = Σ 0.5 Ry Fy sin²α tw h` and
  `P(web) = 0.5 Ry Fy (tw sin 2α below − above) Lcf`; F5.5c (a) compares
  twice the simple-span moment `w Lh²/8` between the hinges with φMp of the
  HBE. On each VBE, the inward load `Ry Fy tw sin²α` (`M(web)` and `V(web)`
  of the storey) and the vertical component summed down the wall.

Not checked here: the capacity design of the HBE and VBE members as a whole
(the hinges `1.1 Ry Mp` of the HBE, the VBE axial force from every web above),
the web connections, the HBE-to-VBE connections and the openings of F5.7b.
