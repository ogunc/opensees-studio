"""Build a 200 m³ elevated steel water tank on four braced columns (AWWA D100-21).

Run from the repository root:

    python examples/elevated_tank_200m3.py

Produces ``examples/elevated_tank_200m3.osmodel``: what
``core.tanks.elevated.plan_elevated_tank`` (the planner behind Define → Create
Elevated Tank) makes of a few numbers.

- **Tower** — four Pipe12STD columns, 4 m from the axis at the base and 3 m at
  the tank, 20 m high, three panels with Pipe5STD struts and crossing
  tension-only rods of 1 in.
- **Tank** — 7 m in diameter, 6 m high, 5.5 m of water (212 m³), 100 kN empty.
- **Wind** — V = 45 m/s, exposure C, from 0°, 45°, 180° and 225°.
- **Earthquake** — Ss = 1.0, S1 = 0.4, site class D, risk category IV, the
  plateau of the spectrum, and the vertical acceleration.
- **Combinations** — ASD, each one a Newton case of its own (``Comb: …``).
"""

from __future__ import annotations

from pathlib import Path

from opensees_studio.console import use_utf8_streams
from opensees_studio.core import Project, ProjectMeta
from opensees_studio.core.default_materials import default_materials
from opensees_studio.core.defaults import make_dead_load_case
from opensees_studio.core.tanks.elevated import (
    ElevatedTankSpec,
    TankLoads,
    TankSeismic,
    TankWind,
    plan_elevated_tank,
)
from opensees_studio.services import load_project, save_project


def build_tank_project() -> Project:
    project = Project(ndm=3, ndf=6, meta=ProjectMeta(name="Elevated tank 200 m³, AWWA D100-21"))
    units = project.meta.units
    project.materials.extend(default_materials(project.next_material_id(), units))
    series, pattern, case = make_dead_load_case(project)
    project.time_series.append(series)
    project.load_patterns.append(pattern)
    project.analyses.append(case)

    loads = TankLoads(
        tank_weight=100.0,
        wind=TankWind(speed=45.0, exposure="C"),
        seismic=TankSeismic(ss=1.0, s1=0.4, site_class="D", risk_category=4),
    )
    plan = plan_elevated_tank(project, ElevatedTankSpec(), loads=loads)
    plan.model.apply(project)
    for note in plan.model.notes:
        print(note)
    return project


def main() -> None:
    project = build_tank_project()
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
