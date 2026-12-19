"""SEAOC 2012 IBC Structural/Seismic Design Manual, Vol. 1, Design Example 30: seismic base shear.

Run from the repository root:

    python examples/seaoc_v1_e30_base_shear.py

Produces ``examples/seaoc_v1_e30_base_shear.osmodel``: the five-storey steel
special moment frame building of the example as a storey stick carrying its
seismic weight, with the equivalent lateral force (ELF) case the program
computes from the example's data (ASCE 7-16 §12.8, Define → Seismic Loads), so
the analysis gives the base shear as a reaction. ``docs/validation/seaoc.md``
has the comparison and ``tests/integration/test_seaoc_v1_e30_base_shear.py``
checks it. Only numbers and page references of the manual are reproduced here,
never its text or figures.

**Data** (Vol. 1, Design Example 30, pp. 80-82). Steel SMF, SDC D, SDS =
0.45 g, SD1 = 0.28 g, Ie = 1.0, R = 8, W = 1626 kips, hn = 60 ft, TL = 8 s;
S1 = 0.21 g (commentary, p. 82). The manual finds Ta = 0.74 s, Cs = 0.047 and
V = 76.4 kips.

**Assumptions.** Five storeys of 12 ft (Figure 30-1 shows five equal storeys
in 60 ft) and the weight shared equally between the five floors (325.2 kips
each; the manual gives only the total). The building is a cantilever stick in
the X-Z plane, fixed at the base: it is statically determinate, so its storey
shears and overturning moments do not depend on the (notional) section, and
no displacement is compared (the manual gives none). T is the program's
approximate period of a steel moment frame for the model's height (Ct in
metres, 0.0724 hn^0.8), rounded to four digits as Define → Seismic Loads
fills it in. Units: kip, in, s.
"""

from __future__ import annotations

import sys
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
from opensees_studio.core.equivalent_lateral import (
    ElfParameters,
    approximate_period,
    building_height,
    equivalent_lateral_forces,
    length_in_metres,
    nodal_forces,
)
from opensees_studio.core.storeys import Storey
from opensees_studio.core.units import gravity
from opensees_studio.core.warehouse import portable
from opensees_studio.services import load_project, save_project

UNITS = UnitSystem.US_IN_KIP
G = gravity(UNITS)
FT = 12.0

#: Design Example 30 (p. 80).
SDS, SD1, S1, TL = 0.45, 0.28, 0.21, 8.0
R, IE = 8.0, 1.0
W = 1626.0  # kips
STOREYS = 5
STOREY_HEIGHT = 12.0  # ft, 60 ft / 5 (assumed equal)


def _stick() -> Project:
    mass = portable(W / STOREYS / G)
    nodes = [Node(id=1, name="Base", coords=(0.0, 0.0, 0.0), restraint=(True,) * 6)]
    for k in range(1, STOREYS + 1):
        nodes.append(
            Node(
                id=k + 1,
                name=f"Level {k + 1}" if k < STOREYS else "Roof",
                coords=(0.0, 0.0, k * STOREY_HEIGHT * FT),
                mass=(mass, 0.0, 0.0, 0.0, 0.0, 0.0),
            )
        )
    return Project(
        meta=ProjectMeta(
            name="SEAOC 2012 IBC SSDM Vol. 1, Example 30: seismic base shear",
            description=(
                "Five-storey steel SMF, W = 1626 kips, as a storey stick with the program's "
                "ASCE 7 ELF case (SEAOC Vol. 1 Design Example 30)."
            ),
            units=UNITS,
        ),
        ndm=2,
        ndf=3,
        nodes=nodes,
        storeys=[
            Storey(id=k, name=n.name, elevation=n.coords[2])
            for k, n in enumerate(nodes[1:], start=1)
        ],
        # Notional stick section: the stick is statically determinate.
        sections=[ElasticSection(id=1, name="Stick", E=29_000.0, A=1000.0, Iz=1.0e6)],
        elements=[
            ElasticBeamColumn(id=k, name=f"Storey {k}", nodes=(k, k + 1), section_id=1)
            for k in range(1, STOREYS + 1)
        ],
        time_series=[LinearTimeSeries(id=1, name="Ramp")],
    )


def period(project: Project) -> float:
    """Eq. 12.8-7 for a steel moment frame of the model's height, as the dialog fills it."""
    ta = approximate_period(
        "asce7_16", "steel_mrf", building_height(project), length_in_metres(project)
    )
    return round(ta, 4)


def elf_parameters(project: Project) -> ElfParameters:
    return ElfParameters(
        code="asce7_16", period=period(project), sds=SDS, sd1=SD1, r=R, importance=IE, tl=TL, s1=S1
    )


def build_seaoc_v1_e30() -> Project:
    project = _stick()
    elf = equivalent_lateral_forces(project, 0, elf_parameters(project))
    forces = nodal_forces(project, elf, 1, 0.0)
    return project.model_copy(
        update={
            "load_patterns": [
                PlainLoadPattern(
                    id=1,
                    name="EQ X",
                    time_series_id=1,
                    nodal_loads=[
                        NodalLoad(node_id=n, forces=tuple(portable(v) for v in f))  # type: ignore[arg-type]
                        for n, f in sorted(forces.items())
                    ],
                )
            ],
            "analyses": [StaticCase(id=1, name="EQ X", pattern_ids=[1])],
        }
    )


def main() -> Path:
    out = Path(__file__).with_suffix(".osmodel")
    project = build_seaoc_v1_e30()
    save_project(project, out)
    again = load_project(out)
    assert again.model_dump(by_alias=True) == project.model_dump(by_alias=True)
    print(f"Wrote {out} ({len(project.nodes)} nodes, {len(project.elements)} elements).")
    return out


if __name__ == "__main__":
    use_utf8_streams()
    main()
