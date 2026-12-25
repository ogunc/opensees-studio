"""RNC-07 Example III on its foundation: tie beams and footings on soil springs.

The column bases stand on zero-length springs (vertical ks A, horizontal stiff,
no rocking spring) and are joined by tie beams, so the tie beams take the whole
base moment. The soil only pushes: the linear vertical spring is the soil while
no footing lifts, which is what is checked here with each footing's weight.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core.design.footing import STRENGTH_UPLIFT, TIED_SLIDING, TOP_FLEXURE
from opensees_studio.core.design.settings import DesignLoadSet
from opensees_studio.core.drawings import foundations
from opensees_studio.services import load_project
from opensees_studio.services.concrete_design import concrete_frame_check
from opensees_studio.services.concrete_reinforcement import apply_design, design_reinforcement
from opensees_studio.services.drawings.foundations import beam_widths
from opensees_studio.services.footings import check_footings, column_bars
from opensees_studio.services.opensees_runner import OpenSeesRunner

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


@pytest.fixture(scope="module")
def solved():  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLES / "rnc07_ejemplo_iii_fundacion.osmodel")
    results = {c.id: OpenSeesRunner(project).run(c) for c in project.analyses if c.type == "Static"}
    assert project.design is not None
    ultimate = [
        DesignLoadSet(source="combination", ref_id=c.id)
        for c in project.combinations
        if c.combination_type != "Envelope" and not c.name.startswith("ASD")
    ]
    settings = project.design.model_copy(update={"load_sets": ultimate})
    designed = apply_design(settings, design_reinforcement(project, results, settings))
    return project.model_copy(update={"design": designed}), results


def _last(values) -> np.ndarray:  # type: ignore[no-untyped-def]
    array = np.asarray(values, dtype=float)
    return array[-1] if array.ndim > 1 else array


def test_the_tie_beams_take_the_whole_base_moment(solved) -> None:  # type: ignore[no-untyped-def]
    project, results = solved
    case = next(c for c in project.analyses if c.name == "EQ X T +e")
    res = results[case.id]
    names = {e.name: e for e in project.elements}
    ground = [n for n in project.nodes if n.name.endswith("-G")]
    assert len(ground) == 9 and all(all(n.restraint) for n in ground)
    assert {n.coords[2] for n in ground} == {-1.5}  # the underside of the footings
    for node in ground:
        reaction = _last(res.node_reaction[node.id])
        assert reaction[3] == pytest.approx(0.0, abs=1.0)  # no rocking spring: no moment
        assert reaction[4] == pytest.approx(0.0, abs=1.0)
    # At B2 the two X tie beams take the column's base moment and the pedestal's
    # (its shear times Df: the pedestal is pinned on the footing).
    column = _last(res.element_forces[names["C1-B2"].id])
    pedestal = _last(res.element_forces[names["P-B2"].id])
    left = _last(res.element_forces[names["VF-2AB"].id])
    right = _last(res.element_forces[names["VF-2BC"].id])
    tf_m = 9806.65
    assert abs(column[4]) > 30.0 * tf_m
    assert abs(pedestal[4]) == pytest.approx(0.0, abs=1.0)  # bottom of the pedestal
    ties = abs(left[11]) + abs(right[5])
    assert ties == pytest.approx(abs(column[4]) + abs(pedestal[10]), rel=0.02)


def test_designed_members_pass_and_no_footing_lifts(solved) -> None:  # type: ignore[no-untyped-def]
    project, results = solved
    check = concrete_frame_check(project, results, project.design)
    checked = [m for m in check.members if m.status != "not designed"]
    assert len(checked) == 105  # 84 + 12 tie beams + 9 pedestals
    # Only torsion fails: columns in net tension under 0.9D +- E lower the threshold
    # (ACI 318-19 Table 22.7.4.1(a)), and the check asks for the closed stirrups and
    # longitudinal torsion steel, which it does not design itself.
    assert check.failing and all(m.check == "Torsion threshold" for m in check.failing)
    assert all(m.ratios["Biaxial bending"] <= 1.0 for m in check.failing)
    reports = check_footings(project, results, project.design)
    assert len(reports) == 9
    names = {n.id: n.name for n in project.nodes}
    for report in reports:
        by_name = {c.name: c for c in report.checks}
        # Service: the footing presses on the soil under every ASD combination.
        assert by_name["Uplift of the footing"].ratio == 0.0
        assert by_name[TIED_SLIDING].ratio < 1.0 and "Sliding" not in by_name
        corner = names[report.node_id][:2] in ("A1", "C1", "A3", "C3")
        if corner:
            # The column pulls up under 0.9 CM - Fs; 0.9 W holds the footing down
            # and the slab hangs from the column on its top bars.
            assert 0.0 < by_name[STRENGTH_UPLIFT].ratio < 1.0
            assert by_name[TOP_FLEXURE].ratio <= 1.0
        assert report.status == "OK"
        assert report.ratio <= 1.0
    bar, tension = column_bars(project, project.design, reports[0].node_id)
    assert bar > 0.0 and not tension  # found through the zero-length springs


def test_the_foundation_plan_draws_the_tie_beams(solved) -> None:  # type: ignore[no-untyped-def]
    project, _results = solved
    plan = foundations.foundation_plan(project, beam_widths(project))
    assert len(plan.footings) == 9
    assert sorted(t.name for t in plan.ties) == sorted(
        e.name for e in project.elements if e.name.startswith("VF-")
    )
