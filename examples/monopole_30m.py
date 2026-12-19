"""Build a 31 m twelve-sided monopole with TIA-222-H wind and P-Delta combinations.

Run from the repository root:

    python examples/monopole_30m.py

Produces ``examples/monopole_30m.osmodel``: what
``core.towers.monopole.plan_monopole`` (the planner behind Define → Create
Monopole) makes of a few numbers.

- **Pole** — three twelve-sided shafts: 12 m from 900 to 700 mm across flats,
  8 mm wall; 12 m from 720 to 520 mm, 6 mm, slipping 1.2 m over the first;
  9 m from 540 to 400 mm, 5 mm, slipping 0.9 m: 30.9 m high, fixed at its base,
  in members of at most 1.5 m with P-Delta transformations.
- **Appurtenances** — six panel antennas at 30.4 m (EPA 0.85 m² front,
  0.35 m² side, 0.25 kN each, Ka 0.8) and feed lines outside the pole
  (0.1 m²/m, 0.04 kN/m); their weight is in ``DEAD``.
- **Wind** — TIA-222-H, V = 45 m/s, exposure C: ``WIND 0°`` (+Y) and
  ``WIND 90°`` (+X), and the same with the 60 mph service wind.
- **Combinations** — 1.2D + 1.0W and 0.9D + 1.0W per direction and 1.0D +
  1.0Ws, each solved as a Newton case of its own (``Comb: …``), and envelopes.
"""

from __future__ import annotations

from pathlib import Path

from opensees_studio.console import use_utf8_streams
from opensees_studio.core import Project, ProjectMeta
from opensees_studio.core.default_materials import default_materials
from opensees_studio.core.defaults import make_dead_load_case
from opensees_studio.core.towers import Appurtenance, Exposure, FeedLine, TowerLoads, TowerWind
from opensees_studio.core.towers.monopole import MonopoleSpec, PoleSegment, plan_monopole
from opensees_studio.services import load_project, save_project


def build_monopole_project() -> Project:
    project = Project(ndm=3, ndf=6, meta=ProjectMeta(name="Monopole 31 m, TIA-222-H"))
    units = project.meta.units
    project.materials.extend(default_materials(project.next_material_id(), units))
    series, pattern, case = make_dead_load_case(project)
    project.time_series.append(series)
    project.load_patterns.append(pattern)
    project.analyses.append(case)

    spec = MonopoleSpec(
        segments=(
            PoleSegment(12.0, 0.9, 0.7, 0.008),
            PoleSegment(12.0, 0.72, 0.52, 0.006, lap=1.2),
            PoleSegment(9.0, 0.54, 0.4, 0.005, lap=0.9),
        ),
        sides=12,
    )
    loads = TowerLoads(
        wind=TowerWind(speed=45.0, exposure=Exposure.C),
        appurtenances=(Appurtenance("Panel antennas", 30.4, 0.85, 0.35, 0.25, 6, 0.0, 0.8),),
        feed_lines=(FeedLine(0.0, 30.4, 0.1, 0.04),),
    )
    plan = plan_monopole(project, spec, loads=loads)
    plan.model.apply(project)
    for note in plan.model.notes:
        print(note)
    return project


def main() -> None:
    project = build_monopole_project()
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
