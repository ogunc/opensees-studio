"""A generated lattice tower solved by OpenSees: stable, in equilibrium, braced by its faces."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import (
    ConstantTimeSeries,
    NodalLoad,
    PlainLoadPattern,
    Project,
    StaticCase,
)
from opensees_studio.core.lattice_tower import (
    Bracing,
    LatticeTowerSpec,
    build_lattice_tower,
    uniform_panels,
)
from opensees_studio.core.sections import ElasticSection
from opensees_studio.core.warehouse import CASE_SYSTEM
from opensees_studio.services.opensees_runner import OpenSeesRunner

E, G = 200e9, 77e9
LATERAL, VERTICAL = 10e3, 20e3


def _section(sid: int, name: str, area: float, inertia: float) -> ElasticSection:
    return ElasticSection(
        id=sid, name=name, E=E, G=G, A=area, Iz=inertia, Iy=inertia, J=2 * inertia
    )


def _solve(legs: int, bracing: Bracing, *, fixed: bool = False):  # type: ignore[no-untyped-def]
    spec = LatticeTowerSpec(
        legs=legs,
        base_width=4.0,
        top_width=1.5,
        taper_height=20.0,
        panels=uniform_panels(30.0, 6, bracing),
        fixed_base=fixed,
    )
    tower = build_lattice_tower(spec, {"legs": 1, "diagonals": 2, "horizontals": 3})
    top = tower.leg_nodes[-1]
    loads = [
        NodalLoad(node_id=n, forces=(LATERAL / legs, 0.0, -VERTICAL / legs, 0.0, 0.0, 0.0))
        for n in top
    ]
    project = Project(
        sections=[
            _section(1, "leg", 2.0e-3, 2.0e-6),
            _section(2, "diagonal", 0.8e-3, 0.4e-6),
            _section(3, "horizontal", 0.8e-3, 0.4e-6),
        ],
        nodes=tower.nodes,
        elements=tower.elements,
        time_series=[ConstantTimeSeries(id=1, name="c")],
        load_patterns=[PlainLoadPattern(id=1, name="top", time_series_id=1, nodal_loads=loads)],
        analyses=[StaticCase(id=1, name="top", pattern_ids=[1], system=CASE_SYSTEM)],
    )
    project.validate_references()
    return tower, OpenSeesRunner(project).run(project.analyses[0])


@pytest.mark.parametrize("legs", [3, 4])
@pytest.mark.parametrize("bracing", list(Bracing))
def test_the_tower_carries_a_load_at_its_top(legs: int, bracing: Bracing) -> None:
    tower, results = _solve(legs, bracing)
    reactions = np.sum(
        [np.asarray(results.node_reaction[n]).reshape(-1, 6)[-1] for n in tower.base_node_ids],
        axis=0,
    )
    assert reactions[:3] == pytest.approx([-LATERAL, 0.0, VERTICAL], abs=1e-6 * VERTICAL)
    top = np.asarray(results.node_disp[tower.leg_nodes[-1][0]]).reshape(-1, 6)[-1]
    # A braced tower: the top moves centimetres, not metres (a mechanism would not solve,
    # or swing far further).
    assert 0.0 < top[0] < 0.2


def test_the_braces_carry_the_shear_not_the_bending_of_the_legs() -> None:
    """With pinned or fixed bases a braced tower is a truss: the base moments are small."""
    tower, results = _solve(4, Bracing.X, fixed=True)
    moments = [
        np.abs(np.asarray(results.node_reaction[n]).reshape(-1, 6)[-1][3:]).max()
        for n in tower.base_node_ids
    ]
    overturning = LATERAL * 30.0
    assert max(moments) < 0.01 * overturning
