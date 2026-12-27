---
title: Define → Ribbed Slab Wizard
group: Define
summary: Ribbed, waffle and joist-and-block slabs as a shell section with the stiffness of their ribs in each direction.
see_also: define.slab_outline, define.steel_deck, design.slabs, define.section_library
order: 1021
---

A thin topping on ribs works mostly along the ribs. The wizard works out the
stiffness of the slab in each direction and builds a shell section that has it,
with the materials it needs, in one undo step. Draw the slab with that section
afterwards, for example with Define → Slab with Openings.

# Types
- **Ribbed, one way**: parallel ribs cast on removable forms.
- **Waffle, ribs both ways**: ribs in the two directions; the second one can have
  its own width and spacing.
- **Joist and block**: precast or cast joists with blocks between them that stay
  in the slab. The blocks weigh and do not stiffen.

# Inputs
- **Topping thickness**, **rib depth below the topping**, **rib width** at the
  bottom and under the topping (tapered ribs) and **rib spacing**, centre to
  centre.
- **Ribs run along** local axis 1 or 2 of each shell. Define → Slab with Openings
  turns the shells so that their axis 1 follows the angle asked for there.
- **Concrete**: its E, ν and density.
- **Filler unit weight**: the mean weight of the blocks or formers that stay, over
  the whole space they fill. Hollow concrete blocks start at 8 kN/m³; type the
  maker's value. Zero when the forms are removed.
- **Blocks as strong as the joists**: the structural fillers of ACI 318-19 8.8.2
  and 9.8.2, which allow a thinner topping.

# What it computes, per unit width, uncracked
- **Along the ribs**: the T section of one spacing about its own centroid.
- **Across the ribs** of a one-way slab: the topping alone.
- **Twisting**: the topping plus the torsion of the ribs, which is much less than
  that of a solid slab.
- **Weight and mass**: topping, ribs (their crossings once) and fillers.

The shell's plane is at the joints for the ribbed part and for the solid part, as
for any shell here: the eccentricity between the two is not modelled.

# The limits of the code
The wizard compares the slab with ACI 318-19 8.8 (waffle) and 9.8 (one way): ribs
at least 100 mm wide and at most 3.5 times as deep as they are wide below the
topping, clear spacing up to 750 mm, and a topping of at least 1/12 of the clear
spacing and 50 mm (40 mm on structural fillers). Within them the slab is joist
construction and Vc may be taken 10 % larger; otherwise it is designed as slabs
and beams.

# Solid heads
**Also a solid section** adds an ordinary plate of the same depth. Give it to the
zones around the columns: Define → Slab with Openings has **Add Heads**, which
puts a square of that section at every column.
