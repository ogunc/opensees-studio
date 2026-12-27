---
title: Design → Deck Diaphragms
group: Design
summary: Floor diaphragms of steel deck: the diaphragm force Fpx of ASCE 7-16 12.10, the shear, chord and collector forces, and the deck shear strength and stiffness of the SDI Diaphragm Design Manual.
see_also: design.steel_check, design.spsw_panels, design.basis
order: 529
---

A **floor diaphragm** carries the inertia of a level to the vertical frames
(the lines of resistance). This dialog lists the diaphragms of the model, holds
what the model cannot tell about them and checks each one: its design force
(ASCE 7-16 12.10.1.1), the forces of a simple beam between two lines of
resistance, and the steel deck that carries the shear (SDI Diaphragm Design
Manual, 4th edition, AISI S310).

**Diaphragms tab.** One row per storey and direction. **Add Every Storey**
adds one diaphragm along X per storey, with the extent of the model in plan
as span and depth and a 6 ft deck span; edit what differs:

- **Span L**: between the two lines of resistance the diaphragm spans, along
  the load. **Depth D**: across the load.
- **Collector Lc**: the length of diaphragm edge whose shear a collector
  drags into the frame (0 = none).
- The deck: wide rib (WR, 1.5 in, 36 in sheets) roof deck, **gauge**, **deck
  span Lv** between its supports, **spans** of one sheet, the fastener
  **patterns** at the end and interior supports (`36/7`: seven fasteners
  across a sheet), the **support** and **sidelap fasteners**, and the
  **sidelaps per span** (between the supports). The edge connectors to the
  perimeter member are taken as many as the sidelaps.
- **Importance factor Ie**, for the limits of Fpx. `SDS` is that of Design →
  Design Settings, and `Ω0` that of its seismic system.

**Check tab.** Per diaphragm:

- **Fpx** (Eq. 12.10-1): `ΣFi / Σwi × wpx` over the levels at and above it,
  from the storey forces of the equivalent lateral force case along the
  direction (the differences of its storey shears; `EQ X`, `EQ Y` or their
  `±e` twins) and the weights of the levels (the mass the solver gets, times
  g); not less than `0.2 SDS Ie wpx` nor more than `0.4 SDS Ie wpx`.
- The diaphragm as a simple beam under `Fpx` spread over the span: end shear
  `V = Fpx/2`, unit shear `v = V/D`, chord force `T = Fpx L / (8 D)`, and the
  collector force `Fc/Fpx × v × Lc` (12.10.2.1, SDC C to F), where the level
  force `Fc` is the largest of `Ω0 Fx`, `Ω0 Fpx` (Eq. 12.10-1 before its
  limits) and `Fpx,min`, but not more than `Fpx,max` (ρ = 1).
- **Deck**: the connection strength `min(Sne, Sni, Snc)` of an edge panel, an
  interior panel and a corner fastener (S310 Eq. D1-1 to D1-3) with the
  fastener strengths of AISI S100 (arc spot welds, screws), and plate buckling
  `Snb` (DDM4 Eq. 2.3-2), each with its seismic `φ` or `Ω` (DDM4 Table 2.4),
  against `v` in kip/ft; and the stiffness `G'` (DDM4 Eq. 3.3-3).

Without the results of the ELF case the row stays unchecked and says why.
Not covered: concrete-filled deck, other profiles, flexible-diaphragm
deflection limits, the alternative design provisions of 12.10.3 and the chord
and collector members themselves (check them in Design → Steel Frame Check).
