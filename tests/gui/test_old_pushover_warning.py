"""Opening a pushover result stored before 0.0.84 says the case must run again.

The project and its stored result are ``tests/data/old_pushover`` (a result file
without the per-step load factor, as 0.0.83 wrote it). File → Open offers the
stored results; once they are loaded the Results panel carries the warning, the
console says it once, and the force diagram repeats it under its settings
instead of presenting the straight beam as a result.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from PySide6.QtWidgets import QMessageBox

from opensees_studio.core.combinations import model_fingerprint
from opensees_studio.services import load_project
from opensees_studio.services.batch import STORED_NAME
from opensees_studio.services.element_forces import STALE_PUSHOVER_NOTE

FIXTURE = Path(__file__).resolve().parents[1] / "data" / "old_pushover"


def _copy(tmp_path: Path) -> Path:
    """The fixture beside a fresh batch marker for the model as it is today."""
    target = tmp_path / "portal.osmodel"
    shutil.copy(FIXTURE / "portal.osmodel", target)
    store = tmp_path / "portal_batch_results"
    shutil.copytree(FIXTURE / "portal_store", store)
    marker = {"fingerprint": model_fingerprint(load_project(target)), "finished_at": "0.0.83"}
    (store / STORED_NAME).write_text(json.dumps(marker), encoding="utf-8")
    return target


@pytest.mark.gui
def test_an_old_pushover_file_asks_to_be_run_again(
    qtbot: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from opensees_studio.views.main_window import MainWindow

    monkeypatch.setattr(
        QMessageBox, "question", staticmethod(lambda *_a, **_k: QMessageBox.StandardButton.Yes)
    )
    mw = MainWindow()
    qtbot.addWidget(mw)
    assert mw.files.open_project(_copy(tmp_path))

    panel = mw.results_view.panel
    assert not panel._warning.isHidden()
    assert STALE_PUSHOVER_NOTE in panel._warning.text()
    console = mw._console.toPlainText()
    assert console.count(STALE_PUSHOVER_NOTE) == 1, "said once, when the file is loaded"

    mw.display.show_force_diagram()
    view = mw.display.dock.widget()
    assert STALE_PUSHOVER_NOTE in view.note()
    # Showing the case again does not repeat the message in the console.
    mw.results_view.show(mw.results.latest)
    assert mw._console.toPlainText().count(STALE_PUSHOVER_NOTE) == 1


@pytest.mark.gui
def test_a_current_pushover_result_carries_no_warning(qtbot: Any) -> None:
    from opensees_studio.services.result_store import load_manifest, load_results
    from opensees_studio.views.main_window import MainWindow

    store = FIXTURE / "portal_store"
    (entry,) = load_manifest(store)["cases"]
    results = load_results(entry, store)
    results.load_factor = [0.0] * (results.n_steps + 1)
    mw = MainWindow()
    qtbot.addWidget(mw)
    mw._vm.adopt(load_project(FIXTURE / "portal.osmodel"))
    mw.results.keep(mw._vm.project, results)
    mw.results_view.show(results)
    assert mw.results_view.panel._warning.isHidden()
    mw.display.show_force_diagram()
    assert mw.display.dock.widget().note() == ""
