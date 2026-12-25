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


@pytest.mark.parametrize("example", sorted(PINNED))
def test_results_match_the_snapshot(example: str) -> None:
    """One example per test, so that several processes share them."""
    current = snap.run_project(snap.EXAMPLES / f"{example}.osmodel")
    changes = snap.compare({example: PINNED[example]}, {example: current})
    assert not changes, "results changed:\n" + snap._report(changes)
    failed = [
        f"case {c}: {fp['message']}" for c, fp in current.items() if fp.get("kind") == "error"
    ]
    assert not failed, failed
