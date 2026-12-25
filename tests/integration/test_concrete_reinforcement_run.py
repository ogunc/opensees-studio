"""Design → Concrete Reinforcement Design on solved models: the bars it saves pass the check."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

pytest.importorskip("openseespy")

from opensees_studio.core.design.rc_detail_model import RcBeamDetail, RcColumnDetail
from opensees_studio.core.design.settings import DesignLoadSet, DesignSettings
from opensees_studio.services import load_project
from opensees_studio.services.concrete_design import concrete_frame_check
from opensees_studio.services.concrete_reinforcement import apply_design, design_reinforcement
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.rc_detail_sections import bar
from opensees_studio.services.verification.design_concrete import ACI_B as B
from opensees_studio.services.verification.design_concrete import ACI_FC as FC
from opensees_studio.services.verification.design_concrete import ACI_FY as FY
from opensees_studio.services.verification.design_concrete import ACI_H as H
from opensees_studio.services.verification.design_concrete import ACI_SPAN as SPAN
from opensees_studio.services.verification.design_concrete import ACI_W as W
from opensees_studio.services.verification.design_concrete import aci_beam_project

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


def test_simply_supported_beam_gets_its_bottom_steel_at_midspan() -> None:
    project = aci_beam_project()
    results = {1: OpenSeesRunner(project).run(project.analyses[0])}
    report = design_reinforcement(project, results, DesignSettings())
    assert [r.status for r in report.rows] == ["OK", "OK"]
    detail = report.rows[0].detail
    assert isinstance(detail, RcBeamDetail) and detail.top_is_positive_y
    # Member 1 runs from the support to midspan: its j end carries w L² / 8.
    mu = abs(W) * SPAN**2 / 8
    d = H - detail.cover - bar(detail.bottom[2].bar, project.meta.units).diameter / 2
    a_req = 0.85 * FC * B / FY * (d - math.sqrt(d * d - 2 * mu / (0.9 * 0.85 * FC * B)))
    area = detail.bottom[2].n * bar(detail.bottom[2].bar, project.meta.units).area
    assert a_req <= area <= a_req * 1.5
    assert report.rows[0].required["bottom j"] == pytest.approx(a_req, rel=0.05)
    assert detail.top[0].n == 2  # no hogging: two bars to hold the stirrups
    designed = apply_design(DesignSettings(), report)
    check = concrete_frame_check(project.model_copy(update={"design": designed}), results, designed)
    assert all(m.status == "OK" for m in check.members)
    assert all(m.section.endswith("(designed bars)") for m in check.members)


def test_the_rnc07_example_is_designed_and_passes_its_check() -> None:
    project = load_project(EXAMPLES / "rnc07_ejemplo_iii.osmodel")
    results = {c.id: OpenSeesRunner(project).run(c) for c in project.analyses if c.type == "Static"}
    assert project.design is not None
    settings = project.design.model_copy(
        update={
            "load_sets": [
                DesignLoadSet(source="combination", ref_id=c.id)
                for c in project.combinations
                if c.combination_type != "Envelope"
            ]
        }
    )
    report = design_reinforcement(project, results, settings)
    assert len(report.rows) == 84 and all(r.status == "OK" for r in report.rows)
    kinds = {type(r.detail) for r in report.rows}
    assert kinds == {RcBeamDetail, RcColumnDetail}
    designed = apply_design(settings, report)
    check = concrete_frame_check(project.model_copy(update={"design": designed}), results, designed)
    assert all(m.status == "OK" for m in check.members)
    assert 0.8 < max(m.ratio for m in check.members) <= 1.0


def test_the_report_prints_the_designed_bars_in_both_languages() -> None:
    from opensees_studio.services.report import build_report
    from opensees_studio.services.report_i18n import translate_html

    project = aci_beam_project()
    results = {1: OpenSeesRunner(project).run(project.analyses[0])}
    designed = apply_design(DesignSettings(), design_reinforcement(project, results))
    page = build_report(project.model_copy(update={"design": designed}), results)
    assert "Concrete frame members — ACI 318-25" in page
    assert "Designed" in page and "(designed bars)" not in page
    spanish = translate_html(page, "es")
    assert "Elementos de pórtico de concreto — ACI 318-25" in spanish
    assert "Flexión M3 con carga axial" in spanish or "Cortante V2" in spanish


def test_the_nscm_example_is_designed_as_a_special_moment_frame() -> None:
    """SDC D: Chapter 18 bars and hoops, then every member and joint passes its check."""
    from opensees_studio.services.design_cache import concrete_frame_report
    from opensees_studio.services.report import build_report
    from opensees_studio.services.report_i18n import translate_html

    project = load_project(EXAMPLES / "nscm_ejemplo_iii.osmodel")
    assert project.design is not None and project.design.concrete is not None
    assert project.design.concrete.frame_system == "special"
    results = {c.id: OpenSeesRunner(project).run(c) for c in project.analyses if c.type == "Static"}
    settings = project.design.model_copy(
        update={
            "load_sets": [
                DesignLoadSet(source="combination", ref_id=c.id)
                for c in project.combinations
                if c.combination_type != "Envelope"
            ]
        }
    )
    report = design_reinforcement(project, results, settings)
    assert len(report.rows) == 84 and all(r.status == "OK" for r in report.rows)
    columns = [r.detail for r in report.rows if isinstance(r.detail, RcColumnDetail)]
    beams = [r.detail for r in report.rows if isinstance(r.detail, RcBeamDetail)]
    # 18.7.5: confined ends with closer hoops; 18.6.4.4: beam end hoops ≤ 150 mm.
    assert all(c.spacing_end is not None and c.spacing_end <= c.spacing for c in columns)
    assert all(c.end_length is not None and c.end_length >= 0.55 - 1e-9 for c in columns)
    assert all(b.spacing_end <= 0.15 + 1e-9 for b in beams)
    designed = apply_design(settings, report)
    model = project.model_copy(update={"design": designed})
    check = concrete_frame_report(model, results, designed)
    assert all(m.status == "OK" for m in check.members)
    assert check.joints and all(j.status == "OK" for j in check.joints)
    assert any(name.startswith("SMF") for m in check.members for name in m.ratios)
    page = build_report(model, results)
    assert "Beam-column joints — ACI 318-19 Chapter 18" in page
    spanish = translate_html(page, "es")
    assert "Nudos viga-columna — ACI 318-19 Capítulo 18" in spanish
    assert "verificación(es) de nudo, 0 sobre el límite" in spanish
    assert "diseño por capacidad" in spanish and "capacity design" not in spanish
