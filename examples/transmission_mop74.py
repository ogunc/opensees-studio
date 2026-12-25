"""Build the suspension tower of ASCE MOP 74 (4th ed.) section 5.0 with its load trees.

Run from the repository root:

    python examples/transmission_mop74.py

Produces ``examples/transmission_mop74.osmodel``: what
``core.towers.transmission.plan_transmission_tower`` (the planner behind
Define → Create Transmission Tower) makes of the example's numbers, with the
wire loads computed by ``core.towers.mop74`` as the manual does.

- **Body** — the manual's tower is a waist type (Figure 5-1); this one is a
  square body with the same heights: 21 ft 2 in. at the base, the conductor
  arms at 74 ft and the shield wire peaks at 89 ft (one panel added above them
  to carry the shield arms), X bracing, default sections.
- **Wires** — 954 kcmil 45/7 ACSR "Rail" (d = 1.165 in., 1.075 lb/ft, 200 lb
  insulator) and 7#8 Alumoweld shield wires (0.385 in., 0.262 lb/ft, 50 lb),
  wind span 1500 ft, weight span 1800 ft, line angle 5°, the tensions of
  Table 5-1. ``zh`` = 80 ft as the manual (three conductors at 74 ft and two
  shield wires at 89 ft; here only the two outer phases are hung).
- **Hypotheses** — ``Wind`` (90 mph, 100-year MRI, Exposure C) and ``Wind and
  ice`` (0.25 in. glaze ice, 40 mph: the wind on the steel scaled by
  (40/90)²), factor 1.0 (Appendix M.6.3); ``FC broken wire`` with the
  conductor loads of Table 5-2 (a broken phase on ``C1 +Y``).
- **Wind on the steel** — MOP 74 2.1: ``Q Kz Kzt V² Gt δΨ Cf A`` per panel.

The wire loads match Table 5-2 (V 2.1 and T 3.1 kips per conductor, 0.5 and
1.0 per shield wire in ``Wind``). Open it, run the combinations and use
Design → Tower Members (ASCE 10-15).
"""

from __future__ import annotations

from pathlib import Path

from opensees_studio.console import use_utf8_streams
from opensees_studio.core import Project, ProjectMeta
from opensees_studio.core.default_materials import default_materials
from opensees_studio.core.defaults import make_dead_load_case
from opensees_studio.core.lattice_tower import Bracing, LatticeTowerSpec, Panel
from opensees_studio.core.towers import mop74
from opensees_studio.core.towers.transmission import (
    CrossArm,
    LoadHypothesis,
    StructureWind,
    TransmissionLoads,
    WireLoad,
    plan_transmission_tower,
)
from opensees_studio.core.warehouse import portable
from opensees_studio.services import load_project, save_project

FT = 0.3048
IN = 0.0254
LB = 4.4482216152605
PLF = LB / FT
MPH = 0.44704


def _wire_loads(weather: mop74.LineWeather, tensions: tuple[float, float]) -> tuple[WireLoad, ...]:
    conductor_h, shield_h = tensions
    wires = [
        mop74.Wire(name, 1.165 * IN, 1.075 * PLF, conductor_h * LB, 200 * LB)
        for name in ("C1 +Y", "C1 -Y")
    ] + [
        mop74.Wire(name, 0.385 * IN, 0.262 * PLF, shield_h * LB, 50 * LB)
        for name in ("G +Y", "G -Y")
    ]
    return tuple(
        WireLoad(
            a.attachment,
            vertical=portable(a.vertical / 1000.0),
            transverse=portable(a.transverse / 1000.0),
        )
        for a in mop74.attachment_loads(wires, weather, 80 * FT)
    )


def build_project() -> Project:
    project = Project(ndm=3, ndf=6, meta=ProjectMeta(name="MOP 74 suspension tower, 89 ft"))
    units = project.meta.units
    project.materials.extend(default_materials(project.next_material_id(), units))
    series, pattern, case = make_dead_load_case(project)
    project.time_series.append(series)
    project.load_patterns.append(pattern)
    project.analyses.append(case)

    heights_ft = (26.0, 8.0, 50.0 / 3.0, 70.0 / 3.0, 15.0, 5.0)
    spec = LatticeTowerSpec(
        legs=4,
        base_width=portable((21.0 + 2.0 / 12.0) * FT),
        top_width=2.0,
        taper_height=portable(74.0 * FT),
        panels=tuple(Panel(portable(h * FT), Bracing.X) for h in heights_ft),
    )
    arms = (
        CrossArm(4, portable(13.0 * FT), panels=2, name="C1"),
        CrossArm(5, portable(10.0 * FT), panels=1, name="G"),
    )
    span = {"wind_span": 1500 * FT, "weight_span": 1800 * FT, "line_angle": 5.0}
    wind = _wire_loads(mop74.LineWeather(speed=90 * MPH, **span), (8530.0, 2917.0))
    ice = _wire_loads(mop74.LineWeather(speed=40 * MPH, ice=0.25 * IN, **span), (8092.0, 2929.0))
    kip = LB  # kN per kip
    broken = (
        WireLoad("C1 +Y", vertical=1.2 * kip, transverse=0.2 * kip, longitudinal=3.9 * kip),
        WireLoad("C1 -Y", vertical=2.1 * kip, transverse=0.5 * kip),
        WireLoad("G +Y", vertical=0.5 * kip, transverse=0.1 * kip),
        WireLoad("G -Y", vertical=0.5 * kip, transverse=0.1 * kip),
    )
    loads = TransmissionLoads(
        hypotheses=(
            LoadHypothesis("Wind", wind, wind_azimuth=0.0),
            LoadHypothesis(
                "Wind and ice", ice, wind_azimuth=0.0, wind_factor=portable((40.0 / 90.0) ** 2)
            ),
            LoadHypothesis("FC broken wire", broken, wind_azimuth=None),
        ),
        wind=StructureWind(code="MOP 74", speed=portable(90 * MPH), exposure="C"),
    )
    plan = plan_transmission_tower(project, spec, arms, loads=loads)
    plan.model.apply(project)
    for note in plan.model.notes:
        print(note)
    for w in wind:
        print(
            f"Wind {w.attachment}: V {w.vertical / kip:.2f} kips, T {w.transverse / kip:.2f} kips"
        )
    return project


def main() -> None:
    project = build_project()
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
