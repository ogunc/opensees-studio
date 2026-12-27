"""AISC 341-22 F4: buckling-restrained braces (Design → BRB Braces).

Pinned to SEAOC 2012 IBC SSDM Vol. 4, Example 3: adjusted strengths on p. 86
and 88, core strain and deformation in Tables 3-13 and 3-14 (p. 93).
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from opensees_studio.core import (
    ElasticUniaxial,
    LinearTimeSeries,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    StaticCase,
    TrussElement,
)
from opensees_studio.core.design.brbf import (
    adjusted_strengths,
    available_strength,
    core_deformation,
    yield_strength,
)
from opensees_studio.core.design.brbf_model import BrbBrace, BrbfSettings
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.services.brbf_check import brbf_check
from opensees_studio.services.results import StaticResults

FT = 12.0
#: First storey brace of line 4: 15 ft run, 12 ft high, Lysc = 0.7 Lwp (p. 92).
LWP = math.hypot(15.0 * FT, 12.0 * FT)


def test_strengths_of_the_first_storey_brace() -> None:
    pysc = yield_strength(5.0, 38.0)
    assert available_strength(pysc) == pytest.approx(171.0)  # > Pu = 167 (p. 84)
    assert available_strength(pysc, "ASD") == pytest.approx(190.0 / 1.67)
    tension, compression = adjusted_strengths(5.0, 46.0, 1.54, 1.04)
    assert tension == pytest.approx(354.2, abs=0.05)  # p. 86
    assert compression == pytest.approx(368.37, abs=0.05)


def test_beta_below_one_is_refused() -> None:
    with pytest.raises(ValueError):
        adjusted_strengths(5.0, 46.0, 1.54, 0.95)


def test_core_strain_of_tables_3_13_and_3_14() -> None:
    # 1st storey: Pbrace 159.2 kips, Asc 5, Keff 1.43, 2 Cd δxe = 2.35 in.
    delta_b = 159.2 * LWP / (1.43 * 29_000.0 * 5.0)
    assert delta_b == pytest.approx(0.177, abs=0.001)
    d = core_deformation(delta_b, 0.235, 144.0, 0.7 * LWP, cd=5.0)
    assert d.drift_ratio == pytest.approx(0.016, abs=0.0005)  # 2.35 in / 144 in
    assert d.scale == pytest.approx(1.23, abs=0.01)
    assert d.two_delta_bm == pytest.approx(2.17, abs=0.01)
    # The manual prints 1.3 % (1.1 % x 1.23).
    assert d.strain == pytest.approx(0.0135, abs=0.0002)
    # 4th storey: the drift is 2 %, nothing to scale.
    d4 = core_deformation(0.172, 0.284, 144.0, 0.7 * LWP, cd=5.0)
    assert d4.scale == pytest.approx(1.0, abs=0.03)
    assert d4.two_delta_bm == pytest.approx(1.75, abs=0.01)  # 1.72 x 1.01


def _one_brace(u: float, w: float, force: float) -> tuple[Project, dict[int, StaticResults]]:
    project = Project(
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=(True,) * 3 + (False,) * 3),
            Node(id=2, coords=(15.0 * FT, 0.0, 12.0 * FT)),
        ],
        materials=[ElasticUniaxial(id=1, E=29_000.0)],
        elements=[TrussElement(id=1, nodes=(1, 2), area=1.43 * 5.0, material_id=1)],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=2, forces=(1.0, 0.0, 0.0, 0.0, 0.0, 0.0))],
            )
        ],
        analyses=[StaticCase(id=1, name="EQ X", pattern_ids=[1])],
    )
    results = StaticResults(
        case_id=1,
        case_name="EQ X",
        n_steps=1,
        node_disp={1: np.zeros((1, 6)), 2: np.array([[u, 0.0, w, 0.0, 0.0, 0.0]])},
        element_forces={1: np.array([[-force, 0.0, 0.0, force, 0.0, 0.0]])},
    )
    return project, {1: results}


def test_the_check_reads_deformation_and_drift_from_the_joints() -> None:
    # A rigid-body free brace: the top moves 0.23 in sideways and the brace
    # stretches by its projection, 0.23 cos θ.
    project, results = _one_brace(0.23, 0.0, 160.0)
    brace = BrbBrace(
        element_id=1, asc=5.0, fysc=38.0, fysc_max=46.0, keff=1.43, omega=1.54, beta=1.04
    )
    settings = DesignSettings(
        brbf=BrbfSettings(braces=[brace.model_copy(update={"tested_strain": 0.013})])
    )
    report = brbf_check(project, results, settings)
    (row,) = report.rows
    assert row.pu == pytest.approx(160.0)
    assert row.strength == pytest.approx(171.0)
    assert row.tension == pytest.approx(354.2, abs=0.05)
    d = row.deformation
    assert d is not None
    assert d.delta_b == pytest.approx(0.23 * 15.0 / math.hypot(15.0, 12.0))
    assert d.drift_ratio == pytest.approx(10.0 * 0.23 / 144.0)
    assert row.drift_case == "EQ X"
    # 1.11 % scaled to 2 % drift (x 1.25): above the 1.3 % of the tests.
    assert d.strain == pytest.approx(0.0139, abs=0.0001)
    assert row.status == "NG"
    assert "F4.2b" in row.notes[-1]
    assert "1 not satisfied" in report.summary()


def test_without_tested_strain_only_the_strength_decides() -> None:
    project, results = _one_brace(0.23, 0.0, 160.0)
    brace = BrbBrace(element_id=1, asc=5.0, fysc=38.0, omega=1.54, beta=1.4)
    report = brbf_check(project, results, DesignSettings(ry=1.2, brbf=BrbfSettings(braces=[brace])))
    (row,) = report.rows
    assert row.status == "OK"
    assert row.tension == pytest.approx(1.54 * 1.2 * 38.0 * 5.0)
    assert any("F4.4c" in note for note in row.notes)


def test_a_project_without_braces_saves_without_the_field() -> None:
    assert "brbf" not in DesignSettings().model_dump(exclude_unset=True)
    brbf = BrbfSettings(braces=[BrbBrace(element_id=3, asc=2.0, fysc=38.0, omega=1.5, beta=1.1)])
    dumped = DesignSettings(brbf=brbf).model_dump(mode="json")
    assert DesignSettings.model_validate(dumped).brbf == brbf
