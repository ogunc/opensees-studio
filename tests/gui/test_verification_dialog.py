"""Help → Verify Calculations from the window, through the child process."""

from __future__ import annotations

import pytest

from opensees_studio.services.verification.base import Check
from opensees_studio.services.verification.manual import CASES
from opensees_studio.services.verification.record import CaseRecord, VerificationRecord


@pytest.mark.gui
def test_the_command_opens_without_a_project(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)
    action = window.action("help.verify_calculations")
    assert action.isEnabled()
    menus = {a.text(): a.menu() for a in window.menuBar().actions()}
    assert action in menus["&Help"].actions()
    action.trigger()
    dialog = window.verification.dialog
    assert dialog is not None and dialog.isVisible()
    action.trigger()
    assert window.verification.dialog is dialog
    dialog.close()
    qtbot.waitUntil(lambda: window.verification.dialog is None)


@pytest.fixture
def dialog(qtbot):  # type: ignore[no-untyped-def]
    from opensees_studio.views.dialogs.verification import VerificationDialog

    made = VerificationDialog(log=lambda _text: None)
    qtbot.addWidget(made)
    made.show()
    return made


@pytest.mark.gui
def test_a_run_fills_the_list_and_saves_the_certificate(  # type: ignore[no-untyped-def]
    qtbot, dialog, tmp_path, monkeypatch
) -> None:
    pytest.importorskip("openseespy")
    from PySide6.QtWidgets import QFileDialog

    assert dialog.progress.maximum() == len(CASES)
    assert not dialog.save_button.isEnabled()
    run = dialog.runner.run
    monkeypatch.setattr(dialog.runner, "run", lambda: run(("V-01", "D-01")))
    with qtbot.waitSignal(dialog.runner.finished, timeout=60000):
        dialog.run_button.click()
        assert dialog.run_button.text() == "Stop"
    assert dialog.message.text() == "2 of 2 cases pass."
    assert dialog.run_button.text() == "Verify"
    assert dialog._cases["V-01"].text(5) == "pass"
    assert dialog._cases["V-01"].childCount() == len(dialog.runner.record.cases[0].checks)
    assert dialog._cases["V-02"].text(5) == ""

    path = tmp_path / "certificate"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_a, **_k: (str(path), ""))
    dialog.save_button.click()
    assert (tmp_path / "certificate.pdf").read_bytes().startswith(b"%PDF")


@pytest.mark.gui
def test_stopping_keeps_what_was_solved_and_says_so(qtbot, dialog) -> None:  # type: ignore[no-untyped-def]
    pytest.importorskip("openseespy")
    with qtbot.waitSignal(dialog.runner.finished, timeout=60000) as blocker:
        dialog.runner.caseFinished.connect(lambda _case: dialog.runner.cancel())
        dialog.run_button.click()
    record, error = blocker.args
    assert error == ""
    assert 0 < len(record.cases) < record.total
    assert "stopped" in dialog.message.text()
    assert dialog.save_button.isEnabled()


@pytest.mark.gui
def test_a_case_out_of_tolerance_is_shown_open_and_red(dialog) -> None:  # type: ignore[no-untyped-def]
    case = CaseRecord("V-01", "Cantilever with a tip load", (Check("Tip", "m", 2.0, 1.0, 0.01),))
    dialog._on_case(case)
    item = dialog._cases["V-01"]
    assert item.text(5) == "FAIL" and item.isExpanded()
    assert item.text(3) == "100 %"
    dialog._on_finished(VerificationRecord(total=1, cases=[case]), "")
    assert dialog.message.level == "warning"
    dialog._on_finished(None, "OpenSeesPy is not installed.")
    assert dialog.message.level == "error"
