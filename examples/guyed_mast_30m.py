"""Build a 30 m guyed telecom mast with TIA-222-H wind.

Run from the repository root:

    python examples/guyed_mast_30m.py

Produces ``examples/guyed_mast_30m.osmodel``: what
``core.towers.guyed.plan_guyed`` (the planner behind Define → Create Guyed
Mast) makes of a few numbers.

- **Mast** — three legs 1 m apart, straight, twenty X-braced panels of 1.5 m;
  L4x4x3/8 legs on pinned bases, L2x2x3/16 diagonals and horizontals.
- **Guys** — two levels, at 15 m (EHS 3/8) and at the top (EHS 1/2), three
  guys each out to anchors 18 m from the axis, at 10 % of the breaking
  strength: tension-only co-rotational trusses with Ernst's modulus.
- **Appurtenances** — three panel antennas at 29.5 m and their feed lines.
- **Wind** — TIA-222-H, V = 45 m/s, exposure C, Gh = 0.85: ``WIND 0°``,
  ``WIND 60°`` and ``WIND 90°`` and the service wind.
- **Combinations** — every one a Newton case of its own (``Comb: …``).

Open it, run the cases and use Design → Tower Members.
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
)
from opensees_studio.core.towers.guyed import GuyLevel, plan_guyed
from opensees_studio.services import load_project, save_project


def build_guyed_project() -> Project:
    project = Project(ndm=3, ndf=6, meta=ProjectMeta(name="Guyed mast 30 m, TIA-222-H"))
    units = project.meta.units
    project.materials.extend(default_materials(project.next_material_id(), units))
    series, pattern, case = make_dead_load_case(project)
    project.time_series.append(series)
    project.load_patterns.append(pattern)
    project.analyses.append(case)

    spec = LatticeTowerSpec(
        legs=3,
        base_width=1.0,
        top_width=1.0,
        taper_height=0.0,
        panels=uniform_panels(30.0, 20, Bracing.X),
    )
    guys = (GuyLevel(15.0, 18.0, "EHS 3/8"), GuyLevel(30.0, 18.0, "EHS 1/2"))
    loads = TowerLoads(
        wind=TowerWind(speed=45.0, exposure=Exposure.C),
        appurtenances=(Appurtenance("Panel antennas", 29.5, 0.85, 0.35, 0.25, 3, 0.0, 0.8),),
        feed_lines=(FeedLine(0.0, 29.5, 0.08, 0.03),),
    )
    plan = plan_guyed(project, spec, guys, loads=loads)
    plan.model.apply(project)
    for note in plan.model.notes:
        print(note)
    return project


def main() -> None:
    project = build_guyed_project()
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
