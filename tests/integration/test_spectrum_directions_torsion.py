"""Accidental torsion and several directions in one response spectrum case.

The closed form is verification case "Rigid floor: accidental torsion and two
directions"; here are the properties any model must have: a case in two
directions is the directional combination of the two cases in one direction, the
torsion only adds, and what is stored is what was computed.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import (
    LinearTimeSeries,
    ModalCase,
    NodalLoad,
    PlainLoadPattern,
    Project,
    ResponseSpectrumCase,
    SpectrumDirection,
    StaticCase,
)
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.persistence import load_project
from opensees_studio.services.reaction_totals import spectrum_totals
from opensees_studio.services.result_store import load_results, write_results
from opensees_studio.services.result_tables import (
    accidental_torsion_table,
    response_spectrum_tables,
    storey_table,
)
from opensees_studio.services.results import ResponseSpectrumResults
from opensees_studio.services.verification.dynamic_linear import torsion_floor

EXAMPLE = Path(__file__).parents[2] / "examples" / "building_3storey_diaphragm.osmodel"


def _case(**fields) -> ResponseSpectrumCase:  # type: ignore[no-untyped-def]
    return ResponseSpectrumCase(id=90, name="RS", modal_case_id=1, spectrum_id=1, **fields)


def _building() -> tuple[Project, dict[str, int]]:
    project = load_project(EXAMPLE)
    spectral = next(c for c in project.analyses if isinstance(c, ResponseSpectrumCase))
    return project, {
        "modal_case_id": spectral.modal_case_id,
        "spectrum_id": spectral.spectrum_id,
    }


def _run(project: Project, case: ResponseSpectrumCase) -> ResponseSpectrumResults:
    result = OpenSeesRunner(project).run(case)
    assert isinstance(result, ResponseSpectrumResults)
    return result


@pytest.mark.parametrize("rule", ["SRSS", "ABS"])
def test_two_directions_are_the_combination_of_the_two_cases(rule: str) -> None:
    project, ids = _building()
    ecc = {"accidental_eccentricity": 0.05}
    x = _run(project, ResponseSpectrumCase(id=90, name="X", direction=1, **ids, **ecc))
    y = _run(
        project, ResponseSpectrumCase(id=91, name="Y", direction=2, scale_factor=0.7, **ids, **ecc)
    )
    both = _run(
        project,
        ResponseSpectrumCase(
            id=92,
            name="XY",
            direction=1,
            other_directions=[
                SpectrumDirection(direction=2, spectrum_id=ids["spectrum_id"], scale_factor=0.7)
            ],
            directional_combination=rule,
            **ids,
            **ecc,
        ),
    )

    def join(a: np.ndarray, b: np.ndarray) -> np.ndarray:
        if rule == "SRSS":
            return np.hypot(a, b)
        return np.maximum(a + 0.3 * b, b + 0.3 * a)

    for name in ("combined_disp", "node_reaction", "element_forces"):
        fx, fy, fxy = (getattr(r, name) for r in (x, y, both))
        scale = max(float(np.max(np.abs(v))) for v in fxy.values())
        for key, value in fxy.items():
            np.testing.assert_allclose(value, join(fx[key], fy[key]), atol=1e-9 * scale)
    totals = [spectrum_totals(project, r) for r in (x, y, both)]
    np.testing.assert_allclose(totals[2], join(totals[0], totals[1]))
    modes = response_spectrum_tables(both, project)[-1]
    assert modes.columns[0] == "Direction" and {row[0] for row in modes.rows} == {"X", "Y"}


def test_torsion_only_adds_and_shears_no_storey() -> None:
    project, ids = _building()
    plain = _run(project, ResponseSpectrumCase(id=90, name="X", direction=1, **ids))
    twisted = _run(
        project,
        ResponseSpectrumCase(id=90, name="X", direction=1, accidental_eccentricity=0.05, **ids),
    )
    assert plain.directions == [] and accidental_torsion_table(plain, project) is None
    for name in ("combined_disp", "node_reaction", "element_forces"):
        before, after = getattr(plain, name), getattr(twisted, name)
        assert all(np.all(after[k] >= before[k]) for k in before)
    gain = [
        float(np.max(twisted.element_forces[k] - plain.element_forces[k]))
        for k in plain.element_forces
    ]
    assert max(gain) > 0.0
    a, b = storey_table(plain, project), storey_table(twisted, project)
    assert a is not None and b is not None
    shears = [i for i, c in enumerate(a.columns) if c.startswith("Shear")]
    assert [[r[i] for i in shears] for r in a.rows] == [[r[i] for i in shears] for r in b.rows]
    table = accidental_torsion_table(twisted, project)
    assert table is not None and len(table.rows) == len(project.storeys)
    for _direction, _floor, _z, force, eccentricity, torque in table.rows:
        assert torque == pytest.approx(force * eccentricity, rel=1e-9)


def test_results_come_back_from_disk_as_they_were(tmp_path: Path) -> None:
    project, _ = torsion_floor()
    project.analyses.append(ModalCase(id=1, name="Modal", n_modes=3))
    case = _case(
        direction=1,
        accidental_eccentricity=0.05,
        other_directions=[SpectrumDirection(direction=2, spectrum_id=1)],
        directional_combination="ABS",
    )
    project.analyses.append(case)
    result = _run(project, case)
    entry = write_results(result, tmp_path)
    back = load_results(entry, tmp_path)
    assert isinstance(back, ResponseSpectrumResults)
    assert (back.directional_combination, back.orthogonal_factor) == ("ABS", 0.3)
    assert [p.direction for p in back.parts()] == [1, 2]
    for ours, theirs in zip(result.parts(), back.parts(), strict=True):
        assert ours.torques == theirs.torques and ours.damping_ratio == theirs.damping_ratio
        for nid, u in ours.torsion_disp.items():
            np.testing.assert_array_equal(u, theirs.torsion_disp[nid])
    np.testing.assert_array_equal(spectrum_totals(project, result), spectrum_totals(project, back))


def test_a_preload_without_effect_leaves_the_torsion_as_it_is() -> None:
    """The preloaded path (tangent stiffness, increments) gives the plain path's torsion."""
    results = []
    for preload in (False, True):
        project, _ = torsion_floor()
        if preload:
            project.time_series.append(LinearTimeSeries(id=1, name="Linear"))
            pull = NodalLoad(node_id=5, forces=(0.0, 0.0, -1.0, 0.0, 0.0, 0.0))
            project.load_patterns.append(
                PlainLoadPattern(id=1, name="Small", time_series_id=1, nodal_loads=[pull])
            )
            project.analyses.append(StaticCase(id=5, name="Small", pattern_ids=[1]))
        project.analyses.append(
            ModalCase(id=1, name="Modal", n_modes=3, preload_case_ids=[5] if preload else [])
        )
        case = _case(direction=1, accidental_eccentricity=0.05)
        project.analyses.append(case)
        results.append(_run(project, case))
    plain, preloaded = results
    np.testing.assert_allclose(
        preloaded.node_reaction[1], plain.node_reaction[1], rtol=1e-8, atol=1e-3
    )
    np.testing.assert_allclose(preloaded.combined_disp[5], plain.combined_disp[5], rtol=1e-8)


def test_a_vertical_spectrum_has_no_accidental_torsion_and_says_so() -> None:
    project, _ = torsion_floor()
    project.analyses.append(ModalCase(id=1, name="Modal", n_modes=3))
    result = _run(project, _case(direction=3, accidental_eccentricity=0.05))
    assert any("No accidental torsion along DOF 3" in w for w in result.warnings)


def test_wall_forces_take_the_torsion_and_the_directions_too() -> None:
    project = load_project(EXAMPLE.with_name("coupled_shell_wall.osmodel"))
    spectral = next(c for c in project.analyses if isinstance(c, ResponseSpectrumCase))
    ids = {"modal_case_id": spectral.modal_case_id, "spectrum_id": spectral.spectrum_id}
    ecc = {"accidental_eccentricity": 0.05}
    x = _run(project, ResponseSpectrumCase(id=90, name="X", direction=1, **ids, **ecc))
    y = _run(project, ResponseSpectrumCase(id=91, name="Y", direction=2, **ids, **ecc))
    other = [SpectrumDirection(direction=2, spectrum_id=ids["spectrum_id"])]
    both = _run(
        project,
        ResponseSpectrumCase(id=92, name="XY", direction=1, other_directions=other, **ids, **ecc),
    )
    assert both.wall_forces
    scale = max(float(np.max(v)) for v in both.wall_forces.values())
    for key, value in both.wall_forces.items():
        joined = np.hypot(x.wall_forces[key], y.wall_forces[key])
        np.testing.assert_allclose(value, joined, atol=1e-9 * scale)
