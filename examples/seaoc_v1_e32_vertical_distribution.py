"""SEAOC 2012 IBC Structural/Seismic Design Manual, Vol. 1, Design Example 32: vertical distribution of seismic forces.

Run from the repository root:

    python examples/seaoc_v1_e32_vertical_distribution.py

Produces ``examples/seaoc_v1_e32_vertical_distribution.osmodel``: the
nine-storey steel moment frame building of the example as a storey stick
carrying the example's storey weights, with the equivalent lateral force (ELF)
case the program computes (ASCE 7-16 §12.8, Define → Seismic Loads), so the
analysis gives the storey shears (Results → Storeys) and the overturning
moment at every level (the stick's bending moment).
``docs/validation/seaoc.md`` has the comparison and
``tests/integration/test_seaoc_v1_e32_vertical_distribution.py`` checks it.
Only numbers and page references of the manual are reproduced here, never its
text or figures.

**Data** (Vol. 1, Design Example 32, pp. 87-90). W = 3762 kips, Cs = 0.062,
R = 8, Ω0 = 3, Ie = 1, T = 1.06 s. Levels 1 to 9 at 20, 32, 44, ... 116 ft
above the base (a 20 ft first storey, then 12 ft), weights 465, 440, 422, 422,
584, 405, 405, 405 and 214 kips (Figure 32-1). The manual finds V = 233.2
kips, k = 1.28 and the storey forces of its table (p. 89).

**Assumptions.** The example gives Cs, not the spectrum. The program computes
Cs from SDS and SD1, so SD1 = Cs T R / Ie = 0.062 x 1.06 x 8 = 0.52576 g makes
Eq. 12.8-3 give exactly 0.062, and SDS = 1.0 g keeps Eq. 12.8-2 above it
(S1 is not given and left out: no Eq. 12.8-6 minimum). The building is a
cantilever stick in the X-Z plane fixed at the base: statically determinate,
so the storey shears and overturning moments do not depend on its notional
section, and no displacement is compared (the manual gives none). Units: kip,
in, s.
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

#: Figure 32-1: (level, height above the base in ft, weight in kips), level 1 first.
LEVELS = (
    (1, 20.0, 465.0),
    (2, 32.0, 440.0),
    (3, 44.0, 422.0),
    (4, 56.0, 422.0),
    (5, 68.0, 584.0),
    (6, 80.0, 405.0),
    (7, 92.0, 405.0),
    (8, 104.0, 405.0),
    (9, 116.0, 214.0),
)
#: Design Example 32 (p. 87).
CS, R, IE, T = 0.062, 8.0, 1.0, 1.06
#: Chosen so that the program's Cs is the example's (see the docstring).
SDS = 1.0
SD1 = portable(CS * T * R / IE)
TL = 8.0

ELF = ElfParameters(code="asce7_16", period=T, sds=SDS, sd1=SD1, r=R, importance=IE, tl=TL)


def _stick() -> Project:
    nodes = [Node(id=1, name="Base", coords=(0.0, 0.0, 0.0), restraint=(True,) * 6)]
    for level, height, weight in LEVELS:
        nodes.append(
            Node(
                id=level + 1,
                name=f"Level {level}",
                coords=(0.0, 0.0, height * FT),
                mass=(portable(weight / G), 0.0, 0.0, 0.0, 0.0, 0.0),
            )
        )
    return Project(
        meta=ProjectMeta(
            name="SEAOC 2012 IBC SSDM Vol. 1, Example 32: vertical distribution",
            description=(
                "Nine-storey steel moment frame, W = 3762 kips, as a storey stick with the "
                "program's ASCE 7 ELF case (SEAOC Vol. 1 Design Example 32)."
            ),
            units=UNITS,
        ),
        ndm=2,
        ndf=3,
        nodes=nodes,
        storeys=[
            Storey(id=level, name=f"Level {level}", elevation=height * FT)
            for level, height, _w in LEVELS
        ],
        # Notional stick section: the stick is statically determinate.
        sections=[ElasticSection(id=1, name="Stick", E=29_000.0, A=1000.0, Iz=1.0e6)],
        elements=[
            ElasticBeamColumn(
                id=level, name=f"Storey {level}", nodes=(level, level + 1), section_id=1
            )
            for level, _h, _w in LEVELS
        ],
        time_series=[LinearTimeSeries(id=1, name="Ramp")],
    )


def build_seaoc_v1_e32() -> Project:
    project = _stick()
    elf = equivalent_lateral_forces(project, 0, ELF)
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
    project = build_seaoc_v1_e32()
    save_project(project, out)
    again = load_project(out)
    assert again.model_dump(by_alias=True) == project.model_dump(by_alias=True)
    print(f"Wrote {out} ({len(project.nodes)} nodes, {len(project.elements)} elements).")
    return out


if __name__ == "__main__":
    use_utf8_streams()
    main()
