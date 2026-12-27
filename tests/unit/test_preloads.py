"""``core.preloads``: the static cases that run before a case, oldest first."""

from __future__ import annotations

import pytest

from opensees_studio.core import ModalCase, StaticCase
from opensees_studio.core.preloads import preload_history, preload_pattern_ids


def _case(cid: int, *preloads: int) -> StaticCase:
    return StaticCase(
        id=cid, name=f"C{cid}", pattern_ids=[10 * cid], preload_case_ids=list(preloads)
    )


def test_a_chain_runs_oldest_first() -> None:
    cases = [_case(1, 2), _case(2, 3), _case(3)]
    assert [c.id for c in preload_history(cases, cases[0])] == [3, 2]
    assert preload_pattern_ids(cases, cases[0]) == [30, 20]


def test_a_shared_preload_runs_once() -> None:
    cases = [_case(1, 2, 4), _case(2, 3), _case(3), _case(4, 3)]
    assert [c.id for c in preload_history(cases, cases[0])] == [3, 2, 4]


def test_a_case_without_preloads_has_no_history() -> None:
    assert preload_history([_case(1)], _case(1)) == []


def test_a_cycle_is_refused() -> None:
    cases = [_case(1, 2), _case(2, 3), _case(3, 1)]
    with pytest.raises(ValueError, match="creates a cycle"):
        preload_history(cases, cases[0])


def test_a_missing_preload_is_refused() -> None:
    with pytest.raises(ValueError, match="missing AnalysisCase id=9"):
        preload_history([_case(1, 9)], _case(1, 9))


def test_a_preload_must_be_static() -> None:
    cases = [_case(1, 2), ModalCase(id=2, name="M")]
    with pytest.raises(TypeError, match="StaticCase"):
        preload_history(cases, cases[0])
