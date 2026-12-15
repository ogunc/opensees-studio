"""Energy balance of a time-history run (issue #442)."""

from __future__ import annotations

from pathlib import Path

import pytest

from opensees_studio.core import Project, TransientCase
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.persistence import load_project
from opensees_studio.services.report import build_report
from opensees_studio.services.report_i18n import translate_html

pytest.importorskip("openseespy")

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


def _with_energy(stem: str, **changes: object) -> tuple[Project, TransientCase]:
    project = load_project(EXAMPLES / f"{stem}.osmodel")
    case = next(c for c in project.analyses if isinstance(c, TransientCase))
    case = case.model_copy(update={"energy_balance": True, **changes})
    project.analyses = [case if c.id == case.id else c for c in project.analyses]
    return project, case


def test_an_elastic_cantilever_under_an_earthquake_closes_the_balance(tmp_path: Path) -> None:
    project, case = _with_energy("ex1a_canti2d_eq")
    results = OpenSeesRunner(project).run(case, results_dir=tmp_path)
    energy = results.energy()
    assert energy is not None
    assert len(energy.time) == results.n_steps + 1
    assert energy.input[-1] > 0.0
    assert energy.damping[-1] > 0.0
    assert not energy.damping_from_balance
    assert energy.relative_error() < 0.01
    # The terms are independent: the damping is the Rayleigh forces' work,
    # not what is left over, and still the four add up to the input.
    assert energy.relative_error() < 1e-6


def test_an_isolated_frame_closes_the_balance(tmp_path: Path) -> None:
    project, case = _with_energy("isolated_portal2d")
    results = OpenSeesRunner(project).run(case, results_dir=tmp_path)
    energy = results.energy()
    assert energy is not None
    assert energy.deformation[-1] > 0.0
    assert energy.relative_error() < 0.01


def test_modal_damping_takes_the_damping_from_the_balance(tmp_path: Path) -> None:
    project, case = _with_energy("isolated_portal2d", modal_damping=0.05, modal_damping_modes=1)
    results = OpenSeesRunner(project).run(case, results_dir=tmp_path)
    energy = results.energy()
    assert energy is not None
    assert energy.damping_from_balance
    assert energy.relative_error() == pytest.approx(0.0, abs=1e-12)


def test_a_case_without_the_option_records_no_energy(tmp_path: Path) -> None:
    project, case = _with_energy("ex1a_canti2d_eq", energy_balance=False, n_steps=20)
    results = OpenSeesRunner(project).run(case, results_dir=tmp_path)
    assert results.energy() is None


def test_the_report_lists_the_energy_in_spanish(tmp_path: Path) -> None:
    project, case = _with_energy("ex1a_canti2d_eq", n_steps=200)
    results = OpenSeesRunner(project).run(case, results_dir=tmp_path)
    page = build_report(project, [results])
    assert "Kinetic energy" in page
    spanish = translate_html(page, "es")
    assert "Balance de energía" in spanish
    assert "Energía cinética" in spanish
