"""ProjectViewModel — Qt-aware adapter holding the current project + undo stack.

Two distinct change signals:
- ``projectChanged(Project | None)`` — the *identity* changed (open, new, close)
- ``modelMutated()`` — the same project's contents changed (commands)

Views typically connect to both: ``projectChanged`` triggers a full
re-bind (re-attach renderer, reset camera); ``modelMutated`` triggers
a re-paint without losing camera/selection state.
"""

from __future__ import annotations

import contextlib
from pathlib import Path

from PySide6.QtCore import QObject, Signal, Slot
from PySide6.QtGui import QUndoStack

from opensees_studio.core import (
    Project,
    UnitSystem,
    ensure_dead_load_case,
    ensure_default_slab_section,
)
from opensees_studio.core.default_materials import default_materials as build_default_materials
from opensees_studio.core.section_materials import sync_material_links
from opensees_studio.diagnostics.performance import perf
from opensees_studio.services import (
    discard_run_snapshot,
    load_project,
    newer_run_snapshot,
    run_snapshot_path,
    save_project,
    write_run_snapshot,
)


class ProjectViewModel(QObject):
    """Holds the current Project, its file path, dirty state, and undo stack."""

    projectChanged = Signal(object)  # emits Project | None
    modelMutated = Signal()  # same project, mutated by a command
    dirtyChanged = Signal(bool)
    noticePosted = Signal(str)  # one-line persistence notices (record migration, sidecars)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._project: Project | None = None
        self._path: Path | None = None
        self._dirty: bool = False

        self._undo_stack = QUndoStack(self)
        # Keep dirty in sync with the stack: clean index ⇒ saved baseline.
        self._undo_stack.cleanChanged.connect(self._on_stack_clean_changed)
        # Connected first, so every later listener of an edit, undo or redo
        # (the model lock among them) sees the sections already updated.
        self._undo_stack.indexChanged.connect(self._sync_material_links)

    @Slot(int)
    def _sync_material_links(self, _index: int = 0) -> None:
        """Sections made of a material follow it (core.section_materials)."""
        if self._project is not None:
            sync_material_links(self._project)

    @Slot(bool)
    def _on_stack_clean_changed(self, clean: bool) -> None:
        # Guard against the late-fire that Qt sends during destruction.
        with contextlib.suppress(RuntimeError):
            self._set_dirty(not clean)

    # ── read ─────────────────────────────────────────────────────────
    @property
    def project(self) -> Project | None:
        return self._project

    @property
    def path(self) -> Path | None:
        return self._path

    @property
    def is_dirty(self) -> bool:
        return self._dirty

    @property
    def undo_stack(self) -> QUndoStack:
        return self._undo_stack

    # ── lifecycle ────────────────────────────────────────────────────
    def new_project(
        self,
        ndm: int = 3,
        ndf: int = 6,
        *,
        dead_case: bool = False,
        units: UnitSystem | None = None,
        default_materials: bool = False,
    ) -> None:
        # No pre-loaded frame section: Draw Frame creates a default one on its
        # first use. A 3D project with the default materials also gets the
        # 20 cm slab of 4000 psi concrete, so Draw Shell works at once. ``default_materials`` adds the steels, concretes and
        # masonry of core.default_materials (File → New and New Model ask for
        # them); without it the project starts empty, which keeps commands,
        # tests and round-trips predictable.
        # ``dead_case`` adds the DEAD case (self weight of the frames plus a
        # linear static analysis that runs it): every model File → New makes
        # starts with it, so drawing a frame and pressing Run already gives a
        # gravity result.
        self._retire_run_snapshot()
        self._project = Project(ndm=ndm, ndf=ndf)
        if units is not None:
            # File → New Model: the units chosen before anything is drawn.
            self._project.meta.units = units
        if default_materials:
            # File → New: the steels, concretes and masonry of
            # core.default_materials, in the units just chosen.
            self._project.materials.extend(
                build_default_materials(self._project.next_material_id(), self._project.meta.units)
            )
            if ndm == 3:
                ensure_default_slab_section(self._project)
        if dead_case:
            ensure_dead_load_case(self._project)
        self._path = None
        self._undo_stack.clear()
        self._set_dirty(False)
        self.projectChanged.emit(self._project)

    def open(self, path: str | Path) -> None:
        path = Path(path)
        project = load_project(path, on_notice=self.noticePosted.emit)
        self._retire_run_snapshot()
        self._project = project
        self._sync_material_links()
        self._path = path
        self._undo_stack.clear()
        self._set_dirty(False)
        self.projectChanged.emit(self._project)

    def adopt(self, project: Project) -> None:
        """Make ``project`` (built by an importer) the current, never-saved project.

        It has no file yet, so it starts dirty: closing it asks before the
        import is thrown away.
        """
        self._project = project
        self._sync_material_links()
        self._path = None
        self._undo_stack.clear()
        self._set_dirty(True)
        self.projectChanged.emit(self._project)

    def save(self, path: str | Path | None = None) -> Path:
        if self._project is None:
            raise RuntimeError("No project to save.")
        target = Path(path) if path is not None else self._path
        if target is None:
            raise ValueError("No path provided and no current path.")
        previous = self._path
        out = save_project(
            self._project, target, on_notice=self.noticePosted.emit, previous_path=previous
        )
        self._path = out
        self._undo_stack.setClean()
        self._set_dirty(False)
        # The saved file now carries everything the snapshot held.
        discard_run_snapshot(out)
        if previous != out:
            discard_run_snapshot(previous)
        return out

    def close(self) -> None:
        discard_run_snapshot(self._path)
        self._project = None
        self._path = None
        self._undo_stack.clear()
        self._set_dirty(False)
        self.projectChanged.emit(None)

    # ── pre-run snapshot (crash recovery) ───────────────────────────
    @property
    def run_snapshot_path(self) -> Path:
        """Where the pre-run snapshot of the current project goes."""
        return run_snapshot_path(self._path)

    def write_run_snapshot(self) -> Path:
        """Write the crash-recovery snapshot of the current project (atomic)."""
        if self._project is None:
            raise RuntimeError("No project to snapshot.")
        return write_run_snapshot(self._project, self._path)

    def pending_run_snapshot(self) -> Path | None:
        """A snapshot newer than the current project file, if any."""
        if self._path is None:
            return None
        return newer_run_snapshot(self._path)

    def restore_run_snapshot(self) -> Path:
        """Load the pending snapshot as unsaved changes of the current project.

        The project path is kept, the undo stack starts fresh and the
        project is marked dirty, so the user decides when (and whether)
        the recovered state overwrites the file.
        """
        snapshot = self.pending_run_snapshot()
        if snapshot is None:
            raise RuntimeError("No pending run snapshot to restore.")
        self._project = load_project(snapshot, on_notice=self.noticePosted.emit)
        self._undo_stack.clear()
        self._set_dirty(True)
        self.projectChanged.emit(self._project)
        return snapshot

    def discard_run_snapshot(self) -> bool:
        """Delete the current project's snapshot, if there is one."""
        return discard_run_snapshot(self._path)

    def _retire_run_snapshot(self) -> None:
        """The project being replaced (New, Open) takes its snapshot with it.

        Called only once the replacement is certain: a cancelled prompt or a
        failed load keeps the current project, and with it the snapshot.
        """
        if self._project is not None:
            discard_run_snapshot(self._path)

    # ── command application ─────────────────────────────────────────
    def apply_command(self, command) -> bool:  # type: ignore[no-untyped-def]
        """Push a :class:`ProjectCommand` to the undo stack and execute it.

        Returns ``False``, and pushes nothing, when the command says it would
        change nothing (``changes_nothing``): an unedited dialog leaves no undo
        entry and does not mark the project as changed.
        """
        if self._project is None:
            raise RuntimeError("Cannot apply a command without an active project.")
        unchanged = getattr(command, "changes_nothing", None)
        if unchanged is not None and unchanged():
            return False
        check = getattr(command, "check", None)
        if check is not None:
            check()  # before the push: an error raised in redo() is lost
        with perf.span(f"command.{type(command).__name__}"):
            self._undo_stack.push(command)
        return True

    def mark_dirty(self) -> None:
        self._set_dirty(True)

    def _set_dirty(self, value: bool) -> None:
        if self._dirty != value:
            self._dirty = value
            self.dirtyChanged.emit(value)
