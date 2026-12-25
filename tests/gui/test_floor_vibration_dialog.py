"""Design → Floor Vibration: bays in the form, settings, the DG11 check."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from opensees_studio.core import Project, ProjectMeta, UnitSystem
from opensees_studio.core.design.composite_model import CompositeDeck, CompositeSettings
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.views.dialogs.floor_vibration import FloorVibrationDialog

DECK = CompositeDeck(
    name="Deck", hr=2.0, wr=6.0, pitch=12.0, tc=3.25, fc=4.0, wc=110.0 / 1728e3, lightweight=True
)


def _project() -> Project:
    project = Project(meta=ProjectMeta(units=UnitSystem.US_IN_KIP), ndm=3, ndf=6)
    project.design = DesignSettings(composite=CompositeSettings(decks=[DECK]))
    return project


@pytest.mark.gui
def test_a_new_bay_is_example_4_1_and_passes(qtbot) -> None:  # type: ignore[no-untyped-def]
    dialog = FloorVibrationDialog(_project())
    qtbot.addWidget(dialog)
    assert not dialog.form_page.isEnabled()
    dialog._on_add()
    assert dialog.form_page.isEnabled()
    dialog.beam_factor.setCurrentIndex(dialog.beam_factor.findData(1.5))
    dialog.floor_width.setValue(1800.0)
    dialog.check()
    report = dialog.report()
    assert report is not None
    (row,) = report.rows
    assert row.result is not None
    assert row.result.fn == pytest.approx(3.99, rel=0.01)
    assert row.status == "OK"
    assert dialog.table.rowCount() == 1
    settings = dialog.settings()
    assert settings.composite is not None
    (bay,) = settings.composite.floor_bays
    assert bay.deck == "Deck" and bay.beam_factor == 1.5


@pytest.mark.gui
def test_joist_fields_follow_the_beam_kind_and_remove_empties(qtbot) -> None:  # type: ignore[no-untyped-def]
    dialog = FloorVibrationDialog(_project())
    qtbot.addWidget(dialog)
    dialog._on_add()
    assert not dialog.joist_i.isEnabled()
    dialog.beam_kind.setCurrentIndex(dialog.beam_kind.findData("joist"))
    assert dialog.joist_i.isEnabled() and not dialog.beam_shape.isEnabled()
    dialog.girder_shape.setText("")
    assert not dialog.girder_span.isEnabled()
    dialog._on_remove()
    assert dialog.settings().composite == CompositeSettings(decks=[DECK])
