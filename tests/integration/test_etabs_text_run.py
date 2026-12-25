"""The hand-written ETABS text fixture solved by OpenSees: reactions balance loads."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

pytest.importorskip("openseespy")

from opensees_studio.services.etabs_text import import_e2k
from opensees_studio.services.opensees_runner import OpenSeesRunner
from tests.e2k_text import MAT_ON_SPRINGS, WALLS_FLOORS, write_e2k, write_two_storey


def _base_reaction(case_name: str, component: int) -> float:
    with tempfile.TemporaryDirectory() as directory:
        project = import_e2k(write_two_storey(Path(directory))).project
    case = next(c for c in project.analyses if c.name == case_name)
    reactions = OpenSeesRunner(project).run(case).node_reaction
    base = [n.id for n in project.nodes if n.coords[2] == 0.0]
    return sum(reactions[node_id][-1][component] for node_id in base)


def test_dead_reactions_carry_the_point_and_uniform_loads() -> None:
    # 5 kip at a joint plus 0.1 kip/in along the 300 in beam B1.
    assert _base_reaction("Dead", 2) == pytest.approx(5 + 0.1 * 300, rel=1e-9)


def test_live_reactions_carry_the_trapezoid_and_point_loads() -> None:
    # 0.05 → 0.15 kip/in along the 240 in beam B2, 12 kip, and 0.0003 ksi on the 300 x 240 floor.
    assert _base_reaction("Live", 2) == pytest.approx(0.1 * 240 + 12 + 0.0003 * 300 * 240, rel=1e-9)


def test_lateral_reactions_balance_the_storey_forces() -> None:
    assert _base_reaction("EQX", 0) == pytest.approx(-30.0, rel=1e-9)


def _import(name: str, text: str):  # type: ignore[no-untyped-def]
    with tempfile.TemporaryDirectory() as directory:
        return import_e2k(write_e2k(Path(directory), name, text)).project


def _reactions(case_name: str) -> list[float]:
    project = _import("walls_floors", WALLS_FLOORS)
    case = next(c for c in project.analyses if c.name == case_name)
    reactions = OpenSeesRunner(project).run(case).node_reaction
    base = [n.id for n in project.nodes if n.coords[2] == 0.0]
    return [sum(reactions[node_id][-1][k] for node_id in base) for k in range(3)]


def test_the_floor_load_reaches_the_supports_through_the_beams() -> None:
    # 0.0004 ksi on 480 x 240 in, on two storeys.
    assert _reactions("Live")[2] == pytest.approx(0.0004 * 480 * 240 * 2, rel=1e-9)


def test_the_dead_case_carries_the_frames_walls_and_slabs() -> None:
    from opensees_studio.core.mass_source import self_weight_per_node

    project = _import("walls_floors", WALLS_FLOORS)
    members = sum(self_weight_per_node(project).values())
    slabs = 6 * 8.68e-5 * 480 * 240 * 2
    assert _reactions("Dead")[2] == pytest.approx(members + slabs, rel=1e-9)


def test_the_wind_on_the_meshed_wall_is_its_pressure_times_its_area() -> None:
    assert _reactions("Wind")[0] == pytest.approx(-0.0002 * 240 * 312, rel=1e-9)


def test_the_modal_and_spectrum_cases_run() -> None:
    project = _import("walls_floors", WALLS_FLOORS)
    runner = OpenSeesRunner(project)
    modal = runner.run(next(c for c in project.analyses if c.name == "Modal"))
    assert len(modal.periods) == 6 and all(t > 0 for t in modal.periods)
    spectrum = runner.run(next(c for c in project.analyses if c.name == "SpecX"))
    base = [n.id for n in project.nodes if n.coords[2] == 0.0]
    assert sum(abs(spectrum.node_reaction[n][0]) for n in base) > 0


def test_a_mat_on_soil_springs_carries_the_building() -> None:
    import numpy as np

    from opensees_studio.core.duplicates import default_tolerance
    from opensees_studio.core.mass_source import self_weight_per_node
    from opensees_studio.core.mesh import pre_run_auto_mesh
    from opensees_studio.core.support_springs import springs_follow_pieces

    project = _import("mat_on_springs", MAT_ON_SPRINGS)
    plan = pre_run_auto_mesh(project)
    removed = set(plan.removed_element_ids)
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    corners = {
        e.id: np.array([coords[n] for n in e.nodes])
        for e in project.elements
        if e.id in removed and len(e.nodes) == 4
    }
    project.nodes.extend(plan.new_nodes)
    project.elements[:] = [e for e in project.elements if e.id not in removed]
    project.elements.extend(plan.new_elements)
    springs_follow_pieces(
        project,
        {k: v for k, v in plan.replacements.items() if k in removed},
        corners,
        default_tolerance(project),
    )
    # Nothing but the springs holds the model up (the mat's corners hold X and Y).
    assert not any(n.restraint[2] for n in project.nodes)
    case = project.analyses[0]
    results = OpenSeesRunner(project).run(case)
    total = sum(results.node_reaction[n][-1][2] for n in results.node_reaction)
    # The weight of the mat (6 x 6 x 0.4 m), beams and columns at 24 kN/m³, and
    # 10 kN/m on the four 4 m beams; a file in kN and m opens in kN and m.
    weight = sum(self_weight_per_node(project).values())
    assert weight == pytest.approx(24.0 * (6 * 6 * 0.4 + 4 * 4 * 0.12 + 4 * 3 * 0.09), rel=1e-9)
    assert total == pytest.approx(weight + 4 * 4 * 10.0, rel=1e-6)
    # The columns stand on the mat: their bases sink, and no joint moves far.
    sink = max(abs(results.node_disp[n][-1][2]) for n in results.node_disp)
    assert 0.0 < sink < 0.01
