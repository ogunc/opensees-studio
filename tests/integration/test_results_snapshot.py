"""Every example's results match their pinned snapshot.

``tools/results_snapshot.py`` runs each project in ``examples/`` through the
analysis CLI and reduces each case to a fingerprint (see its docstring). A
quantity that moved by more than ``RTOL`` fails here, with the before and after:
pin an intended change with ``--write --reason`` (which records it in
``docs/results-changes.md``) and announce it under *Results changed* in the
CHANGELOG.
"""

from __future__ import annotations

import pytest

pytest.importorskip("openseespy")

from opensees_studio.services import load_project
from tests.integration._case_params import ONE_CASE_AT_A_TIME, example_params
from tools import results_snapshot as snap

pytestmark = pytest.mark.slow

PINNED = snap.load_pinned()


def test_every_example_is_pinned() -> None:
    examples = {
        path.stem for path in snap.EXAMPLES.glob("*.osmodel") if load_project(path).analyses
    }
    assert examples == {name for name, cases in PINNED.items() if cases}, (
        "pin new examples with --write"
    )
    assert {path.stem for path in snap.EXAMPLES.glob("*.osmodel")} == set(PINNED)


@pytest.mark.parametrize("example", ONE_CASE_AT_A_TIME)
def test_every_case_of_a_split_example_is_pinned(example: str) -> None:
    """The snapshot test sees one case of it at a time: neither side may have another."""
    cases = load_project(snap.EXAMPLES / f"{example}.osmodel").analyses
    assert {str(c.id) for c in cases} == set(PINNED[example])


@pytest.mark.parametrize(("example", "only"), example_params(PINNED))
def test_results_match_the_snapshot(example: str, only: int | None) -> None:
    """One example per test, or one case, so that several processes share them."""
    cases = None if only is None else [only]
    current = snap.run_project(snap.EXAMPLES / f"{example}.osmodel", cases)
    pinned = {c: fp for c, fp in PINNED[example].items() if only is None or c == str(only)}
    changes = snap.compare({example: pinned}, {example: current})
    assert not changes, "results changed:\n" + snap._report(changes)
    failed = [
        f"case {c}: {fp['message']}" for c, fp in current.items() if fp.get("kind") == "error"
    ]
    assert not failed, failed
