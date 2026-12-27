"""Isolator types read from the bearings of the SEAOC Vol. 5 Example 1 models."""

from __future__ import annotations

from pathlib import Path

import pytest

from opensees_studio.core.design import asce7_isolation as iso
from opensees_studio.core.design.isolation_from_model import isolators_from_model
from opensees_studio.core.project import Project
from opensees_studio.services import load_project

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
W = 11_770.0


def test_lead_rubber_model_gives_table_1_1() -> None:
    """8 LRB (Qd 81.1 kips, K2 3.5 k/in, K1 82.2 k/in) and 24 NR at 3.9 k/in."""
    isolators, notes = isolators_from_model(load_project(EXAMPLES / "seaoc_v5_e1_lrb.osmodel"), W)
    assert notes == []
    by_count = {i.count: i for i in isolators}
    lrb, nr = by_count[8], by_count[24]
    assert (lrb.qd, lrb.k2) == (81.1, 3.5)
    assert lrb.dy == pytest.approx(81.1 / (82.2 - 3.5))
    assert (nr.qd, nr.k2, nr.dy) == (0.0, 3.9, 0.0)
    # the composite at 17 in: Keff 160 k/in (Table 1-1)
    k = iso.effective_stiffness(iso.loops(isolators, "nominal"), 17.0)
    assert k == pytest.approx(160.0, rel=0.005)


def test_friction_pendulum_model_shares_the_weight() -> None:
    project = load_project(EXAMPLES / "seaoc_v5_e1_fp.osmodel")
    isolators, notes = isolators_from_model(project, W)
    assert sum(i.count for i in isolators) == 32
    assert notes
    qd = sum(i.count * i.qd for i in isolators)
    k2 = sum(i.count * i.k2 for i in isolators)
    assert 0.03 < qd / W < 0.15
    assert k2 > 0.0


def test_a_model_without_bearings() -> None:
    isolators, notes = isolators_from_model(Project(), W)
    assert isolators == [] and notes
