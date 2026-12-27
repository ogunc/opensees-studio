"""The Design menu on models each of its checks can act on, with their results (slice I6).

``test_menu_command_audit.py`` drives every command on four models; most checks that came
from the fork find nothing to check there (no tower, no tank, no bridge, no shear wall), so
their windows open empty. Here every command of the Design menu runs on solved examples of
those structures, accepted unedited: the model keeps its bytes, nothing is
pushed, raised or logged, and the windows named for a model have rows. The windows that need settings no example
stores are opened on stored ones in ``test_design_settings_kept.py``.
"""

# ruff: noqa: F811  (the fixtures imported from the menu audit)
from __future__ import annotations

import logging
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QDialog, QTableWidget

from opensees_studio.services.persistence import load_project, save_project
from tests.gui import test_menu_command_audit as audit
from tests.gui.test_menu_command_audit import (  # noqa: F401
    EXAMPLES,
    Config,
    _session_settings_kept,
    answers,
    audited_window,
    command_actions,
    drive,
    problems,
)

pytestmark = pytest.mark.gui

#: Example -> the structure it is there for, and the windows that must have rows on it.
MODELS: dict[str, tuple[str, set[str]]] = {
    "tower_lattice_30m": ("a tower", {"tower_check", "member_classification"}),
    "elevated_tank_200m3": ("a tank on legs", {"tank_check", "ground_tank"}),
    "truss_bridge_60m": ("a truss bridge", {"bridge_check", "bridge_live_load"}),
    "footbridge_72ft": ("a footbridge", {"u_frames", "bridge_check"}),
    "girder_bridge_2span": ("a girder bridge", {"girder_check"}),
    "concrete_tank_2cells": ("a concrete tank", {"concrete_tank", "mats"}),
    "coupled_shell_wall": ("coupled walls of shells", {"concrete_walls"}),
    "seaoc_v4_e1_smf_line1": ("a special moment frame", {"connections", "base_plates"}),
    "seaoc_v4_e3_brbf": ("buckling-restrained braces", {"brb_braces"}),
    "seaoc_v4_e4_spsw": ("a plate shear wall", {"joint_connections"}),
    "seaoc_v4_e5_ebf": ("an eccentrically braced frame", {"live_load_reduction"}),
    "seaoc_v4_e8_smf_base": ("column bases", {"base_plates", "footings"}),
    "nscm_ejemplo_iii": ("a concrete building", {"footings", "storey_checks"}),
}


def solved(model: str, folder: Path) -> Config:
    project = load_project(EXAMPLES / f"{model}.osmodel")
    path = save_project(project, folder / f"{model}.osmodel")
    out = folder / "results"
    command = [sys.executable, "-m", "opensees_studio.run", "--project", str(path)]
    cases = [str(case.id) for case in project.analyses]
    done = subprocess.run(
        [*command, "--cases", *cases, "--out", str(out)],
        capture_output=True, text=True, timeout=600,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr[-2000:]
    return Config(model, path, out)


@pytest.fixture
def recorder(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """The rows of the tables of every window the audit answers, read before it does."""
    rows: list[int] = []
    press = audit._press

    def recorded(dialog: QDialog, roles: tuple[Any, ...]) -> bool | None:
        rows.extend(table.rowCount() for table in dialog.findChildren(QTableWidget))
        return press(dialog, roles)

    monkeypatch.setattr(audit, "_press", recorded)
    return rows


@pytest.mark.parametrize("model", list(MODELS))
def test_the_design_menu_leaves_a_solved_model_unchanged(  # type: ignore[no-untyped-def]
    audited_window, caplog, answers, tmp_path, recorder, model
) -> None:
    trace, answer = answers
    answer["mode"] = "ok"
    caplog.set_level(logging.INFO)
    config = solved(model, tmp_path)
    config.load(audited_window)
    failures, filled = [], set()
    for key, action in command_actions(audited_window).items():
        if not key.startswith("design.") or not action.isEnabled():
            continue
        recorder.clear()
        outcome = drive(audited_window, key, action, trace, caplog, "ok")
        if any(recorder):
            filled.add(key.removeprefix("design."))
        failures += [f"{key}: {found}" for found in problems(outcome, "ok")]
        if outcome.changed or outcome.undo_entries:
            config.load(audited_window)
    empty = MODELS[model][1] - filled
    assert not empty, f"windows without a row: {sorted(empty)}"
    assert not failures, "\n".join(failures)
