"""Steps OpenSees accepts out of balance, and reactions damped on the committed
stiffness, are reported with the result (services.step_balance)."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import (
    LinearTimeSeries,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    StaticCase,
)
from opensees_studio.core.geometry.elements import TrussElement
from opensees_studio.core.materials import Steel01
from opensees_studio.services import load_project
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.report import build_report
from opensees_studio.services.result_store import load_results, write_results
from opensees_studio.services.step_balance import (
    UNBALANCE_LIMIT,
    balance_notes,
    committed_damping_note,
    unbalance_warning,
)

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
FY, E, A, L = 250.0, 200e3, 10.0, 1000.0


def _bar(test: str, max_iter: int) -> tuple[Project, StaticCase]:
    """A Steel01 bar pulled to twice its yield force in ten steps."""
    case = StaticCase(
        id=1, name="pull", pattern_ids=[1], n_steps=10, load_factor_increment=0.1,
        algorithm="Newton", test=test, tolerance=1e-10, max_iter=max_iter,
    )  # fmt: skip
    project = Project(
        ndm=2,
        ndf=2,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=(True,) * 6),
            Node(id=2, coords=(L, 0.0, 0.0), restraint=(False, False, True, True, True, True)),
        ],
        materials=[Steel01(id=1, Fy=FY, E0=E, b=0.02)],
        elements=[TrussElement(id=1, nodes=(1, 2), area=A, material_id=1)],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=2, forces=(2 * FY * A, 0, 0, 0, 0, 0))],
            )
        ],
        analyses=[case],
    )
    return project, case


def test_a_step_accepted_after_one_iteration_past_yield_is_reported() -> None:
    project, case = _bar("FixedNumIter", 1)
    results = OpenSeesRunner(project).run(case)
    notes = balance_notes(results)
    assert len(notes) == 1, results.warnings
    assert "accepted out of balance" in notes[0]
    assert "NormUnbalance" in notes[0] and "step" in notes[0]


def test_the_same_bar_solved_to_convergence_warns_nothing() -> None:
    project, case = _bar("NormDispIncr", 50)
    results = OpenSeesRunner(project).run(case)
    assert balance_notes(results) == []


def test_the_warning_counts_the_steps_and_names_the_worst() -> None:
    ratios = [0.0, 2 * UNBALANCE_LIMIT, 0.5 * UNBALANCE_LIMIT, 0.03]
    text = unbalance_warning(ratios)
    assert text is not None
    assert text.startswith("2 of 4 steps were accepted out of balance")
    assert "3 %, at step 4" in text
    assert unbalance_warning([0.5 * UNBALANCE_LIMIT] * 3) is None
    assert unbalance_warning([2 * UNBALANCE_LIMIT], first_step=1).startswith("1 step was")


def test_an_inelastic_history_damped_on_the_committed_stiffness_carries_the_note(
    tmp_path: Path,
) -> None:
    project = load_project(EXAMPLES / "ex4_portal2d_inelastic_section.osmodel")
    case = next(c for c in project.analyses if c.id == 3)
    assert case.rayleigh_beta_k_comm or case.rayleigh_mode1_damping is not None
    results = OpenSeesRunner(project).run(case, tmp_path)
    assert balance_notes(results) == [committed_damping_note()]


def test_a_converged_pushover_and_an_elastic_history_say_nothing(tmp_path: Path) -> None:
    project = load_project(EXAMPLES / "ex1a_canti2d.osmodel")
    for case in project.analyses:
        if case.type in ("Pushover", "Transient", "Static"):
            results = OpenSeesRunner(project).run(case, tmp_path / str(case.id))
            assert balance_notes(results) == [], (case.id, results.warnings)


def test_the_report_and_the_stored_results_keep_the_warning(tmp_path: Path) -> None:
    project, case = _bar("FixedNumIter", 1)
    results = OpenSeesRunner(project).run(case)
    page = build_report(project, {case.id: results})
    assert f"Warning: {balance_notes(results)[0]}" in page.replace("&#x27;", "'")
    stored = load_results(write_results(results, tmp_path), tmp_path)
    assert balance_notes(stored) == balance_notes(results)


def test_a_result_stored_without_the_notes_still_opens_and_says_nothing(tmp_path: Path) -> None:
    project, case = _bar("FixedNumIter", 1)
    results = OpenSeesRunner(project).run(case)
    results.warnings = []  # as a file written before the check existed
    stored = load_results(write_results(results, tmp_path), tmp_path)
    assert balance_notes(stored) == []
    assert "accepted out of balance" not in build_report(project, {case.id: stored})
