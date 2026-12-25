"""File → Export → Drawings and the title block fields of File → Project Information."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialogButtonBox

from opensees_studio.core.project import ProjectMeta
from opensees_studio.views.dialogs.drawings_export import DrawingsExportDialog
from opensees_studio.views.dialogs.project_info import ProjectInfoDialog

pytestmark = pytest.mark.gui


def _titles(language: str) -> list[tuple[str, str]]:
    spanish = language == "es"
    return [("S-001", "Notas" if spanish else "Notes"), ("S-601", "Cuadro" if spanish else "Table")]


def test_the_sheets_are_english_until_spanish_is_picked(qtbot) -> None:  # type: ignore[no-untyped-def]
    dialog = DrawingsExportDialog(_titles, None)
    qtbot.addWidget(dialog)
    assert dialog.language() == "en"
    dialog._sheets.item(0).setCheckState(Qt.CheckState.Unchecked)
    dialog._language.setCurrentIndex(1)
    assert dialog.language() == "es"
    assert [dialog._sheets.item(k).text() for k in range(2)] == ["S-001  Notas", "S-601  Cuadro"]
    assert dialog.sheets() == ["S-601"]  # the ticks stay


def test_ok_needs_a_folder_and_a_sheet(qtbot, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    dialog = DrawingsExportDialog(_titles, None)
    qtbot.addWidget(dialog)
    ok = dialog._buttons.button(QDialogButtonBox.StandardButton.Ok)
    assert not ok.isEnabled()
    dialog._folder.setText(str(tmp_path))
    assert ok.isEnabled()
    assert dialog.sheets() == ["S-001", "S-601"]
    assert dialog.sheet_size() == "auto"  # Automatic: the smallest size each sheet fits on
    dialog._size.setCurrentIndex(dialog._size.findData("A2"))
    assert dialog.sheet_size() == "A2"
    assert dialog.folder() == tmp_path
    dialog._sheets.item(0).setCheckState(Qt.CheckState.Unchecked)
    assert dialog.sheets() == ["S-601"]
    dialog._sheets.item(1).setCheckState(Qt.CheckState.Unchecked)
    assert not ok.isEnabled()


def test_project_information_keeps_the_workspace_and_edits_the_title_block(qtbot) -> None:  # type: ignore[no-untyped-def]
    meta = ProjectMeta(name="Puente", workspace="bridge", client="old")
    dialog = ProjectInfoDialog(meta)
    qtbot.addWidget(dialog)
    dialog._client.setText("MTI")
    dialog._location.setText("Managua")
    dialog._checked_by.setText("MB")
    edited = dialog.meta()
    assert edited.workspace == "bridge"
    assert (edited.client, edited.location, edited.checked_by) == ("MTI", "Managua", "MB")
    assert edited.design_basis.seismic_code == ""
    dialog._basis["wind_code"].setText("RNC-07, Título IV")
    assert dialog.meta().design_basis.wind_code == "RNC-07, Título IV"
    assert edited.units == meta.units
