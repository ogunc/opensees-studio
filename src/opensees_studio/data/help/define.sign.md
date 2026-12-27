---
title: Define → Create Sign
group: Define
summary: A sign or billboard on one or two posts: frame, panel weight, wind and combinations.
see_also: define.section_library, define.warehouse, define.building, define.load_combinations, design.steel_check
order: 942
---

Builds a sign (a billboard or a road sign) into the open 3D frame model as one
undoable step: the posts fixed at their bases, the horizontal rails that carry
the panel and run through the posts, the vertical studs pinned to the rails, a
group per kind of member and section, the weight of the panel, the wind cases
of ASCE 7-22 or RNC-07 and the load combinations of a design code. The panel
faces the Y axis: the wind blows along +Y and -Y. The preview on the left
follows every field. The project switches to the **Sign** workspace, whose tab
gathers the wizard, the cases, Run, the steel check and the report.

The wizard needs a 3D frame model (ndm = 3, ndf = 6).

# Panel and posts
- **Panel width** B and **panel height** s, and the **clearance** from the
  ground to the bottom of the panel; the top of the panel is h = clearance + s.
- **Posts** — one post, or two posts under the panel. Two posts need their
  **distance**, no more than the width of the panel. One post can carry the
  panel off centre with the **panel offset** (half the width puts the post at
  one edge, a flag sign).
- **Rails** — horizontal members across the panel, the top and the bottom one
  included, evenly spaced. They are continuous through the posts and carry the
  wind and the weight of the panel.
- **Studs between the edges** — vertical members pinned to the rails; there is
  always one at each edge of the panel (where no post stands).

# Sections
One section for posts, rails and studs. The first entry of each list creates a
default AISC shape with the sign (Pipe 8 STD posts, HSS 3×3×3/16 rails,
HSS 2×2×1/8 studs); the others are the project's sections. **Section Library…**
adds shapes without leaving the wizard. The defaults are a starting point: run
the analysis and the steel check, then change the sections.

# Wind and design code
- **ASCE 7-22 Chapter 29** — p = qh Kd G Cf, with qh at the top of the panel
  (qz = 0.613 Kz Kzt Ke V² N/m², without Kd), Kd 0.85 (Table 26.6-1) and
  G 0.85. Enter the **basic wind speed** V, the **exposure**, **Kzt** and
  **Ke**. Cf comes from Figure 29.3-1 by B/s and s/h:
  - Case A: uniform over the panel.
  - Case B (B/s < 2): the same force, 0.2 B off centre toward each edge in turn,
    spread linearly along the panel.
  - Case C (B/s ≥ 2): the regions of the figure from each edge, reduced for a
    **return corner** (Lr/s) and when s/h > 0.8.
- **RNC-07 Art. 54, Case II** — pz = 0.0479 Cp VD², VD at the top of the panel
  (Art. 49 to 52: **zone**, **group**, **terrain roughness** and
  **topography**; a regional speed of 0 takes the one of Table 5). Cp of Table
  10 with the wind normal to the face (a wall when s/h > 0.7), and the zones of
  Table 11 at 45° from each edge, with the resultant at least d/10 off centre.
- **Solidity** — solid area over gross area. ASCE 7-22 reduces every case by
  1 - (1 - ε)^1.5 for openings under 30 % and refuses more (an open sign,
  Figure 29.4-2, is not covered yet); RNC-07 multiplies by Φ (2 - Φ).
- **Post width** and **post shape** — the posts below the panel take the wind
  of a chimney of that section (ASCE Figure 29.4-1 with its own Kd; RNC-07
  Case IV, Table 13), at each member's height. 0 leaves them unloaded.
- **Panel dead load** — the face, its frame and the lighting per area of
  panel, added to the dead load case on the rails. The members' self weight is
  already in that case.
- **Design code** — the combinations of the dead load and the wind cases, each
  wind case with its own sign, and an envelope per group.

Each wind case is a load case named "Wind A +Y", "Wind C from left -Y", "Wind
45° from right +Y" and so on: the pressure goes on the rails as trapezoidal
loads over the strip of panel each one carries.

Wind parallel to the face (RNC-07 Table 12) and a sign standing on the ground (s/h = 1) are not generated.
