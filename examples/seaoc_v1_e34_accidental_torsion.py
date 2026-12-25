"""SEAOC 2012 IBC Structural/Seismic Design Manual, Vol. 1, Design Example 34: amplification of accidental torsion.

Run from the repository root:

    python examples/seaoc_v1_e34_accidental_torsion.py

Produces ``examples/seaoc_v1_e34_accidental_torsion.osmodel``: a five-storey
shear wall building with rigid floors loaded by the example's storey forces
with ±5 % accidental eccentricity, whose second storey gives the wall shears,
drifts and displacements of the example's computer analysis, so the program's
storey checks compute the torsional irregularity, A2 and the new eccentricity.
``docs/validation/seaoc.md`` has the comparison and
``tests/integration/test_seaoc_v1_e34_accidental_torsion.py`` checks it. Only
numbers and page references of the manual are reproduced here.

**The example** (pp. 96-99). Plan 80 x 60 ft (Figure 34-1); north-south
forces resisted by wall A on line 1 (x = 0) and wall B on line 5 (x = 80 ft);
walls on lines A and D (y = 60 ft and 0) resist east-west and torsion. Storey
forces Fx = 23.0, 42.1, 65.1, 82.8, 110.0 kips (Levels 1 to 5, V = 323 kips),
Lx = 80 ft, eacc = ±4 ft. Second storey, force at the centre of mass / at
-eacc / at +eacc: VA = 185 / 196 / 174 kips, VB = 115 / 104 / 126 kips, drifts
ΔA = 0.35 / 0.37 / 0.33 in, ΔB = 0.62 / 0.56 / 0.68 in, Level 2 displacements
δA = 0.80 / 0.85 / 0.75 in, δB = 1.31 / 1.18 / 1.44 in.

**The model.** Each wall is a storey spring (``_seaoc_v1_storeys``), A and B
at mid-depth (y = 30 ft), the east-west walls N (y = 60 ft) and S (y = 0) at
x = 40 ft. Storeys of 12 ft and floor weights of 1000 kips (only the mass that
carries the forces) are assumed. The stiffness of every wall comes from the
example's second-storey table: kA = 185 / 0.35 and kB = 115 / 0.62 kip/in, the
east-west walls from the change of storey rotation between the centred and
the eccentric force; the first storey from the Level 1 displacements the table
implies (δ - Δ). Storeys 3 to 5, which the example does not describe, have
80 % of the second storey's stiffness (assumed; equal stiffness would make the
second storey a soft storey of Table 12.3-2 by a small margin).

The example says its centre of mass is at the centre of rigidity (zero
inherent torsion, p. 97), but its own table is not consistent with that: with
the forces at the centres of mass the drifts at A and B would be equal, and
they are 0.35 and 0.62 in. A rigid floor on these walls gives the table only
when the resultant of the forces above the second storey acts 34.3 ft from
line 1 instead of the 26.1 ft of the x̄ column (p. 96). The model keeps the
forces Fx and the ±4 ft and moves the centres of mass where the table needs
them: Levels 2 to 5 at x̄ + 8.18 ft, Level 1 at 16.40 ft (instead of 31.5).
Every number the example derives (Δmax / Δavg, A2, eacc) uses the eccentric
cases only, which this reproduces.

Cases ``EQ Y``, ``EQ Y +e``, ``EQ Y -e``: the forces at the centre of mass and
moved by ±0.05 Lx by the program's eccentricity (Define → Seismic Loads).
Storey check settings: ASCE 7-16, Cd = 5 (shear walls, building frame
system), SDC D.
"""

from __future__ import annotations

import dataclasses
import sys
from pathlib import Path

if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from examples._seaoc_v1_storeys import FT, Element, Floor, plan_model

from opensees_studio.console import use_utf8_streams
from opensees_studio.core import NodalLoad, PlainLoadPattern, Project, StaticCase
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.design.storey_checks_model import StoreyCheckSettings
from opensees_studio.core.equivalent_lateral import (
    ElfParameters,
    equivalent_lateral_forces,
    nodal_forces,
)
from opensees_studio.core.warehouse import portable
from opensees_studio.services import load_project, save_project

E = 3_600.0  # ksi (concrete; only I = k h³ / 12 E depends on it)
N_STOREYS = 5
HEIGHT = 12.0 * FT  # assumed
LENGTH, DEPTH = 80.0 * FT, 60.0 * FT  # Figure 34-1
WEIGHT = 1000.0  # kips per floor (assumed; carries the forces only)
ECCENTRICITY = 0.05

#: p. 96, Levels 1 to 5: storey force (kips) and x̄ of the centre of mass (ft).
FORCES = (23.0, 42.1, 65.1, 82.8, 110.0)
X_BAR = (31.5, 30.3, 27.8, 25.1, 24.2)

#: p. 97, second storey: (VA, VB, ΔA, ΔB, δA, δB) with the force at the centre
#: of mass and at +eacc (the -eacc column is their mirror image).
CENTRED = (185.0, 115.0, 0.35, 0.62, 0.80, 1.31)
PLUS_E = (174.0, 126.0, 0.33, 0.68, 0.75, 1.44)

#: Stiffness of storeys 3 to 5 over the second storey's (assumed).
UPPER = 0.8

LEVER = LENGTH  # between walls A and B
ARM = DEPTH / 2.0  # of each east-west wall from the centre line y = 30 ft


@dataclasses.dataclass(frozen=True)
class Calibration:
    k_a: tuple[float, ...]
    k_b: tuple[float, ...]
    k_ew: tuple[float, ...]
    x_cm: tuple[float, ...]
    """Centre of mass of each level (in) that the table needs."""


def calibrate() -> Calibration:
    """Wall stiffness and centres of mass that give the example's second-storey table."""
    e = ECCENTRICITY * LENGTH
    shears = [sum(FORCES[k:]) for k in range(N_STOREYS)]
    va, vb, da, db, _, _ = CENTRED
    va_e, vb_e = PLUS_E[0], PLUS_E[1]
    # Second storey: the wall shears over the drifts of the centred case.
    ka2, kb2 = va / da, vb / db
    da2_e, db2_e = va_e / ka2, vb_e / kb2
    phi2, phi2_e = (db - da) / LEVER, (db2_e - da2_e) / LEVER
    # The accidental torque the walls A and B do not take goes to the torsional
    # stiffness of the east-west pair, 2 k ARM² (the floor slides freely along X).
    kt2 = (shears[1] * e - LEVER * (vb_e - vb)) / (phi2_e - phi2)
    # First storey: Level 1 displacements = δ - Δ of the table, both cases.
    d1 = (CENTRED[4] - da, CENTRED[5] - db)
    d1_e = (PLUS_E[4] - da2_e, PLUS_E[5] - db2_e)
    det = d1[0] * d1_e[1] - d1[1] * d1_e[0]
    ka1 = shears[0] * (d1_e[1] - d1[1]) / det
    kb1 = shears[0] * (d1[0] - d1_e[0]) / det
    phi1, phi1_e = (d1[1] - d1[0]) / LEVER, (d1_e[1] - d1_e[0]) / LEVER
    kt1 = (shears[0] * e - LEVER * kb1 * (d1_e[1] - d1[1])) / (phi1_e - phi1)
    # Moments about line 1 the centred forces must have above storeys 1 and 2.
    m2 = LEVER * vb + kt2 * phi2
    m1 = LEVER * kb1 * d1[1] + kt1 * phi1
    book = sum(f * x * FT for f, x in zip(FORCES[1:], X_BAR[1:], strict=True))
    shift = (m2 - book) / shears[1]
    x_cm = ((m1 - m2) / FORCES[0], *(x * FT + shift for x in X_BAR[1:]))
    upper = (UPPER,) * (N_STOREYS - 2)
    ka = (ka1, ka2, *(f * ka2 for f in upper))
    kb = (kb1, kb2, *(f * kb2 for f in upper))
    kt = (kt1, kt2, *(f * kt2 for f in upper))
    return Calibration(
        k_a=tuple(portable(k) for k in ka),
        k_b=tuple(portable(k) for k in kb),
        k_ew=tuple(portable(k / (2.0 * ARM**2)) for k in kt),
        x_cm=tuple(portable(x) for x in x_cm),
    )


def build_model(x_cm: tuple[float, ...] | None = None) -> Project:
    """The calibrated model; ``x_cm`` puts the centres of mass elsewhere (in)."""
    c = calibrate()
    centres = c.x_cm if x_cm is None else x_cm
    middle = DEPTH / 2.0
    project = plan_model(
        name="SEAOC 2012 IBC SSDM Vol. 1, Example 34: amplification of accidental torsion",
        description=(
            "Five storeys, rigid floors, shear walls A and B north-south and two "
            "east-west walls (SEAOC Vol. 1 Design Example 34, pp. 96-99)."
        ),
        heights=(HEIGHT,) * N_STOREYS,
        floors=[Floor(WEIGHT, x, middle, LENGTH, DEPTH) for x in centres],
        elements=[
            Element("A", 0.0, middle, 1, c.k_a),
            Element("B", LENGTH, middle, 1, c.k_b),
            Element("N", LENGTH / 2.0, DEPTH, 0, c.k_ew),
            Element("S", LENGTH / 2.0, 0.0, 0, c.k_ew),
        ],
        e=E,
    )
    # The program's storey levels and eccentricity, with the example's forces.
    nominal = ElfParameters(code="asce7_16", period=0.5, sds=1.0, sd1=0.6, r=5.0, tl=8.0)
    result = equivalent_lateral_forces(project, 1, nominal)
    result = dataclasses.replace(
        result,
        levels=[
            dataclasses.replace(level, force=f)
            for level, f in zip(result.levels, FORCES, strict=True)
        ],
        base_shear=sum(FORCES),
    )
    patterns = []
    for pid, (name, sign) in enumerate((("EQ Y", 0), ("EQ Y +e", 1), ("EQ Y -e", -1)), start=1):
        forces = nodal_forces(project, result, sign, ECCENTRICITY)
        patterns.append(
            PlainLoadPattern(
                id=pid,
                name=name,
                time_series_id=1,
                nodal_loads=[
                    NodalLoad(node_id=n, forces=tuple(portable(v) for v in f))  # type: ignore[arg-type]
                    for n, f in sorted(forces.items())
                ],
            )
        )
    return project.model_copy(
        update={
            "load_patterns": patterns,
            "analyses": [StaticCase(id=p.id, name=p.name, pattern_ids=[p.id]) for p in patterns],
            "design": DesignSettings(
                storey_checks=StoreyCheckSettings(code="asce7_16", cd=5.0, category="D")
            ),
        }
    )


def build_seaoc_v1_e34() -> Project:
    return build_model()


def main() -> Path:
    out = Path(__file__).with_suffix(".osmodel")
    project = build_seaoc_v1_e34()
    save_project(project, out)
    again = load_project(out)
    assert len(again.elements) == len(project.elements)
    print(f"Wrote {out} ({len(project.nodes)} nodes, {len(project.elements)} elements).")
    return out


if __name__ == "__main__":
    use_utf8_streams()
    main()
