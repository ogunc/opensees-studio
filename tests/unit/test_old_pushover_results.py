"""A pushover result stored before 0.0.84 says its span forces are not known.

``tests/data/old_pushover`` holds a portal whose pushover pushes the frame with a
uniform load on the beam in the same reference pattern, and its result stored as
0.0.83 wrote it (``portal_store``, no per-step ``load_factor``; ``make_fixture.py`` made it). The
result opens, its beam is drawn straight, and both the results view and the force
diagram are told to say that the case must be run again.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("h5py")

from opensees_studio.services import load_project
from opensees_studio.services.element_diagrams import element_applied_loads
from opensees_studio.services.element_forces import (
    STALE_PUSHOVER_NOTE,
    span_loads_known,
    stale_pushover_note,
)
from opensees_studio.services.result_store import load_manifest, load_results

FIXTURE = Path(__file__).resolve().parents[1] / "data" / "old_pushover"
STORE = FIXTURE / "portal_store"


@pytest.fixture
def old() -> tuple[object, object]:
    project = load_project(FIXTURE / "portal.osmodel")
    (entry,) = load_manifest(STORE)["cases"]
    return project, load_results(entry, STORE)


def test_the_stored_file_has_no_load_factor(old: tuple[object, object]) -> None:
    project, results = old
    assert results.load_factor is None  # type: ignore[attr-defined]
    assert not span_loads_known(project, results, -1)  # type: ignore[arg-type]


def test_an_old_pushover_with_span_loads_asks_to_be_run_again(old: tuple[object, object]) -> None:
    project, results = old
    note = stale_pushover_note(project, results)  # type: ignore[arg-type]
    assert note == STALE_PUSHOVER_NOTE
    assert "Run the case again" in note
    # The member diagram window says the same instead of blaming the time series.
    _segments, _points, text = element_applied_loads(project, results, 3)  # type: ignore[arg-type]
    assert text == STALE_PUSHOVER_NOTE


def test_no_note_once_the_load_factor_is_known(old: tuple[object, object]) -> None:
    project, results = old
    results.load_factor = np.linspace(0.0, 1.0, results.n_steps + 1)  # type: ignore[attr-defined]
    assert stale_pushover_note(project, results) == ""  # type: ignore[arg-type]


def test_no_note_when_the_reference_pattern_has_no_span_load(old: tuple[object, object]) -> None:
    project, results = old
    project.load_patterns[0].element_loads = []  # type: ignore[attr-defined]
    assert stale_pushover_note(project, results) == ""  # type: ignore[arg-type]


def test_no_note_for_other_results(old: tuple[object, object]) -> None:
    project, _results = old
    assert stale_pushover_note(project, None) == ""  # type: ignore[arg-type]
    assert stale_pushover_note(project, object()) == ""  # type: ignore[arg-type]
