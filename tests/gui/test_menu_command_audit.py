"""Every menu and ribbon command, driven through its real entry point.

The dialog audit (``test_dialog_audit.py``) builds each dialog on its own, but most
Define and Assign dialogs hand their values to a menu controller, which turns them
into a command. This audit starts one step earlier: it triggers each ``QAction``
of the window (every leaf of the menu bar plus every button of the ribbon, so a
new command is covered by being declared), on an empty model and on
``building_office`` with a selection that enables it, and answers what opens:

- ``cancel``: every dialog is rejected, every message box answered No or Cancel,
  every input box cancelled;
- ``ok``: every dialog is accepted with nothing edited (its accepting button
  pressed), every message box answered Yes or OK, every input box given back
  the value it offered.

File dialogs are always cancelled (nothing is read or written), and the child
processes a run, a stability check or a batch would start are recorded instead
of started. After each command the model must keep its bytes and the undo stack
must be empty, except for the commands in :data:`MAKES`, which change the model
by design: they push exactly one undo entry, and undoing it gives the bytes back.
Nothing may be logged at error level, no exception may escape and no error box
may open.

A command enabled while what it needs is missing (no selection, no results) must
say so in plain words: :data:`SILENT_OK` lists the commands that legitimately
show nothing (a view toggle, a camera move), and any other command that leaves
no trace (no dialog, no window, no box, no status or console line, no dock or
view of the results) fails.

Four configurations: an empty model, ``building_office``, ``space_frame_3d``
solved through the analysis CLI (static, modal, time history and response
spectrum results; a results command is also tried with each case on screen), and
``portal_pushover`` with a shell panel and an influence line case added, solved
the same way (pushover, modal, influence line and static shell results, for Show
Pushover Curve, Influence Line and Show Shell Contours). The coverage test fails
when a command is enabled in none of them and is not listed in
:data:`NEVER_ENABLED` with the reason.

Debugging: ``AUDIT_ONLY=id1,id2`` drives only those commands, ``AUDIT_DIFF=1``
prints how a command changed the model, ``AUDIT_DUMP=<prefix>`` writes every
outcome as JSON.
"""

from __future__ import annotations

import logging
import os
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
import shiboken6
from PySide6.QtCore import QCoreApplication, QEvent, QProcess
from PySide6.QtGui import QAction, QColor
from PySide6.QtWidgets import (
    QApplication,
    QColorDialog,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QInputDialog,
    QMessageBox,
)

from opensees_studio.core import Project
from opensees_studio.services.persistence import _project_json, save_project
from tests.gui.interface_probe import EXAMPLES

pytestmark = pytest.mark.gui

#: Commands whose OK, accepted without an edit, makes something by design, with
#: what. They push exactly one undo entry and undoing it gives the model back;
#: cancelled, they change nothing.
MAKES: dict[str, str] = {
    "edit.paste": "the copy Edit > Copy took",
    "edit.mirror": "a mirrored copy of the selection",
    "edit.replicate": "copies of the selection at the offset it offers",
    "edit.extrude": "frames extruded from the selected joints",
    "edit.mesh": "the members divided as the dialog proposes",
    "define.grid_wizard": "the grid the wizard proposes",
    "define.seismic_loads": "the equivalent lateral load patterns it computes",
    "Define/Add Node…": "a joint at the coordinates it offers",
    "define.frame_wizard": "the portal frame it proposes",
    "define.truss_wizard": "the truss it proposes",
    "define.warehouse_wizard": "the warehouse it proposes",
    "define.building_wizard": "the building it proposes",
    "define.mc2010": "a creep and shrinkage concrete",
    "define.concrete_section": "a concrete section and its materials",
    "define.steel_deck": "a steel deck slab and its materials",
    "define.linear_ts": "a time series",
    "define.path_ts": "a time series",
    "define.function_ts": "a time series",
    "define.constant_ts": "a time series",
    "define.plain_pattern": "a load pattern",
    "define.uniform_excitation": "a ground motion pattern",
    "define.multi_support": "a support motion pattern",
    "assign.rigid_link": "the link between the two joints",
    "assign.imposed_displacement": "the settlement it offers (-0.01)",
    "assign.joint_pattern": "the joint pattern it names",
    "assign.tendon": "a tendon with the jacking force it offers",
    "assign.hinge": "plastic hinges at the member ends",
    "assign.line_springs": "line springs with the stiffness it offers",
    "assign.group": "the selection added to the group it offers",
    "assign.zero_length": "a zero-length element between the two joints",
    "assign.zls": "a zero-length section between the two joints",
    "assign.bearing": "a bearing between the two joints",
    "assign.link": "a link between the two joints",
    "design.direct_analysis": "the direct analysis cases",
    "design.notional_loads": "the notional load patterns",
    "design.footings": "a footing under every support",
    "design.live_load_reduction": "the reduction it proposes for the live cases",
    "define.pattern_live_load": "the patterned live cases it proposes",
    "define.surface_wind": "the wind patterns on the surfaces it proposes",
    "define.ribbed_slab": "the ribbed slab it proposes: its section and material",
    "define.slab_outline": "the shells of the slab it proposes",
    "design.mats": "the mat it proposes at each level of shells on area springs",
    "design.slabs": "the slab it proposes at the lowest floor",
    "design.target_displacement": "the NSP inputs it shows (Ti among them), kept for the report",
    "define.wind_loads": "the storey wind load patterns it computes",
    "define.sign_wizard": "the sign it proposes",
    "define.stair_wizard": "the stair it proposes",
    "define.tower_wizard": "the telecom tower it proposes",
    "define.monopole_wizard": "the monopole it proposes",
    "define.guyed_wizard": "the guyed mast it proposes",
    "define.transmission_wizard": "the transmission tower it proposes",
    "define.elevated_tank_wizard": "the elevated tank it proposes",
    "define.truss_bridge_wizard": "the truss bridge it proposes",
    "define.footbridge_wizard": "the pedestrian bridge it proposes",
    "define.girder_bridge_wizard": "the girder bridge it proposes",
    "define.concrete_tank_wizard": "the concrete tank it proposes",
}

#: Commands that change the model as soon as they are triggered, with no dialog:
#: what each does is the command (a toggle stored in the project, a delete, a
#: preset), checked through its single undo entry in both modes.
MAKES_WITHOUT_A_DIALOG: dict[str, str] = {
    "edit.delete": "deletes the selection",
    "edit.join_frames": "joins the selected frames",
    "define.create_shell": "a shell on the selected joints (one plate section: nothing to ask)",
    "define.default_materials": "adds the default steel grades",
    "Assign/Fixed": "fixes the selected joints",
    "Assign/Pinned": "pins the selected joints",
    "Assign/Roller": "puts the selected joints on rollers",
    "Assign/Free": "frees the selected joints",
    "assign.remove_constraints": "removes the selected joints' constraints",
    "Analyze/Auto-mesh Frames Before Run": "a run option stored in the project",
    "View/Show Grids": "stored in the project's grid",
    "View/Show Grid Labels": "stored in the project's grid",
    "Tools/Draw Shell": "adds the default slab section the tool draws with",
    "Tools/Quick Draw Shell": "adds the default slab section the tool draws with",
}
MAKES.update(MAKES_WITHOUT_A_DIALOG)

#: Commands that replace the open project by design (New, the importers): driven,
#: and they must not raise or log an error, but the model they leave is a new one.
REPLACES: dict[str, str] = {
    "file.new": "a new blank model",
    "file.new_model": "the model the template builds",
    "file.new_2d": "a new 2D frame",
    "file.new_2d_truss": "a new 2D truss model",
}

#: Commands that cannot be driven here, with why.
NOT_DRIVEN = {
    "file.quit": "closes the window the audit drives",
    "Edit/Undo": "enabled only with a history; test_command_undo_audit drives every command",
    "Edit/Redo": "enabled only with a history; test_command_undo_audit drives every command",
    # They change the whole application for every later test of the session (its
    # style and palette, a translator filtering every event): their own tests
    # switch them and put them back (test_ui_mode_and_loads, test_theme_contrast,
    # test_interface_language).
    "Options/Dark Mode": "switches the application's style; test_ui_mode_and_loads",
    "Options/English": "installs an application-wide translator; test_interface_language",
    "Options/Español": "installs an application-wide translator; test_interface_language",
}

#: Commands never enabled in the three configurations, with why. A command that
#: becomes enabled in one of them fails the coverage test until it leaves this list.
NEVER_ENABLED: dict[str, str] = {
    "File/No recent projects": "a placeholder: the audit opens no file through the menu",
    "File/Clear List": "the recent list is empty in a test session",
    "Ribbon/(none in the model)": "a placeholder of an empty list",
    "Select/(none in the model)": "a placeholder of an empty list",
    "Analyze/Cancel Stability Check": "enabled only while a check runs; the check is not started",
    "View/Close View Window": "enabled only in a secondary view window",
}

#: Commands that rightly leave no trace beyond what they show (a view toggle, a
#: camera move, a selection, a ticked option).
SILENT_OK = {
    "display.show_reactions",  # a tick: the reaction arrows appear on the canvas
    "display.reactions_table",  # brings the Reactions panel to the front
    "Edit/Clear selection",
    "masonry.clear_wall_selection",
    "edit.delete",
    "file.new",
    "Analyze/Auto-mesh Frames Before Run",
}
SILENT_OK_PREFIXES = ("view.", "View/", "select.", "Select/", "Options/", "Tools/", "Masonry/")


@dataclass
class Trace:
    """What the user saw while one command ran."""

    dialogs: list[str] = field(default_factory=list)
    boxes: list[str] = field(default_factory=list)
    inputs: list[str] = field(default_factory=list)
    spawned: list[str] = field(default_factory=list)
    status: list[str] = field(default_factory=list)

    def clear(self) -> None:
        for name in ("dialogs", "boxes", "inputs", "spawned", "status"):
            getattr(self, name).clear()


def _press(dialog: QDialog, roles: tuple[Any, ...]) -> bool | None:
    """Click the dialog's first button with one of ``roles``.

    ``True`` when clicked, ``None`` when there is one but it is disabled (the user
    cannot press it either), ``False`` when the dialog has no such button.
    """
    disabled = False
    for box in dialog.findChildren(QDialogButtonBox):
        for button in box.buttons():
            if box.buttonRole(button) in roles:
                if button.isEnabled():
                    button.click()
                    return True
                disabled = True
    return None if disabled else False


ACCEPT_ROLES = (QDialogButtonBox.ButtonRole.AcceptRole, QDialogButtonBox.ButtonRole.YesRole)


@pytest.fixture(autouse=True)
def _session_settings_kept(qapp) -> Iterator[None]:  # type: ignore[no-untyped-def]
    """The session's QSettings come back as they were when the walk ends.

    The window walked is never shown, so View → Panels starts with its panels
    ticked off; walking those ticks, and closing the window, saved a layout with
    every panel hidden, which each later window of the session restored and saved
    again (macOS then crashed showing one in test_ribbon_layout).
    """
    from PySide6.QtCore import QSettings

    settings = QSettings()
    saved = {key: settings.value(key) for key in settings.allKeys()}
    yield
    settings.clear()
    for key, value in saved.items():
        settings.setValue(key, value)
    settings.sync()


@pytest.fixture
def answers(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Trace, dict[str, str]]]:
    """Patch every way a command asks the user; ``mode["mode"]`` picks the answer."""
    trace = Trace()
    mode = {"mode": "cancel"}

    def run_dialog(self: QDialog) -> int:
        trace.dialogs.append(type(self).__name__)
        if mode["mode"] == "ok" and not isinstance(self, QFileDialog):
            pressed = _press(self, ACCEPT_ROLES)
            if pressed is None:
                self.reject()
            elif not pressed:
                self.accept()
        else:
            self.reject()
        return int(self.result())

    def run_box(self: QMessageBox) -> int:
        trace.boxes.append(f"box[{self.icon().name}]: {self.text()[:200]}")
        wanted = (
            (QMessageBox.ButtonRole.YesRole, QMessageBox.ButtonRole.AcceptRole)
            if mode["mode"] == "ok"
            else (QMessageBox.ButtonRole.NoRole, QMessageBox.ButtonRole.RejectRole)
        )
        for button in self.buttons():
            if self.buttonRole(button) in wanted:
                self.setProperty("_audit_clicked", True)
                for standard in QMessageBox.StandardButton:
                    if self.button(standard) is button:
                        return int(standard.value)
                return 0
        return int(QMessageBox.StandardButton.Ok.value)

    def static_box(kind: str) -> Callable[..., Any]:
        def box(*args: Any, **kwargs: Any) -> Any:
            texts = [a for a in args if isinstance(a, str)]
            trace.boxes.append(f"{kind}: {' | '.join(texts)[:200]}")
            buttons = next(
                (a for a in args if isinstance(a, QMessageBox.StandardButton)),
                kwargs.get("buttons"),
            )
            if mode["mode"] == "ok":
                for wanted in (QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.Ok):
                    if buttons is None or buttons & wanted:
                        return wanted
                return QMessageBox.StandardButton.Ok
            for wanted in (QMessageBox.StandardButton.No, QMessageBox.StandardButton.Cancel):
                if buttons is not None and buttons & wanted:
                    return wanted
            return QMessageBox.StandardButton.Cancel if buttons else QMessageBox.StandardButton.Ok

        return box

    for kind in ("critical", "warning", "information", "question"):
        monkeypatch.setattr(QMessageBox, kind, static_box(kind))
    monkeypatch.setattr(QMessageBox, "exec", run_box)
    for cls in (QDialog, QInputDialog, QColorDialog):
        monkeypatch.setattr(cls, "exec", run_dialog)
    monkeypatch.setattr(QFileDialog, "exec", lambda self: trace.dialogs.append("file") or 0)

    def file_dialog(default: Any) -> Callable[..., Any]:
        def ask(*args: Any, **kwargs: Any) -> Any:
            trace.dialogs.append("file")
            return default

        return ask

    for name in ("getOpenFileName", "getSaveFileName"):
        monkeypatch.setattr(QFileDialog, name, file_dialog(("", "")))
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", file_dialog(([], "")))
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", file_dialog(""))

    def input_box(kind: str, value_at: int) -> Callable[..., Any]:
        def ask(*args: Any, **kwargs: Any) -> Any:
            trace.inputs.append(f"{kind}: {' | '.join(a for a in args if isinstance(a, str))}")
            if kind == "item":
                items = list(args[3]) if len(args) > 3 else list(kwargs.get("items", []))
                current = args[4] if len(args) > 4 else kwargs.get("current", 0)
                value = items[current] if items else ""
            elif len(args) > value_at:
                value = args[value_at]
            else:
                value = kwargs.get("value", kwargs.get("text", 0 if kind != "text" else ""))
            return value, mode["mode"] == "ok"

        return ask

    monkeypatch.setattr(QInputDialog, "getText", input_box("text", 4))
    monkeypatch.setattr(QInputDialog, "getDouble", input_box("double", 3))
    monkeypatch.setattr(QInputDialog, "getInt", input_box("int", 3))
    monkeypatch.setattr(QInputDialog, "getItem", input_box("item", 3))

    def color(*args: Any, **kwargs: Any) -> QColor:
        trace.dialogs.append("color")
        initial = args[0] if args and isinstance(args[0], QColor) else QColor()
        return QColor(initial) if mode["mode"] == "ok" else QColor()

    monkeypatch.setattr(QColorDialog, "getColor", color)

    def no_child(self: QProcess, *args: Any, **kwargs: Any) -> None:
        trace.spawned.append(" ".join(str(a) for a in args)[:200])

    # A run, a stability check or a batch is recorded, not started: a child that
    # never answers would leave the runner busy for every later command.
    from opensees_studio.viewmodels.analysis_runner import AnalysisRunner
    from opensees_studio.viewmodels.batch_runner import BatchRunner
    from opensees_studio.viewmodels.stability_checker import StabilityChecker

    def recorded(name: str) -> Callable[..., None]:
        return lambda self, *args, **kwargs: trace.spawned.append(name)

    monkeypatch.setattr(AnalysisRunner, "run", recorded("run"))
    monkeypatch.setattr(AnalysisRunner, "run_cases", recorded("run_cases"))
    monkeypatch.setattr(StabilityChecker, "check", recorded("stability"))
    monkeypatch.setattr(BatchRunner, "start", recorded("batch"))
    monkeypatch.setattr(QProcess, "start", no_child)
    yield trace, mode


def _leaves(menu: Any) -> Iterator[QAction]:
    menu.aboutToShow.emit()
    for action in menu.actions():
        if action.isSeparator():
            continue
        if action.menu() is not None:
            yield from _leaves(action.menu())
        else:
            yield action


def command_actions(window: Any) -> dict[str, QAction]:
    """Every command of the menu bar and the ribbon, by id (or by menu path)."""
    return {key: action for key, (action, _) in _commands(window).items()}


def command_menus(window: Any) -> dict[str, str]:
    """The top menu of each command, or ``Ribbon`` for one only the ribbon has."""
    return {key: menu for key, (_, menu) in _commands(window).items()}


def _commands(window: Any) -> dict[str, tuple[QAction, str]]:
    found: dict[str, tuple[QAction, str]] = {}

    def add(action: QAction, where: str) -> None:
        if any(action is known for known, _ in found.values()):
            return
        key = action.objectName() or f"{where}/{action.text().replace('&', '')}"
        found[key] = (action, where)

    for top in window.menuBar().actions():
        title = top.text().replace("&", "")
        for action in _leaves(top.menu()):
            add(action, title)
    for action in window._ribbon.actions():
        if action.menu() is not None:
            for leaf in _leaves(action.menu()):
                add(leaf, "Ribbon")
        else:
            add(action, "Ribbon")
    return found


SOLVED = "space_frame_3d"
"""The solved configuration: static, modal, time history and response spectrum results."""


@pytest.fixture(scope="session")
def solved_run(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    """``space_frame_3d`` saved to a folder and every case run through the analysis CLI."""
    import subprocess

    from opensees_studio.services.persistence import load_project

    folder = tmp_path_factory.mktemp("solved")
    project = load_project(EXAMPLES / f"{SOLVED}.osmodel")
    path = save_project(project, folder / f"{SOLVED}.osmodel")
    out = folder / "results"
    cases = [str(case.id) for case in project.analyses]
    command = [sys.executable, "-m", "opensees_studio.run", "--project", str(path)]
    done = subprocess.run(
        [*command, "--cases", *cases, "--out", str(out)],
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert done.returncode == 0, done.stderr[-2000:]
    return path, out


SECOND = "portal_pushover"
"""The second solved configuration: pushover, modal, influence line and static shell results."""


@pytest.fixture(scope="session")
def second_solved_run(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    """``portal_pushover`` with a shell infill and an influence line case, every case run."""
    import subprocess

    from opensees_studio.core import ShellMITC4Element
    from opensees_studio.core.analysis import InfluenceLineCase, StaticCase
    from opensees_studio.core.sections import ElasticMembranePlateSection
    from opensees_studio.services.persistence import load_project

    folder = tmp_path_factory.mktemp("second")
    project = load_project(EXAMPLES / f"{SECOND}.osmodel")
    project.sections.append(ElasticMembranePlateSection(id=99, E=25e9, nu=0.2, h=0.15))
    project.elements.append(ShellMITC4Element(id=99, nodes=(1, 2, 4, 3), section_id=99))
    project.analyses.append(InfluenceLineCase(id=99, name="Beam line", path=[3], stations=4))
    # Shell contours are drawn from a static result.
    project.analyses.append(StaticCase(id=98, name="Lateral", pattern_ids=[1]))
    path = save_project(project, folder / f"{SECOND}.osmodel")
    out = folder / "results"
    cases = [str(case.id) for case in project.analyses]
    command = [sys.executable, "-m", "opensees_studio.run", "--project", str(path)]
    done = subprocess.run(
        [*command, "--cases", *cases, "--out", str(out)],
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert done.returncode == 0, done.stderr[-2000:]
    return path, out


@dataclass
class Config:
    """A model the commands are driven on, and how to put it back."""

    name: str
    path: Path | None
    results_dir: Path | None = None

    def load(self, window: Any) -> None:
        from opensees_studio.services.result_store import load_manifest, load_results

        window.results_view.drop() if hasattr(window.results_view, "drop") else None
        window.results.clear()
        vm = window._vm
        if self.path is None:
            vm.new_project(ndm=3, ndf=6)
        else:
            vm.open(self.path)
        self.solved: list[Any] = []
        if self.results_dir is not None:
            entries = load_manifest(self.results_dir)["cases"]
            self.solved = [load_results(entry, self.results_dir) for entry in entries]
            for results in self.solved:
                window.results_view.on_case_finished(results)
            window.results_view.on_finished(self.solved[0])
        vm.undo_stack.clear()
        window._canvas.selection.clear()
        QApplication.processEvents()


def _selections(project: Project) -> list[tuple[str, set[int], set[int]]]:
    nodes = [n.id for n in project.nodes]
    frames = [e.id for e in project.elements if len(e.nodes) == 2]
    shells = [e.id for e in project.elements if len(e.nodes) >= 3]
    out: list[tuple[str, set[int], set[int]]] = [("nothing", set(), set())]
    if len(nodes) >= 2:
        out.append(("two joints", set(nodes[:2]), set()))
    if frames:
        out.append(("frames", set(), set(frames[:3])))
    if shells:
        out.append(("a shell", set(), set(shells[:1])))
    if nodes and frames:
        out.append(("joints and frames", set(nodes[:3]), set(frames[:3])))
    return out


@dataclass
class Outcome:
    key: str
    selection: str
    enabled: bool
    trace: Trace = field(default_factory=Trace)
    errors: list[str] = field(default_factory=list)
    exception: str | None = None
    changed: bool = False
    undo_entries: int = 0
    undone_to_same: bool = True
    said: bool = False
    new_windows: list[str] = field(default_factory=list)


def _visible_docks(window: Any) -> frozenset[str]:
    from PySide6.QtWidgets import QDockWidget

    docks = window.findChildren(QDockWidget)
    return frozenset(d.objectName() or d.windowTitle() for d in docks if not d.isHidden())


def _visible_top_levels() -> set[int]:
    return {id(w) for w in QApplication.topLevelWidgets() if w.isVisible()}


def drive(window: Any, key: str, action: QAction, trace: Trace, caplog: Any, mode: str) -> Outcome:
    """Trigger ``action``, answer what it opens, and record what happened to the model."""
    vm = window._vm
    trace.clear()
    caplog.clear()
    before = _project_json(vm.project)
    console = window._console.toPlainText()
    view = (window.display.dock, window.display.mode, _visible_docks(window))
    tops = _visible_top_levels()
    exception = None
    try:
        action.trigger()
        QApplication.processEvents()
        # A window the command left open (a non-modal dialog, a results window) is
        # answered the same way, then closed.
        for widget in QApplication.topLevelWidgets():
            if widget.isVisible() and id(widget) not in tops and widget is not window:
                if isinstance(widget, QDialog):
                    trace.dialogs.append(type(widget).__name__)
                    pressed = _press(widget, ACCEPT_ROLES) if mode == "ok" else None
                    if not pressed and widget.isVisible():
                        widget.reject()
                QApplication.processEvents()
    except Exception as error:  # reported below
        exception = f"{type(error).__name__}: {error}"
    new_windows = [
        type(w).__name__
        for w in QApplication.topLevelWidgets()
        if w.isVisible() and id(w) not in tops and w is not window
    ]
    for widget in QApplication.topLevelWidgets():
        if widget.isVisible() and id(widget) not in tops and widget is not window:
            widget.close()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    after = _project_json(vm.project) if vm.project is not None else ""
    if os.environ.get("AUDIT_DIFF") and after != before:
        import difflib

        diff = difflib.unified_diff(before.splitlines(), after.splitlines(), lineterm="", n=1)
        print(f"--- {key}", *list(diff)[:60], sep="\n", file=sys.stderr)
    entries = vm.undo_stack.count() if vm.project is not None else 0
    undone = True
    if entries:
        while vm.undo_stack.canUndo():
            vm.undo_stack.undo()
        undone = _project_json(vm.project) == before
    errors = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
    said = bool(
        trace.spawned  # the run or check it started reports for itself
        or trace.dialogs
        or trace.boxes
        or trace.inputs
        or trace.status
        or new_windows
        or window._console.toPlainText() != console
        # a results dock, a view of the canvas, a panel raised
        or (window.display.dock, window.display.mode, _visible_docks(window)) != view
    )
    copied = Trace(*(list(getattr(trace, n)) for n in ("dialogs", "boxes", "inputs", "spawned")))
    copied.status = list(trace.status)
    return Outcome(
        key,
        "",
        True,
        copied,
        errors,
        exception,
        after != before,
        entries,
        undone,
        said,
        new_windows,
    )


def _select(window: Any, action: QAction, nodes: set[int], elements: set[int]) -> None:
    if nodes or elements:
        window._canvas.selection.set_selection(set(nodes), set(elements))
    else:
        window._canvas.selection.clear()
    window._refresh_action_enablement()
    # Some menus enable their commands when they open (the Select menu).
    for menu in action.associatedObjects():
        if hasattr(menu, "aboutToShow"):
            menu.aboutToShow.emit()
    QApplication.processEvents()


def _radio_siblings(action: QAction) -> list[QAction]:
    """The actions ticked one at a time with ``action`` (a group, or a menu of ticks)."""
    if not action.isCheckable():
        return []
    group = action.actionGroup()
    if group is not None and group.isExclusive():
        return list(group.actions())
    for menu in action.associatedObjects():
        if hasattr(menu, "actions") and hasattr(menu, "aboutToShow"):
            ticks = [a for a in menu.actions() if not a.isSeparator()]
            radio = len(ticks) > 1 and all(a.isCheckable() for a in ticks)
            if radio and sum(a.isChecked() for a in ticks) == 1:
                return ticks
    return []


def _enabled_with(
    window: Any, config: Config, key: str, action: QAction | None
) -> tuple[QAction | None, str | None]:
    """The command and the first selection, or the result on screen, that enables it."""
    for name, nodes, elements in _selections(window._vm.project):
        if shiboken6.isValid(action):
            _select(window, action, nodes, elements)  # type: ignore[arg-type]
        if not shiboken6.isValid(action):
            # A menu that rebuilds its items when it opens (Select by pattern,
            # Open Recent) made a new action for the same command.
            action = command_actions(window).get(key)
            if action is None:
                return None, None
        if action.isEnabled():  # type: ignore[union-attr]
            return action, name
    # A results view is enabled by the kind of result on screen: show
    # each solved case in turn (a mode shape needs the modal case).
    for results in config.solved:
        window.results_view.show(results)
        if not shiboken6.isValid(action):
            action = command_actions(window).get(key)
            if action is None:
                return None, None
        _select(window, action, set(), set())  # type: ignore[arg-type]
        if shiboken6.isValid(action) and action.isEnabled():  # type: ignore[union-attr]
            return action, f"nothing, {type(results).__name__} on screen"
    return action, None


def walk(
    window: Any, config: Config, trace: Trace, caplog: Any, mode: str, part: str
) -> list[Outcome]:
    """Drive every command of the window once on ``config``'s model.

    ``part`` drives only the commands :func:`in_part` gives it, in their order (Paste
    is enabled by the Copy before it).
    """
    outcomes = []
    window.statusBar().messageChanged.connect(lambda text: text and trace.status.append(text))
    only = os.environ.get("AUDIT_ONLY")
    config.load(window)  # the Select by … submenus list what the model holds
    stale = True
    menus = command_menus(window)
    for key, action in command_actions(window).items():
        if not in_part(key, menus[key], part):
            continue
        if key in NOT_DRIVEN or (only and key not in only.split(",")):
            continue
        vm = window._vm
        if stale or vm.project is None or vm.undo_stack.count():
            config.load(window)
            baseline = _project_json(window._vm.project)
            results = window.results.latest
        action, chosen = _enabled_with(window, config, key, action)  # type: ignore[assignment]
        results = window.results.latest  # maybe another case shown to enable it
        if chosen is None or action is None:
            outcomes.append(Outcome(key, "-", False))
            continue
        siblings = _radio_siblings(action)
        previous = next((a for a in siblings if a.isChecked()), None)
        was_checked = action.isChecked()
        outcome = drive(window, key, action, trace, caplog, mode)
        outcome.selection = chosen
        if action.isCheckable():
            if previous is not None and previous is not action:
                previous.trigger()
            elif not siblings and action.isChecked() != was_checked:
                action.trigger()
        outcomes.append(outcome)
        stale = (
            window._vm.project is None
            or _project_json(window._vm.project) != baseline
            or window.results.latest is not results
        )
    return outcomes


def problems(outcome: Outcome, mode: str) -> list[str]:
    """What the audit refuses in one command's outcome."""
    found = []
    if outcome.exception:
        found.append(f"raised {outcome.exception}")
    if outcome.errors:
        found.append(f"logged errors {outcome.errors}")
    errors = [b for b in outcome.trace.boxes if b.startswith(("critical", "box[Critical]"))]
    if errors:
        found.append(f"opened an error box {errors}")
    key = outcome.key
    if key in REPLACES:
        return found
    if key in MAKES and (mode == "ok" or key in MAKES_WITHOUT_A_DIALOG):
        if outcome.undo_entries > 1:
            found.append(f"pushed {outcome.undo_entries} undo entries, not one")
        if not outcome.undone_to_same:
            found.append("undo did not give the model back")
        return found
    if outcome.changed:
        found.append("changed the model")
    if outcome.undo_entries:
        found.append(f"pushed {outcome.undo_entries} undo entr(ies)")
    if not outcome.said and not _silent_ok(key):
        found.append("did nothing and said nothing")
    return found


def _silent_ok(key: str) -> bool:
    return key in SILENT_OK or key.startswith(SILENT_OK_PREFIXES)


def _remove_translators() -> None:
    """No interface translator outlives the test: it filters every event of the session."""
    from opensees_studio.views.i18n import InterfaceTranslator

    app = QApplication.instance()
    for translator in [c for c in app.children() if isinstance(c, InterfaceTranslator)]:
        translator.set_language("en")
        app.removeEventFilter(translator)
        translator.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


CONFIGS = ["empty", "building_office", f"{SOLVED} solved", f"{SECOND} solved"]

#: The walks are cut in parts that CI can run side by side. The wizards of Define are
#: most of the time and need nothing from another command, so they go apart, in halves;
#: the menus of ``building_office``, the longest walk, are cut too, whole menus since a
#: command can enable a later one of its menu.
WIZARDS = ("wizards 1", "wizards 2")
NO_WIZARD = "no wizard"
OFFICE_MENUS = {"file, edit, view": ("File", "Edit", "View"), "define": ("Define",)}
#: The menus named in none of :data:`OFFICE_MENUS` (a new one, the ribbon).
OTHER_MENUS = "other menus"
OK_WALKS = [
    (model, part)
    for model in CONFIGS
    for part in (
        *((*OFFICE_MENUS, OTHER_MENUS) if model == "building_office" else (NO_WIZARD,)),
        *WIZARDS,
    )
]


def is_wizard(key: str) -> bool:
    return key.startswith("define.") and key.endswith("_wizard")


def in_part(key: str, menu: str, part: str) -> bool:
    """Whether a walk of ``part`` drives the command ``key`` of ``menu``: every command is
    driven by exactly one part of a model's walk."""
    if is_wizard(key):
        return part == WIZARDS[sum(key.encode()) % 2]
    if part == NO_WIZARD:
        return True
    if part == OTHER_MENUS:
        return not any(menu in menus for menus in OFFICE_MENUS.values())
    return menu in OFFICE_MENUS.get(part, ())


def _config(model: str, folder: Path, request: pytest.FixtureRequest) -> Config:
    from opensees_studio.services.persistence import load_project

    if model == "empty":
        return Config(model, None)
    if model == "building_office":
        project = load_project(EXAMPLES / "building_office.osmodel")
        return Config(model, save_project(project, folder / "office.osmodel"))
    fixture = "solved_run" if model.startswith(SOLVED) else "second_solved_run"
    path, out = request.getfixturevalue(fixture)
    return Config(model, path, out)


@pytest.fixture
def audited_window(qtbot, answers) -> Iterator[Any]:  # type: ignore[no-untyped-def]
    from opensees_studio.views.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)
    # Earlier tests of the session leave projects in Open Recent (a shared
    # QSettings): each would open another project instead of the one driven.
    window.files.clear_recent()
    try:
        yield window
    finally:
        window._help_controller.uninstall()
        window.close()
        _remove_translators()


def _check_walk(outcomes: list[Outcome], mode: str, name: str) -> None:
    out = os.environ.get("AUDIT_DUMP")
    if out:
        import json

        with open(f"{out}-{name}-{mode}.json", "w") as handle:
            rows = [o.__dict__ | {"trace": o.trace.__dict__} for o in outcomes]
            json.dump(rows, handle, indent=1)
    failures = [
        f"{o.key} ({o.selection}): {'; '.join(found)}"
        for o in outcomes
        if o.enabled and (found := problems(o, mode))
    ]
    assert not failures, "\n".join(failures)


@pytest.mark.parametrize(("model", "part"), OK_WALKS)
def test_every_menu_command_accepted_leaves_the_model_unchanged(  # type: ignore[no-untyped-def]
    audited_window, caplog, answers, tmp_path, request, model, part
) -> None:
    trace, answer = answers
    answer["mode"] = "ok"
    caplog.set_level(logging.INFO)
    config = _config(model, tmp_path, request)
    outcomes = walk(audited_window, config, trace, caplog, "ok", part)
    _check_walk(outcomes, "ok", f"{model} {part}".replace(" ", "_"))


@dataclass
class Driven:
    """What the cancelled walks drove, for the coverage test after them."""

    seen: set[str] = field(default_factory=set)
    enabled: dict[str, set[str]] = field(default_factory=dict)


@pytest.fixture(scope="module")
def driven() -> Driven:
    """A fixture of the module, so that CI keeps these tests in one process."""
    return Driven()


@pytest.mark.parametrize("model", CONFIGS)
def test_every_menu_command_cancelled_leaves_the_model_unchanged(  # type: ignore[no-untyped-def]
    audited_window, caplog, answers, tmp_path, request, driven, model
) -> None:
    trace, answer = answers
    answer["mode"] = "cancel"
    caplog.set_level(logging.INFO)
    config = _config(model, tmp_path, request)
    outcomes = walk(audited_window, config, trace, caplog, "cancel", NO_WIZARD)
    driven.seen.update(command_actions(audited_window))
    driven.enabled[model] = {o.key for o in outcomes if o.enabled}
    _check_walk(outcomes, "cancel", model.replace(" ", "_"))


@pytest.mark.parametrize("part", WIZARDS)
@pytest.mark.parametrize("model", CONFIGS)
def test_every_wizard_cancelled_leaves_the_model_unchanged(  # type: ignore[no-untyped-def]
    audited_window, caplog, answers, tmp_path, request, model, part
) -> None:
    trace, answer = answers
    answer["mode"] = "cancel"
    caplog.set_level(logging.INFO)
    config = _config(model, tmp_path, request)
    outcomes = walk(audited_window, config, trace, caplog, "cancel", part)
    # The coverage test below leaves the wizards to this one: each is enabled here.
    assert outcomes and all(o.enabled for o in outcomes)
    _check_walk(outcomes, "cancel", f"{model} {part}".replace(" ", "_"))


def test_every_command_was_driven(driven: Driven) -> None:
    """Each command was enabled, and so driven, in at least one configuration.

    The wizards are driven by a test of their own, which asks the same of them.
    """
    if set(driven.enabled) != set(CONFIGS) or os.environ.get("AUDIT_ONLY"):
        pytest.skip("runs after the whole cancelled walk")
    enabled = set().union(*driven.enabled.values())
    seen = {key for key in driven.seen if not is_wizard(key)}
    never = sorted(seen - enabled - set(NOT_DRIVEN) - set(NEVER_ENABLED))
    assert not never, f"never enabled, so never driven: {never}"
    stale = sorted(set(NEVER_ENABLED) & enabled)
    assert not stale, f"listed in NEVER_ENABLED but driven: {stale}"
