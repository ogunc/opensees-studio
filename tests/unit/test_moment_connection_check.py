"""Design → Moment Connections over a portal: forces from AISC 358-22 2.4 and the checks."""

from __future__ import annotations

import pytest

from opensees_studio.core import ElasticBeamColumn, Node, Project, ProjectMeta, UnitSystem
from opensees_studio.core.aisc import get_shape, shape_to_elastic_section
from opensees_studio.core.design import end_plate as ep
from opensees_studio.core.design.moment_connections import EndPlateConnection, WufWConnection
from opensees_studio.services.moment_connection_check import (
    DETAIL_HEADERS,
    detail_rows,
    moment_connection_results,
    summary_rows,
)

KIP_IN = UnitSystem.US_IN_KIP
SPAN = 300.0


def _section(sid: int, name: str):  # type: ignore[no-untyped-def]
    section = shape_to_elastic_section(
        get_shape(name), elastic_modulus=29000.0, shear_modulus=11200.0, units=KIP_IN, ndm=2
    )
    return section.model_copy(update={"id": sid, "name": name, "material_id": None})


def _portal(*connections: EndPlateConnection | WufWConnection) -> Project:
    return Project(
        meta=ProjectMeta(units=KIP_IN),
        ndm=2,
        ndf=3,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0)),
            Node(id=2, coords=(SPAN, 0.0, 0.0)),
            Node(id=3, coords=(0.0, 0.0, 150.0)),
            Node(id=4, coords=(SPAN, 0.0, 150.0)),
        ],
        sections=[_section(1, "W14X109"), _section(2, "W21X55")],
        elements=[
            ElasticBeamColumn(id=1, nodes=(1, 3), section_id=1),
            ElasticBeamColumn(id=2, nodes=(2, 4), section_id=1),
            ElasticBeamColumn(id=3, nodes=(3, 4), section_id=2),
        ],
        moment_connections=list(connections),
    )


def test_an_end_plate_on_a_portal() -> None:
    connection = EndPlateConnection(
        id=1,
        beam_element_id=3,
        column_element_id=1,
        kind="4E",
        bp=9.0,
        tp=1.25,
        g=5.5,
        pfi=2.0,
        pfo=2.0,
        de=1.625,
        db=1.25,
    )
    project = _portal(connection)
    (result,) = moment_connection_results(project, {})
    mpr = 1.15 * 1.1 * 50.0 * 126.0  # Cpr (50 + 65) / 100, Ry 1.1 of A992
    assert result.mpr == pytest.approx(mpr)
    assert result.sh == pytest.approx(10.4)
    lh = SPAN - 14.3 - 2 * 10.4  # half a W14 at each end
    assert result.vh == pytest.approx(2 * mpr / lh)
    assert result.mf == pytest.approx(mpr + result.vh * 10.4)
    assert result.label == "EP1" and result.kind == "4E"
    assert any("Vgravity is taken as zero" in note for note in result.notes)
    # The joint is at the top of the column: Ct = 0.5 in the web yielding.
    web = next(c for c in result.checks if c.name == "Column web local yielding Ffu")
    k = 0.86 + 1.2 * 0.525
    assert web.capacity == pytest.approx((6 * 0.5 * k + 0.522 + 2 * 1.25) * 50.0 * 0.525)
    assert result.status == "NG"  # the unstiffened W14X109 flange of DG4 Example A
    assert summary_rows([result])[0][0] == "EP1"
    assert len(detail_rows(result)[0]) == len(DETAIL_HEADERS)


def test_continuity_plates_make_the_column_flange_pass() -> None:
    connection = EndPlateConnection(
        id=1,
        beam_element_id=3,
        column_element_id=1,
        kind="4E",
        bp=9.0,
        tp=1.25,
        g=5.5,
        pfi=2.0,
        pfo=2.0,
        de=1.625,
        db=1.25,
        tcp=0.5,
    )
    (result,) = moment_connection_results(_portal(connection), {})
    flange = next(
        c for c in result.checks if c.name.startswith("Column flange tcf,req (stiffened)")
    )
    assert flange.ratio < 1.0


def test_a_wuf_w_connection() -> None:
    connection = WufWConnection(id=2, name="Roof", beam_element_id=3, column_element_id=2)
    (result,) = moment_connection_results(_portal(connection), {})
    assert result.mpr == pytest.approx(1.4 * 1.1 * 50.0 * 126.0)
    assert result.sh == 0.0 and result.mf == result.mpr
    limits = {c.name: c for c in result.limits}
    assert limits["Beam W36 maximum"].demand == 21.0
    assert limits["Beam weight ≤ 150 lb/ft"].demand == 55.0
    assert result.label == "Roof" and result.kind == "WUF-W"


def test_a_missing_shape_is_reported() -> None:
    connection = WufWConnection(id=2, beam_element_id=3, column_element_id=2)
    project = _portal(connection)
    project.sections[1] = project.sections[1].model_copy(update={"name": "Beam"})
    (result,) = moment_connection_results(project, {})
    assert result.status == "Not checked"
    assert "AISC I-shapes" in result.notes[0]


def test_the_project_saves_without_the_field_when_empty() -> None:
    assert "moment_connections" not in _portal().model_dump(mode="json")
    dumped = _portal(WufWConnection(id=1, beam_element_id=3, column_element_id=1)).model_dump(
        mode="json"
    )
    assert dumped["moment_connections"] == [
        {"type": "wuf_w", "id": 1, "beam_element_id": 3, "column_element_id": 1}
    ]
    assert Project.model_validate(dumped).moment_connections[0].type == "wuf_w"
    assert ep.PHI_N == 0.9


def test_the_report_lists_the_connections() -> None:
    from opensees_studio.services.report import build_report
    from opensees_studio.services.report_i18n import _phrase

    connection = WufWConnection(id=2, beam_element_id=3, column_element_id=2)
    html = build_report(_portal(connection), {})
    assert "Moment connections — AISC 358-22 end plates and WUF-W" in html
    assert "Column web crippling Ffu" in html
    assert _phrase("Column web crippling Ffu").startswith("Aplastamiento")
