"""Build a U-shaped steel stair with a landing on posts, with the ASCE 7-22 stair live load.

Run from the repository root:

    python examples/stair_u.py

Produces ``examples/stair_u.osmodel``: what ``core.stairs.plan_stair`` (the
planner behind Define → Create Stair) makes of a few numbers.

- **Frame** — 3.4 m floor to floor in 20 risers of 0.17 m and treads of
  0.28 m, two flights 1.2 m wide with a 0.1 m well, each of ten risers. C10x15.3
  stringers with a C4x5.4 tread welded between them at every step; a landing
  1.3 m deep at 1.7 m, framed with C8x11.5 beams and standing on four
  HSS 4x4x1/4 posts with pinned bases. The foot of the first flight is pinned
  and the head of the second pinned to the floor above, both as forks.
- **Dead load** — the self weight plus 0.5 kPa of grating on the plan (``DEAD``).
- **Live load** — ASCE 7-22 Table 4.3-1, stairs and exit ways, 100 psf
  (4.79 kPa) on the plan (``STAIR LIVE``), on the stringers and the landing beams.
- **Combinations** — ASCE 7-16 LRFD and the envelope.

Open it, run the cases and use Design → Steel Frame Check; the treads (1.33 kN on 50 x 50 mm) and the handrails are local checks the
log lists.
"""

from __future__ import annotations

from pathlib import Path

from opensees_studio.console import use_utf8_streams
from opensees_studio.core import Project, ProjectMeta
from opensees_studio.core.default_materials import default_materials
from opensees_studio.core.defaults import make_dead_load_case
from opensees_studio.core.stairs import StairLoads, StairSpec, plan_stair
from opensees_studio.services import load_project, save_project


def build_stair_project() -> Project:
    project = Project(ndm=3, ndf=6, meta=ProjectMeta(name="U stair 3.4 m, ASCE 7-22"))
    units = project.meta.units
    project.materials.extend(default_materials(project.next_material_id(), units))
    series, pattern, case = make_dead_load_case(project)
    project.time_series.append(series)
    project.load_patterns.append(pattern)
    project.analyses.append(case)

    spec = StairSpec(
        height=3.4,
        width=1.2,
        risers=20,
        going=0.28,
        kind="u",
        landing_length=1.3,
        well=0.1,
    )
    plan = plan_stair(project, spec, loads=StairLoads(code="asce7_lrfd", finish=0.5))
    plan.model.apply(project)
    for note in plan.model.notes:
        print(note)
    return project


def main() -> None:
    project = build_stair_project()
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
