"""SEAOC 2012 IBC Structural/Seismic Design Manual, Vol. 1, Design Example 31: approximate fundamental period.

Run from the repository root:

    python examples/seaoc_v1_e31_approximate_period.py

Produces ``examples/seaoc_v1_e31_approximate_period.osmodel``: the first of
the example's five structures, a steel special moment frame 96 ft above grade
over a 22 ft basement, as a storey stick that includes the basement, to show
which height hn the program takes for Eq. 12.8-7 (the "Approximate" button of
Define → Seismic Loads). The other four structures need only a height and a
system; ``tests/integration/test_seaoc_v1_e31_approximate_period.py`` checks
all five against the program's ``approximate_period`` and
``docs/validation/seaoc.md`` has the comparison. Only numbers and page
references of the manual are reproduced here, never its text or figures.

**Data** (Vol. 1, Design Example 31, pp. 83-86). Ta = Ct hn^x with the
coefficients of Table 12.8-2 in feet: steel SMF hn = 96 ft (base at grade, the
22 ft basement left out), Ct = 0.028, x = 0.8, Ta = 1.08 s; concrete SMF
hn = 33 ft, 0.016 and 0.9, 0.37 s; steel EBF hn = 44 ft, 0.030 and 0.75,
0.51 s; masonry shear walls hn = 29 ft, 0.020 and 0.75, 0.25 s; tilt-up
hn = 20 ft, 0.020 and 0.75, 0.19 s.

**Assumptions.** Eight storeys of 12 ft above grade (the manual gives only the
height); the basement is one 22 ft storey of stiff walls below grade, fixed
at its foot. No weights or cases: the model is about the height the program
reads. Units: kip, in, s.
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
    Node,
    Project,
    ProjectMeta,
    UnitSystem,
)
from opensees_studio.core.storeys import Storey
from opensees_studio.services import load_project, save_project

UNITS = UnitSystem.US_IN_KIP
FT = 12.0

BASEMENT = 22.0  # ft below grade (Figure 31-1)
STOREYS = 8  # assumed
STOREY_HEIGHT = 12.0  # ft, 96 ft / 8

#: The five structures of the example: (system key of the program, hn in ft,
#: the manual's Ct and x in feet, the manual's Ta in s, page).
STRUCTURES = (
    ("steel_mrf", 96.0, 0.028, 0.8, 1.08, 83),
    ("concrete_mrf", 33.0, 0.016, 0.9, 0.37, 84),
    ("braced_ebf", 44.0, 0.030, 0.75, 0.51, 85),
    ("other", 29.0, 0.020, 0.75, 0.25, 85),
    ("other", 20.0, 0.020, 0.75, 0.19, 86),
)


def build_seaoc_v1_e31() -> Project:
    nodes = [
        Node(id=1, name="Basement", coords=(0.0, 0.0, -BASEMENT * FT), restraint=(True,) * 6),
        Node(id=2, name="Grade", coords=(0.0, 0.0, 0.0)),
    ]
    for k in range(1, STOREYS + 1):
        nodes.append(
            Node(
                id=k + 2,
                name="Roof" if k == STOREYS else f"Level {k + 1}",
                coords=(0.0, 0.0, k * STOREY_HEIGHT * FT),
            )
        )
    return Project(
        meta=ProjectMeta(
            name="SEAOC 2012 IBC SSDM Vol. 1, Example 31: approximate period",
            description=(
                "Steel SMF 96 ft above grade over a 22 ft basement (SEAOC Vol. 1 Design "
                "Example 31, structure 1): which hn the program reads for Ta."
            ),
            units=UNITS,
        ),
        ndm=2,
        ndf=3,
        nodes=nodes,
        storeys=[
            Storey(id=k - 1, name=n.name, elevation=n.coords[2])
            for k, n in enumerate(nodes[2:], start=2)
        ],
        sections=[
            ElasticSection(id=1, name="Basement walls", E=4_000.0, A=1.0e4, Iz=1.0e9),
            ElasticSection(id=2, name="Moment frame", E=29_000.0, A=1000.0, Iz=1.0e5),
        ],
        elements=[
            ElasticBeamColumn(id=1, name="Basement", nodes=(1, 2), section_id=1),
            *(
                ElasticBeamColumn(id=k + 1, name=f"Storey {k}", nodes=(k + 1, k + 2), section_id=2)
                for k in range(1, STOREYS + 1)
            ),
        ],
    )


def main() -> Path:
    out = Path(__file__).with_suffix(".osmodel")
    project = build_seaoc_v1_e31()
    save_project(project, out)
    again = load_project(out)
    assert again.model_dump(by_alias=True) == project.model_dump(by_alias=True)
    print(f"Wrote {out} ({len(project.nodes)} nodes, {len(project.elements)} elements).")
    return out


if __name__ == "__main__":
    use_utf8_streams()
    main()
