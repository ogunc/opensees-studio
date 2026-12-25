"""Commands for analysis case management."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from opensees_studio.commands.base import ProjectCommand
from opensees_studio.core.analysis import ResponseSpectrumCase, ScaleKey

if TYPE_CHECKING:
    from opensees_studio.core.design.settings import DesignSettings
    from opensees_studio.viewmodels import ProjectViewModel


class ReplaceDirectAnalysisCasesCommand(ProjectCommand):
    """Swap the Direct Analysis Method cases for a new set and store the design basis.

    Every case and combination carrying a ``direct_analysis`` tag goes; ``cases``
    and ``combinations`` are appended; the design settings become ``settings``.
    One undo step restores all of it.
    """

    def __init__(
        self,
        vm: ProjectViewModel,
        cases: list[Any],
        settings: DesignSettings,
        combinations: list[Any] | None = None,
    ) -> None:
        super().__init__(vm, f"Generate {len(cases)} direct analysis case(s)")
        self._cases = list(cases)
        self._combinations = list(combinations or [])
        self._settings = settings
        self._old_cases: list[Any] = []
        self._old_combinations: list[Any] = []
        self._old_settings: DesignSettings | None = None

    def redo(self) -> None:
        self._old_cases = list(self.project.analyses)
        self._old_combinations = list(self.project.combinations)
        self._old_settings = self.project.design
        kept = [c for c in self.project.analyses if getattr(c, "direct_analysis", None) is None]
        existing = {c.id for c in kept}
        clash = [c.id for c in self._cases if c.id in existing]
        if clash:
            raise ValueError(f"Analysis case id {clash[0]} already exists.")
        combinations = [c for c in self.project.combinations if c.direct_analysis is None]
        taken = {c.id for c in combinations}
        clash = [c.id for c in self._combinations if c.id in taken]
        if clash:
            raise ValueError(f"Combination id {clash[0]} already exists.")
        self.project.analyses[:] = [*kept, *self._cases]
        self.project.combinations[:] = [*combinations, *self._combinations]
        self.project.design = self._settings
        self._notify()

    def undo(self) -> None:
        self.project.analyses[:] = self._old_cases
        self.project.combinations[:] = self._old_combinations
        self.project.design = self._old_settings
        self._notify()


class AddAnalysisCasesCommand(ProjectCommand):
    """Add one or more analysis cases."""

    def __init__(self, vm: ProjectViewModel, cases: list[Any], *, text: str | None = None) -> None:
        super().__init__(vm, text or f"Add {len(cases)} analysis case(s)")
        self._cases = list(cases)

    def redo(self) -> None:
        existing = {c.id for c in self.project.analyses}
        for case in self._cases:
            if case.id in existing:
                raise ValueError(f"Analysis case id {case.id} already exists.")
        self.project.analyses.extend(self._cases)
        self._notify()

    def undo(self) -> None:
        ids = {c.id for c in self._cases}
        self.project.analyses[:] = [c for c in self.project.analyses if c.id not in ids]
        self._notify()


class DeleteAnalysisCasesCommand(ProjectCommand):
    """Remove a set of analysis cases."""

    def __init__(self, vm: ProjectViewModel, case_ids: set[int]) -> None:
        super().__init__(vm, f"Delete {len(case_ids)} analysis case(s)")
        self._case_ids = set(case_ids)
        self._removed: list[tuple[int, Any]] = []

    def redo(self) -> None:
        self._removed = [
            (i, c) for i, c in enumerate(self.project.analyses) if c.id in self._case_ids
        ]
        self.project.analyses[:] = [c for c in self.project.analyses if c.id not in self._case_ids]
        self._notify()

    def undo(self) -> None:
        for i, c in self._removed:
            self.project.analyses.insert(min(i, len(self.project.analyses)), c)
        self._removed.clear()
        self._notify()


class RenameAnalysisCaseCommand(ProjectCommand):
    """Rename one analysis case, without touching anything else about it."""

    def __init__(self, vm: ProjectViewModel, case_id: int, name: str) -> None:
        super().__init__(vm, f"Rename analysis case {case_id}")
        self._case_id = case_id
        self._name = name
        self._old = ""
        self._index: int | None = None

    def redo(self) -> None:
        for i, c in enumerate(self.project.analyses):
            if c.id == self._case_id:
                self._old = c.name
                self._index = i
                self.project.analyses[i] = c.model_copy(update={"name": self._name})
                self._notify()
                return
        raise KeyError(f"Analysis case with id={self._case_id} not found.")

    def undo(self) -> None:
        if self._index is not None:
            case = self.project.analyses[self._index]
            self.project.analyses[self._index] = case.model_copy(update={"name": self._old})
        self._notify()


class UpdateAnalysisCaseCommand(ProjectCommand):
    """Replace an analysis case at a given id."""

    def __init__(self, vm: ProjectViewModel, new_case: Any) -> None:
        super().__init__(vm, f"Edit analysis case {new_case.id}")
        self._new = new_case
        self._old: Any | None = None
        self._index: int | None = None

    def redo(self) -> None:
        for i, c in enumerate(self.project.analyses):
            if c.id == self._new.id:
                self._old = c
                self._index = i
                self.project.analyses[i] = self._new
                self._notify()
                return
        raise KeyError(f"Analysis case with id={self._new.id} not found.")

    def undo(self) -> None:
        if self._old is not None and self._index is not None:
            self.project.analyses[self._index] = self._old
        self._notify()


class SetSpectrumScaleFactorsCommand(ProjectCommand):
    """Set the scale factor of response spectrum cases as one undo step.

    A key is a case id, or ``(case id, DOF)`` for another direction of the case.
    """

    def __init__(self, vm: ProjectViewModel, factors: dict[ScaleKey, float]) -> None:
        cases = {key if isinstance(key, int) else key[0] for key in factors}
        super().__init__(vm, f"Scale {len(cases)} response spectrum case(s)")
        self._factors = dict(factors)
        self._old: dict[int, Any] = {}

    def redo(self) -> None:
        self._old = {}
        for i, case in enumerate(self.project.analyses):
            if not isinstance(case, ResponseSpectrumCase):
                continue
            wanted = {
                case.direction if isinstance(key, int) else key[1]: value
                for key, value in self._factors.items()
                if case.id == (key if isinstance(key, int) else key[0])
            }
            if wanted:
                self._old[i] = case
                self.project.analyses[i] = case.with_scale_factors(wanted)
        self._notify()

    def undo(self) -> None:
        for i, case in self._old.items():
            self.project.analyses[i] = case
        self._notify()
