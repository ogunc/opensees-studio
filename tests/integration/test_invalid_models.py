"""A model with one defect fails clearly: in Check Model, in Run and in the script export.

Each case starts from ``frame_2d`` of :mod:`tests.integration._unit_models` (a
portal with a brace, springs, masses, every span load, static, modal and time
history cases) and breaks one thing. For each:

- Analyze → Check Model (:func:`review_model`) names the object and the problem;
- Run (the analysis CLI, as the window starts it) stops before or at the solver
  with an error line that names the case and the cause, and stores no result
  for that case (the cases before it, which are sound, keep theirs);
- the script export of the failing case is refused with the same message, or,
  for a singularity only the solution shows, is the same commands as the run;
- a file whose values cannot exist (a zero area, a zero time step) is refused
  when it is opened, with the field named.

A singular or unstable model never stores a result: OpenSees does return numbers
for a static mechanism (displacements of 1e12 m) and for an eigen analysis of a
massless or a mechanism model (eigenvalues of 1.8e308 or 1e-11); the runner
reads them and refuses them (``services/run_checks.py``).
"""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from opensees_studio.core import (
    ElasticBeamColumn,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    StaticCase,
    UniformElementLoad,
    UnitSystem,
)
from opensees_studio.core.model_check import review_model
from opensees_studio.services import load_project, save_project
from opensees_studio.services.opensees_script import export_script
from opensees_studio.services.result_store import load_manifest
from tests.integration._unit_models import build

pytestmark = pytest.mark.slow

FREE = (False,) * 6
ROLLER = (False, False, True, False, False, False)


def _no_restraints(p: Project) -> None:
    for i, n in enumerate(p.nodes):
        p.nodes[i] = n.model_copy(update={"restraint": FREE, "spring": (0.0,) * 6})


def _mechanism(p: Project) -> None:
    p.nodes[0] = p.nodes[0].model_copy(update={"restraint": ROLLER})
    p.nodes[1] = p.nodes[1].model_copy(update={"restraint": ROLLER, "spring": (0.0,) * 6})


def _loose_joint(p: Project) -> None:
    p.nodes.append(Node(id=99, coords=(3.0, 0.0, 6.0)))


def _coincident(p: Project) -> None:
    p.nodes.append(Node(id=98, coords=p.nodes[2].coords))
    p.elements[2] = p.elements[2].model_copy(update={"nodes": (98, 4)})


def _zero_length_frame(p: Project) -> None:
    p.nodes.append(Node(id=97, coords=p.nodes[2].coords))
    p.elements.append(ElasticBeamColumn(id=9, nodes=(3, 97), section_id=2))


def _set(collection: str, index: int, **values: Any) -> Callable[[Project], None]:
    def edit(p: Project) -> None:
        items = getattr(p, collection)
        items[index] = items[index].model_copy(update=values)

    return edit


def _add_load(p: Project) -> None:
    p.load_patterns[0].nodal_loads.append(NodalLoad(node_id=99, forces=(1.0, 0, 0, 0, 0, 0)))


def _add_member_load(p: Project) -> None:
    p.load_patterns[0].element_loads.append(UniformElementLoad(element_id=99, wy=-1.0))


def _empty_pattern(p: Project) -> None:
    p.load_patterns.append(PlainLoadPattern(id=5, name="Nothing", time_series_id=1))
    p.analyses.append(StaticCase(id=7, name="Empty", pattern_ids=[5]))


def _missing_pattern(p: Project) -> None:
    p.analyses.append(StaticCase(id=7, name="Ghost", pattern_ids=[99]))


def _missing_preload(p: Project) -> None:
    p.analyses.append(StaticCase(id=7, name="After", pattern_ids=[1], preload_case_ids=[99]))


def _no_mass(p: Project) -> None:
    for i, n in enumerate(p.nodes):
        p.nodes[i] = n.model_copy(update={"mass": (0.0,) * 6})
    for i, e in enumerate(p.elements):
        p.elements[i] = e.model_copy(update={"rho": 0.0})


def _only(case_id: int, edit: Callable[[Project], None]) -> Callable[[Project], None]:
    """``edit``, then only case ``case_id`` is run (an earlier case would stop first)."""

    def both(p: Project) -> None:
        edit(p)
        p.analyses[:] = [c for c in p.analyses if c.id == case_id]

    return both


@dataclass(frozen=True)
class Defect:
    edit: Callable[[Project], None]
    #: What Check Model says (a fragment of one finding), and how severe.
    check: str
    severity: str
    #: The case Run stops at (None: the whole project is refused, exit 3).
    case: int | None
    #: What the error line says.
    run: str
    #: True when the export of that case is refused with the run's message.
    export_refused: bool = True


DEFECTS: dict[str, Defect] = {
    "no restraints": Defect(_no_restraints, "has no supports", "error", 1, "unbounded", False),
    "a mechanism": Defect(_mechanism, "slides along X", "error", 1, "unbounded", False),
    "a loose joint": Defect(_loose_joint, "Node 99 is not connected", "error", 1, "Node 99"),
    "a zero-length frame": Defect(_zero_length_frame, "has zero length", "error", 1, "Element 9"),
    "a member with no section": Defect(
        _set("elements", 2, section_id=99), "missing section 99", "error", None, "section 99"
    ),
    "a truss with no material": Defect(
        _set("elements", 3, material_id=99), "missing material 99", "error", None, "material 99"
    ),
    "a section with no material": Defect(
        _set("sections", 1, material_id=99), "missing material 99", "error", None, "material 99"
    ),
    "a load on a deleted joint": Defect(
        _add_load, "missing node 99", "error", None, "missing node 99"
    ),
    "a load on a deleted member": Defect(
        _add_member_load, "missing element 99", "error", None, "missing element 99"
    ),
    "a pattern with no loads in a case": Defect(
        _empty_pattern, "carry no load", "error", 7, "carry no load"
    ),
    "a case that names a missing pattern": Defect(
        _missing_pattern, "missing pattern 99", "error", 7, "missing pattern 99"
    ),
    "a case that names a missing preload": Defect(
        _missing_preload, "missing preload case 99", "error", 7, "missing preload case 99"
    ),
    "a ground motion with no series": Defect(
        _set("load_patterns", 1, accel_series_id=99), "time series 99", "error", None, "series 99"
    ),
    "more modes than the model has": Defect(
        _set("analyses", 1, n_modes=40), "asks for 40 modes", "error", 2, "asks for 40 modes"
    ),
    "no mass in a modal case": Defect(_only(2, _no_mass), "no mass", "error", 2, "no mass", True),
    "no mass in a time history": Defect(
        _only(3, _no_mass), "no mass", "error", 3, "has none", True
    ),
}

#: Values no model can hold: the file is refused when it is opened, field named.
JSON_DEFECTS: dict[str, tuple[Callable[[dict[str, Any]], None], str]] = {
    "zero area": (lambda d: d["sections"][1].__setitem__("A", 0.0), "ElasticSection.A"),
    "negative inertia": (lambda d: d["sections"][1].__setitem__("Iz", -3e-4), "ElasticSection.Iz"),
    "zero modulus": (lambda d: d["sections"][0].__setitem__("E", 0.0), "ElasticSection.E"),
    "zero truss area": (lambda d: d["elements"][3].__setitem__("area", 0.0), "Truss.area"),
    "zero time step": (lambda d: d["analyses"][2].__setitem__("dt", 0.0), "Transient.dt"),
    "a ground motion with no record": (
        lambda d: d["time_series"][1].__setitem__("values", []),
        "requires values",
    ),
}


def _run(path: Path, cases: list[int], out: Path) -> tuple[int, list[dict[str, Any]]]:
    command = [sys.executable, "-m", "opensees_studio.run", "--project", str(path)]
    done = subprocess.run(
        [*command, "--cases", *map(str, cases), "--out", str(out)],
        capture_output=True,
        text=True,
        timeout=600,
    )
    return done.returncode, [json.loads(line) for line in done.stdout.splitlines() if line]


def _stored(out: Path) -> list[int]:
    try:
        return [entry["case_id"] for entry in load_manifest(out)["cases"]]
    except FileNotFoundError:
        return []


@pytest.mark.parametrize("name", list(DEFECTS))
def test_a_broken_model_fails_clearly(name: str, tmp_path: Path) -> None:
    defect = DEFECTS[name]
    project = build("frame_2d", UnitSystem.SI_M_N)
    defect.edit(project)

    found = [f for f in review_model(project).findings if defect.check in f.message]
    assert found, [f.summary() for f in review_model(project).findings]
    assert found[0].severity.value == defect.severity

    path = save_project(project, tmp_path / "broken.osmodel")
    cases = [c.id for c in project.analyses]
    code, lines = _run(path, cases, tmp_path / "out")
    errors = [line["message"] for line in lines if line["type"] == "error"]
    assert len(errors) == 1, lines
    assert defect.run in errors[0], errors[0]
    stored = _stored(tmp_path / "out")
    if defect.case is None:
        assert code == 3 and stored == []
        failing = project.analyses[0]
    else:
        assert code == 2
        failing = next(c for c in project.analyses if c.id == defect.case)
        assert errors[0].startswith((f"Case '{failing.name}'", f"Case {failing.id}:")), errors[0]
        assert defect.case not in stored
        assert stored == cases[: cases.index(defect.case)]

    if defect.export_refused:
        with pytest.raises((ValueError, RuntimeError)) as refused:
            export_script(project, failing, version="test", filename="m.py")
        assert defect.run in str(refused.value)
    else:
        # Only the solution shows it: the script holds the same commands as the run
        # and, for a static case, stops on the solution with the run's message.
        script = export_script(project, failing, version="test", filename="m.py")
        assert "ops.analyze" in script or "ops.eigen" in script
        if failing.type == "Static":
            path = tmp_path / "m.py"
            path.write_text(script, encoding="utf-8")
            ran = subprocess.run(
                [sys.executable, str(path)], capture_output=True, text=True, timeout=600
            )
            assert ran.returncode == 1, ran.stdout[-2000:] + ran.stderr[-2000:]
            # The same words as the run (OpenSees adds its own lines at exit).
            assert errors[0] in ran.stderr.splitlines(), (ran.stderr, errors[0])


def test_joints_at_the_same_place_are_a_warning_and_the_model_runs(tmp_path: Path) -> None:
    project = build("frame_2d", UnitSystem.SI_M_N)
    _coincident(project)
    found = [f for f in review_model(project).findings if "at the same place" in f.message]
    assert [f.severity.value for f in found] == ["warning"]
    assert set(found[0].node_ids) == {3, 98}
    path = save_project(project, tmp_path / "coincident.osmodel")
    code, _ = _run(path, [1, 2, 3], tmp_path / "out")
    assert code == 0 and _stored(tmp_path / "out") == [1, 2, 3]


@pytest.mark.parametrize("name", list(JSON_DEFECTS))
def test_a_value_no_model_can_hold_is_refused_on_opening(name: str, tmp_path: Path) -> None:
    edit, field = JSON_DEFECTS[name]
    path = save_project(build("frame_2d", UnitSystem.SI_M_N), tmp_path / "bad.osmodel")
    data = json.loads(path.read_text(encoding="utf-8"))
    edit(data)
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(Exception) as refused:
        load_project(path)
    assert field in str(refused.value)
    code, lines = _run(path, [1], tmp_path / "out")
    assert code == 3
    assert any(field in line["message"] for line in lines if line["type"] == "error")
    assert _stored(tmp_path / "out") == []


def test_a_mechanism_has_a_mode_of_zero_frequency_and_says_so_in_check_model(
    tmp_path: Path,
) -> None:
    # A free-floating structure's modes are a legitimate run (the help says so):
    # the rigid-body mode comes back with a zero eigenvalue, an infinite period.
    project = build("frame_2d", UnitSystem.SI_M_N)
    _only(2, _mechanism)(project)
    assert any("slides along X" in f.message for f in review_model(project).errors)
    path = save_project(project, tmp_path / "mechanism.osmodel")
    code, _ = _run(path, [2], tmp_path / "out")
    assert code == 0
    from opensees_studio.services.result_store import load_results

    entry = load_manifest(tmp_path / "out")["cases"][0]
    modal = load_results(entry, tmp_path / "out")
    assert abs(modal.eigenvalues[0]) <= 1e-10 * max(abs(modal.eigenvalues))


# ── plane and solid elements with their joints out of order ──────────
def _reordered(name: str, order: tuple[int, ...]) -> Project:
    from tests.integration.test_every_command_form import _MODELS, _step_case

    project = _MODELS[name]()
    first = project.elements[0]
    project.elements[0] = first.model_copy(update={"nodes": tuple(first.nodes[k] for k in order)})
    project.analyses.append(_step_case())
    return project


ORDERS: dict[str, tuple[str, tuple[int, ...], str]] = {
    "a quad clockwise": ("QuadElement-quad-PlaneStrain2D", (0, 3, 2, 1), "opposite order"),
    "a quad that crosses itself": ("QuadElement-quad-PlaneStrain2D", (1, 0, 2, 3), "crosses"),
    "a triangle clockwise": ("Tri31-PlaneStrain2D", (0, 2, 1), "opposite order"),
    "a brick upside down": ("Brick-stdBrick", (4, 5, 6, 7, 0, 1, 2, 3), "opposite order"),
    "a brick clockwise": ("Brick-SSPbrick", (0, 3, 2, 1, 4, 7, 6, 5), "opposite order"),
    "a brick that crosses itself": ("Brick-bbarBrick", (1, 0, 2, 3, 4, 5, 6, 7), "crosses"),
}


@pytest.mark.parametrize("name", list(ORDERS))
def test_joints_out_of_order_are_named_and_stop_the_run(name: str) -> None:
    """OpenSees takes them: with a negative area it answers with every sign turned."""
    from opensees_studio.services.opensees_runner import OpenSeesRunner

    model, order, words = ORDERS[name]
    project = _reordered(model, order)
    (finding,) = [f for f in review_model(project).findings if f.code == "joint_order"]
    assert finding.severity.value == "error" and words in finding.message
    assert finding.element_ids == (1,) and "counter-clockwise" in finding.hint
    with pytest.raises(ValueError, match=words):
        OpenSeesRunner(project).run(project.analyses[-1])


@pytest.mark.parametrize("name", sorted({model for model, _o, _w in ORDERS.values()}))
def test_the_right_order_is_not_named(name: str) -> None:
    from tests.integration.test_every_command_form import _MODELS

    assert not [f for f in review_model(_MODELS[name]()).findings if f.code == "joint_order"]
