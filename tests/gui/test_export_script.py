"""File → Export → OpenSees script: the model leaves the application as code."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from PySide6.QtWidgets import QFileDialog, QInputDialog, QMessageBox

from opensees_studio.services.opensees_script import case_label

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


@pytest.fixture
def window_with_project(qtbot):  # type: ignore[no-untyped-def]
    from opensees_studio.views.main_window import MainWindow

    win = MainWindow()
    qtbot.addWidget(win)
    assert win.files.open_project(EXAMPLES / "cantilever.osmodel")
    return win


def _choose(monkeypatch: pytest.MonkeyPatch, target: Path, case: str | None) -> None:
    """Answer the two dialogs: which case, and where to write."""
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(target), ""))
    )
    if case is not None:
        monkeypatch.setattr(QInputDialog, "getItem", staticmethod(lambda *a, **k: (case, True)))


@pytest.mark.gui
def test_exporting_writes_a_runnable_model_script(
    qtbot, window_with_project, monkeypatch, tmp_path
) -> None:  # type: ignore[no-untyped-def]
    target = tmp_path / "cantilever.py"
    _choose(monkeypatch, target, "Model only")

    window_with_project.exports.script()

    source = target.read_text(encoding="utf-8")
    assert "ops.model('basic', '-ndm', 3, '-ndf', 6)" in source
    assert "Analysis:" not in source


@pytest.mark.gui
def test_exporting_can_include_a_case(qtbot, window_with_project, monkeypatch, tmp_path) -> None:  # type: ignore[no-untyped-def]
    case = window_with_project._vm.project.analyses[0]
    target = tmp_path / "cantilever_case.py"
    _choose(monkeypatch, target, case_label(case))

    window_with_project.exports.script()

    source = target.read_text(encoding="utf-8")
    assert f"# --- Analysis: case {case_label(case)} ---" in source
    assert "ops.analysis('Static')" in source


@pytest.mark.gui
def test_cancelling_the_case_chooser_writes_nothing(
    qtbot, window_with_project, monkeypatch, tmp_path
) -> None:  # type: ignore[no-untyped-def]
    target = tmp_path / "never.py"
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(target), ""))
    )
    monkeypatch.setattr(QInputDialog, "getItem", staticmethod(lambda *a, **k: ("", False)))

    window_with_project.exports.script()

    assert not target.exists()


@pytest.mark.gui
def test_without_a_project_it_says_so(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtWidgets import QMessageBox

    from opensees_studio.views.main_window import MainWindow

    win = MainWindow()
    qtbot.addWidget(win)
    assert win._vm.project is None
    calls: list[str] = []
    monkeypatch.setattr(
        QMessageBox, "information", staticmethod(lambda *a, **k: calls.append(a[1]))
    )

    win.exports.script()

    assert calls == ["Export script"]


@pytest.mark.gui
def test_file_export_ifc_writes_a_valid_ifc4(qtbot, monkeypatch, tmp_path) -> None:  # type: ignore[no-untyped-def]
    pytest.importorskip("ifcopenshell")
    import ifcopenshell

    from opensees_studio.views.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)
    assert window.files.open_project(EXAMPLES / "space_frame_3d.osmodel")
    target = tmp_path / "frame"  # no suffix: the action adds .ifc
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(target), ""))
    )
    menus = {a.text(): a.menu() for a in window.menuBar().actions()}
    export_menu = next(
        a.menu() for a in menus["&File"].actions() if a.menu() and "Export" in a.text()
    )
    assert window._act_export_ifc in export_menu.actions()
    shown: list[str] = []
    # The summary names what IFC cannot carry (this frame's joint masses, its modal
    # case) in a box; answer it instead of leaving the event loop waiting.
    monkeypatch.setattr(
        QMessageBox, "information", staticmethod(lambda *a, **k: shown.append(a[2]))
    )
    window._act_export_ifc.trigger()
    assert shown and "Not carried by IFC" in shown[0] and "joint mass" in shown[0]
    f = ifcopenshell.open(str(target) + ".ifc")
    assert len(f.by_type("IfcColumn")) == 8 and f.by_type("IfcStructuralAnalysisModel")
    assert "IFC4 written" in window._console.toPlainText()
