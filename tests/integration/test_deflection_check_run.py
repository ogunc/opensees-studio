"""Member deflections against the design's limits, and the auto select that meets them.

A simply supported W18X50 under a uniform live load deflects 5 w L⁴ / 384 E I at
mid-span; a cantilever under a tip load H L³ / 3 E I, with its allowable doubled
(RNC-07 Arto. 7). The auto select must lift a beam that is strong enough but too
flexible to the lightest shape that also meets the limit.
"""

from __future__ import annotations

import pytest

pytest.importorskip("openseespy")

from opensees_studio.core import (
    ElasticBeamColumn,
    LinearTimeSeries,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    ProjectMeta,
    StaticCase,
    UnitSystem,
)
from opensees_studio.core.aisc import get_shape, shape_to_elastic_section
from opensees_studio.core.auto_select import apply_changes
from opensees_studio.core.design.settings import (
    AutoSelectList,
    DeflectionLimit,
    DesignSettings,
    SteelMemberDesign,
)
from opensees_studio.services.auto_select import propose
from opensees_studio.services.deflection_check import deflection_check
from opensees_studio.services.opensees_runner import OpenSeesRunner
from tests.integration.test_steel_design_run import SPAN, W_LIVE, E, _beam, _results

KIP_IN = UnitSystem.US_IN_KIP
CM_IN_INCHES = 1.0 / 2.54


@pytest.mark.parametrize("ndm", [2, 3])
def test_a_simple_beam_deflects_five_w_l4_over_384_ei(ndm: int) -> None:
    project = _beam(ndm)
    limit = DeflectionLimit(source="case", ref_id=2, divisor=240.0, extra=0.005)

    report = deflection_check(project, _results(project), DesignSettings(deflection_limits=[limit]))

    (member,) = report.members.values()
    assert member.element_ids == (1, 2, 3, 4) and not member.cantilever
    expected = 5 * W_LIVE * SPAN**4 / (384 * E * get_shape("W18X50").ix)
    allowable = SPAN / 240.0 + 0.5 * CM_IN_INCHES
    assert member.limits[0].allowable == pytest.approx(allowable)
    assert member.ratio() == pytest.approx(expected / allowable, rel=1e-6)


def test_a_cantilever_is_measured_from_its_support_with_twice_the_allowable() -> None:
    length, force = 144.0, 2.0
    section = shape_to_elastic_section(
        get_shape("W14X90"), elastic_modulus=E, shear_modulus=11200.0, units=KIP_IN, ndm=2
    )
    project = Project(
        meta=ProjectMeta(units=KIP_IN),
        ndm=2,
        ndf=3,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=(True,) * 6),
            Node(id=2, coords=(0.0, 0.0, length / 2)),
            Node(id=3, coords=(0.0, 0.0, length)),
        ],
        sections=[section],
        elements=[
            ElasticBeamColumn(id=1, nodes=(1, 2), section_id=1),
            ElasticBeamColumn(id=2, nodes=(2, 3), section_id=1),
        ],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=3, forces=(force, 0, 0, 0, 0, 0))],
            )
        ],
        analyses=[StaticCase(id=1, name="W", pattern_ids=[1])],
    )
    settings = DesignSettings(deflection_limits=[DeflectionLimit(source="case", ref_id=1)])

    (member,) = deflection_check(project, _results(project), settings).members.values()

    assert member.cantilever
    tip = force * length**3 / (3 * E * get_shape("W14X90").ix)
    assert member.limits[0].allowable == pytest.approx(2 * length / 240.0)
    assert member.ratio() == pytest.approx(tip / (2 * length / 240.0), rel=1e-6)


def test_the_auto_select_lifts_a_beam_that_is_strong_but_too_flexible() -> None:
    project = _beam(2)
    # Lightest first, and each stiffer than the one before.
    list_ = ["W14X22", "W16X26", "W18X35", "W21X44", "W24X55", "W24X62"]
    settings = DesignSettings(
        load_sets=[],
        auto_select_lists=[AutoSelectList(name="W", shapes=list_)],
        members=[SteelMemberDesign(element_id=k, auto_select="W") for k in range(1, 5)],
        deflection_limits=[DeflectionLimit(source="case", ref_id=2, divisor=2000.0)],
    )
    results = _results(project)
    (change,) = propose(project, results, settings).changes
    assert change.current_ratio < 1.0 < change.current_deflection
    assert change.proposed is not None and change.proposed_deflection <= 1.0

    # Solved again with the proposed shape, the estimate is the deflection itself.
    changed = apply_changes(project, [change])
    solved = {c.id: OpenSeesRunner(changed).run(c) for c in changed.analyses}
    (member,) = deflection_check(changed, solved, settings).members.values()
    assert member.ratio() == pytest.approx(change.proposed_deflection, rel=1e-6)
    # The shape just lighter than it fails the limit.
    lighter = list_[list_.index(change.proposed) - 1]
    assert get_shape(lighter).ix < get_shape(change.proposed).ix
    assert change.current_deflection * get_shape("W18X50").ix / get_shape(lighter).ix > 1.0
