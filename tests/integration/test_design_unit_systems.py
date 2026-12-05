"""A design check gives the same utilisation in every unit system.

The steel frame check (AISC 360-16, with its default yield stress of 50 ksi
written in the project's units) and the footing check (ACI 318-19 and the soil)
of a steel portal, and the simplified masonry check of a small house, each in
every unit system the application offers: the ratio of every member, footing
and wall must equal the SI one, and the forces behind them must be the SI ones
converted. The portal is solved through the analysis CLI in each system.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from opensees_studio.core import UnitSystem
from opensees_studio.core.masonry.simplified import SimplifiedCheckSettings, simplified_check
from opensees_studio.core.masonry.walls import MasonryWall
from opensees_studio.services import save_project
from opensees_studio.services.footings import check_footings
from opensees_studio.services.result_store import load_manifest, load_results
from opensees_studio.services.steel_design import steel_frame_check
from tests.integration._unit_models import SI, Scale, build_for_design

pytestmark = pytest.mark.slow

#: A ratio is a quotient of two numbers computed in the same system: round-off.
RELATIVE = 1e-9

SYSTEMS = [u for u in UnitSystem if u is not SI]


def _solve(project: Any, folder: Path) -> dict[int, Any]:
    path = save_project(project, folder / f"portal-{project.meta.units.name}.osmodel")
    out = folder / f"portal-{project.meta.units.name}"
    command = [sys.executable, "-m", "opensees_studio.run", "--project", str(path)]
    done = subprocess.run(
        [*command, "--cases", "1", "--out", str(out)], capture_output=True, text=True, timeout=600
    )
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-2000:]
    return {e["case_id"]: load_results(e, out) for e in load_manifest(out)["cases"]}


@pytest.fixture(scope="module")
def checks(tmp_path_factory: pytest.TempPathFactory) -> dict[UnitSystem, tuple[Any, Any]]:
    """The steel and footing reports of the portal in every system."""
    folder = tmp_path_factory.mktemp("design_units")
    out = {}
    for units in UnitSystem:
        project = build_for_design("steel_portal", units)
        results = _solve(project, folder)
        out[units] = (
            steel_frame_check(project, results, project.design),
            check_footings(project, results, project.design),
        )
    return out


def _close(a: float, b: float, scale: float = 1.0) -> bool:
    return abs(a - b * scale) <= RELATIVE * max(abs(a), abs(b * scale), 1e-300)


@pytest.mark.parametrize("units", SYSTEMS, ids=lambda u: u.name)
def test_the_steel_check_does_not_depend_on_the_unit_system(checks, units: UnitSystem) -> None:  # type: ignore[no-untyped-def]
    reference, other = checks[SI][0], checks[units][0]
    designed = {m.element_id: m for m in reference.members}
    assert len(designed) == 3 and all(m.status != "not designed" for m in designed.values())
    for member in other.members:
        ref = designed[member.element_id]
        assert (member.status, member.check, member.load_set) == (
            ref.status,
            ref.check,
            ref.load_set,
        )
        assert _close(member.ratio, ref.ratio), (member.element_id, member.ratio, ref.ratio)
        assert sorted(member.ratios) == sorted(ref.ratios)
        for key, value in ref.ratios.items():
            assert _close(member.ratios[key], value), (member.element_id, key)


@pytest.mark.parametrize("units", SYSTEMS, ids=lambda u: u.name)
def test_the_footing_check_does_not_depend_on_the_unit_system(checks, units: UnitSystem) -> None:  # type: ignore[no-untyped-def]
    reference, other = checks[SI][1], checks[units][1]
    stress = Scale.to(units).stress
    assert len(reference) == 2 and all(r.status != "not checked" for r in reference)
    for ref, got in zip(reference, other, strict=True):
        assert (got.node_id, got.status, got.governing) == (ref.node_id, ref.status, ref.governing)
        assert _close(got.ratio, ref.ratio), (got.node_id, got.ratio, ref.ratio)
        assert _close(got.q_max, ref.q_max, stress), (got.node_id, got.q_max, ref.q_max)
        assert [c.ratio for c in got.checks] == pytest.approx(
            [c.ratio for c in ref.checks], rel=RELATIVE
        )


def _house(s: Scale) -> list[MasonryWall]:
    """A 6 x 4 m box of 150 mm walls, 2.5 m high, written in the system."""
    L = s.length
    ends = [((0, 0), (6, 0)), ((0, 4), (6, 4)), ((0, 0), (0, 4)), ((6, 0), (6, 4))]
    return [
        MasonryWall(
            id=i + 1,
            name=f"M{i + 1}",
            start=(a[0] * L, a[1] * L),
            end=(b[0] * L, b[1] * L),
            height=2.5 * L,
            thickness=0.15 * L,
        )
        for i, (a, b) in enumerate(ends)
    ]


@pytest.mark.parametrize("units", SYSTEMS, ids=lambda u: u.name)
def test_the_masonry_check_does_not_depend_on_the_unit_system(units: UnitSystem) -> None:
    settings = SimplifiedCheckSettings(coefficient=0.3)
    reference = simplified_check(_house(Scale.to(SI)), settings, SI)
    other = simplified_check(_house(Scale.to(units)), settings, units)
    force = Scale.to(units).force
    assert _close(other.coefficient, reference.coefficient)
    assert _close(other.base_shear, reference.base_shear, force)
    assert _close(other.total_weight, reference.total_weight, force)
    for got, ref in zip(other.storeys, reference.storeys, strict=True):
        for wall, wall_ref in zip(got.walls, ref.walls, strict=True):
            assert wall.wall_id == wall_ref.wall_id
            assert _close(wall.demand / wall.capacity, wall_ref.demand / wall_ref.capacity)
            assert _close(wall.capacity, wall_ref.capacity, force), wall.name
    assert [c.status for c in other.conditions] == [c.status for c in reference.conditions]
