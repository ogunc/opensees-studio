"""Roof stiffeners and each kind of wall bracing, solved by OpenSees under the wind."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core.default_materials import default_materials
from opensees_studio.core.defaults import ensure_dead_load_case
from opensees_studio.core.project import Project, ProjectMeta
from opensees_studio.core.warehouse import (
    WarehouseLoads,
    WarehouseSpec,
    WarehouseWind,
    plan_warehouse,
    pressure_from_kpa,
)
from opensees_studio.services.opensees_runner import OpenSeesRunner

CASES = ("LIVE", "WIND +X", "WIND +Y")
TRUSS_DOUBLE_X = {
    "roof_stiffeners": "truss",
    "stiffener_depth": 0.8,
    "wall_bracing_type": "double_x",
}


def _building(fields: dict) -> Project:  # type: ignore[type-arg]
    project = Project(ndm=3, ndf=6, meta=ProjectMeta(name="stiffened"))
    units = project.meta.units
    project.materials.extend(default_materials(project.next_material_id(), units))
    ensure_dead_load_case(project)
    spec = WarehouseSpec(
        span=12.0, eave_height=5.0, frame_spacing=6.0, n_frames=4, slope=0.10, **fields
    )
    loads = WarehouseLoads(
        code="rnc07",
        roof_dead=0.0,
        roof_live=pressure_from_kpa(0.5, units),
        midspan_point=0.0,
        wind=WarehouseWind(),
    )
    plan_warehouse(project, spec, loads=loads).apply(project)
    return project


def _drifts(project: Project) -> dict[str, float]:
    runner = OpenSeesRunner(project)
    drifts = {}
    for case in project.analyses:
        if case.name in CASES:
            results = runner.run(case)
            disp = np.array([np.asarray(d).reshape(-1, 6)[-1] for d in results.node_disp.values()])
            drifts[case.name] = float(np.abs(disp[:, :3]).max())
    return drifts


@pytest.mark.parametrize(
    "fields",
    [
        {"roof_stiffeners": "beam", "stiffener_lines": 1},
        TRUSS_DOUBLE_X,
        {"wall_bracing_type": "double_x", "girt_spacing": 1.5},
        {"wall_bracing_type": "moment_frame"},
    ],
    ids=["beam", "truss-double-x", "double-x-on-girt", "moment-frame"],
)
def test_the_building_stands_along_and_across(fields: dict) -> None:  # type: ignore[type-arg]
    project = _building(fields)
    runner = OpenSeesRunner(project)
    for case in project.analyses:
        if case.name not in CASES:
            continue
        results = runner.run(case)
        disp = np.array([np.asarray(d).reshape(-1, 6)[-1] for d in results.node_disp.values()])
        assert np.all(np.isfinite(disp)), case.name
        assert np.abs(disp[:, :3]).max() < 0.2, case.name  # a building, not a mechanism
        if case.name == "LIVE":
            reaction = sum(
                np.asarray(r).reshape(-1, 6)[-1][2] for r in results.node_reaction.values()
            )
            assert float(reaction) == pytest.approx(0.5e3 * 12.0 * 18.0, rel=1e-9)


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_the_stiffening_truss_does_not_hang_on_round_off(seed: int) -> None:
    # The bottom chord of the stiffening truss once swung freely across the
    # building (its verticals were pinned at both ends): the stiffness matrix had
    # a zero eigenvalue and the drift was whatever the solver's round-off made of
    # it (0.13 on Windows, 0.45 on macOS, 4.9 after a 1e-9 nudge). A properly
    # restrained structure answers the same to a 1e-9 change of its data.
    nominal = _drifts(_building(TRUSS_DOUBLE_X))
    project = _building(TRUSS_DOUBLE_X)
    rng = np.random.default_rng(seed)

    def nudge(value: float) -> float:
        return float(value * (1.0 + 1e-9 * rng.uniform(-1.0, 1.0)))

    project.nodes = [
        n.model_copy(update={"coords": tuple(nudge(c) for c in n.coords)}) for n in project.nodes
    ]
    for pattern in project.load_patterns:
        pattern.element_loads = [
            load.model_copy(update={k: nudge(getattr(load, k)) for k in ("wx", "wy", "wz")})
            for load in pattern.element_loads
        ]
    nudged = _drifts(project)
    assert set(nudged) == set(CASES)
    for name in CASES:
        assert nudged[name] == pytest.approx(nominal[name], rel=0.01), name
        assert nominal[name] < 0.05, name
