---
title: Design → Isolation System (ASCE 7-16 Chapter 17)
group: Design
summary: Equivalent lateral force procedure of a seismically isolated structure (ASCE 7-16 §17.5) for the upper and lower bound isolator properties - DM, DTM, Vb, Vs and its limits, forces over the height - and the conditions of §17.4.1.
see_also: assign.bearing, mechanics.isolators, design.storey_checks, design.record_suite
order: 524
---

Works the minimum displacements and forces of ASCE 7-16 Section 17.5 for an
isolated structure, separately with the upper and the lower bound properties
of the isolators (§17.2.8.7); the larger of the two governs each quantity.
Forces and lengths are in the project's units. The system is saved with the
project's design settings.

## System tab

**Isolator types.** One row per kind of isolator unit: how many there are, the
characteristic strength Qd, the post-yield stiffness K2 and the yield
displacement Dy of its bilinear loop (a lead-rubber bearing: Qd, K2 and
Dy = Qd / (K1 − K2); a friction pendulum: Qd = μW, K2 = W/R and Dy ≈ 0; a plain
rubber bearing: Qd = 0 and K2 = its shear stiffness). The four λ columns are the
property modification factors of §17.2.8.4 applied to Qd and to K2 for the
upper (max) and lower (min) bound. Without approved qualification tests the
standard asks for λmax ≥ 1.8 and λmin ≤ 0.60 (Eqs. 17.2-1 and 17.2-2); the
factors are used as you give them.

**Isolators From Model** replaces the rows with the model's bearings, equal
loops grouped into one type: an elastomeric bearing gives its Qd, K2 = α1 Kinit
and Dy = Qd / (Kinit − K2); a friction pendulum Qd = μW and K2 = W/Reff, a flat
slider Qd = μW, both with each unit carrying W / N (its own axial load is not
known before an analysis) and μ the sliding coefficient of its friction model
(μfast when it depends on velocity); a two-node link with a linear elastic
material in a shear direction (a plain rubber bearing) K2 = that stiffness. The
λ factors start at 1.0.

**Structure above.** W (the effective seismic weight above the isolation
interface), Ws (W without the base level; 0 takes W, as §17.5.4.2 requires
when the isolators are more than 3 ft below the base level framing), R of
Table 12.2-1 (RI = 3R/8 between 1.0 and 2.0), Ie, the fixed-base period Tfb,
the plan dimensions b and d, the eccentricity e (0 takes 5 % of d, no actual
eccentricity), the distance y to the isolator of interest (0 takes d/2) and
PT of Eq. 17.5-4 (taken at least 1.0). **Levels above the base level** are
levels 2 to n, each with its share of Ws and its height above the isolators,
for the vertical distribution of §17.5.5.

**Ground motion.** SMS, SM1 (MCER), S1 and TL; SDS = 2/3 SMS and SD1 = 2/3 SM1
only enter the fixed-base limit of §17.5.4.3.

## Results tab

For each bound: kM and βM at DM (Eqs. 17.2-3, 17.2-4), BM of Table 17.5-1, TM
and DM (Eqs. 17.5-1, 17.5-2), found by iterating until DM repeats itself, DTM
(Eq. 17.5-3, at least 1.15 DM), Vb = kM DM (17.5-5), Vst (17.5-7, exponent
1 − 2.5βM, or 1 − 3.5βM with **Abrupt yield or slip**), Vs = Vst / RI and the
limits of §17.5.4.3: the 12.8 force of a fixed-base structure of weight Ws at
the period TM, the factored wind base shear, and Vst with Vb set to the force
that fully activates the system (the larger of the upper bound loop at yield
and 1.5 times the nominal yield level). The forces over the height are
F1 = (Vb − Vst)/RI at the base level and Fx = Cvx Vs with k = 14 βM Tfb.

**Procedure.** With Response spectrum or Response history (§17.6) the Results
tab adds the minimums of §17.6.4 for each bound: DM0 = DM / √(1 + (Tfb/TM)²)
(Eq. 17.6-1) and the minimum DTM, 80 % of Eq. 17.5-3 with DM0; the minimum
base shear below the isolators, 90 % of Vb; for response history the minimum
Vs above, the larger of 80 % of Vb (100 % with **Structure above irregular**)
over RI and the limits of §17.5.4.3; the drift limit (0.015 hsx for the
spectrum, 0.020 hsx for response history, Cd = RI) and the drift ratio 0.010/RI
past which P-delta is to be investigated. For the spectrum the floor is the
storey shears of Eq. 17.5-9 with Vb from the analysis, which the note recalls.
Give the base shears (Vs before dividing by RI) and DTM your analysis gave and
the tab shows the factors of §17.6.4.3 that scale the results up to the
minimums, and whether DTM passes.

The list at the end says which conditions of §17.4.1 for using this procedure
hold: site class, TM ≤ 5 s, at most four storeys and 65 ft, βM ≤ 30 %, TM > 3 Tfb
and kM greater than a third of the stiffness at 0.2 DM. Items 6 and 7b-7c
(irregularity, restoring force, displacement restraint) are not checked.
