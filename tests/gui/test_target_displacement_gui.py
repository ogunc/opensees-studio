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
