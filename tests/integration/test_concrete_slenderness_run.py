"""Slender columns in a solved frame: the sway of the storey and the bow of the column.

A one-bay portal, 6 m high, pushed sideways. The sway magnifier 1 / (1 - Q) is compared
with the P-Delta solution of the same frame, and the bars designed for the magnified
moments pass the check.
"""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("openseespy")

from opensees_studio.core import (
    ElasticBeamColumn,
    LinearTimeSeries,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    StaticCase,
)
from opensees_studio.core.combinations import LoadCombination
from opensees_studio.core.design.settings import ConcreteDesign, DesignLoadSet, DesignSettings
from opensees_studio.core.sections.concrete import ConcreteSectionSpec, build_concrete_section
from opensees_studio.services.concrete_design import (
    column_slenderness,
    concrete_frame_check,
    load_set_demands,
)
from opensees_studio.services.concrete_reinforcement import apply_design, design_reinforcement
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.report import build_report
from opensees_studio.services.report_i18n import translate_html

HEIGHT, SPAN = 6.0, 6.0


def _portal(p: float, h: float, *, split: bool = False, width: float = 0.4) -> tuple[Project, dict]:  # type: ignore[type-arg]
    column = build_concrete_section(
        ConcreteSectionSpec(h=width, b=width, name="C"), material_id=1, section_id=1, elastic=True
    )
    beam = build_concrete_section(
        ConcreteSectionSpec(h=0.6, b=0.4, role="beam", name="B"),
        material_id=4,
        section_id=3,
        elastic=True,
    )
    held = (True,) * 6
    nodes = [
        Node(id=1, coords=(0.0, 0.0, 0.0), restraint=held),
        Node(id=2, coords=(0.0, 0.0, HEIGHT)),
        Node(id=3, coords=(SPAN, 0.0, HEIGHT)),
        Node(id=4, coords=(SPAN, 0.0, 0.0), restraint=held),
    ]
    columns = [(1, 1, 2), (2, 4, 3)]
    if split:
        nodes.append(Node(id=5, coords=(0.0, 0.0, HEIGHT / 2)))
        columns = [(1, 1, 5), (4, 5, 2), (2, 4, 3)]
    loads = [
        [NodalLoad(node_id=n, forces=(0.0, 0.0, -p, 0.0, 0.0, 0.0)) for n in (2, 3)],
        [NodalLoad(node_id=2, forces=(h, 0.0, 0.0, 0.0, 0.0, 0.0))],
    ]
    project = Project(
        ndm=3,
        ndf=6,
        nodes=nodes,
        materials=[*column.materials, *beam.materials],
        sections=[column.fiber, column.elastic, beam.fiber, beam.elastic],
        elements=[
            *(ElasticBeamColumn(id=e, nodes=(i, j), section_id=2) for e, i, j in columns),
            ElasticBeamColumn(id=3, nodes=(2, 3), section_id=4, local_axis_angle=90.0),
        ],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(id=k + 1, time_series_id=1, nodal_loads=rows)
            for k, rows in enumerate(loads)
        ],
        analyses=[
            StaticCase(id=1, name="D", pattern_ids=[1]),
            StaticCase(id=2, name="E", pattern_ids=[2]),
            StaticCase(
                id=3, name="D+E second order", pattern_ids=[1, 2], p_delta=True,
                algorithm="Newton", n_steps=1,
            ),
        ],
        combinations=[
            LoadCombination.model_validate(
                {
                    "id": 1,
                    "name": "D+E",
                    "terms": [
                        {"source": "case", "ref_id": 1, "factor": 1.0},
                        {"source": "case", "ref_id": 2, "factor": 1.0},
                    ],
                }
            )
        ],
    )  # fmt: skip
    return project, {c.id: OpenSeesRunner(project).run(c) for c in project.analyses}


def _settings(source: str, ref_id: int, **concrete: object) -> DesignSettings:
    return DesignSettings(
        load_sets=[DesignLoadSet(source=source, ref_id=ref_id)],
        concrete=ConcreteDesign.model_validate(concrete),
    )


def _foot(project: Project, results: dict, settings: DesignSettings) -> tuple[float, float, object]:  # type: ignore[type-arg]
    demands = load_set_demands(project, results, settings)
    slender = column_slenderness(project, results, settings.concrete, demands)
    _label, alt = demands.alternatives[0]
    moments = [
        max(abs(found[c][k]) for c in ("M2", "M3") for k in (0, -1))
        for found in (demands.first_order(alt, 1), demands.values(alt, 1))
    ]
    return moments[0], moments[1], slender


def test_the_sway_magnifier_agrees_with_p_delta() -> None:
    project, results = _portal(1200e3, 60e3)
    first, magnified, slender = _foot(project, results, _settings("combination", 1))
    storey = slender.sway.storeys[0]  # type: ignore[attr-defined]
    assert storey.force[1][2] == pytest.approx(2400e3)  # ΣPu of the two columns
    assert storey.force[2][0] == pytest.approx(60e3)  # Vus
    second, untouched, _ = _foot(project, results, _settings("case", 3))
    assert magnified / first > 1.05
    assert magnified == pytest.approx(second, rel=0.03)
    assert untouched == second  # a P-Delta case already has it


def test_a_column_in_two_pieces_is_one_column() -> None:
    whole = _portal(1200e3, 60e3)
    pieces = _portal(1200e3, 60e3, split=True)
    settings = _settings("combination", 1)
    one, two = (_foot(*model, settings) for model in (whole, pieces))
    assert two[2].length(1) == pytest.approx(one[2].length(1))  # type: ignore[attr-defined]
    assert two[2].length(4) == pytest.approx(HEIGHT - 0.6)  # type: ignore[attr-defined]
    ratios = [
        next(m for m in concrete_frame_check(*model, settings).members if m.element_id == 1).ratio
        for model in (whole, pieces)
    ]
    assert ratios[1] == pytest.approx(ratios[0], rel=0.02)


def test_an_axis_without_moment_is_magnified_with_cm_1() -> None:
    """6.6.4.5.4: the portal gives the columns no moment across its plane, only the least one,
    whose Cm is 1. Under 1200 kN the second-order moment passes 1.4 times it (6.2.5.3)."""
    project, results = _portal(1200e3, 60e3)
    check = concrete_frame_check(project, results, _settings("combination", 1))
    column = next(m for m in check.members if m.element_id == 1)
    pu = column.ratios["Slenderness M3: critical load"]
    delta = 1.0 / (1.0 - pu)
    assert column.ratios["Slenderness M3: second-order moment"] == pytest.approx(delta / 1.4)
    assert delta > 1.4 and column.status == "NG"


def test_the_designed_columns_pass_the_check_and_neglecting_needs_less() -> None:
    project, results = _portal(900e3, 60e3)
    settings = _settings("combination", 1)
    report = design_reinforcement(project, results, settings)
    assert all(r.status == "OK" for r in report.rows), [r.notes for r in report.rows]
    designed = apply_design(settings, report)
    check = concrete_frame_check(project, results, designed)
    column = next(m for m in check.members if m.element_id == 1)
    assert all(m.status == "OK" for m in check.members), [m.ratios for m in check.members]
    assert "Storey sway X" in column.ratios
    assert any("moment magnification" in n for n in check.notes)
    page = build_report(project.model_copy(update={"design": designed}), results)
    assert "Columnas esbeltas por magnificación" in translate_html(page, "es")
    plain = designed.model_copy(
        update={"concrete": designed.concrete.model_copy(update={"slenderness": "neglected"})}
    )
    stocky = next(
        m for m in concrete_frame_check(project, results, plain).members if m.element_id == 1
    )
    # The minimum steel (10.6.1.1) governs both: what the slenderness adds is in the bending.
    assert stocky.ratios["Biaxial bending"] < column.ratios["Biaxial bending"]


def test_an_unstable_column_is_not_designed() -> None:
    project, results = _portal(900e3, 5e3, width=0.25)
    settings = _settings("combination", 1)
    row = next(
        r for r in design_reinforcement(project, results, settings).rows if r.element_id == 1
    )
    assert row.status == "NG" and any("too slender" in n for n in row.notes)
    check = concrete_frame_check(project, results, settings)
    member = next(m for m in check.members if m.element_id == 1)
    assert member.status == "NG" and np.isfinite(member.ratio)
