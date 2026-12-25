"""Design → Deck Diaphragms: one diaphragm per storey, settings, check without results."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from opensees_studio.core.design.diaphragm_model import DeckDiaphragm, DiaphragmSettings
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.services.persistence import load_project
from opensees_studio.views.dialogs.deck_diaphragms import DeckDiaphragmsDialog

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "seaoc_v4_e1_smf.osmodel"


@pytest.mark.gui
def test_every_storey_gets_a_diaphragm(qtbot) -> None:  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLE)
    dialog = DeckDiaphragmsDialog(project, {})
    qtbot.addWidget(dialog)
    dialog._on_add_storeys()
    settings = dialog.settings()
    assert settings.diaphragms is not None
    rows = settings.diaphragms.diaphragms
    assert [d.storey_id for d in rows] == [s.id for s in project.storeys]
    assert rows[0].deck_span == pytest.approx(72.0)  # 6 ft in inches
    assert rows[0].span > 0.0 and rows[0].depth > 0.0


@pytest.mark.gui
def test_saved_diaphragms_come_back_and_wait_for_results(qtbot) -> None:  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLE)
    saved = DeckDiaphragm(
        storey_id=2,
        direction="Y",
        span=1440.0,
        depth=1800.0,
        deck_span=72.0,
        gauge="18",
        sidelap="weld_5/8",
        support="weld_3/4",
    )
    project.design = DesignSettings(diaphragms=DiaphragmSettings(diaphragms=[saved], ie=1.25))
    dialog = DeckDiaphragmsDialog(project, {})
    qtbot.addWidget(dialog)
    settings = dialog.settings()
    assert settings.diaphragms is not None
    assert settings.diaphragms.diaphragms == [saved]
    assert settings.diaphragms.ie == pytest.approx(1.25)
    report = dialog.report()
    assert report is not None and len(report.rows) == 1
    assert report.rows[0].status == "-"
    assert any("run it first" in n for n in report.rows[0].notes)


@pytest.mark.gui
def test_an_empty_dialog_leaves_no_diaphragm_settings(qtbot) -> None:  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLE)
    dialog = DeckDiaphragmsDialog(project, {})
    qtbot.addWidget(dialog)
    assert dialog.settings().diaphragms is None
