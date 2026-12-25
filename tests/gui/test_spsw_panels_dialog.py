"""Design → SPSW Panels: panels from the selected strips, settings, check."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.design.spsw_model import SpswPanel, SpswSettings
from opensees_studio.services.persistence import load_project
from opensees_studio.views.dialogs.spsw_panels import SpswPanelsDialog

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "seaoc_v4_e4_spsw.osmodel"


def _strips(project, storey: int) -> list[int]:  # type: ignore[no-untyped-def]
    prefix = f"STRIP-{storey}."
    return sorted(e.id for e in project.elements if (e.name or "").startswith(prefix))


@pytest.mark.gui
def test_selected_strips_become_a_panel(qtbot) -> None:  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLE)
    strips = _strips(project, 1)
    assert len(strips) >= 10
    dialog = SpswPanelsDialog(project, {}, strips)
    qtbot.addWidget(dialog)
    dialog._on_add_selected()
    settings = dialog.settings()
    assert settings.spsw is not None
    (panel,) = settings.spsw.panels
    assert panel.strip_ids == strips
    assert panel.tw == pytest.approx(0.125)


@pytest.mark.gui
def test_without_results_the_panel_is_measured_but_not_checked(qtbot) -> None:  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLE)
    project.design = DesignSettings(
        fy=50.0,
        ry=1.1,
        spsw=SpswSettings(panels=[SpswPanel(name="P1", strip_ids=_strips(project, 1), tw=0.25)]),
    )
    dialog = SpswPanelsDialog(project, {})
    qtbot.addWidget(dialog)
    dialog.check()
    report = dialog.report()
    assert report is not None and len(report.rows) == 1
    assert dialog.table.rowCount() == 1
    assert report.rows[0].lcf > 0.0


@pytest.mark.gui
def test_an_empty_dialog_leaves_no_spsw_settings(qtbot) -> None:  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLE)
    dialog = SpswPanelsDialog(project, {})
    qtbot.addWidget(dialog)
    assert dialog.settings().spsw is None
