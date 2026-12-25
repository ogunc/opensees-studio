"""SEAOC 2012 IBC SSDM Vol. 3, Design Example 1: special reinforced concrete wall.

Run from the repository root:

    python examples/seaoc_v3_e1_wall.py

Produces ``examples/seaoc_v3_e1_wall.osmodel``: the eight-storey cantilever wall
of the example as a stack of frame members (2D, the wall in the X-Z plane), its
forces those of Table 1-1 (p. 3) and the wall saved with the design settings.

- Wall 30 ft 6 in x 20 in (Figure 1-3), f'c = 5 ksi, fy = 60 ksi.
- End bars (Table 1-3 and p. 9): at each end three #11 at 3 in from the end,
  then two #11 at 12, 21, 30, 39, 48 and 57 in (fifteen #11); web 27 #8 per
  curtain at 9 in between them (54 #8, p. 6), horizontal #7 at 6 in each face
  (the bottom storey of Table 1-7).
- Storey heights from the moments of Table 1-1 (ΔM / V): 17.9 ft at the bottom,
  11.07 ft above, so hw = 95.4 ft (p. 22).
- Dead and live loads at each level are the steps of PD and PL of Table 1-1;
  the earthquake is the storey forces whose shears and moments are Table 1-1.
- Load combinations of p. 4: 1.41D + 0.5L ± E and 0.686D ± E (SDS = 1.07,
  ρ = 1.0). ``δu`` = Cd δxe / Ie = 5 x 1.55 in (p. 22), given to the wall.

The member section is the gross wall in the plane (it only sets the stiffness);
the strength comes from the wall's own section. The book follows ACI 318-11; the
program ACI 318-19 (see ``docs/validation/seaoc.md``).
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
from opensees_studio.core.combinations import CombinationTerm, LoadCombination
from opensees_studio.core.design.settings import ConcreteDesign, DesignSettings
from opensees_studio.core.design.wall_model import BarLine, WallPier, WallSection
from opensees_studio.services import load_project, save_project

FT = 12.0
#: Storey heights from the base, in.
HEIGHTS = (17.9 * FT,) + (11.07 * FT,) * 7
#: Table 1-1 from level 2 to the roof: PD, PL (kips, cumulative) and VE (kips).
PD = (1540.0, 1310.0, 1130.0, 945.0, 758.0, 573.0, 388.0, 193.0)
PL = (290.0, 253.0, 217.0, 181.0, 144.0, 108.0, 72.0, 37.0)
VE = (1420.0, 1220.0, 987.0, 785.0, 595.0, 414.0, 244.0, 84.0)

FC, FY = 5.0, 60.0
WALL = WallSection(
    length=366.0,
    thickness=20.0,
    cover=3.0,
    boundary_bar="#11",
    boundary_lines=[BarLine(distance=3.0, bars=3)]
    + [BarLine(distance=d, bars=2) for d in (12.0, 21.0, 30.0, 39.0, 48.0, 57.0)],
    web_bar="#8",
    web_spacing=9.0,
    curtains=2,
    horizontal_bar="#7",
    horizontal_spacing=6.0,
    tie="#4",
    tie_spacing=6.0,
    tie_legs_long=7,
    tie_legs_thick=3,
)


def _steps(cumulative: tuple[float, ...]) -> list[float]:
    """The load added at each level from the cumulative values below it."""
    upper = (*cumulative[1:], 0.0)
    return [a - b for a, b in zip(cumulative, upper, strict=True)]


def build() -> Project:
    nodes = [Node(id=1, name="Base", coords=(0.0, 0.0, 0.0), restraint=(True,) * 6)]
    z = 0.0
    for k, h in enumerate(HEIGHTS):
        z += h
        name = "Roof" if k == len(HEIGHTS) - 1 else f"Level {k + 2}"
        nodes.append(Node(id=k + 2, name=name, coords=(0.0, 0.0, round(z, 6))))
    ec = 57.0 * (FC * 1000.0) ** 0.5  # ksi, ACI 318 19.2.2.1
    area = WALL.length * WALL.thickness
    inertia = WALL.thickness * WALL.length**3 / 12.0
    section = ElasticSection(
        id=1, name="Wall 366 x 20 (gross)", E=ec, A=area, Iz=inertia, Iy=inertia, G=0.4 * ec, J=1.0
    )
    elements = [
        ElasticBeamColumn(id=k + 1, name=f"W{k + 1}", nodes=(k + 1, k + 2), section_id=1)
        for k in range(len(HEIGHTS))
    ]
    level_nodes = range(2, len(HEIGHTS) + 2)
    forces = _steps(VE)
    patterns = [
        PlainLoadPattern(
            id=1,
            name="DEAD",
            time_series_id=1,
            nodal_loads=[
                NodalLoad(node_id=n, forces=(0.0, 0.0, -p, 0.0, 0.0, 0.0))
                for n, p in zip(level_nodes, _steps(PD), strict=True)
            ],
        ),
        PlainLoadPattern(
            id=2,
            name="LIVE",
            time_series_id=1,
            nodal_loads=[
                NodalLoad(node_id=n, forces=(0.0, 0.0, -p, 0.0, 0.0, 0.0))
                for n, p in zip(level_nodes, _steps(PL), strict=True)
            ],
        ),
        PlainLoadPattern(
            id=3,
            name="EQ X",
            time_series_id=1,
            nodal_loads=[
                NodalLoad(node_id=n, forces=(f, 0.0, 0.0, 0.0, 0.0, 0.0))
                for n, f in zip(level_nodes, forces, strict=True)
            ],
        ),
    ]
    cases = [
        StaticCase(id=1, name="DEAD", pattern_ids=[1]),
        StaticCase(id=2, name="LIVE", pattern_ids=[2]),
        StaticCase(id=3, name="EQ X", pattern_ids=[3]),
    ]
    combinations = []
    for k, (label, d, live) in enumerate((("1.41D + 0.5L", 1.41, 0.5), ("0.686D", 0.686, 0.0))):
        for j, sign in enumerate((1.0, -1.0)):
            terms = [CombinationTerm(ref_id=1, factor=d), CombinationTerm(ref_id=3, factor=sign)]
            if live:
                terms.insert(1, CombinationTerm(ref_id=2, factor=live))
            combinations.append(
                LoadCombination(
                    id=2 * k + j + 1, name=f"{label} {'+' if sign > 0 else '-'} E", terms=terms
                )
            )
    pier = WallPier(
        name="Wall 1",
        element_ids=[e.id for e in elements],
        section=WALL,
        fc=FC,
        fy=FY,
        delta_u=5.0 * 1.55,
    )
    return Project(
        meta=ProjectMeta(
            name="SEAOC 2012 Vol. 3 Example 1: special RC wall", units=UnitSystem.US_IN_KIP
        ),
        ndm=2,
        ndf=3,
        nodes=nodes,
        sections=[section],
        elements=elements,
        time_series=[LinearTimeSeries(id=1, name="Linear")],
        load_patterns=patterns,
        analyses=cases,
        combinations=combinations,
        design=DesignSettings(concrete=ConcreteDesign(code="ACI 318-19", walls=[pier])),
    )


def main() -> None:
    project = build()
    project.validate_references()
    out_path = Path(__file__).with_suffix(".osmodel")
    save_project(project, out_path)
    print(f"Saved -> {out_path}")
    restored = load_project(out_path)
    assert restored.model_dump(by_alias=True) == project.model_dump(by_alias=True)
    print("Round-trip OK.")


if __name__ == "__main__":
    use_utf8_streams()
    main()
