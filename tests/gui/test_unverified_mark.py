"""The mark "not yet verified" where a user meets it: windows, pages, captions, documents."""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QDialog, QVBoxLayout, QWidget, QWizard

from opensees_studio.core.unverified import MODULES, NOTICE, SHORT, modules_of_window
from opensees_studio.views.screen_fit import FittedDialog, MessageArea
from opensees_studio.views.unverified_mark import OBJECT_NAME, add_mark
from tests.gui.interface_probe import construct, probe_arguments, widget_classes
from tests.gui.test_dialog_audit import MODELS

pytestmark = pytest.mark.gui

#: Parts of a window that has the mark; the results panel adds it to the storey checks.
PARTS = ("CouplingBeamsTab", "StoreyChecksView", "TankBeamTab")
WINDOWS = sorted({w for m in MODULES for w in m.windows})


def _marks(widget: QWidget) -> list[str]:
    return [area.text() for area in widget.findChildren(MessageArea, OBJECT_NAME)]


def _classes() -> dict[str, type]:
    return {cls.__name__: cls for cls in widget_classes()}


def test_every_marked_window_adds_the_mark_by_itself() -> None:
    """By its base class, or by a call of its own for a page of another window."""
    import inspect

    from opensees_studio.views.dialogs.parametric_wizard import ParametricWizard

    classes = _classes()
    for name in WINDOWS:
        cls = classes.get(name)
        if cls is None or issubclass(cls, FittedDialog | ParametricWizard):
            continue
        source = "".join(
            inspect.getsource(c) for c in cls.__mro__ if c.__module__.startswith("ope")
        )
        inside_marked = name in PARTS
        assert "add_mark(self)" in source or inside_marked, name


@pytest.mark.parametrize("name", WINDOWS)
def test_the_window_opens_with_its_mark_first(qtbot, name: str) -> None:  # type: ignore[no-untyped-def]
    cls = _classes().get(name)
    if cls is None:
        pytest.skip("not among the widgets the probe walks")
    for model in ("building_office", "empty"):
        known, by_class = probe_arguments(MODELS[model]())
        try:
            window = construct(cls, known, by_class)
            break
        except Exception as error:
            reason = error
    else:
        pytest.skip(f"not built: {type(reason).__name__}")
    qtbot.addWidget(window)
    if name in PARTS:
        return
    window.show()
    qtbot.waitExposed(window)
    QApplication.processEvents()
    marks = _marks(window)
    assert marks, "no mark"
    for module in modules_of_window([name]):
        assert all(module.title in text for text in marks)
    shown = [a for a in window.findChildren(MessageArea, OBJECT_NAME) if a.isVisible()]
    assert shown and shown[0].height() == shown[0].heightForWidth(shown[0].width())
    window.close()


def test_a_window_without_a_marked_module_has_no_mark(qtbot) -> None:  # type: ignore[no-untyped-def]
    dialog = FittedDialog()
    qtbot.addWidget(dialog)
    QVBoxLayout(dialog)
    dialog.show()
    assert not _marks(dialog)


def test_the_mark_is_added_once_and_on_the_first_and_last_page(qtbot) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtWidgets import QWizardPage

    module = MODULES[:1]
    dialog = QDialog()
    qtbot.addWidget(dialog)
    QVBoxLayout(dialog)
    add_mark(dialog, module)
    add_mark(dialog, module)
    assert len(_marks(dialog)) == 1
    wizard = QWizard()
    qtbot.addWidget(wizard)
    for _ in range(3):
        page = QWizardPage()
        QVBoxLayout(page)
        wizard.addPage(page)
    add_mark(wizard, module)
    ids = wizard.pageIds()
    assert [len(_marks(wizard.page(k))) for k in ids] == [1, 0, 1]


def test_the_soil_block_page_and_no_other_carries_the_mark(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.dialogs.new_model import NewModelDialog

    dialog = NewModelDialog()
    qtbot.addWidget(dialog)
    assert len(_marks(dialog)) == 1
    assert _marks(dialog.pages.widget(dialog.pages.count() - 1))


def test_the_caption_of_a_buckling_case_says_it(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from types import SimpleNamespace

    from opensees_studio.views.controllers.display import DisplayController

    shown: list[Any] = []
    canvas = SimpleNamespace(set_result_label=shown.append)
    cases = [SimpleNamespace(id=1, type="Buckling"), SimpleNamespace(id=2, type="Static")]
    controller = SimpleNamespace(
        _vm=SimpleNamespace(project=SimpleNamespace(analyses=cases)),
        _results=SimpleNamespace(latest=SimpleNamespace(case_id=1)),
        _canvases=lambda: [canvas],
        title=None,
    )
    controller._runs_marked_case = lambda: DisplayController._runs_marked_case(controller)
    DisplayController.set_caption(controller, "B")  # type: ignore[arg-type]
    controller._results.latest.case_id = 2
    DisplayController.set_caption(controller, "S")  # type: ignore[arg-type]
    assert SHORT in shown[0] and SHORT not in shown[1]


def test_spanish_reaches_the_mark(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.core.i18n import resource
    from opensees_studio.views import unverified_mark

    dialog = QDialog()
    qtbot.addWidget(dialog)
    QVBoxLayout(dialog)
    monkeypatch.setattr(unverified_mark, "current_language", lambda: "es")
    add_mark(dialog, MODULES[:1])
    text = _marks(dialog)[0]
    assert text.startswith(resource("es_unverified")[NOTICE]) and MODULES[0].title not in text
