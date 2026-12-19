"""What the user sees follows the display units, in every unit system.

``frame_2d`` of :mod:`tests.integration._unit_models` is built in every unit
system the application offers and its static case is solved through the analysis
CLI. In the window, through the application's own unit change (Options → Set
Display Units, :meth:`UnitsController.set_display`):

- the model built in any system and shown in SI (m, N) shows the tables the SI
  model shows: the same headers, and every number equal to 1e-9;
- the SI model shown in any system shows the tables that system's own model
  shows, and the units of every header are that system's labels;
- the deformed shape's peak, the force diagram's unit, the unit picker of the
  status bar, the exported table (full precision) and the report's results
  chapter follow the display units;
- a display change never changes the model: everything but ``display_units``
  keeps its bytes, and the model's own system stays.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from opensees_studio.core import UnitSystem
from opensees_studio.core.units import labels_for, unit_system_label
from opensees_studio.services import save_project
from opensees_studio.services.result_store import load_manifest, load_results
from tests.integration._unit_models import SI, build

pytestmark = pytest.mark.gui

RELATIVE = 1e-9
SYSTEMS = list(UnitSystem)


@pytest.fixture(scope="module")
def solved(tmp_path_factory: pytest.TempPathFactory) -> dict[UnitSystem, tuple[Path, Any]]:
    """``frame_2d`` in every system, saved, with its static case solved."""
    folder = tmp_path_factory.mktemp("display_units")
    out: dict[UnitSystem, tuple[Path, Any]] = {}
    for units in SYSTEMS:
        path = save_project(build("frame_2d", units), folder / f"frame-{units.name}.osmodel")
        results_dir = folder / f"frame-{units.name}"
        command = [sys.executable, "-m", "opensees_studio.run", "--project", str(path)]
        done = subprocess.run(
            [*command, "--cases", "1", "--out", str(results_dir)],
            capture_output=True,
            text=True,
            timeout=600,
        )
        assert done.returncode == 0, done.stderr[-2000:]
        entry = load_manifest(results_dir)["cases"][0]
        out[units] = (path, load_results(entry, results_dir))
    return out


@pytest.fixture(scope="module")
def window(qapp):  # type: ignore[no-untyped-def]
    from opensees_studio.views.main_window import MainWindow

    mw = MainWindow()
    yield mw
    mw._help_controller.uninstall()
    mw.close()
    mw.deleteLater()
    # Now, not inside the next test: a render window freed in another test's
    # first render is what crashed the GUI suite before (slice 4).
    from PySide6.QtCore import QCoreApplication, QEvent

    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def _show(window: Any, path: Path, results: Any, display: UnitSystem) -> None:
    window.results.clear()
    window._vm.open(path)
    window.results_view.on_finished(results)
    window.units.set_display(display)


def _tables(window: Any) -> list[tuple[str, list[str], list[list[Any]]]]:
    """Every table of the results panel: title, headers, raw cells."""
    panel = window.results_view.panel
    out = []
    for index in range(panel._tabs.count()):
        panel._tabs.setCurrentIndex(index)
        for table in panel.tables():
            out.append((table.title, list(table.columns), [list(r) for r in table.rows]))
    panel._tabs.setCurrentIndex(0)
    return out


def _same_numbers(a: list[Any], b: list[Any], where: str) -> None:
    """Cell by cell: text equal, numbers to RELATIVE of the column's peak."""
    assert len(a) == len(b), where
    numeric = [i for i, cell in enumerate(a[0]) if isinstance(cell, float)] if a else []
    peaks = {i: max(abs(float(row[i])) for row in a) or 1.0 for i in numeric}
    for row_a, row_b in zip(a, b, strict=True):
        for i, (x, y) in enumerate(zip(row_a, row_b, strict=True)):
            if i in peaks:
                assert abs(float(x) - float(y)) <= RELATIVE * peaks[i], (where, i, x, y)
            else:
                assert x == y, (where, i, x, y)


def _units_of(headers: list[str]) -> set[str]:
    return {m for h in headers for m in re.findall(r"\[([^\]]+)\]", h)}


def _without_display_units(text: str) -> dict[str, Any]:
    data = json.loads(text)
    data["meta"].pop("display_units", None)
    return data


def _compare(first: list[Any], second: list[Any]) -> None:
    # Displacements, reactions and element forces, each with numbers in it.
    assert len(first) >= 3 and all(rows for _, _, rows in first), [t[0] for t in first]
    assert [t[0] for t in first] == [t[0] for t in second]
    for (title, head_a, rows_a), (_, head_b, rows_b) in zip(first, second, strict=True):
        assert head_a == head_b, title
        _same_numbers(rows_a, rows_b, title)


@pytest.mark.parametrize("units", [u for u in SYSTEMS if u is not SI], ids=lambda u: u.name)
def test_any_model_shown_in_si_shows_the_si_tables(window, solved, units: UnitSystem) -> None:  # type: ignore[no-untyped-def]
    _show(window, *solved[SI], SI)
    reference = _tables(window)
    _show(window, *solved[units], SI)
    assert window._vm.project.meta.units is units
    _compare(_tables(window), reference)


@pytest.mark.parametrize("units", [u for u in SYSTEMS if u is not SI], ids=lambda u: u.name)
def test_the_si_model_shown_in_any_system_shows_that_systems_tables(  # type: ignore[no-untyped-def]
    window, solved, units: UnitSystem, tmp_path: Path
) -> None:
    from opensees_studio.services.persistence import _project_json
    from opensees_studio.services.report import _results_section

    _show(window, *solved[units], units)
    reference = _tables(window)
    reference_csv = window.results_view.panel.export_current(tmp_path / "own.csv")
    reference_report = _results_section(solved[units][1], window._vm.project)

    path, results = solved[SI]
    _show(window, path, results, SI)
    before = _project_json(window._vm.project)
    window.units.set_display(units)
    shown = _tables(window)
    _compare(shown, reference)

    labels = labels_for(units)
    allowed = {labels.length, labels.force, labels.moment, labels.stress, labels.rotation}
    headers = [h for _, columns, _ in shown for h in columns]
    assert _units_of(headers) <= allowed | {"rad"}, _units_of(headers)
    assert labels.length in _units_of(headers) and labels.force in _units_of(headers)

    # The status bar's picker names the system; the model is the same model.
    assert window.units.combo.currentText() == unit_system_label(units)
    after = _project_json(window._vm.project)
    assert window._vm.project.meta.units is SI
    assert window._vm.project.meta.display_units is units
    assert _without_display_units(after) == _without_display_units(before)

    # The exported table carries every digit, in the display units.
    exported = window.results_view.panel.export_current(tmp_path / "shown.csv")
    own = reference_csv.read_text(encoding="utf-8").splitlines()
    got = exported.read_text(encoding="utf-8").splitlines()
    assert got[0] == own[0]
    for line_a, line_b in zip(got[1:], own[1:], strict=True):
        for x, y in zip(line_a.split(","), line_b.split(","), strict=True):
            try:
                assert float(x) == pytest.approx(float(y), rel=1e-9, abs=1e-12), (x, y)
            except ValueError:
                assert x == y

    # The report's results chapter is the one the system's own model prints.
    assert _results_section(results, window._vm.project) == reference_report


@pytest.mark.parametrize("units", SYSTEMS, ids=lambda u: u.name)
def test_the_docks_follow_the_display_units(window, solved, units: UnitSystem) -> None:  # type: ignore[no-untyped-def]
    path, results = solved[SI]
    _show(window, path, results, SI)
    labels = labels_for(units)
    window.display.show_deformed()
    window.units.set_display(units)
    peak = window.display.dock.widget()._peak_label.text()
    assert peak.endswith(f" {labels.length}"), peak
    window.display.show_force_diagram()
    view = window.display.dock.widget()
    unit = view._units_label.text()
    assert labels.moment in unit or labels.force in unit, unit
    window.display.back_to_model()
