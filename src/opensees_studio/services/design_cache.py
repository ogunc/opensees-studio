"""The last steel and concrete frame checks, kept so the design commands do not run them again.

Steel Frame Check, Display Steel Ratios, the calculation memory and the report
each want the :class:`~opensees_studio.services.steel_design.DesignReport` of the
same model, results and settings, and a check of a warehouse takes seconds.
:func:`steel_frame_report` answers the repeated ones from here, and
:func:`concrete_frame_report` does the same for the Concrete Frame Check.

A report is kept against everything it is computed from: the whole project as
it is now (its JSON, so a change anywhere, a combination or a member override
included, is a new check), the design settings and the very results objects of
each case (by identity, and held here so an identity is never reused). The
report is shared between the callers, which only read it.
"""

from __future__ import annotations

import hashlib
from collections import OrderedDict
from collections.abc import Callable, Mapping
from typing import Any

from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.services.concrete_design import ConcreteReport, concrete_frame_check
from opensees_studio.services.steel_design import DesignReport, steel_frame_check

#: How many checks of each kind are kept: one per settings tried in the dialog is plenty.
KEPT = 4

_Kept = OrderedDict[tuple[Any, ...], tuple[Any, tuple[Any, ...]]]
_steel: _Kept = OrderedDict()
_concrete: _Kept = OrderedDict()


def _key(
    project: Any, results: Mapping[int, Any], settings: DesignSettings | None
) -> tuple[Any, ...]:
    model = hashlib.sha256(project.model_dump_json().encode()).hexdigest()
    cases = tuple(sorted((int(cid), id(found)) for cid, found in results.items()))
    chosen = (settings or DesignSettings()).model_dump_json()
    return model, cases, chosen


def _ask(
    kept: _Kept,
    check: Callable[[], Any],
    project: Any,
    results: Mapping[int, Any],
    settings: DesignSettings | None,
) -> Any:
    key = _key(project, results, settings)
    found = kept.get(key)
    if found is not None:
        kept.move_to_end(key)
        return found[0]
    report = check()
    kept[key] = (report, tuple(results.values()))
    while len(kept) > KEPT:
        kept.popitem(last=False)
    return report


def steel_frame_report(
    project: Any,
    results: Mapping[int, Any],
    settings: DesignSettings | None = None,
    *,
    progress: Callable[[int, int], None] | None = None,
) -> DesignReport:
    """:func:`~opensees_studio.services.steel_design.steel_frame_check`, kept for the next ask.

    ``progress`` is passed to the check (not called when the report is kept).
    """
    report: DesignReport = _ask(
        _steel,
        lambda: steel_frame_check(project, results, settings, progress=progress),
        project,
        results,
        settings,
    )
    return report


def concrete_frame_report(
    project: Any, results: Mapping[int, Any], settings: DesignSettings | None = None
) -> ConcreteReport:
    """:func:`~opensees_studio.services.concrete_design.concrete_frame_check`, kept likewise."""
    report: ConcreteReport = _ask(
        _concrete,
        lambda: concrete_frame_check(project, results, settings),
        project,
        results,
        settings,
    )
    return report


def forget() -> None:
    """Drop every kept check (results deleted, another project open)."""
    _steel.clear()
    _concrete.clear()
