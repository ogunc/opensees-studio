"""Design → Target Displacement: the dialog computes Eq. 7-29 and keeps its choices."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("openseespy")


@pytest.mark.gui
def test_the_dialog_computes_and_returns_its_settings(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.dialogs.target_displacement import TargetDisplacementDialog
    from tests.integration.test_nsp_run import _project_and_results

    project, results, push = _project_and_results()
    dialog = TargetDisplacementDialog(project, results)
    qtbot.addWidget(dialog)
    assert dialog.ti_auto.isChecked() and dialog.weight_auto.isChecked()
    result = dialog.compute()
    assert result is not None and result.delta_t > 0.0
    assert dialog.table.model().rowCount() >= 15
    settings = dialog.settings()
    assert settings.pushover_case_id == push.id and settings.target_spectrum_id == 1
    assert settings.ti is None and settings.weight is None


@pytest.mark.gui
def test_a_missing_spectrum_is_reported(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.dialogs.target_displacement import TargetDisplacementDialog
    from tests.integration.test_nsp_run import _project_and_results

    project, results, _ = _project_and_results()
    project.target_spectra.clear()
    dialog = TargetDisplacementDialog(project, results)
    qtbot.addWidget(dialog)
    assert dialog.compute() is None


@pytest.mark.gui
def test_the_concrete_hinges_of_a_frame(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.core.design.nsp_model import ConcreteHingeSettings
    from opensees_studio.core.target_spectrum import TargetSpectrum
    from opensees_studio.views.dialogs.target_displacement import TargetDisplacementDialog
    from tests.integration.test_concrete_hinges import _frame

    project, results, push = _frame()
    project.target_spectra.append(
        TargetSpectrum(id=1, name="BSE-2N", kind="asce7_16", sds=1.0, sd1=0.6)
    )
    dialog = TargetDisplacementDialog(project, {push.id: results})
    qtbot.addWidget(dialog)
    dialog.ti_auto.setChecked(False)
    dialog.ti.setValue(0.6)
    dialog.weight_auto.setChecked(False)
    dialog.weight.setValue(360.0)
    assert dialog.settings().concrete_hinges == ConcreteHingeSettings()
    assert dialog.compute() is not None
    assert dialog.concrete_table.model().rowCount() == 4
    free = dialog.concrete_states[0].limits.cp
    dialog.rc_spliced.setChecked(True)
    dialog.compute()
    assert dialog.concrete_states[0].limits.cp < free
    assert dialog.settings().concrete_hinges.columns_spliced


@pytest.mark.gui
def test_the_tables_follow_the_interface_language(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtCore import Qt

    from opensees_studio.services.concrete_hinges import HINGE_HEADERS
    from opensees_studio.views.dialogs import target_displacement as dialog

    def shown() -> tuple[str, str]:
        model = dialog._table_model(HINGE_HEADERS, [["Column"] * len(HINGE_HEADERS)])
        header = model.headerData(0, Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole)
        return header, model.data(model.index(0, 2), Qt.ItemDataRole.DisplayRole)

    assert shown() == ("Member", "Column")
    monkeypatch.setattr(dialog, "current_language", lambda: "es")
    assert shown() == ("Barra", "Columna")
