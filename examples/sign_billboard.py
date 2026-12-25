"""Build an 8 m x 4 m billboard on two posts with the wind of ASCE 7-22 Chapter 29.

Run from the repository root:

    python examples/sign_billboard.py

Produces ``examples/sign_billboard.osmodel``: what ``core.signs.plan_sign``
(the planner behind Define → Create Sign) makes of a few numbers.

- **Frame** — two Pipe 8 STD posts 5 m apart, fixed at their bases; the panel
  stands 5 m above the ground (top at 9 m) on three HSS 3x3x3/16 rails that run
  through the posts, and HSS 2x2x1/8 studs at the edges and at the quarter
  points, pinned to the rails. A group per kind of member and section.
- **Dead load** — the self weight of the members plus 0.25 kPa of face, frame
  and lighting on the rails (``DEAD``).
- **Wind** — ASCE 7-22 Section 29.3: V = 50 m/s, exposure C, Kzt = Ke = 1,
  Kd = 0.85, G = 0.85, qh at the top of the panel. B/s = 2, so Figure 29.3-1
  gives Case A (uniform) and Case C (regions from each edge); s/h = 0.44. Each
  case acts along +Y and -Y, six cases in all, on the rails over the strip of
  panel each one carries. The posts below the panel take the wind of a round
  chimney of Figure 29.4-1 with their own Kd.
- **Combinations** — ASCE 7-16 LRFD with the dead load and each wind case in
  its own sign, and the envelope.

Open it, run the cases and use Design → Steel Frame Check: the posts take the
bending and the torsion of Case C, which pushes harder near the windward edge.
"""

from __future__ import annotations

from pathlib import Path

from opensees_studio.console import use_utf8_streams
from opensees_studio.core import Project, ProjectMeta
from opensees_studio.core.default_materials import default_materials
from opensees_studio.core.defaults import make_dead_load_case
from opensees_studio.core.signs import SignLoads, SignSpec, SignWind, plan_sign
from opensees_studio.services import load_project, save_project


def build_sign_project() -> Project:
    project = Project(ndm=3, ndf=6, meta=ProjectMeta(name="Billboard 8 x 4 m, ASCE 7-22"))
    units = project.meta.units
    project.materials.extend(default_materials(project.next_material_id(), units))
    series, pattern, case = make_dead_load_case(project)
    project.time_series.append(series)
    project.load_patterns.append(pattern)
    project.analyses.append(case)

    spec = SignSpec(
        panel_width=8.0,
        panel_height=4.0,
        clearance=5.0,
        posts=2,
        post_spacing=5.0,
        rails=3,
        studs=3,
    )
    loads = SignLoads(
        code="asce7_lrfd",
        wind=SignWind(method="asce7", speed=50.0, exposure="C", post_width=0.219),
    )
    plan = plan_sign(project, spec, loads=loads)
    plan.model.apply(project)
    for note in plan.model.notes:
        print(note)
    return project


def main() -> None:
    project = build_sign_project()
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
