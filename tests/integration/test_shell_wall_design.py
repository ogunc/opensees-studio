"""Design → Concrete Walls on walls of shells: the same answers as statics and as frames."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core.design.wall_model import CouplingBeam
from opensees_studio.services import load_project
from opensees_studio.services.concrete_walls import concrete_wall_check
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.report import build_report
from opensees_studio.services.report_layout import ReportOptions
from opensees_studio.services.report_walls import walls_section
from opensees_studio.services.verification.design_walls import (
    ordinary_wall_project,
    special_wall_project,
    t_wall_project,
)

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


def _run(project):  # type: ignore[no-untyped-def]
    runner = OpenSeesRunner(project)
    results = {}
    for case in project.analyses:
        results[case.id] = runner.run(case)
    return results


@pytest.fixture(scope="module")
def coupled():  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLES / "coupled_shell_wall.osmodel")
    return project, _run(project)


def test_the_published_wall_of_shells_equals_the_one_of_frames() -> None:
    shells = special_wall_project()
    frames = load_project(EXAMPLES / "seaoc_v3_e1_wall.osmodel")
    a = concrete_wall_check(shells, _run(shells), shells.design).walls[0]
    b = concrete_wall_check(frames, _run(frames), frames.design).walls[0]
    assert len(a.members) == len(b.members) == 8
    for of_shells, of_frames in zip(a.members, b.members, strict=True):
        assert abs(of_shells.mu) == pytest.approx(abs(of_frames.mu), rel=1e-6)
        assert of_shells.flexure == pytest.approx(of_frames.flexure, rel=1e-6)
        assert of_shells.shear == pytest.approx(of_frames.shear, rel=1e-6)
        assert of_shells.boundary == of_frames.boundary
    assert (a.c, a.c_limit, a.omega_v) == pytest.approx((b.c, b.c_limit, b.omega_v), rel=1e-6)
    assert a.ratio == pytest.approx(b.ratio, rel=1e-6)


def test_an_ordinary_wall_has_no_seismic_amplification() -> None:
    project = ordinary_wall_project()
    wall = concrete_wall_check(project, _run(project), project.design).walls[0]
    assert wall.status == "OK"
    assert not wall.special_boundary
    assert all(m.ve == abs(m.vu) for m in wall.members)
    assert not any("18.10" in check.clause for check in wall.checks)


def test_each_pier_and_spandrel_is_checked_in_every_storey(coupled) -> None:  # type: ignore[no-untyped-def]
    project, results = coupled
    report = concrete_wall_check(project, results, project.design)
    assert [w.name for w in report.walls] == ["P1", "P2"]
    for wall, length in zip(report.walls, (3.0, 3.5), strict=True):
        assert [m.label for m in wall.members] == [f"Story{k}" for k in range(1, 6)]
        assert all(m.spec.length == pytest.approx(length) for m in wall.members)
        assert wall.members[0].boundary == "special boundary element"
        assert wall.delta_u > 0.0
        assert wall.status == "OK"
    labelled = {e.id for e in project.elements if e.pier == "P1"}
    assert set(report.walls[0].element_ids) == labelled
    assert [b.name for b in report.coupling] == [f"S1, Story{k}" for k in range(1, 6)]
    for beam in report.coupling:
        assert (beam.ln, beam.h, beam.bw) == pytest.approx((1.5, 1.0, 0.25))
        assert beam.vu > 0.0 and beam.status == "OK"


def test_a_beam_with_stirrups_designs_for_the_shear_of_its_bars(coupled) -> None:  # type: ignore[no-untyped-def]
    project, results = coupled
    project = project.model_copy(deep=True)
    beam = CouplingBeam(
        name="S1",
        spandrel_label="S1",
        height=1.0,
        width=0.25,
        fc=28e6,
        fy=420e6,
        cover=0.04,
        longitudinal_bar="φ20",
        longitudinal_bars=2,
        stirrup="φ12",
        stirrup_spacing=0.15,
    )
    steel = 2 * 314.159e-6
    d = 1.0 - 0.04 - 0.012 - 0.010
    for category in ("special", "ordinary"):
        project.design.concrete.coupling_beams = [beam.model_copy(update={"category": category})]
        found = concrete_wall_check(project, results, project.design).coupling[1]
        ratios = {c.name: c.ratio for c in found.checks}
        a = steel * 420e6 / (0.85 * 28e6 * 0.25)
        phi_mn = 0.9 * steel * 420e6 * (d - a / 2)
        assert ratios["Flexure, longitudinal bars"] == pytest.approx(found.mu / phi_mn, rel=1e-3)
        mpr = 1.25 * steel * 420e6 * (d - 1.25 * a / 2)
        vs = 2 * 113.097e-6 * 420e6 * d / 0.15
        if category == "special":
            expected = max(found.vu, 2 * mpr / 1.5) / (0.75 * vs)
        else:
            expected = found.vu / (0.75 * (0.17 * 28**0.5 * 1e6 * 0.25 * d + vs))
        assert ratios["Shear, stirrups"] == pytest.approx(expected, rel=1e-3)


def test_a_label_without_shells_or_forces_says_so(coupled) -> None:  # type: ignore[no-untyped-def]
    project, results = coupled
    project = project.model_copy(deep=True)
    project.design.concrete.walls[0].pier_label = "P9"
    project.design.concrete.coupling_beams[0].spandrel_label = "S9"
    report = concrete_wall_check(project, results, project.design)
    assert report.walls[0].status == "not designed"
    assert "P9" in report.walls[0].notes[0]
    assert "S9" in report.coupling[0].notes[0]


def test_the_report_has_the_bars_and_boundaries_of_each_pier(coupled) -> None:  # type: ignore[no-untyped-def]
    project, results = coupled
    english = build_report(project, results)
    assert "Structural walls — ACI 318-19" in english
    assert "8 φ25 (2 + 2 + 2 + 2)" in english
    spanish = build_report(project, results, options=ReportOptions(language="es"))
    assert "Muros estructurales — ACI 318-19" in spanish
    assert "elemento especial de borde" in spanish
    for text in ("special boundary element", "Web vertical bars", "Hoop spacing", "Flexure with"):
        assert text in english
        assert text not in spanish
    assert walls_section(project, results, None, lambda *_: "") == ""


def test_a_t_wall_is_checked_on_the_side_that_is_in_compression() -> None:
    walls = {}
    for sign in (1.0, -1.0):
        project = t_wall_project(sign)
        walls[sign] = concrete_wall_check(project, _run(project), project.design).walls[0]
    towards, away = walls[1.0].members[0], walls[-1.0].members[0]
    # Four bars at the free end of the web against all those of the flange.
    assert towards.phi_mn < 0.95 * away.phi_mn
    names = {c.name for c in walls[1.0].checks}
    assert "Shear of the flanges, Story1" in names
    assert not any(name.startswith("Axial force, out of plane") for name in names)


def test_a_special_t_wall_has_the_flange_as_its_boundary() -> None:
    walls = {}
    for sign in (1.0, -1.0):
        project = t_wall_project(sign)
        # Half as high again, so that hwcs/lw is over 2 and 18.10.6.2 governs.
        for node in project.nodes:
            node.coords = (node.coords[0], node.coords[1], 1.5 * node.coords[2])
        for storey in project.storeys:
            storey.elevation *= 1.5
        project.analyses[0].name = "EQ X"
        design = project.design
        assert design is not None
        design.concrete.walls[0] = design.concrete.walls[0].model_copy(
            update={"category": "special", "delta_u": 0.07}
        )
        walls[sign] = concrete_wall_check(project, _run(project), design).walls[0]
    # The whole flange in compression needs a much smaller depth than the web's end.
    assert 0.0 < walls[1.0].c < 0.5 * walls[-1.0].c


def test_the_report_lists_the_effective_flanges() -> None:
    project = t_wall_project(1.0)
    text = build_report(project, _run(project), options=ReportOptions(language="es"))
    assert "Alas efectivas [m]" in text
    assert "1.375 x 0.25 + 1.375 x 0.25" in text
    assert "Corte de las alas" in text


def test_aci_318_25_spaces_the_hoops_of_coupling_beams_by_grade(coupled) -> None:  # type: ignore[no-untyped-def]
    project, results = coupled
    project = project.model_copy(deep=True)
    beam = CouplingBeam(
        name="S1",
        spandrel_label="S1",
        height=1.0,
        width=0.25,
        fc=28e6,
        fy=550e6,
        cover=0.04,
        longitudinal_bar="φ20",
        stirrup="φ12",
        stirrup_spacing=0.12,
    )
    diagonal = beam.model_copy(
        update={"stirrup": None, "diagonal_bar": "φ20", "tie": "φ12", "tie_spacing": 0.12}
    )
    ratios = {}
    for code in ("ACI 318-19", "ACI 318-25"):
        project.design.concrete.code = code
        for kind, made in (("stirrups", beam), ("diagonals", diagonal)):
            project.design.concrete.coupling_beams = [made]
            found = concrete_wall_check(project, results, project.design).coupling[0]
            ratios[code, kind] = {c.name: c.ratio for c in found.checks}
    assert "Stirrup spacing" not in ratios["ACI 318-19", "stirrups"]
    assert ratios["ACI 318-25", "stirrups"]["Stirrup spacing"] == pytest.approx(0.12 / 0.10)
    assert ratios["ACI 318-19", "diagonals"]["Hoop spacing"] == pytest.approx(0.12 / 0.12)
    assert ratios["ACI 318-25", "diagonals"]["Hoop spacing"] == pytest.approx(0.12 / 0.10)


def test_the_report_names_the_edition(coupled) -> None:  # type: ignore[no-untyped-def]
    project, results = coupled
    project = project.model_copy(deep=True)
    project.design.concrete.code = "ACI 318-25"
    spanish = build_report(project, results, options=ReportOptions(language="es"))
    assert "Muros estructurales — ACI 318-25" in spanish
