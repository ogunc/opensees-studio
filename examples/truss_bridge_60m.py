"""Build a 60 m steel through-truss road bridge (AASHTO LRFD 9th edition).

Run from the repository root:

    python examples/truss_bridge_60m.py

Produces ``examples/truss_bridge_60m.osmodel``: what
``core.bridges.truss.plan_truss_bridge`` (the planner behind Define → Create
Truss Bridge) makes of a few numbers.

- **Trusses** — Pratt, 60 m in eight panels of 7.5 m, 7.5 m deep, 9 m apart,
  continuous W14 chords and end posts, pinned verticals and diagonals.
- **Floor** — a W36X150 floor beam at every panel point and four lines of
  W21X62 stringers under a 7.4 m roadway (two design lanes).
- **Bracing** — top and bottom X bracing of angles, struts and two rigid portals.
- **Loads** — DC (steel, a 200 mm slab, 5 kN/m barriers each side), DW (50 mm
  of asphalt), the Strength III wind across the bridge (45 m/s, exposure C,
  10 m above the ground) with the vertical wind, and a unit-load influence
  line case per line of stringers for HL-93.
- **Combinations** — Strength I and III and Service I without the live load.
"""

from __future__ import annotations

from pathlib import Path

from opensees_studio.console import use_utf8_streams
from opensees_studio.core import Project, ProjectMeta
from opensees_studio.core.bridges.truss import (
    BridgeLoads,
    BridgeWind,
    TrussBridgeSpec,
    plan_truss_bridge,
)
from opensees_studio.core.default_materials import default_materials
from opensees_studio.core.defaults import make_dead_load_case
from opensees_studio.services import load_project, save_project


def build_bridge_project() -> Project:
    project = Project(ndm=3, ndf=6, meta=ProjectMeta(name="Truss bridge 60 m, AASHTO LRFD"))
    units = project.meta.units
    project.materials.extend(default_materials(project.next_material_id(), units))
    series, pattern, case = make_dead_load_case(project)
    project.time_series.append(series)
    project.load_patterns.append(pattern)
    project.analyses.append(case)

    loads = BridgeLoads(
        slab_thickness=0.20,
        wearing_thickness=0.05,
        barrier_weight=5.0,
        wind=BridgeWind(speed=45.0, exposure="C", elevation=10.0),
    )
    plan = plan_truss_bridge(project, TrussBridgeSpec(), loads=loads)
    plan.model.apply(project)
    for note in plan.model.notes:
        print(note)
    return project


def main() -> None:
    project = build_bridge_project()
    project.validate_references()
    print(
        f"Built '{project.meta.name}' — {len(project.nodes)} nodes, "
        f"{len(project.elements)} elements, {len(project.analyses)} cases, "
        f"{len(project.combinations)} combinations."
    )
    out_path = Path(__file__).with_suffix(".osmodel")
    save_project(project, out_path)
    print(f"Saved -> {out_path}")
    restored = load_project(out_path)
    restored.validate_references()
    assert restored.model_dump(by_alias=True) == project.model_dump(by_alias=True)
    print("Round-trip OK.")


if __name__ == "__main__":
    use_utf8_streams()
    main()
