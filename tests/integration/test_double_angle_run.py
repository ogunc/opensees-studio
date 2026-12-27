"""Double angles through the steel frame check, over real OpenSees results."""

from __future__ import annotations

import pytest

pytest.importorskip("openseespy")

from opensees_studio.core.design.aisc360 import Steel
from opensees_studio.core.design.double_angle import analysis_section, double_angle_shape
from opensees_studio.core.design.double_angle_model import DoubleAngle
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.project import Project
from opensees_studio.services.steel_design import steel_frame_check
from tests.integration.test_steel_design_run import (
    KIP_IN,
    SPAN,
    W_DEAD,
    W_LIVE,
    E,
    G,
    _beam,
    _results,
)

PAIR = DoubleAngle(name="2L4X4X3/8", angle="L4X4X3_8", gap=0.75, connector_spacing=24.0)


def _double_angle_beam(ndm: int) -> tuple[Project, DesignSettings]:
    project = _beam(ndm)
    section = analysis_section(
        PAIR, KIP_IN, section_id=1, elastic_modulus=E, shear_modulus=G, ndm=ndm
    )
    return project.model_copy(update={"sections": [section]}), DesignSettings(double_angles=[PAIR])


@pytest.mark.parametrize("ndm", [2, 3])
def test_a_double_angle_beam_bends_in_its_plane_of_symmetry(ndm: int) -> None:
    project, settings = _double_angle_beam(ndm)
    shape = double_angle_shape(PAIR, KIP_IN)
    assert shape.Iy > shape.Ix  # the gap makes the axis of symmetry the stiffer one
    report = steel_frame_check(project, _results(project), settings)
    middle = next(m for m in report.members if m.element_id == 2)
    assert middle.shape == "2L4X4X3/8"
    w = 1.2 * W_DEAD + 1.6 * W_LIVE
    capacity = shape.flexure_major(Steel(50.0, E, G), "LRFD", unbraced=SPAN).available
    assert middle.ratios["Major flexure"] == pytest.approx(w * SPAN**2 / 8 / capacity, rel=1e-6)
    assert middle.ratios["Minor flexure"] == pytest.approx(0.0, abs=1e-9)
