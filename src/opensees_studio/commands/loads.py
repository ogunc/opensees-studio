"""Commands that apply nodal, distributed and point element loads.

If the project has no time series and no plain pattern yet, this
module ensures a default pair (LinearTimeSeries id=1 +
PlainLoadPattern id=1) gets created as part of the same undoable step.

Each command takes a ``mode``: ``"add"`` appends the new loads, ``"replace"``
first removes the loads of the same kind that the target joints or elements
already have in that pattern, and ``"delete"`` only removes them. Undo puts the
removed loads back where they were.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from opensees_studio.commands.base import ProjectCommand, restore_project, snapshot_project
from opensees_studio.core import (
    DEFAULT_PATTERN_NAME,
    FRAME_ELEMENT_CLASSES,
    NodalLoad,
    PlainLoadPattern,
    PointElementLoad,
    TemperatureLoad,
    TimeSeries,
    TrapezoidalElementLoad,
    UniformElementLoad,
    find_plain_pattern,
    make_default_pattern,
    make_default_time_series,
)
from opensees_studio.core.load_axes import global_to_local
from opensees_studio.core.load_removal import Scope, count_loads, remove_loads

if TYPE_CHECKING:
    from opensees_studio.viewmodels import ProjectViewModel

#: What a load command does to the loads already on its targets.
LOAD_MODES = ("add", "replace", "delete")


def _check_mode(mode: str) -> str:
    if mode not in LOAD_MODES:
        raise ValueError(f"Unknown load mode {mode!r}: use one of {', '.join(LOAD_MODES)}.")
    return mode


class AddNodalLoadsCommand(ProjectCommand):
    """Apply a force vector to a set of nodes within an existing pattern.

    If ``pattern_id`` is ``None`` the command falls back to (or creates)
    a default ``PlainLoadPattern(id=1)`` paired with a default
    ``LinearTimeSeries(id=1)``.
    """

    def __init__(
        self,
        vm: ProjectViewModel,
        node_ids: set[int],
        forces: tuple[float, float, float, float, float, float],
        pattern_id: int | None = None,
        new_pattern_name: str | None = None,
        new_ts_type: str = "Linear",
        mode: str = "add",
    ) -> None:
        verb = {"add": "Apply", "replace": "Replace", "delete": "Delete"}[_check_mode(mode)]
        super().__init__(vm, f"{verb} load on {len(node_ids)} node(s)")
        self._node_ids = set(node_ids)
        self._forces = forces
        self._pattern_id = pattern_id
        self._new_pattern_name = new_pattern_name
        self._new_ts_type = new_ts_type  # "Linear" or "Constant"
        self._mode = mode
        self._created_ts: TimeSeries | None = None
        self._created_pattern: PlainLoadPattern | None = None
        self._added_loads: list[tuple[int, NodalLoad]] = []  # (pattern_id, load)
        #: (pattern id, the pattern's nodal loads before a replace / delete).
        self._before: tuple[int, list[NodalLoad]] | None = None

    # ── helpers ──────────────────────────────────────────────────────
    def _resolve_pattern(self) -> PlainLoadPattern:
        if self._pattern_id is not None:
            for pat in self.project.load_patterns:
                if pat.id == self._pattern_id and isinstance(pat, PlainLoadPattern):
                    return pat
            raise ValueError(f"Plain pattern id={self._pattern_id} not found.")
        # No pattern requested. When the caller supplied a name, always
        # create a fresh pattern (letting the user stack several named
        # patterns on the same project — useful for moment-curvature
        # where "RefMoment" must stay separate from a gravity pattern).
        # With no name, reuse an existing plain pattern if one is there.
        if self._new_pattern_name is None:
            existing = find_plain_pattern(self.project)
            if existing is not None:
                return existing
        # Need to create both ts + pattern. The TimeSeries kind follows the
        # caller's requested type so constant axial preloads don't get a
        # ramping Linear factor by accident (see core.defaults).
        name = self._new_pattern_name or DEFAULT_PATTERN_NAME
        self._created_ts = make_default_time_series(
            self.project.next_time_series_id(), kind=self._new_ts_type, name=name
        )
        self.project.time_series.append(self._created_ts)
        self._created_pattern = make_default_pattern(
            self.project.next_pattern_id(), self._created_ts.id, name=name
        )
        self.project.load_patterns.append(self._created_pattern)
        return self._created_pattern

    # ── do/undo ──────────────────────────────────────────────────────
    def redo(self) -> None:
        pattern = self._resolve_pattern()
        if self._mode != "add":
            self._before = (pattern.id, list(pattern.nodal_loads))
            pattern.nodal_loads[:] = [
                load for load in pattern.nodal_loads if load.node_id not in self._node_ids
            ]
        if self._mode != "delete":
            for nid in sorted(self._node_ids):
                load = NodalLoad(node_id=nid, forces=self._forces)
                pattern.nodal_loads.append(load)
                self._added_loads.append((pattern.id, load))
        self._notify()

    def undo(self) -> None:
        # Remove the loads we added (by identity).
        for pid, load in self._added_loads:
            for pat in self.project.load_patterns:
                if pat.id == pid and isinstance(pat, PlainLoadPattern):
                    pat.nodal_loads[:] = [x for x in pat.nodal_loads if x is not load]
                    break
        self._added_loads.clear()
        if self._before is not None:
            pid, loads = self._before
            for pat in self.project.load_patterns:
                if pat.id == pid and isinstance(pat, PlainLoadPattern):
                    pat.nodal_loads[:] = loads
                    break
            self._before = None
        # Roll back any infrastructure we created.
        if (
            self._created_pattern is not None
            and self._created_pattern in self.project.load_patterns
        ):
            self.project.load_patterns.remove(self._created_pattern)
            self._created_pattern = None
        if self._created_ts is not None and self._created_ts in self.project.time_series:
            self.project.time_series.remove(self._created_ts)
            self._created_ts = None
        self._notify()


class _ElementLoadCommand(ProjectCommand):
    """Shared pattern handling for the element-load commands.

    Same pattern-resolution strategy as :class:`AddNodalLoadsCommand`:
    reuses an existing plain pattern, or creates a default one, and undo
    rolls that infrastructure back together with the loads.
    """

    #: Name of the ``PlainLoadPattern`` list the subclass appends to.
    _list_name: str

    def __init__(
        self, vm: ProjectViewModel, text: str, pattern_id: int | None, mode: str = "add"
    ) -> None:
        if _check_mode(mode) != "add":
            text = ("Replace" if mode == "replace" else "Delete") + text.removeprefix("Apply")
        super().__init__(vm, text)
        self._pattern_id = pattern_id
        self._mode = mode
        self._created_ts: TimeSeries | None = None
        self._created_pattern: PlainLoadPattern | None = None
        self._added_loads: list[tuple[int, Any]] = []
        #: (pattern id, the pattern's list before a replace / delete).
        self._before: tuple[int, list[Any]] | None = None

    def _resolve_pattern(self) -> PlainLoadPattern:
        if self._pattern_id is not None:
            for pat in self.project.load_patterns:
                if pat.id == self._pattern_id and isinstance(pat, PlainLoadPattern):
                    return pat
            raise ValueError(f"Plain pattern id={self._pattern_id} not found.")
        existing = find_plain_pattern(self.project)
        if existing is not None:
            return existing
        self._created_ts = make_default_time_series(self.project.next_time_series_id())
        self.project.time_series.append(self._created_ts)
        self._created_pattern = make_default_pattern(
            self.project.next_pattern_id(), self._created_ts.id
        )
        self.project.load_patterns.append(self._created_pattern)
        return self._created_pattern

    def _make_loads(self) -> list[Any]:
        raise NotImplementedError

    def _target_ids(self) -> set[int]:
        """The elements whose loads of this kind a replace or delete removes."""
        raise NotImplementedError

    def redo(self) -> None:
        loads = self._make_loads() if self._mode != "delete" else []
        pattern = self._resolve_pattern()
        target = getattr(pattern, self._list_name)
        if self._mode != "add":
            ids = self._target_ids()
            self._before = (pattern.id, list(target))
            target[:] = [x for x in target if x.element_id not in ids]
        for load in loads:
            target.append(load)
            self._added_loads.append((pattern.id, load))
        self._notify()

    def undo(self) -> None:
        for pid, load in self._added_loads:
            for pat in self.project.load_patterns:
                if pat.id == pid and isinstance(pat, PlainLoadPattern):
                    target = getattr(pat, self._list_name)
                    # By identity: two loads on the same element can be equal.
                    target[:] = [x for x in target if x is not load]
                    break
        self._added_loads.clear()
        if self._before is not None:
            pid, before = self._before
            for pat in self.project.load_patterns:
                if pat.id == pid and isinstance(pat, PlainLoadPattern):
                    getattr(pat, self._list_name)[:] = before
                    break
            self._before = None
        if (
            self._created_pattern is not None
            and self._created_pattern in self.project.load_patterns
        ):
            self.project.load_patterns.remove(self._created_pattern)
            self._created_pattern = None
        if self._created_ts is not None and self._created_ts in self.project.time_series:
            self.project.time_series.remove(self._created_ts)
            self._created_ts = None
        self._notify()


class AddElementLoadsCommand(_ElementLoadCommand):
    """Apply a uniform distributed load (wy, wz, wx) to a set of elements."""

    _list_name = "element_loads"

    def __init__(
        self,
        vm: ProjectViewModel,
        element_ids: set[int],
        wy: float = 0.0,
        wz: float = 0.0,
        wx: float = 0.0,
        pattern_id: int | None = None,
        global_vector: tuple[float, float, float] | None = None,
        mode: str = "add",
    ) -> None:
        super().__init__(
            vm, f"Apply distributed load to {len(element_ids)} element(s)", pattern_id, mode
        )
        self._element_ids = set(element_ids)
        self._wy = wy
        self._wz = wz
        self._wx = wx
        #: When given, ``wy/wz/wx`` are ignored and each member gets the
        #: projection of this global (Fx, Fy, Fz) vector on its own axes.
        self._global_vector = global_vector

    def _target_ids(self) -> set[int]:
        return self._element_ids

    def _make_loads(self) -> list[Any]:
        if self._global_vector is not None:
            loads = []
            for eid in self._element_ids:
                wx, wy, wz = global_to_local(self.project, eid, self._global_vector)
                loads.append(UniformElementLoad(element_id=eid, wy=wy, wz=wz, wx=wx))
            return loads
        return [
            UniformElementLoad(element_id=eid, wy=self._wy, wz=self._wz, wx=self._wx)
            for eid in self._element_ids
        ]


class AddPointElementLoadsCommand(_ElementLoadCommand):
    """Apply a concentrated load (py, pz, px) inside a set of frame elements.

    ``positions`` maps each element id to the load position as a fraction of
    that element's length from end i, so an absolute distance can be turned
    into a different fraction on each member by the caller. Only beam-column
    elements (``FRAME_ELEMENT_CLASSES``) take the load; any other id is refused
    before anything is changed.
    """

    _list_name = "point_loads"

    def __init__(
        self,
        vm: ProjectViewModel,
        positions: dict[int, float],
        py: float = 0.0,
        pz: float = 0.0,
        px: float = 0.0,
        pattern_id: int | None = None,
        global_vector: tuple[float, float, float] | None = None,
        mode: str = "add",
    ) -> None:
        super().__init__(vm, f"Apply point load to {len(positions)} element(s)", pattern_id, mode)
        self._positions = dict(positions)
        self._py = py
        self._pz = pz
        self._px = px
        #: Global (Fx, Fy, Fz), projected on each member's local axes.
        self._global_vector = global_vector

    def _target_ids(self) -> set[int]:
        return set(self._positions)

    def _make_loads(self) -> list[Any]:
        by_id = {el.id: el for el in self.project.elements}
        not_frames = sorted(
            eid for eid in self._positions if not isinstance(by_id.get(eid), FRAME_ELEMENT_CLASSES)
        )
        if not_frames:
            raise ValueError(
                "A point load needs a frame (beam-column) element; not one: "
                + ", ".join(str(eid) for eid in not_frames)
            )
        loads = []
        for eid, x in sorted(self._positions.items()):
            if self._global_vector is None:
                py, pz, px = self._py, self._pz, self._px
            else:
                px, py, pz = global_to_local(self.project, eid, self._global_vector)
            loads.append(PointElementLoad(element_id=eid, py=py, pz=pz, px=px, x=x))
        return loads


class AddTrapezoidalElementLoadsCommand(_ElementLoadCommand):
    """Apply the same trapezoidal / partial-span load to a set of frame elements.

    ``values`` are the ``TrapezoidalElementLoad`` fields other than
    ``element_id`` (relative distances and the local end values). Only
    beam-column elements take it; any other id is refused before anything changes.
    """

    _list_name = "distributed_loads"

    def __init__(
        self,
        vm: ProjectViewModel,
        element_ids: set[int],
        values: dict[str, float],
        pattern_id: int | None = None,
        global_start: tuple[float, float, float] | None = None,
        global_end: tuple[float, float, float] | None = None,
        mode: str = "add",
    ) -> None:
        super().__init__(
            vm, f"Apply trapezoidal load to {len(element_ids)} element(s)", pattern_id, mode
        )
        self._element_ids = set(element_ids)
        self._values = dict(values)
        if (global_start is None) != (global_end is None):
            raise ValueError("A global trapezoidal load needs both end vectors.")
        #: Global (Fx, Fy, Fz) at the start and end of the loaded span.
        self._global_start = global_start
        self._global_end = global_end

    def _target_ids(self) -> set[int]:
        return self._element_ids

    def _make_loads(self) -> list[Any]:
        by_id = {el.id: el for el in self.project.elements}
        not_frames = sorted(
            eid
            for eid in self._element_ids
            if not isinstance(by_id.get(eid), FRAME_ELEMENT_CLASSES)
        )
        if not_frames:
            raise ValueError(
                "A distributed load needs a frame (beam-column) element; not one: "
                + ", ".join(str(eid) for eid in not_frames)
            )
        if self._global_start is not None and self._global_end is not None:
            start_values: dict[str, float] = {}
            end_values: dict[str, float] = {}
            loads = []
            for eid in sorted(self._element_ids):
                wx_start, wy_start, wz_start = global_to_local(
                    self.project, eid, self._global_start
                )
                wx_end, wy_end, wz_end = global_to_local(self.project, eid, self._global_end)
                start_values.update(wx_start=wx_start, wy_start=wy_start, wz_start=wz_start)
                end_values.update(wx_end=wx_end, wy_end=wy_end, wz_end=wz_end)
                loads.append(
                    TrapezoidalElementLoad(
                        element_id=eid,
                        x_start=self._values["x_start"],
                        x_end=self._values["x_end"],
                        **start_values,
                        **end_values,
                    )
                )
            return loads
        return [
            TrapezoidalElementLoad(element_id=eid, **self._values)
            for eid in sorted(self._element_ids)
        ]


class AddPatternLoadsCommand(_ElementLoadCommand):
    """Append prebuilt loads to one list of a Plain pattern (surface, floor, imposed).

    ``list_name`` is the ``PlainLoadPattern`` field (``surface_loads``,
    ``floor_loads``, ``imposed_displacements``); with no ``pattern_id`` the
    first Plain pattern is used, or a default one is created (and removed on
    undo), as for the other load commands.
    """

    def __init__(
        self,
        vm: ProjectViewModel,
        list_name: str,
        loads: list[Any],
        pattern_id: int | None = None,
        *,
        text: str | None = None,
    ) -> None:
        super().__init__(vm, text or f"Add {len(loads)} {list_name.replace('_', ' ')}", pattern_id)
        self._list_name = list_name
        self._loads = list(loads)

    def _make_loads(self) -> list[Any]:
        return list(self._loads)


class AddTemperatureLoadsCommand(_ElementLoadCommand):
    """Apply a temperature change (uniform and gradients) to a set of frame elements."""

    _list_name = "temperature_loads"

    def __init__(
        self,
        vm: ProjectViewModel,
        element_ids: set[int],
        *,
        alpha: float,
        uniform: float = 0.0,
        gradient_y: float = 0.0,
        gradient_z: float = 0.0,
        pattern_id: int | None = None,
        mode: str = "add",
    ) -> None:
        super().__init__(
            vm, f"Apply temperature load to {len(element_ids)} element(s)", pattern_id, mode
        )
        self._element_ids = set(element_ids)
        self._values = {
            "alpha": alpha,
            "uniform": uniform,
            "gradient_y": gradient_y,
            "gradient_z": gradient_z,
        }

    def _target_ids(self) -> set[int]:
        return self._element_ids

    def _make_loads(self) -> list[Any]:
        return [
            TemperatureLoad(element_id=eid, **self._values) for eid in sorted(self._element_ids)
        ]


class DeleteLoadsCommand(ProjectCommand):
    """Edit → Delete Loads: remove loads by type, pattern and selection, in one undo step."""

    def __init__(self, vm: ProjectViewModel, kinds: set[str], scope: Scope) -> None:
        super().__init__(vm, "Delete loads")
        self._kinds = set(kinds)
        self._scope = scope
        self._before: dict[str, Any] | None = None
        self.removed: dict[str, int] = {}

    def changes_nothing(self) -> bool:
        return not any(count_loads(self.project, self._kinds, self._scope).values())

    def redo(self) -> None:
        self._before = snapshot_project(self.project)
        self.removed = remove_loads(self.project, self._kinds, self._scope)
        self._notify()

    def undo(self) -> None:
        if self._before is not None:
            restore_project(self.project, self._before)
        self._notify()
