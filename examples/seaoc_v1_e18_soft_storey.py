"""SEAOC 2012 IBC Structural/Seismic Design Manual, Vol. 1, Design Example 18: soft storey (types 1a and 1b).

Run from the repository root:

    python examples/seaoc_v1_e18_soft_storey.py

Produces ``examples/seaoc_v1_e18_soft_storey.osmodel``: a five-storey
building whose equivalent lateral force (ELF) case gives exactly the floor
displacements the example starts from, so Design → Storey Seismic Checks
evaluates the vertical irregularities 1a and 1b on it.
``docs/validation/seaoc.md`` has the comparison and
``tests/integration/test_seaoc_v1_e18_soft_storey.py`` checks it. Only numbers
and page references of the manual are reproduced here, never its text or
figures.

**Data** (Vol. 1, Design Example 18, pp. 44-47). Five-storey concrete special
moment frame in Seismic Design Category D; first storey 12 ft, the others
10 ft (Figure 18-1). Elastic displacements of the floors under the ELF forces
(Eq. 12.8-11) at the centres of mass: 0.71, 1.08, 1.45, 1.75 and 2.02 in from
the second floor to the roof.

**Assumptions** (the manual gives neither the weights nor the forces, only
that the force pattern is triangular). Every floor weighs 1000 kips; the ELF
case is the program's own (ASCE 7-16 §12.8, SDS = 1.0 g, SD1 = 0.6 g, R = 8,
Ie = 1) with T = 0.5 s, so k = 1 and the forces are proportional to the
height, the triangle of the figure. The building is a shear stick in the X-Z
plane: one column per storey with its top free only to translate (vertical
translation and rotation restrained at every floor), so a storey's lateral
stiffness is ``12 E I / h³``. Each storey's ``I`` is chosen so that its
stiffness is the ELF storey shear over the storey drift of the example:
the ELF case then gives the example's displacements exactly. The magnitude of
the forces does not matter to the check (stiffness ratios); only their
distribution does. Cd = 5.5 (concrete SMF). Units: kip, in, s.
"""

from __future__ import annotations

import sys
from itertools import accumulate
from pathlib import Path

if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from opensees_studio.console import use_utf8_streams
from opensees_studio.core import (
    ElasticBeamColumn,
    ElasticSection,
    LinearTimeSeries,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    ProjectMeta,
    StaticCase,
    UnitSystem,
)
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.design.storey_checks_model import StoreyCheckSettings
from opensees_studio.core.equivalent_lateral import (
    ElfParameters,
    equivalent_lateral_forces,
    nodal_forces,
)
from opensees_studio.core.storeys import Storey
from opensees_studio.core.units import gravity
from opensees_studio.core.warehouse import portable
from opensees_studio.services import load_project, save_project

UNITS = UnitSystem.US_IN_KIP
G = gravity(UNITS)
FT = 12.0

#: Figure 18-1: storey heights from the first storey up, ft.
STOREY_HEIGHTS = (12.0, 10.0, 10.0, 10.0, 10.0)
#: Figure 18-1: elastic displacement δxe of each floor, second floor to roof, in.
DISPLACEMENTS = (0.71, 1.08, 1.45, 1.75, 2.02)
#: Assumed: the weight of every floor, kips.
FLOOR_WEIGHT = 1000.0

#: Assumed ELF parameters: T = 0.5 s gives k = 1, the triangular pattern.
ELF = ElfParameters(code="asce7_16", period=0.5, sds=1.0, sd1=0.6, r=8.0, importance=1.0, tl=8.0)
CD = 5.5
E = 4_000.0  # ksi, nominal (only E I matters)


def _frame(inertias: list[float]) -> Project:
    elevations = list(accumulate(h * FT for h in STOREY_HEIGHTS))
    mass = portable(FLOOR_WEIGHT / G)
    nodes = [Node(id=1, name="Base", coords=(0.0, 0.0, 0.0), restraint=(True,) * 6)]
    for k, z in enumerate(elevations, start=1):
        nodes.append(
            Node(
                id=k + 1,
                name=f"Floor {k + 1}",
                coords=(0.0, 0.0, z),
                restraint=(False, False, True, False, True, False),
                mass=(mass, 0.0, 0.0, 0.0, 0.0, 0.0),
            )
        )
    return Project(
        meta=ProjectMeta(
            name="SEAOC 2012 IBC SSDM Vol. 1, Example 18: soft storey",
            description=(
                "Five-storey shear stick whose ELF displacements are those of SEAOC Vol. 1 "
                "Design Example 18 (Figure 18-1), for the vertical irregularity checks 1a / 1b."
            ),
            units=UNITS,
        ),
        ndm=2,
        ndf=3,
        nodes=nodes,
        storeys=[
            Storey(id=k, name=f"Storey {k}", elevation=z) for k, z in enumerate(elevations, start=1)
        ],
        sections=[
            ElasticSection(id=k, name=f"Storey {k}", E=E, A=1.0e4, Iz=inertia)
            for k, inertia in enumerate(inertias, start=1)
        ],
        elements=[
            ElasticBeamColumn(id=k, name=f"Storey {k}", nodes=(k, k + 1), section_id=k)
            for k in range(1, len(STOREY_HEIGHTS) + 1)
        ],
        time_series=[LinearTimeSeries(id=1, name="Ramp")],
    )


def build_seaoc_v1_e18() -> Project:
    project = _frame([1.0] * len(STOREY_HEIGHTS))
    elf = equivalent_lateral_forces(project, 0, ELF)
    forces = {
        n: tuple(portable(v) for v in f) for n, f in nodal_forces(project, elf, 1, 0.0).items()
    }
    # Storey shear = the forces at and above the storey; drift from Figure 18-1.
    applied = [forces[k + 1][0] for k in range(1, len(STOREY_HEIGHTS) + 1)]
    shears = list(accumulate(reversed(applied)))[::-1]
    drifts = [d - b for d, b in zip(DISPLACEMENTS, (0.0, *DISPLACEMENTS[:-1]), strict=True)]
    inertias = [
        portable(v / d * (h * FT) ** 3 / (12.0 * E))
        for v, d, h in zip(shears, drifts, STOREY_HEIGHTS, strict=True)
    ]
    project = _frame(inertias)
    return project.model_copy(
        update={
            "load_patterns": [
                PlainLoadPattern(
                    id=1,
                    name="EQ X",
                    time_series_id=1,
                    nodal_loads=[
                        NodalLoad(node_id=n, forces=f)  # type: ignore[arg-type]
                        for n, f in sorted(forces.items())
                    ],
                )
            ],
            "analyses": [StaticCase(id=1, name="EQ X", pattern_ids=[1])],
            "design": DesignSettings(
                storey_checks=StoreyCheckSettings(code="asce7_16", cd=CD, category="D")
            ),
        }
    )


def main() -> Path:
    out = Path(__file__).with_suffix(".osmodel")
    project = build_seaoc_v1_e18()
    save_project(project, out)
    again = load_project(out)
    assert again.model_dump(by_alias=True) == project.model_dump(by_alias=True)
    print(f"Wrote {out} ({len(project.nodes)} nodes, {len(project.elements)} elements).")
    return out


if __name__ == "__main__":
    use_utf8_streams()
    main()
