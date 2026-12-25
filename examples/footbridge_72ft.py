"""Build the 72 ft pedestrian pony truss of the AASHTO Guide Specifications' design example.

Run from the repository root:

    python examples/footbridge_72ft.py

Produces ``examples/footbridge_72ft.osmodel``: what
``core.bridges.footbridge.plan_footbridge`` (the planner behind Define →
Create Pedestrian Bridge) makes of the example of Sec. 9 of the AASHTO LRFD
Guide Specifications for the Design of Pedestrian Bridges (2009).

- **Truss** — half-through Pratt, 72 ft (21.95 m) in twelve panels of 6 ft,
  5 ft deep, trusses 10.5 ft apart; HSS6X3X5/16 chords and end posts,
  HSS5X3X5/16 verticals rigid with W8X10 floor beams (U-frames), HSS4X3X1/4
  diagonals, HSS3X3X1/4 X bracing under the deck.
- **Loads** — DC (steel and a 25 psf deck), PL 90 psf on the 10 ft deck, the
  wind of Art. 3.4 (100 mph, Kz 1.00, G 1.14, Ir 1.15, Cd 2.0) with the
  vertical wind, and an influence line case per line of stringers.
- **Combinations** — Strength I, Strength III and Service I of Art. 3.7.
"""

from __future__ import annotations

from pathlib import Path

from opensees_studio.console import use_utf8_streams
from opensees_studio.core import Project, ProjectMeta
from opensees_studio.core.bridges import pedestrian as ped
from opensees_studio.core.bridges.footbridge import (
    FootbridgeLoads,
    FootbridgeWind,
    footbridge_spec,
    plan_footbridge,
)
from opensees_studio.core.default_materials import default_materials
from opensees_studio.core.defaults import make_dead_load_case
from opensees_studio.services import load_project, save_project


def build_footbridge_project() -> Project:
    project = Project(ndm=3, ndf=6, meta=ProjectMeta(name="Pedestrian bridge 72 ft, AASHTO"))
    units = project.meta.units
    project.materials.extend(default_materials(project.next_material_id(), units))
    series, pattern, case = make_dead_load_case(project)
    project.time_series.append(series)
    project.load_patterns.append(pattern)
    project.analyses.append(case)

    loads = FootbridgeLoads(wind=FootbridgeWind(speed=round(100.0 * ped.MPH, 6)))
    plan = plan_footbridge(project, footbridge_spec(), loads=loads)
    plan.model.apply(project)
    for note in plan.model.notes:
        print(note)
    return project


def main() -> None:
    project = build_footbridge_project()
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
