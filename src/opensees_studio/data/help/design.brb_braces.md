---
title: Design → BRB Braces
group: Design
summary: Buckling-restrained braces by AISC 341-22 F4: core strength, adjusted strengths and core strain.
see_also: design.steel_check, design.basis, design.drift_check, design.storey_checks
order: 521
---

A **buckling-restrained brace** (BRB) is a steel core that yields in tension
and in compression inside a casing that keeps it from buckling. Its design
values come from the manufacturer's qualification tests (AISC 341-22 F4.2b and
K3), so this dialog asks for them brace by brace and checks the braces with
the results in memory. OK saves the braces with the project; Cancel leaves the
project as it was. A brace listed here is left out of the Steel Frame Check.

# Model
Each brace is **one element from work point to work point**: usually a truss
whose area is `Keff Asc`, where `Keff` is the stiffness factor the
manufacturer gives (the core is only part of the length; the rest is stiffer).
A pinned frame member works as well. The analysis reads the stiffness from the
model; the check reads the forces and the deformations from the results.

# Braces
Select the brace elements in the model before opening the dialog and press
**Add Selected Elements**; a new row copies the values of the last one, and
`Asc` starts as the element's area over `Keff`. For each brace:

- **Asc**: area of the yielding segment of the core.
- **Fysc**: specified minimum yield stress of the core, the lower bound of the
  range the manufacturer is held to. It gives the available strength.
- **Ry Fysc**: the expected yield stress, the upper bound of that range or
  the coupon value. 0 takes `Ry Fysc` with the `Ry` of Design Basis.
- **Keff**: the stiffness factor, shown for reference.
- **Lysc / Lwp**: yielding length over the length between work points
  (0.7 is a common value; ask the manufacturer).
- **ω** and **β**: the strain-hardening and compression strength adjustment
  factors of the tests (β is never below 1.0).
- **Tested strain %**: the core strain at which ω and β were measured. 0
  leaves the comparison out.

# Deformation
**Cd** and **Ie** amplify the elastic deformation (ASCE 7 12.8.6; Cd = 5 for
a BRBF). **Minimum storey drift** is the 2 % of F4.2. Tick the **design
earthquake cases** (ρ = 1) the deformation is read from; with none ticked,
every case named as an earthquake (`EQ`, `EX`, `Sismo`…) is used.

# Check
For each brace:

- **Strength** (F4-1): `Pysc = Fysc Asc`, `φ = 0.90` (LRFD) or `Ω = 1.67`
  (ASD), against the largest axial force `Pu` of the steel check's load sets.
- **Adjusted strengths** (F4.2a): `ω Ry Pysc` in tension and `β ω Ry Pysc`
  in compression, for the brace connections (F4.6c) and the beams and columns
  designed for the capacity-limited seismic load (F4.3).
- **Core strain** (F4.2): from a static case, the brace deformation `Δb` is the
  change of length between its ends and the storey drift `δxe` the horizontal
  movement of its upper end relative to the lower one; from a response
  spectrum case, `Δb = |N| L / (E A)` and the drift is the one that stretches
  the brace by it. The expected deformation is `2 Δbm = 2 Cd Δb / Ie`, scaled
  up by `2 % / (2 Cd δxe / (Ie h))` when twice the design drift is under 2 %,
  and the strain is `2 Δbm / Lysc`. It must not exceed the tested strain.
- β above 1.3 adds the reminder of F4.4c (braces in tension take 30 % to 70 %
  of the force along each line).

The calculation memory of the Steel Frame Check includes the table. The
Steel Frame Check designs the beams and columns for the adjusted brace
strengths (F4.3; see its page). Not checked: the moment of the unbalanced load
on V-braced beams (F4.4a), the gussets and the brace connections.
