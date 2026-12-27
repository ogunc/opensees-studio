"""Build a 30 m self-supporting triangular telecom tower with TIA-222-H wind.

Run from the repository root:

    python examples/tower_lattice_30m.py

Produces ``examples/tower_lattice_30m.osmodel``: what ``core.towers.plan_tower``
(the planner behind Define → Create Telecom Tower) makes of a few numbers.

- **Frame** — three legs, 4.5 m apart at the base, tapering to 1.5 m at 24 m
  and straight to 30 m, ten X-braced panels of 3 m. L4x4x3/8 legs (pinned
  bases), L2x2x3/16 diagonals and horizontals pinned to the legs.
- **Appurtenances** — six panel antennas at 29.5 m (EPA 0.85 m² front,
  0.35 m² side, 0.25 kN each, Ka 0.8) and feed lines up to them (0.15 m²/m,
  0.05 kN/m); their weight is in ``DEAD``.
- **Wind** — TIA-222-H, V = 45 m/s, exposure C, flat site: ``WIND 0°``,
  ``WIND 60°`` and ``WIND 90°``, and the same with the 60 mph service wind.
- **Combinations** — 1.2D + 1.0W and 0.9D + 1.0W per direction, 1.0D + 1.0Ws,
  and an envelope of each.

Open it, run the cases and use Design → Steel Frame Check.
"""

from __future__ import annotations

from pathlib import Path

from opensees_studio.console import use_utf8_streams
from opensees_studio.core import Project, ProjectMeta
from opensees_studio.core.default_materials import default_materials
from opensees_studio.core.defaults import make_dead_load_case
from opensees_studio.core.lattice_tower import Bracing, LatticeTowerSpec, uniform_panels
from opensees_studio.core.towers import (
    Appurtenance,
    Exposure,
    FeedLine,
    TowerLoads,
    TowerWind,
    plan_tower,
)
from opensees_studio.services import load_project, save_project


def build_tower_project() -> Project:
    project = Project(ndm=3, ndf=6, meta=ProjectMeta(name="Telecom tower 30 m, TIA-222-H"))
    units = project.meta.units
    project.materials.extend(default_materials(project.next_material_id(), units))
    series, pattern, case = make_dead_load_case(project)
    project.time_series.append(series)
    project.load_patterns.append(pattern)
    project.analyses.append(case)

    spec = LatticeTowerSpec(
        legs=3,
        base_width=4.5,
        top_width=1.5,
        taper_height=24.0,
        panels=uniform_panels(30.0, 10, Bracing.X),
    )
    loads = TowerLoads(
        wind=TowerWind(speed=45.0, exposure=Exposure.C),
        appurtenances=(Appurtenance("Panel antennas", 29.5, 0.85, 0.35, 0.25, 6, 0.0, 0.8),),
        feed_lines=(FeedLine(0.0, 29.5, 0.15, 0.05),),
    )
    plan = plan_tower(project, spec, loads=loads)
    plan.model.apply(project)
    for note in plan.model.notes:
        print(note)
    return project


def main() -> None:
    project = build_tower_project()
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
