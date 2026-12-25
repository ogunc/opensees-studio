"""Design → Target Displacement on a real pushover: the fibre portal of example 4."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

pytest.importorskip("openseespy")

from opensees_studio.core import ModalCase
from opensees_studio.core.design.nsp_model import NspSettings
from opensees_studio.core.target_spectrum import TargetSpectrum
from opensees_studio.core.units import gravity
from opensees_studio.services.nsp_check import NspError, evaluate, nsp_table
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.persistence import load_project

EXAMPLE = (
    Path(__file__).resolve().parents[2]
    / "examples"
    / "ex4_portal2d_inelastic_fiber_section.osmodel"
)


def _project_and_results():  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLE)
    project.analyses.append(ModalCase(id=90, name="Modes", n_modes=2))
    project.target_spectra.append(
        TargetSpectrum(id=1, name="BSE-2N", kind="asce7_16", sds=1.0, sd1=0.6)
    )
    runner = OpenSeesRunner(project)
    results = {case.id: runner.run(case) for case in project.analyses if case.type != "Transient"}
    push = next(c for c in project.analyses if c.type == "Pushover")
    return project, results, push


def test_the_target_displacement_follows_eq_7_29() -> None:
    project, results, push = _project_and_results()
    settings = NspSettings(pushover_case_id=push.id, target_spectrum_id=1, weight=500.0)
    result = evaluate(project, results, settings)
    g = gravity(project.meta.units)
    expected = result.c0 * result.c1 * result.c2 * result.sa * result.te**2 / (4 * math.pi**2) * g
    assert result.delta_t == pytest.approx(expected, rel=1e-5)
    assert result.ti == pytest.approx(float(results[90].periods[0]))
    assert result.te == pytest.approx(result.ti * math.sqrt(result.ki / result.curve.ke))
    assert result.c0 == 1.0 and result.cm == 1.0  # no storeys: one story
    headers, rows = nsp_table(result)
    assert headers[0] == "Quantity" and rows[-1][0].startswith("Target displacement")


def test_missing_inputs_are_named() -> None:
    project, results, push = _project_and_results()
    with pytest.raises(NspError, match="target spectrum"):
        evaluate(project, results, NspSettings(pushover_case_id=push.id))
    with pytest.raises(NspError, match="pushover case first"):
        evaluate(project, {}, NspSettings(pushover_case_id=push.id, target_spectrum_id=1))


def test_the_report_repeats_the_calculation() -> None:
    from opensees_studio.core.design.settings import DesignSettings
    from opensees_studio.services.report import build_report

    project, results, push = _project_and_results()
    settings = NspSettings(pushover_case_id=push.id, target_spectrum_id=1, weight=500.0)
    project.design = DesignSettings(nsp=settings)
    html = build_report(project, results)
    assert "Target displacement — ASCE 41-23 Nonlinear Static Procedure" in html
    assert "Eq. 7-29" in html


def test_the_report_lists_the_hinges_of_steel_members() -> None:
    from opensees_studio.core.design.settings import DesignSettings, SteelMemberDesign
    from opensees_studio.services.report import build_report

    project, results, push = _project_and_results()
    settings = NspSettings(pushover_case_id=push.id, target_spectrum_id=1, weight=500.0)
    shapes = {"column": "W14X311", "beam": "W24X84"}
    members = [
        SteelMemberDesign(element_id=e.id, shape=shapes["beam" if e.name == "Beam" else "column"])
        for e in project.elements
    ]
    project.design = DesignSettings(nsp=settings, members=members)
    html = build_report(project, results)
    assert "Hinges of steel beams and columns at δt — AISC 342-22" in html
    assert "C2.2 line" in html and "C3.6" in html
