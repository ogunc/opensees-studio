"""Build the two-span rolled-beam bridge of Steel Bridge Design Handbook Design Example 2B.

Run from the repository root:

    python examples/girder_bridge_2span.py

Produces ``examples/girder_bridge_2span.osmodel``: what
``core.bridges.girder.plan_girder_bridge`` (the planner behind Define →
Create Girder Bridge) makes of the bridge of the Steel Bridge Design Handbook
(2022) Design Example 2B.

- **Girders** — four W40x249 (Gr. 50W) at 10 ft, two continuous spans of
  90 ft, 3.5 ft overhangs, 1.5 ft barriers (34 ft roadway), cross-frames at
  15 ft.
- **Deck** — 8.5 in. with a 0.5 in. integral wearing surface, 2 in. haunch,
  f'c 4 ksi, n = 8, concrete at 0.150 kcf; the bars of the example's Table 11
  (6.375 + 4.335 in.² over the 102 in. of an exterior girder, 1.31 % of the
  8 in. deck).
- **Loads** — DC1 (steel, slab, haunch, overhang taper, 15 psf forms, 0.018
  klf details), DC2 (two 0.520 klf barriers), DW (25 psf) per girder on one
  girder line that stands for the four (line-girder analysis), an influence
  line case on it; Strength I and Service I with the permanent loads.
"""

from __future__ import annotations

from pathlib import Path

from opensees_studio.console import use_utf8_streams
from opensees_studio.core import Project, ProjectMeta
from opensees_studio.core.bridges import aashto_lrfd as lrfd
from opensees_studio.core.bridges.girder import (
    GirderBridgeLoads,
    GirderBridgeSpec,
    plan_girder_bridge,
)
from opensees_studio.core.default_materials import default_materials
from opensees_studio.core.defaults import make_dead_load_case
from opensees_studio.services import load_project, save_project

FT = lrfd.FOOT
IN = FT / 12.0


def build_girder_bridge_project() -> Project:
    project = Project(
        ndm=3, ndf=6, meta=ProjectMeta(name="Two-span girder bridge, SBDH Example 2B")
    )
    units = project.meta.units
    project.materials.extend(default_materials(project.next_material_id(), units))
    series, pattern, case = make_dead_load_case(project)
    project.time_series.append(series)
    project.load_patterns.append(pattern)
    project.analyses.append(case)

    spec = GirderBridgeSpec(
        spans=(round(90 * FT, 9), round(90 * FT, 9)),
        girders=4,
        spacing=round(10 * FT, 9),
        overhang=round(3.5 * FT, 9),
        barrier_width=round(1.5 * FT, 9),
        cross_frames=6,
    )
    loads = GirderBridgeLoads(
        concrete_unit_weight=0.150 * lrfd.KIP / FT**3,
        rebar_ratio=(6.375 + 4.335) / (102.0 * 8.0),
        rebar_top_depth=round(2.98 * IN, 9),
        rebar_bottom_depth=round((8.0 - 1.91) * IN, 9),
    )
    plan = plan_girder_bridge(project, spec, loads)
    plan.model.apply(project)
    for note in plan.model.notes:
        print(note)
    return project


def main() -> None:
    project = build_girder_bridge_project()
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
