"""Build a two-cell rectangular concrete water tank on the ground (ACI 350-20, phase T1).

Run from the repository root:

    python examples/concrete_tank_2cells.py

Produces ``examples/concrete_tank_2cells.osmodel``: what
``core.tanks.concrete.plan_concrete_tank`` (the planner behind Define → Create
Concrete Tank) makes of a few numbers.

- **Tank** — 12 × 8 m between the centre lines of the outer walls, walls 4 m
  high, two cells of 6 × 8 m, 3.5 m of water (336 m³).
- **Concrete** — f'c 28 MPa, 24 kN/m³; walls 300 mm, partition 250 mm, bottom
  slab 350 mm, roof slab 200 mm; ShellMITC4 meshed at 1 m.
- **Ground** — vertical springs of 20,000 kN/m³ under the bottom slab.
- **Loads** — DEAD (self weight and 1.5 kN/m² on the roof), WATER C1 and
  WATER C2 (the hydrostatic pressure of each cell), LIVE ROOF 1 kN/m².
- **Combinations** — the service ones, D + F and D + F + Lr.
"""

from __future__ import annotations

from pathlib import Path

from opensees_studio.console import use_utf8_streams
from opensees_studio.core import Project, ProjectMeta
from opensees_studio.core.tanks.concrete import (
    ConcreteTankLoads,
    ConcreteTankSpec,
    plan_concrete_tank,
)
from opensees_studio.services import load_project, save_project


def build_tank_project() -> Project:
    project = Project(ndm=3, ndf=6, meta=ProjectMeta(name="Concrete tank, two cells, ACI 350-20"))
    spec = ConcreteTankSpec(length=12.0, width=8.0, cells_x=2, mesh_size=1.0)
    plan = plan_concrete_tank(project, spec, loads=ConcreteTankLoads(roof_dead=1.5))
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
