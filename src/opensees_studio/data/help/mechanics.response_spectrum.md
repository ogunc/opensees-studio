---
title: Response spectrum: modes, damping and combination
group: Mechanics
summary: Combining modal maxima with SRSS or CQC.
see_also: mechanics.modal, display.response_spectrum
order: 100
---

A response spectrum case takes a design spectrum (a code spectrum such as
TBDY-2018, a user target spectrum, or one computed from a record) and the
structure's modes, and combines them into a design response.

# Parameters
- **Spectrum and direction** — the curve, its damping and the direction it acts
  in (horizontal X/Y, vertical Z). The application's default damping is 5 %.
- **Combination rule** — **SRSS** (root sum of squares) or **CQC** (complete
  quadratic combination). SRSS assumes the modes are far apart in period; CQC
  adds the cross terms with a correlation coefficient and is the safer default
  when modes are close, which is the usual case for a 3D building.
- **Scale factor** — multiplies the spectrum's accelerations for this case
  (Analyze → Cases, default 1). Use it for the base-shear scaling a code asks
  for: NSCM Ec. 8.2-14 (Vb / Vt when the modal base shear Vt is below the ELF
  Vb), ASCE 7 §12.9.1.4, or RNC-07 Art. 33 a (0.8 a W0 / (Ω Q')). Divide the
  required base shear by the case's base shear and type the ratio.
- **Accidental eccentricity** — a fraction of each floor's dimension across the
  earthquake (Analyze → Cases, default 0): 0.05 by ASCE 7 §12.8.4.2 and NSCM
  9.8, 0.1 by RNC-07 Art. 32 d. See **Accidental torsion** below.
- **Second and third direction** — the case also acts in another direction, with
  its own spectrum and scale factor. See **Several directions** below.
- **Modes** — every mode used must be orthogonalised and sign-normalised; the
  application does that before combining, so a repeated eigenvalue cannot
  produce a wrong combination. Inside a group of repeated modes it also turns
  the basis so one mode carries all of the group's participation in the
  spectrum's direction: SRSS and CQC then give the same answer whatever basis
  the eigen solver returned, on every platform.
- **Modal case with preloads or a stiffness factor** — the spectrum takes the
  modal case's model: with a P-Delta preload (1.2D + L, say) the modes and the
  static response to each mode's load use the tangent stiffness under that load,
  and the result is only the earthquake's part, the preload's own forces left
  out. This is how a steel frame's spectrum forces carry the P-Delta of its
  gravity load (AISC 360 C2.1), as ETABS's spectrum on a P-Delta modal case does.

# Mechanics
The peak response of mode *i* is Sa(T_i)·Γ_i·φ_i (Γ is the modal participation
factor). The total peak is **not** the sum: the modes do not peak at the same
instant, so they are combined statistically. SRSS/CQC give a design envelope,
not a time history — nothing here tells you when the peak happens.

**Forces and reactions.** Element forces, support reactions and shell
resultants come from the static response of the model to each mode's equivalent
load, M·φ_i·Γ_i·Sa(T_i), combined component by component with the same rule and
correlation as the displacements. They are peak magnitudes (the sign is lost in
the combination), and a combination uses them as plus and minus that peak. The
load uses the nodal mass, as the participation factors do; mass given as an
element density is not in it.

**Accidental torsion.** The spectrum already carries the torsion of the
eccentricity the model has. The accidental one is added as ASCE 7 §12.9.1.5
allows, with a static torque on every floor: the floor's force along the
earthquake (combined over the modes) times the accidental eccentricity times the
floor's extent across the earthquake. The torque goes to the diaphragm's retained
node, or to the joints of a floor without a diaphragm as forces shared by mass,
the same as in Define → Seismic Loads. Every floor turns the same way, and the
absolute value of the response is added to the spectrum's peaks, so one case
covers both senses. The floors are the project's storeys (Define → Storeys); mass
off them has no torque and the case warns when it is more than 5 %. The torsional
amplification Ax is not applied: where the code asks for it (ASCE 7 §12.8.4.3;
Design → Storey Seismic Checks computes it), type the eccentricity times Ax. The
torques are in the results, tab **Accidental torsion**.

**Several directions.** Each direction is solved on its own, its accidental
torsion included, and then the peaks are joined response by response: **SRSS**
(NSCM Ec. 8.2-13), or the largest of **100 % of one direction plus a share of the
others** (0.3 for the 100 % + 30 % rule of RNC-07 Art. 32 f and ASCE 7 §12.5).
The result is the same as running one case per direction and combining them that
way. Adding the torsion in both directions at once is on the safe side: ASCE 7
§12.8.4.2 asks for it only in the direction that gives the greater effect. The
combination generator does not pair such a case again with the 100 % + 30 % rule,
and the spectrum scaling of the storey checks uses each direction's own base
shear and sets each direction's own scale factor.

For a nonlinear structure a response spectrum is only an approximation: it comes
from linear modal analysis. The usual route is a pushover or a transient.
