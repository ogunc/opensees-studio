"""Design → Steel Joists: catalog, joists from the selection, settings, check."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from opensees_studio.core import (
    ElasticBeamColumn,
    Node,
    Project,
    ProjectMeta,
    UnitSystem,
)
from opensees_studio.core.aisc import get_shape, shape_to_elastic_section
from opensees_studio.core.design.joist_model import JoistCatalogEntry
from opensees_studio.views.dialogs.steel_joists import SteelJoistsDialog

ENTRY = JoistCatalogEntry(
    designation="10K1", method="LRFD", depth=10, weight=5, spans=[20.0], total=[298.0], red=[97.0]
)


def _project() -> Project:
    units = UnitSystem.US_IN_KIP
    section = shape_to_elastic_section(
        get_shape("W10X12"), elastic_modulus=29000.0, shear_modulus=11200.0, units=units, ndm=3
    ).model_copy(update={"id": 1, "name": "W10X12"})
    return Project(
        meta=ProjectMeta(units=units),
        ndm=3,
        ndf=6,
        nodes=[Node(id=1, coords=(0.0, 0.0, 0.0)), Node(id=2, coords=(240.0, 0.0, 0.0))],
        sections=[section],
        elements=[ElasticBeamColumn(id=1, nodes=(1, 2), section_id=1)],
    )


@pytest.mark.gui
def test_catalog_and_selected_members_go_to_the_settings(qtbot) -> None:  # type: ignore[no-untyped-def]
    dialog = SteelJoistsDialog(_project(), {}, {1})
    qtbot.addWidget(dialog)
    dialog.add_entries([ENTRY])
    dialog._on_add_selected()
    dialog._on_add_selected()  # a member is listed once
    settings = dialog.settings()
    assert settings.joists is not None
    assert settings.joists.catalog == [ENTRY]
    assert [m.element_id for m in settings.joists.members] == [1]
    assert settings.joists.members[0].designation == "10K1"


@pytest.mark.gui
def test_without_results_the_check_says_so(qtbot) -> None:  # type: ignore[no-untyped-def]
    dialog = SteelJoistsDialog(_project(), {}, {1})
    qtbot.addWidget(dialog)
    dialog.add_entries([ENTRY])
    dialog._on_add_selected()
    dialog.check()
    report = dialog.report()
    assert report is not None
    assert any("No results" in n for n in report.notes)
