"""Every dialog opens, cancels and accepts without changing the model.

The walk is the English guard's (:mod:`tests.gui.interface_probe`): every widget
class of the views whose constructor it can make up. For each one, on an empty
model and on the office building example:

- a dialog is built and cancelled: the model keeps its bytes and the undo stack
  stays empty; built again and accepted with nothing edited (its accepting
  button pressed, or ``accept()`` when it has none): the same;
- a panel (any other widget) is built: the same.

Nothing may be logged at error level and no exception may escape (pytest-qt
fails a test on an exception raised in a Qt virtual method or slot). A message
box a dialog opens on its own is answered with its default button and recorded:
an unedited dialog has nothing to warn about.

The widgets the walk cannot build are listed with the reason in
:data:`NOT_BUILT` (the classes that need the results of an analysis, and on the
empty model those that need a joint or an element to point at).
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from typing import Any

import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QFileDialog, QMessageBox, QWidget

from opensees_studio.core import Project
from opensees_studio.services.persistence import _project_json
from tests.gui.interface_probe import (
    NOT_BUILDABLE,
    construct,
    probe_arguments,
    sample_project,
    widget_classes,
)

pytestmark = pytest.mark.gui

MODELS = {"empty": lambda: Project(ndm=3, ndf=6), "building_office": sample_project}

#: Built on the populated model, but not on the empty one: what each needs.
NEEDS_A_MODEL = {
    name: "two joints: its command is enabled only with exactly two joints selected"
    for name in (
        "AssignElastomericBearingDialog",
        "AssignLinkDialog",
        "AssignRigidLinkDialog",
        "AssignZeroLengthDialog",
        "AssignZeroLengthSectionDialog",
    )
} | {"ObjectInfoDialog": "a joint or element to describe: it opens on a picked object"}

#: Dialogs whose OK makes something by design, with what: accepting one pushes one undo
#: entry, and undoing it gives the model back.
ACCEPT_MAKES = {
    "SeismicLoadsDialog": "the equivalent lateral load patterns it computes",
    "WindLoadsDialog": "the storey wind load patterns it computes",
    "SurfaceWindDialog": "the wind patterns on the surfaces it proposes",
}

#: The results windows: each shows a solved case and is given no project or view
#: model it could change.
NOT_BUILT = {**NOT_BUILDABLE}


@pytest.fixture
def boxes(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Message boxes and file dialogs answer at once; what they said is kept."""
    seen: list[str] = []

    def answer(kind: str, default: Any) -> Any:
        def box(*args: Any, **kwargs: Any) -> Any:
            texts = [a for a in args if isinstance(a, str)]
            seen.append(f"{kind}: {' | '.join(texts)[:200]}")
            return default

        return box

    for kind in ("critical", "warning", "information", "question"):
        monkeypatch.setattr(QMessageBox, kind, answer(kind, QMessageBox.StandardButton.Cancel))
    monkeypatch.setattr(QMessageBox, "exec", lambda self: seen.append(f"box: {self.text()}") or 0)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", answer("open", ("", "")))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", answer("save", ("", "")))
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", answer("dir", ""))
    return seen


def _accept(dialog: QDialog) -> None:
    """Press the button that accepts the dialog, as a user would; ``accept()`` without one."""
    for box in dialog.findChildren(QDialogButtonBox):
        for button in box.buttons():
            if box.buttonRole(button) in (
                QDialogButtonBox.ButtonRole.AcceptRole,
                QDialogButtonBox.ButtonRole.YesRole,
            ):
                button.click()
                return
    dialog.accept()


def _cases() -> Iterator[Any]:
    for model in MODELS:
        for cls in widget_classes():
            yield pytest.param(model, cls, id=f"{model}-{cls.__name__}")


def _build(cls: type, project: Any) -> tuple[QWidget, Any]:
    known, by_class = probe_arguments(project)
    vm = known["vm"]
    vm.undo_stack.clear()
    return construct(cls, known, by_class), vm


def _dispose(widget: QWidget) -> None:
    widget.deleteLater()  # not close(): a PlotWidget closes only once
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.mark.parametrize(("model", "cls"), list(_cases()))
def test_the_widget_leaves_the_model_unchanged(  # type: ignore[no-untyped-def]
    qtbot, caplog, boxes, model, cls
) -> None:
    caplog.set_level(logging.ERROR)
    project = MODELS[model]()
    before = _project_json(project)
    try:
        widget, vm = _build(cls, project)
    except Exception as error:  # what the walk cannot make up
        reason = NOT_BUILT.get(cls.__name__) or NEEDS_A_MODEL.get(cls.__name__)
        if reason is None:
            raise
        pytest.skip(f"not built ({reason}): {type(error).__name__}")
    try:
        if isinstance(widget, QDialog):
            widget.reject()
            assert _project_json(vm.project) == before, "cancel changed the model"
            assert vm.undo_stack.count() == 0, "cancel pushed an undo entry"
            _dispose(widget)
            widget, vm = _build(cls, project)
            _accept(widget)
        if cls.__name__ in ACCEPT_MAKES and vm.undo_stack.count():
            assert vm.undo_stack.count() == 1
            vm.undo_stack.undo()
        assert _project_json(vm.project) == before, "accepting without an edit changed the model"
        assert vm.undo_stack.index() == 0, "accepting without an edit pushed an undo entry"
        # A warning that says why nothing was done ("Enter a non-zero load") is the
        # dialog's answer to an empty form; an error box is not.
        assert not [box for box in boxes if box.startswith(("critical", "box"))], boxes
        errors = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
        assert not errors, errors
    finally:
        _dispose(widget)
