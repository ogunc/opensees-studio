---
title: Design → Pile Caps (ACI 318)
group: Design
summary: A cap on piles under a support: pile forces, thickness, bars, and strut-and-tie.
see_also: design.footings, design.concrete_piles, assign.pile_springs, design.base_plates
order: 432
---

One row per **support restrained in Uz** that is not on a combined footing. Tick
the first column to stand the support on piles: it loses its spread footing in
Design → Footings, and the 3D view draws the cap with a stub of each pile. The
load sets are those of Design → Footings: the **service** ones check the piles
and the **strength** ones the concrete.

# The piles
- **Arrangement** fills the usual group of 2 to 12 piles at the **spacing**.
  *Positions of the table* takes any group: type the X and Y of each pile from
  the origin of the cap.
- **Allowable compression, tension and lateral force** are per pile, from the
  soil report. A pile pulled up with an allowable tension of 0 fails. A lateral
  force of 0 is not checked.
- The cap is rigid and the piles are alike and pinned to it: `R = N/n + M x/Σx²`
  in both directions, plus the torsion for the lateral force. Service loads
  carry the whole weight of the cap, the pedestal and the fill.

Piles in one line cannot take a moment about that line. The window says so and
asks for tie beams or for the bending of the piles.

# The cap
The bottom bars rest on the pile heads: `d = h − embedment − pile head to the
bars − half a bar`. **Outline** is a rectangle or follows the piles (a triangle
with its corners cut for three piles). **Offset** moves the support from the
centre of the group. With **Support at the underside** the support node is the
bottom of the cap and the pedestal is a member of the model.

# Checks of the concrete
- `d ≥ 300 mm` (13.4.6.1), minimum steel, bar spacing, development of the bottom
  bars and of the column bars. Concrete beyond a pile ≥ 100 mm and embedment
  ≥ 75 mm come from ACI 318-25 13.4.6.3.
- **One-way shear** at `d` and **two-way shear** at `d/2` from the column, with
  its moment. A pile counts whole when its centre is half a diameter outside
  the section, not at all half a diameter inside, and linearly between
  (13.4.6.5).
- **Two-way shear at the piles**, one alone, at an edge or a corner, or two
  whose perimeters overlap.
- **Flexure** at the face of the column (13.2.7.1), and the top bars when piles
  pull. **Bearing** of the column on the cap.

# Strut-and-tie
Piles close to the column fall inside the critical sections, and those sections
then say little. **Method** set to the first option adds the strut-and-tie model
(13.2.6.5, Chapter 23) in that case. *Sections only* leaves it out, and
*Strut-and-tie instead of the shear sections* uses it in place of the shear at
the column.

A strut goes from each quarter of the column to each pile. Checks: angle of 25°
or more, the strut at the pile (`0.85 βc βs f'c` with `βs = 0.60 λ`), the nodes, the
ties against all the bars of each direction, and their anchorage beyond the
pile. **Confinement βc** counts the concrete around the pile head (Table
23.4.3(b)); untick it to be conservative.

With **ACI 318-25** chosen in the concrete design, the strut uses 0.75 or 0.4 as
23.4.3 says, and piles at 4 diameters or less have no size effect (13.4.6.8). Hooked bars take
the length of its 25.4.3.1.

# Sizing
**Size piles and cap** keeps the spacing, the pile and the materials, and finds
the fewest piles (up to 12), then the thinnest cap in 50 mm steps, then its bars.
**Size the cap, keep the piles** leaves the group as it is. **Apply to the
selected supports** only keeps what you typed. **OK** saves the caps with the
project in one undoable step; they do not change the analysis.

# Not computed
Caps under several columns, piles that are not alike, the bending of piles fixed
to the cap, settlement and the group effect of the soil. The pile itself is
checked in Design → Concrete Piles.
