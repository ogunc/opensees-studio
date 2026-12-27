"""Design → EBF Links: links from the selection, their overrides, settings, check."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from opensees_studio.core import (
    ElasticBeamColumn,
    Node,
    Project,
    ProjectMeta,
    StaticCase,
    UnitSystem,
)
from opensees_studio.core.aisc import get_shape, shape_to_elastic_section
from opensees_studio.core.design.ebf_model import EbfLink, EbfSettings
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.views.dialogs.ebf_links import EbfLinksDialog


def _project() -> Project:
    section = shape_to_elastic_section(
        get_shape("W10X68"),
        elastic_modulus=29_000.0,
        section_id=1,
        name="W10X68",
        units=UnitSystem.US_IN_KIP,
        ndm=2,
    )
    return Project(
        meta=ProjectMeta(units=UnitSystem.US_IN_KIP),
        ndm=2,
        ndf=3,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 144.0)),
            Node(id=2, coords=(156.0, 0.0, 144.0)),
            Node(id=3, coords=(204.0, 0.0, 144.0)),
        ],
        sections=[section],
        elements=[
            ElasticBeamColumn(id=1, nodes=(1, 2), section_id=1),
            ElasticBeamColumn(id=2, nodes=(2, 3), section_id=1),
        ],
        analyses=[StaticCase(id=1, name="EQ", pattern_ids=[1])],
    )


@pytest.mark.gui
def test_selected_elements_become_links(qtbot) -> None:  # type: ignore[no-untyped-def]
    project = _project()
    project.design = DesignSettings(ebf=EbfSettings(links=[EbfLink(element_id=2, bay=360.0)]))
    dialog = EbfLinksDialog(project, {}, {1, 2})
    qtbot.addWidget(dialog)
    dialog._on_add_selected()
    dialog._on_add_selected()  # a link is listed once
    settings = dialog.settings()
    assert settings.ebf is not None
    assert [k.element_id for k in settings.ebf.links] == [2, 1]
    assert settings.ebf.links[0].bay == 360.0
    assert settings.ebf.links[1] == EbfLink(element_id=1)


@pytest.mark.gui
def test_without_results_the_link_is_shown_but_not_checked(qtbot) -> None:  # type: ignore[no-untyped-def]
    project = _project()
    project.design = DesignSettings(ebf=EbfSettings(links=[EbfLink(element_id=2)]))
    dialog = EbfLinksDialog(project, {})
    qtbot.addWidget(dialog)
    report = dialog.report()
    assert report is not None and len(report.rows) == 1
    assert dialog.table.rowCount() == 1
    assert report.rows[0].status == "not checked"
    assert report.rows[0].shape == "W10X68"


@pytest.mark.gui
def test_an_empty_dialog_leaves_no_ebf_settings(qtbot) -> None:  # type: ignore[no-untyped-def]
    dialog = EbfLinksDialog(_project(), {})
    qtbot.addWidget(dialog)
    assert dialog.settings().ebf is None
