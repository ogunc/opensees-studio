---
title: Design → Storey Seismic Checks
group: Design
summary: Spectrum scaling, irregularities, stability θ, torsional amplification Ax and redundancy ρ per storey.
see_also: define.seismic_loads, define.storeys, design.drift_check
order: 509
---

The checks a building needs once its seismic cases have run, storey by storey
and in each direction, for **ASCE/SEI 7-16**, the **NSCM** (Managua) or
**RNC-07**. They read the results of this session: run the equivalent lateral
force (ELF) cases, the response spectrum cases and the gravity cases first.
The same tables are in the **Seismic checks** tab of the Results panel, next
to Storeys, and in the report (File → Export → Report).

**Cases.** "(find by name)" takes the ELF cases Define → Seismic Loads writes:
`EQ X` with `EQ X +e` and `EQ X -e` (without the centred case, the mean of the
two ±e cases, which is the same thing), the response spectrum case of each
direction, and as gravity the static cases named DEAD, LIVE, ROOF LIVE, CM, CV…
at factor 1. Pick other cases or factors in the lists when yours have other
names. For RNC-07 use the static cases computed with the period (Art. 32 b),
since Art. 33 a compares the modal base shear with 0.8 a W0 / (Ω Q').

**Spectrum scaling.** The modal base shear Vt is compared with 100 % of the ELF
base shear V (ASCE 7 12.9.1.4.1, NSCM Ec. 8.2-14) or with 80 % of it (RNC-07
Art. 33 a). *Needed* is the factor the case should carry: its current
factor times `target / Vt` when Vt falls short, else the current factor, so it
does not grow when applied twice and keeps what the factor already holds (`Ie /
R` typed on an elastic spectrum, `g`, an earlier scaling). **Apply scale factors**
writes it into every spectral case that needs it (one undo step); the results
then go stale, so run the cases again. The ELF case must use T no greater than
Cu Ta (ASCE 7, NSCM).

**Torsion.** With the ±e cases (Ax = 1), the drift at the two ends of each floor
across the load: above 1.2 times their average is a torsional irregularity (ASCE 7
Table 12.3-1 type 1a, NSCM Tipo 1, ϕP = 0.9), above 1.4 an extreme one (1b,
1Ex, ϕP = 0.8). **Ax** = (δmax / 1.2 δavg)², between 1 and 3, applies at every
level once there is a torsional irregularity, in category C to F. The average
of the two ends is algebraic: when they move opposite ways it is smaller than
the mean of their sizes (C12.8.4.3), and a floor that only turns has an
unbounded ratio. The floor's
displacement across it is the straight line through its joints, exact with a
rigid diaphragm.

**Vertical irregularities.** Storey stiffness V / Δe against the storey above
and the mean of the three above (soft storey, 1a / 1b, NSCM Tipo 1 and 3Ex),
storey weight against its neighbours (mass, the lighter roof excepted), and the
floor's extent along the load (geometry, 130 %). Types 1 and 2 do not apply
when no storey drift ratio exceeds 130 % of the storey above, to one-storey
buildings, or to two-storey buildings in category B to D. With the NSCM the
table gives ΦP and ΦE (Tabla 5.4.1) for Ro = R ΦP ΦE.

**RNC-07 Art. 23.** Conditions 7 (weight), 8 (floor area), 10 (stiffness against
the storey below) and 12 (static eccentricity es ≤ 0.1 b), and the strongly
irregular conditions c 1 (es > 0.2 b) and c 2; es comes from the floor rotation
of the ±e cases with the accidental eccentricity typed here (0.10 b by default).
The class (regular, 0.9, 0.8, 0.7 Q') counts the conditions evaluated.

**Stability.** θ = P Δ Ie / (V h Cd), which is P Δe / (V h) with Δ = Cd Δe / Ie
(ASCE 7 Eq. 12.8-16, NSCM Ec. 9.5-1): up to 0.10 P-delta need not be considered,
up to θmax = 0.5 / (β Cd) ≤ 0.25 amplify by 1 / (1 − θ), above it redesign. P is
the vertical load at and above the storey from the gravity cases. RNC-07 Ec. 16:
second-order effects may be neglected where Δ/H ≤ 0.08 V / P, with Δ = Q Ω Δe
(the collapse displacements of Art. 34 b).

**Redundancy ρ (ASCE 7 12.3.4).** 1.0 in category B or C; 1.3 with an extreme
torsional irregularity in D; otherwise 1.0 when the plan has no torsional
irregularity and every storey resisting more than 35 % of the base shear has at
least two framed bays on each perimeter side (columns on the edge line joined by
beams or braced), else 1.3. Condition (a), Table 12.3-3, needs the removal of
each element: when you have shown it holds, choose 1.0.

Not evaluated, because they need judgement or a storey strength: reentrant
corners, diaphragm discontinuities, out-of-plane offsets and nonparallel
systems, in-plane discontinuities and weak storeys.
