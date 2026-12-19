"""The hand-written ETABS text fixture solved by OpenSees: reactions balance loads."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

pytest.importorskip("openseespy")

from opensees_studio.services.etabs_text import import_e2k
from opensees_studio.services.opensees_runner import OpenSeesRunner
from tests.e2k_text import write_two_storey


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
    # 0.05 → 0.15 kip/in along the 240 in beam B2, plus 12 kip; the floor load is not imported.
    assert _base_reaction("Live", 2) == pytest.approx(0.1 * 240 + 12, rel=1e-9)


def test_lateral_reactions_balance_the_storey_forces() -> None:
    assert _base_reaction("EQX", 0) == pytest.approx(-30.0, rel=1e-9)
