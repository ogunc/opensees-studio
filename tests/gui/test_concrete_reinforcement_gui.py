"""Design → Concrete Reinforcement Design: the dialog designs the bars and keeps them."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("openseespy")

from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.verification.design_concrete import aci_beam_project


@pytest.mark.gui
def test_the_dialog_designs_the_beam_and_keeps_its_bars(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.dialogs.concrete_reinforcement import (
        ConcreteReinforcementDialog,
    )

    project = aci_beam_project()
    results = {1: OpenSeesRunner(project).run(project.analyses[0])}
    dialog = ConcreteReinforcementDialog(project, results)
    qtbot.addWidget(dialog)
    assert dialog.settings() is project.design  # nothing designed yet: unchanged
    dialog.run()
    report = dialog.report()
    assert report is not None and [r.status for r in report.rows] == ["OK", "OK"]
    assert dialog._table.rowCount() == 2
    settings = dialog.settings()
    assert settings is not None and settings.concrete is not None
    assert [m.element_id for m in settings.concrete.members] == [1, 2]

    stored = project.model_copy(update={"design": settings})
    again = ConcreteReinforcementDialog(stored, results)
    qtbot.addWidget(again)
    assert again._clear.isEnabled()
    again._clear.setChecked(True)
    cleared = again.settings()
    assert cleared is not None and cleared.concrete is not None
    assert cleared.concrete.members == []


@pytest.mark.gui
def test_the_frame_system_is_kept_with_the_settings(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.dialogs.concrete_design import ConcreteDesignDialog
    from opensees_studio.views.dialogs.concrete_reinforcement import (
        ConcreteReinforcementDialog,
    )

    project = aci_beam_project()
    results = {1: OpenSeesRunner(project).run(project.analyses[0])}
    dialog = ConcreteReinforcementDialog(project, results)
    qtbot.addWidget(dialog)
    assert dialog._system.currentData() == "ordinary"
    dialog._system.setCurrentIndex(dialog._system.findData("special"))
    settings = dialog.settings()
    assert settings is not None and settings.concrete is not None
    assert settings.concrete.frame_system == "special"

    check = ConcreteDesignDialog(project.model_copy(update={"design": settings}), results)
    qtbot.addWidget(check)
    assert check._system.currentData() == "special"
    kept = check.settings().concrete
    assert kept is not None and kept.frame_system == "special"
