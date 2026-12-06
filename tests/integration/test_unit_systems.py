"""The same structure gives the same results in every unit system.

Each of the three models of :mod:`tests.integration._unit_models` (frames, a
truss, a fibre section, masses, span loads, a temperature load, springs, self
weight; static, modal, pushover and time history cases) is written in every
unit system the application offers and every case is run through the analysis
CLI. Converted back to SI, each result must equal the SI run:

- displacements, velocities and accelerations (a translation by the length
  scale, a rotation as it is), reactions and element end forces (a force by the
  force scale, a moment by force times length), the pushover curve, the
  response histories: to :data:`RELATIVE` of the array's own peak;
- periods to :data:`RELATIVE`, and mode shapes, once each is scaled to its
  largest translation (the solver's own normalisation of a shape depends on
  the mass unit), to :data:`MODE_SHAPES` (why there).

The application has no command that converts a model from one unit system to
another (the display units convert what is shown, not the model), so each model
is written in each system from its SI definition with the factors of
``core.units``; :func:`test_the_unit_factors_are_coherent` checks those factors
against each other and against the definitions of the units.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

import h5py
import numpy as np
import pytest

from opensees_studio.core import UnitSystem
from opensees_studio.core.units import force_scale, gravity, length_scale, mass_scale
from opensees_studio.services import save_project
from opensees_studio.services.result_store import load_manifest, load_results
from opensees_studio.services.results import (
    ModalResults,
    PushoverResults,
    StaticResults,
    TransientResults,
)
from tests.integration._unit_models import MODELS, SI, Scale, build

pytestmark = pytest.mark.slow

#: Relative to the peak of each result kind: a linear case agrees to round-off.
RELATIVE = 1e-9

#: The fibre cantilever is nonlinear. Newton stops once the energy increment is
#: below the case's tolerance, which is written in each system's own units, so
#: every system stops at the same accuracy; the round-off of each system's
#: numbers moves the point where it stops within that accuracy, not to the last
#: digit (5.6e-9 seen). A tighter tolerance does not converge on round-off.
NONLINEAR = {"fibre_cantilever": 1e-7}

#: Mode shapes come from the dense QZ solution of K phi = lambda M phi. In a system
#: whose length unit is small (mm), K and M hold translations and rotations a
#: million apart, and the eigenvectors carry the solver's round-off times that
#: spread: 5.6e-11 on Linux, 5.8e-9 on Windows' LAPACK for the space frame (whose
#: modes are 13 % or more apart). The eigenvalues, and so the periods, stay at
#: round-off (RELATIVE).
MODE_SHAPES = 1e-7

SYSTEMS = list(UnitSystem)


def _run(name: str, units: UnitSystem, folder: Path) -> dict[int, Any]:
    project = build(name, units)
    path = save_project(project, folder / f"{name}-{units.name}.osmodel")
    out = folder / f"{name}-{units.name}"
    cases = [str(case.id) for case in project.analyses]
    command = [sys.executable, "-m", "opensees_studio.run", "--project", str(path)]
    done = subprocess.run(
        [*command, "--cases", *cases, "--out", str(out)],
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-2000:]
    return {e["case_id"]: load_results(e, out) for e in load_manifest(out)["cases"]}


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> dict[tuple[str, UnitSystem], Any]:
    """Every model in every system, run once for the module."""
    folder = tmp_path_factory.mktemp("units")
    return {(name, u): _run(name, u, folder) for name in MODELS for u in SYSTEMS}


def _node_layout(ndm: int, width: int) -> np.ndarray:
    """True where a node column is a rotation (OpenSees' DOF order)."""
    rotations = {(2, 3): [2], (3, 6): [3, 4, 5]}.get((ndm, width), [])
    return np.isin(np.arange(width), rotations)


def _force_layout(element: Any, ndm: int, width: int) -> np.ndarray:
    """True where an element force column is a moment.

    A zero-length element reports one force per material, in the order of its
    DOFs; every other element its two ends in DOF order.
    """
    dofs = getattr(element, "dofs", None)
    if dofs is not None and width == len(dofs):
        return np.array([dof > (2 if ndm == 2 else 3) for dof in dofs])
    if width % 2:
        return np.zeros(width, bool)
    return np.tile(_node_layout(ndm, width // 2), 2)


def _to_si(values: np.ndarray, rotational: np.ndarray, plain: float, turned: float) -> np.ndarray:
    """``values`` in the system back to SI: ``plain`` divides the columns that are
    not rotations (or moments), ``turned`` divides the others."""
    return np.asarray(values, float) / np.where(rotational, turned, plain)


class Gaps:
    """The largest difference per result kind, relative to the kind's own peak.

    One peak per kind (every joint's reactions together, every element's forces
    together): a joint without a support has a reaction of round-off size, which
    no unit system has to reproduce digit for digit.
    """

    def __init__(self) -> None:
        self._diff: dict[str, float] = {}
        self._peak: dict[str, float] = {}

    def add(self, kind: str, reference: Any, other: Any) -> None:
        reference, other = np.asarray(reference, float), np.asarray(other, float)
        assert reference.shape == other.shape, (kind, reference.shape, other.shape)
        if not reference.size:
            return
        diff = float(np.max(np.abs(reference - other)))
        self._diff[kind] = max(self._diff.get(kind, 0.0), diff)
        self._peak[kind] = max(self._peak.get(kind, 0.0), float(np.max(np.abs(reference))))

    def relative(self) -> dict[str, float]:
        return {
            kind: diff / self._peak[kind] if self._peak[kind] else diff
            for kind, diff in self._diff.items()
        }


def compare(reference: Any, other: Any, project: Any, s: Scale) -> dict[str, float]:
    """The largest relative difference per result type, ``other`` converted to SI."""
    L, F = s.length, s.force
    ndm = project.ndm
    elements = {e.id: e for e in project.elements}
    gaps = Gaps()

    def nodes(kind: str, ref: dict[int, Any], got: dict[int, Any], scale: float) -> None:
        # A displacement's rotation is unit-free (scale / L); a reaction's moment
        # is a force times a length (scale * L).
        turned_scale = 1.0 if scale == L else F * L
        assert sorted(ref) == sorted(got)
        for key in ref:
            turned = _node_layout(ndm, np.shape(ref[key])[-1])
            gaps.add(kind, ref[key], _to_si(got[key], turned, scale, turned_scale))

    def forces(kind: str, element_id: int, ref: Any, got: Any) -> None:
        moment = _force_layout(elements[int(element_id)], ndm, np.shape(ref)[-1])
        gaps.add(kind, ref, _to_si(got, moment, F, F * L))

    assert type(reference) is type(other)
    if isinstance(reference, StaticResults | PushoverResults):
        nodes("displacements", reference.node_disp, other.node_disp, L)
        assert sorted(reference.element_forces) == sorted(other.element_forces)
        for key, values in reference.element_forces.items():
            forces("element forces", key, values, other.element_forces[key])
    if isinstance(reference, StaticResults):
        nodes("reactions", reference.node_reaction, other.node_reaction, F)
    if isinstance(reference, PushoverResults):
        gaps.add("pushover curve", reference.control_disp, np.asarray(other.control_disp) / L)
        gaps.add("pushover curve", reference.base_shear, np.asarray(other.base_shear) / F)
    if isinstance(reference, ModalResults):
        periods = 2 * np.pi / np.sqrt(reference.eigenvalues)
        gaps.add("periods", periods, 2 * np.pi / np.sqrt(other.eigenvalues))
        for mode, shape in reference.mode_shapes.items():
            got = {
                n: _to_si(v, _node_layout(ndm, len(v)), L, 1.0)
                for n, v in other.mode_shapes[mode].items()
            }
            ref_peak, got_peak = _largest_translation(shape, ndm), _largest_translation(got, ndm)
            for node in shape:
                gaps.add("mode shapes", shape[node] / ref_peak, got[node] / got_peak)
    if isinstance(reference, TransientResults):
        gaps.add("time", reference.time(), other.time())
        with h5py.File(reference.h5_path) as a, h5py.File(other.h5_path) as b:
            for node in a["nodes"]:
                for name in a["nodes"][node]:
                    scale, turned_scale = (F, F * L) if name == "reaction" else (L, 1.0)
                    rows = a["nodes"][node][name][()]
                    turned = _node_layout(ndm, rows.shape[-1])
                    got = _to_si(b["nodes"][node][name][()], turned, scale, turned_scale)
                    gaps.add(f"history: {name}", rows, got)
            for element in a["elements"]:
                rows = a["elements"][element]["forces"][()]
                forces("history: forces", element, rows, b["elements"][element]["forces"][()])
    return gaps.relative()


def _largest_translation(shape: dict[int, np.ndarray], ndm: int) -> float:
    """The translation of largest magnitude in a mode shape, with its sign."""
    best = 0.0
    for values in shape.values():
        translations = np.asarray(values, float)[~_node_layout(ndm, len(values))]
        for value in translations:
            if abs(value) > abs(best) + 1e-12 * abs(best):
                best = float(value)
    assert best != 0.0
    return best


#: Each system's length and force unit by definition, written here and not taken
#: from ``core.units``: the models are built with that module's factors, so this
#: table is what ties them to the units the labels name.
_LBF = 0.45359237 * 9.80665
DEFINITIONS = {
    UnitSystem.SI_M_N: (1.0, 1.0),
    UnitSystem.SI_MM_N: (1e-3, 1.0),
    UnitSystem.US_FT_KIP: (0.3048, 1000 * _LBF),
    UnitSystem.US_IN_KIP: (0.0254, 1000 * _LBF),
    UnitSystem.SI_M_KN: (1.0, 1e3),
    UnitSystem.SI_MM_KN: (1e-3, 1e3),
    UnitSystem.MKS_M_KGF: (1.0, 9.80665),
    UnitSystem.MKS_CM_KGF: (1e-2, 9.80665),
    UnitSystem.MKS_M_TONF: (1.0, 9806.65),
    UnitSystem.US_IN_LB: (0.0254, _LBF),
    UnitSystem.US_FT_LB: (0.3048, _LBF),
}


def test_the_unit_factors_are_the_units_definitions() -> None:
    assert set(DEFINITIONS) == set(SYSTEMS)
    for units, (metres, newtons) in DEFINITIONS.items():
        s = Scale.to(units)
        assert s.length == pytest.approx(1 / metres, rel=1e-15), units
        assert s.force == pytest.approx(1 / newtons, rel=1e-15), units


def test_the_unit_factors_are_coherent() -> None:
    """Mass is force times s² per length, and g is 9.80665 m/s², in every system."""
    for units in SYSTEMS:
        s = Scale.to(units)
        assert s.mass == pytest.approx(s.force / s.length, rel=1e-12), units
        assert s.gravity == pytest.approx(9.80665 * s.length, rel=1e-12), units
        assert length_scale(units, SI) * length_scale(SI, units) == pytest.approx(1.0)
        assert force_scale(units, SI) * force_scale(SI, units) == pytest.approx(1.0)
        assert mass_scale(units, SI) == pytest.approx(1 / s.mass)
        assert gravity(SI) == pytest.approx(9.80665)


#: The largest difference seen per (model, system) and result type, for the report.
GAPS: dict[tuple[str, str], dict[str, float]] = {}


@pytest.mark.parametrize("units", [u for u in SYSTEMS if u is not SI], ids=lambda u: u.name)
@pytest.mark.parametrize("name", list(MODELS))
def test_every_case_gives_the_si_results(runs, name: str, units: UnitSystem) -> None:  # type: ignore[no-untyped-def]
    reference, other = runs[(name, SI)], runs[(name, units)]
    assert sorted(reference) == sorted(other)
    project = build(name, SI)
    found: dict[str, float] = {}
    for case_id, results in reference.items():
        for kind, gap in compare(results, other[case_id], project, Scale.to(units)).items():
            found[kind] = max(found.get(kind, 0.0), gap)
    GAPS[(name, units.name)] = found
    assert found, "no result compared"
    bound = NONLINEAR.get(name, RELATIVE)
    limits = {"mode shapes": max(bound, MODE_SHAPES)}
    worst = {kind: gap for kind, gap in found.items() if gap > limits.get(kind, bound)}
    assert not worst, f"{name} in {units.value}: {worst}"
