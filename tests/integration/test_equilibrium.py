"""The reactions the application reports balance what is applied, in every case type.

Every case of every project in ``examples/`` (a new example is covered by being
there) runs through the analysis CLI, and its stored results are checked step by
step with the formulas of ``_equilibrium`` (forces in each global direction,
moments about each global axis at the origin), to 1e-8 of the largest force or
moment of the case:

- static, staged (each stage's self weight weighs what it builds) and influence
  line: every stored step;
- pushover: the stored base shear against the reference load at the stored load
  factor, every step, every pushover example to the same tolerance (none is listed
  in ``OUT_OF_BALANCE``: a test that only looks at the displacement increment can
  accept a step out of balance, so ``portal_pushover`` tests its unbalance);
- transient: forces with inertia and damping, every step;
- modal and response spectrum: no balance to check (a mode shape has no load,
  and the spectrum's reactions are peak magnitudes per component).

Two kinds of step do not balance to round-off, and are held to what makes them
differ instead:

- iterated steps of an inelastic or geometrically nonlinear model are in balance
  to the solver's convergence test, not to round-off: 1e-5 (``ITERATED``);
- a P-Delta or corotational model balances on its deformed geometry, which the
  P-Delta transformation follows to first order only: moments within
  ``0.1 u/L``, ``u`` the largest displacement and ``L`` the model's extent.

A corotational frame or bar with consistent mass is held to 1e-3 in a time
history (``TURNING_CONSISTENT_MASS``): the inertia computed here from the joints'
histories misses the part its chord's own rotation adds. ``OUT_OF_BALANCE``
lists the steps known to be further off, each with its cause.

Two kinds of inelastic time history are off by more than their convergence test,
each for a cause shown in slice 22:

- damped on the current tangent (``rc_frame_3d``, ``steel_mrf_2storey``), OpenSees
  accepts steps its displacement test passes while a joint is still out of balance
  (8.5877 kN at step 2824 of ``rc_frame_3d``'s X history, the same in the notebook
  run directly in OpenSeesPy): a step off by more than ``ITERATED`` must be off by
  exactly what OpenSees itself left unbalanced at the joints that are not supports
  (:func:`_opensees_unbalance`), so the application adds nothing to it;
- damped on the committed stiffness (``COMMITTED_STIFFNESS_DAMPING``), the recorded
  reactions carry damping on another stiffness than the step was solved with: an
  expected failure, strictly, until that is fixed.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

import openseespy.opensees as ops

from opensees_studio.core import UniformExcitationPattern
from opensees_studio.core.analysis import (
    InfluenceLineCase,
    PushoverCase,
    StagedCase,
    StaticCase,
    TransientCase,
)
from opensees_studio.core.area_loads import quad_shape_products
from opensees_studio.core.geometry.local_axes import frame_local_axes
from opensees_studio.core.influence import influence_positions
from opensees_studio.core.staging import stage_plan
from opensees_studio.services import load_project
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.result_store import load_manifest, load_results
from tests.integration import _equilibrium as eq
from tests.integration._case_params import example_params

pytestmark = pytest.mark.slow

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
TOLERANCE = 1e-8
ITERATED = 1e-5
#: A corotational frame with consistent mass: its inertia also depends on its chord's
#: own rotation, which the joints' stored histories give only approximately
#: (``curved_arch``: 8e-4 at the snap-through; its script matches the run to 0.0).
TURNING_CONSISTENT_MASS = 1e-3
#: Inelastic time histories damped on the committed stiffness (``rayleigh_beta_k_comm``,
#: or the mode-1 damping, which uses it), with the residual measured in slice 22.
#: OpenSees' ``Domain::commit`` commits every element, which sets its committed stiffness
#: to the tangent at the end of the step, and only then runs the recorders: the reactions
#: recorded at a step carry Rayleigh forces on that new stiffness, while the step was
#: solved on the one committed at its start. The residual is the same when the step is
#: solved to NormUnbalance 1e-6 (the solver leaves nothing), it is gone without damping
#: (2e-11) or with initial-stiffness damping (7e-6), and an elastic model with the same
#: damping balances to 5e-11 (its stiffness does not change). Expected to fail at
#: ``ITERATED``, strictly, until the reactions are taken on the start-of-step stiffness
#: (roadmap, defect phase).
COMMITTED_STIFFNESS_DAMPING: dict[tuple[str, int], float] = {
    ("ex2c_canti2d_inelastic_fiber_section", 3): 5.7e-4,
    ("ex3_canti2d_inelastic_fiber_section", 3): 2.7e-4,
    ("ex4_portal2d_inelastic_fiber_section", 3): 3.2e-2,
    ("ex4_portal2d_inelastic_section", 3): 4.7e-3,
    ("rc_frame_earthquake", 1): 1.6e-2,
}
#: The element types whose state is linear in the displacements.
ELASTIC = {"ElasticBeamColumn", "Truss", "CorotTruss", "ShellMITC4", "Quad"}
#: (example, case id) -> {step: why}: steps known to be out of balance.
_MIXED_GEOMETRY = (
    "the mast is linear frames (in balance where they were drawn) held by corotational "
    "guys (in balance where they moved): no one geometry balances both, off by the guy "
    "tension times the drift of the mast (about 5e-4 of the wind's moment)"
)
OUT_OF_BALANCE: dict[tuple[str, int], dict[int, str]] = {
    ("guyed_mast_30m", case): {step: _MIXED_GEOMETRY for step in range(10)} for case in range(2, 17)
}
#: What those steps may be off by: known does not mean any size.
KNOWN_AT_MOST = 2e-3

#: Examples with a case whose resultant passes through the origin, or cancels: the loads
#: leave round-off only, and a residual is measured as :func:`_balance` says. Every other
#: example keeps the strict measure, the largest resultant of the case.
RESULTANT_CANCELS = {
    "elevated_tank_200m3": "a tower about the origin: its weight has no moment",
    "guyed_mast_30m": "a mast about the origin",
    "monopole_30m": "a pole about the origin: only the drift gives its weight a moment",
    "seaoc_v5_e1_lrb": "a bearing pushed by the floor above: the reactions cancel",
    "sign_billboard": "a sign about the origin",
    "tower_lattice_30m": "a tower about the origin",
}


def _inelastic(project: Any) -> bool:
    materials = {m.id: m for m in project.materials}
    for e in project.elements:
        if e.type not in ELASTIC:
            return True
        mat = materials.get(getattr(e, "material_id", None))
        if mat is not None and getattr(mat, "type", "Elastic") != "Elastic":
            return True
    return False


def _turning_consistent_mass(project: Any) -> bool:
    return any(
        getattr(e, "consistent_mass", False)
        and (getattr(e, "geom_transf", None) == "Corotational" or e.type == "CorotTruss")
        for e in project.elements
    )


#: Elements that balance in their deformed position: a corotational bar, and the
#: sliding bearings, which carry the P-Delta moment of the vertical load on their
#: displaced slider (OpenSees ``singleFPBearing``, ``flatSliderBearing``, TFP).
DEFORMED_BALANCE = {"CorotTruss", "SingleFPBearing", "FlatSliderBearing", "TripleFrictionPendulum"}


def _geometric(project: Any, case: Any) -> bool:
    return bool(getattr(case, "p_delta", False)) or any(
        getattr(e, "geom_transf", None) in ("PDelta", "Corotational") or e.type in DEFORMED_BALANCE
        for e in project.elements
    )


def _preload_factors(project: Any, case: Any, factors: eq.SeriesFactors) -> list:
    """(pattern, factor) of a case's preloads, each held where its chain of preloads ends."""
    chain = [next(c for c in project.analyses if c.id == pid) for pid in case.preload_case_ids]
    end = sum(pre.n_steps * pre.load_factor_increment for pre in chain)
    return [
        (pid, pre.factor_of(i) * factors(pid, end))
        for pre in chain
        for i, pid in enumerate(pre.pattern_ids)
    ]


def _balance(
    rows: list[tuple[np.ndarray, np.ndarray]],
    comps: list[int],
    extent: float = 0.0,
    floor: float = 0.0,
) -> list[float]:
    """Per step, the worst residual of ``R + P`` over the active components, relative to
    the largest force (or moment) of the case.

    A force is measured against at least ``floor``, the largest reaction of one
    joint, and a moment against at least the largest force times the model's
    ``extent``: a case whose loads pass through the origin, or whose reactions
    cancel (a bearing pushed by an imposed displacement of the floor above), has
    resultants of round-off only (1e-12), and a residual of the same round-off is
    not out of balance.
    """
    forces = [c for c in comps if c < 3]
    moments = [c for c in comps if c >= 3]
    scales = {}
    for name, group in (("f", forces), ("m", moments)):
        scales[name] = max(
            (max(float(np.abs(p[group]).max(initial=0.0)), float(np.abs(r[group]).max(initial=0.0)))
             for r, p in rows),
            default=0.0,
        )  # fmt: skip
    scales["f"] = max(scales["f"], floor)
    scales["m"] = max(scales["m"], scales["f"] * extent)
    out = []
    for r, p in rows:
        residual = r + p
        worst = 0.0
        for name, group in (("f", forces), ("m", moments)):
            if group and scales[name]:
                worst = max(worst, float(np.abs(residual[group]).max()) / scales[name])
        out.append(worst)
    return out


def _static_rows(project: Any, case: Any, res: Any, factors: Any, resultants: dict) -> list:
    pre = _preload_factors(project, case, factors)
    rows = []
    for k in range(res.n_steps):
        t = (k + 1) * case.load_factor_increment
        own = [(p, case.factor_of(i) * factors(p, t)) for i, p in enumerate(case.pattern_ids)]
        if _geometric(project, case):
            disp = {n.id: eq.to_global6(project, res.node_disp[n.id][k]) for n in project.nodes}
            moved = {nid: d[:3] for nid, d in disp.items()}
            local = {
                p.id: eq.pattern_resultant(project, p, moved)
                for p in project.load_patterns
                if p.type == "Plain"
            }
            rows.append(
                (
                    eq.reaction_resultant(project, res.node_reaction, k, disp),
                    eq.applied(project, pre + own, local),
                )
            )
        else:
            rows.append(
                (
                    eq.reaction_resultant(project, res.node_reaction, k),
                    eq.applied(project, pre + own, resultants),
                )
            )
    return rows


def _staged_rows(project: Any, case: Any, res: Any, factors: Any) -> list:
    plan = stage_plan(project, case)
    patterns = {p.id: p for p in project.load_patterns}
    total = np.zeros(6)
    rows = []
    for k, stage in enumerate(case.stages):
        built = set(plan.added[k]) | (set(plan.initial) if k == 0 else set())
        for pid in stage.pattern_ids:
            total = total + eq.pattern_resultant(project, patterns[pid], weighed=built) * factors(
                pid, 1.0
            )
        rows.append((eq.reaction_resultant(project, res.node_reaction, k), total.copy()))
    return rows


def _influence_rows(project: Any, case: Any, res: Any) -> list:
    load = np.zeros(3)
    load["XYZ".index(case.direction)] = case.load
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    rows = []
    for k, stop in enumerate(influence_positions(project, case.path, case.stations)):
        if stop.node_id is not None:
            point = coords[stop.node_id]
        else:
            start, axes, length = eq._member(project, stop.element_id)
            point = start + stop.fraction * length * axes[0]
        rows.append((eq.reaction_resultant(project, res.node_reaction, k), eq._wrench(load, point)))
    return rows


def _pushover(project: Any, case: Any, res: Any, factors: Any, resultants: dict) -> list[float]:
    direction = np.zeros(6)
    dof = case.control_dof - 1
    direction[dof if project.ndm == 3 else (0, 2, 4)[dof]] = 1.0
    pre = _preload_factors(project, case, factors)
    expected = np.array(
        [
            float(
                eq.applied(
                    project, pre + [(p, factors(p, res.load_factor[k])) for p in case.pattern_ids],
                    resultants,
                ) @ direction
            )
            for k in range(1, res.n_steps + 1)
        ]
    )  # fmt: skip
    shear = np.asarray(res.base_shear[1:], dtype=float)
    scale = max(float(np.abs(expected).max(initial=0.0)), float(np.abs(shear).max(initial=0.0)))
    out = np.abs(shear - expected) / scale if scale else np.zeros_like(shear)
    return [0.0, *out.tolist()]  # step 0 is the state before the first step


def _lumped_masses(project: Any, case: Any) -> dict[int, np.ndarray]:
    """Each joint's translational mass: what OpenSees holds at it plus half of each
    member's (a lumped or a consistent bar mass sums to that in each direction)."""
    ops.wipe()
    OpenSeesRunner(project, ops_module=ops).build(case)
    out = {
        n.id: eq.to_global6(
            project, np.array([ops.nodeMass(n.id, d) for d in range(1, project.ndf + 1)])
        )
        for n in project.nodes
    }
    ops.wipe()
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    materials = {m.id: m for m in project.materials}
    for e in project.elements:
        if e.type == "Quad":
            # Its material's density over its area, to each corner by its shape function.
            density = float(getattr(materials[e.material_id], "rho", 0.0) or 0.0)
            if density:
                points = np.array([coords[nid] for nid in e.nodes])
                shares = quad_shape_products(points).sum(axis=1)
                for nid, share in zip(e.nodes, shares, strict=True):
                    out[nid][:3] += density * e.thickness * share
            continue
        rho = float(getattr(e, "rho", 0.0) or 0.0)
        if rho and len(e.nodes) == 2:
            half = 0.5 * rho * float(np.linalg.norm(coords[e.nodes[1]] - coords[e.nodes[0]]))
            for nid in e.nodes:
                out[nid][:3] += half
    return out


def _translations(project: Any, history: np.ndarray) -> np.ndarray:
    """Global X, Y, Z of a stored nodal history (rows are steps, OpenSees' DOF order)."""
    out = np.zeros((history.shape[0], 3))
    slots = range(3) if project.ndm == 3 else (0, 2)
    for k, slot in enumerate(slots):
        if k < history.shape[1]:
            out[:, slot] = history[:, k]
    return out


def _rotary_coupling(project: Any, res: Any, steps: int) -> np.ndarray:
    """The sideways inertia of a consistent-mass frame's end rotations, per step.

    A frame's consistent mass ties the force across it to its end rotations: summed
    over its translational rows, ``rho L^2 / 12 (a_ri - a_rj)`` along local y for the
    rotations about local z (and ``-rho L^2 / 12 (a_ri - a_rj)`` along local z for those
    about local y), on the member's current chord (a corotational member turns).
    """
    out = np.zeros((steps, 3))
    for e in project.elements:
        if not getattr(e, "consistent_mass", False) or "Truss" in e.type or len(e.nodes) != 2:
            continue
        rho = float(getattr(e, "rho", 0.0) or 0.0)
        if not rho:
            continue
        i, j = e.nodes
        xi = np.asarray(project.node(i).coords, dtype=float)
        xj = np.asarray(project.node(j).coords, dtype=float)
        length = float(np.linalg.norm(xj - xi))
        pi = xi + _translations(project, res.node_disp_history(i))
        pj = xj + _translations(project, res.node_disp_history(j))
        ai, aj = res.node_accel_history(i), res.node_accel_history(j)
        chord = (pj - pi) / np.linalg.norm(pj - pi, axis=1)[:, None]
        if project.ndm == 2:
            # In the X-Z plane local y is (-x_z, 0, x_x); the stored rotation is about +Y,
            # OpenSees' about local z is its negative.
            y = np.column_stack([-chord[:, 2], np.zeros(steps), chord[:, 0]])
            out += rho * length**2 / 12.0 * (-(ai[:, 2] - aj[:, 2]))[:, None] * y
            continue
        angle = float(getattr(e, "local_axis_angle", 0.0) or 0.0)
        for k in range(steps):
            axes = frame_local_axes(3, pi[k], pj[k], angle)
            if axes is None:
                continue
            _x, y, z = axes
            about_z = float((ai[k, 3:6] - aj[k, 3:6]) @ z)
            about_y = float((ai[k, 3:6] - aj[k, 3:6]) @ y)
            out[k] += rho * length**2 / 12.0 * (about_z * y - about_y * z)
    return out


def _transient(project: Any, case: Any, res: Any, factors: Any, resultants: dict) -> list[float]:
    assert res.node_reaction, "a time history records its supports' reactions"
    if case.modal_damping is not None:
        pytest.skip("modal damping forces are not Rayleigh forces at the joints")
    masses = _lumped_masses(project, case)
    patterns = {p.id: p for p in project.load_patterns}
    removed = set(case.remove_patterns or [])
    pre = [(p, f) for p, f in _preload_factors(project, case, factors) if p not in removed]
    alpha = float(case.rayleigh_alpha_m or 0.0)
    time = res.time()
    reactions = sum(_translations(project, r) for r in res.node_reaction.values())
    applied = np.tile(eq.applied(project, pre, resultants)[:3], (len(time), 1))
    ground = np.zeros((len(time), 3))
    for pid in case.pattern_ids:
        pattern = patterns[pid]
        if isinstance(pattern, UniformExcitationPattern):
            d = pattern.direction - 1
            series = next(ts for ts in project.time_series if ts.id == pattern.accel_series_id)
            ground[:, d if project.ndm == 3 else (0, 2, 4)[d]] += pattern.factor * (
                factors.series_values(series, time)
            )
        elif pattern.type == "Plain":
            series = factors.series_of(pid)
            values = np.ones(len(time)) if series is None else factors.series_values(series, time)
            applied += np.outer(values, resultants[pid][:3])
    inertia = np.zeros((len(time), 3))
    for n in project.nodes:
        m = masses[n.id][:3]
        if not m.any():
            continue
        a = _translations(project, res.node_accel_history(n.id))
        v = _translations(project, res.node_vel_history(n.id))
        free = ~np.asarray(n.restraint[:3], dtype=bool)
        inertia += m * (a + alpha * v) + m * free * ground
    inertia += _rotary_coupling(project, res, len(time))
    residual = reactions + applied - inertia
    comps = [c for c in eq.active_components(project) if c < 3]
    scale = max(float(np.abs(x).max(initial=0.0)) for x in (reactions, applied, inertia))
    worst = np.abs(residual[:, comps]).max(axis=1)
    return (worst / scale).tolist() if scale else [0.0] * len(worst), scale


def _opensees_unbalance(project: Any, case: Any, out: Path) -> np.ndarray:
    """Per stored step of ``case``, the largest global component of what OpenSees itself
    leaves unbalanced at the joints that are not supports (``reactions -dynamic`` there:
    the unbalance, inertia and damping included), from the same run in this process.

    It is what the supports' recorded reactions miss when the application adds
    nothing: an equalDOF pair's constraint forces cancel in the sum.
    """
    from opensees_studio.services.support_reactions import reaction_nodes

    ops.wipe()
    runner = OpenSeesRunner(project, ops_module=ops)
    stepped = runner._step_with_fallback
    supports: set[int] = set()
    rows: list[np.ndarray] = []
    ndm = project.ndm

    def step(c: Any, args: tuple[Any, ...], fallback_iter: int) -> int:
        status = stepped(c, args, fallback_iter)
        if c.id != case.id or status != 0:
            return status
        if not supports:
            attached = runner._frame_plan.attached
            for nid in reaction_nodes(project, attached):
                supports.update([nid, *(e.tag for e in attached.get(nid, ()))])
        ops.reactions("-dynamic")
        total = np.zeros(3)
        for tag in ops.getNodeTags():
            if tag in supports:
                continue
            force = np.array([ops.nodeReaction(tag, d + 1) for d in range(ndm)])
            total[[0, 1, 2] if ndm == 3 else [0, 2]] += force
        rows.append(total)
        return status

    runner._step_with_fallback = step  # type: ignore[method-assign]
    runner.run(case, out)
    ops.wipe()
    comps = [c for c in eq.active_components(project) if c < 3]
    return np.array([np.abs(row[comps]).max() for row in rows])


def _checked_cases(project: Any) -> list[Any]:
    kinds = (StaticCase, StagedCase, InfluenceLineCase, PushoverCase, TransientCase)
    return [c for c in project.analyses if isinstance(c, kinds)]


def _solve(path: Path, cases: list[Any], out: Path) -> dict[int, Any]:
    """The stored results of ``cases``, run through the analysis CLI."""
    cli = subprocess.run(
        [
            sys.executable,
            "-u",
            "-m",
            "opensees_studio.run",
            "--project",
            str(path),
            "--cases",
            *(str(c.id) for c in cases),
            "--out",
            str(out),
        ],
        capture_output=True,
        text=True,
        timeout=3600,
        cwd=path.parent,
    )
    assert cli.returncode == 0, cli.stdout[-2000:] + cli.stderr[-2000:]
    return {int(e["case_id"]): load_results(e, out) for e in load_manifest(out)["cases"]}


def _residuals(
    project: Any, case: Any, res: Any, *, cancels: bool = False
) -> tuple[list[float], float, float]:
    """Per stored step, the residual of ``case``; its tolerance; the scale of a transient."""
    factors = eq.SeriesFactors(project, ops)
    resultants = {
        p.id: eq.pattern_resultant(project, p) for p in project.load_patterns if p.type == "Plain"
    }
    comps = eq.active_components(project)
    extent = float(np.ptp([n.coords for n in project.nodes], axis=0).max()) or 1.0
    reactions = getattr(res, "node_reaction", None)
    floor, lever = 0.0, extent if cancels else 0.0
    if cancels and isinstance(reactions, dict):
        for values in reactions.values():
            joint = np.abs(np.asarray(values, dtype=float)[..., : project.ndm])
            floor = max(floor, float(joint.max(initial=0.0)))
    scale = 0.0
    if isinstance(case, StaticCase):
        residuals = _balance(
            _static_rows(project, case, res, factors, resultants), comps, lever, floor
        )
    elif isinstance(case, StagedCase):
        residuals = _balance(_staged_rows(project, case, res, factors), comps, lever, floor)
    elif isinstance(case, InfluenceLineCase):
        residuals = _balance(_influence_rows(project, case, res), comps, lever, floor)
    elif isinstance(case, PushoverCase):
        residuals = _pushover(project, case, res, factors, resultants)
    else:
        residuals, scale = _transient(project, case, res, factors, resultants)
    tolerance = TOLERANCE
    iterated = getattr(case, "algorithm", "Linear") != "Linear" or isinstance(
        case, (PushoverCase, TransientCase)
    )
    if iterated and (_inelastic(project) or _geometric(project, case)):
        tolerance = ITERATED
    if _geometric(project, case) and hasattr(res, "node_disp") and isinstance(res.node_disp, dict):
        drift = max(
            float(np.abs(np.asarray(v)[..., : project.ndm]).max()) for v in res.node_disp.values()
        )
        tolerance = max(tolerance, TOLERANCE + 0.1 * drift / extent)
    if isinstance(case, TransientCase) and _turning_consistent_mass(project):
        tolerance = max(tolerance, TURNING_CONSISTENT_MASS)
    return residuals, tolerance, scale


@pytest.mark.parametrize(
    ("example", "only"), example_params(p.stem for p in EXAMPLES.glob("*.osmodel"))
)
def test_the_reactions_balance_the_loads_in_every_case(
    example: str, only: int | None, tmp_path: Path
) -> None:
    path = EXAMPLES / f"{example}.osmodel"
    project = load_project(path)
    cases = [
        c
        for c in _checked_cases(project)
        if (example, c.id) not in COMMITTED_STIFFNESS_DAMPING and only in (None, c.id)
    ]
    if not cases:
        pytest.skip("no case with a balance to check")
    stored = _solve(path, cases, tmp_path / "cli")
    failures = []
    for case in cases:
        res = stored[case.id]
        residuals, tolerance, scale = _residuals(
            project, case, res, cancels=example in RESULTANT_CANCELS
        )
        known = OUT_OF_BALANCE.get((example, case.id), {})
        off = [
            k
            for k, value in enumerate(residuals)
            if value > (max(tolerance, KNOWN_AT_MOST) if k in known else tolerance)
        ]
        if off and isinstance(case, TransientCase) and _inelastic(project):
            # Off by exactly what OpenSees accepted, or the application added something.
            accepted = _opensees_unbalance(project, case, tmp_path / f"in_process_{case.id}")
            assert len(accepted) == len(residuals), (len(accepted), len(residuals))
            off = [k for k in off if abs(residuals[k] - accepted[k] / scale) > tolerance]
        failures += [
            f"case {case.id} {case.type} step {k}: {residuals[k]:.3g} (tolerance {tolerance:.1g})"
            for k in off
        ]
    assert not failures, "\n".join(failures)


@pytest.mark.xfail(
    strict=True,
    reason="reactions recorded after the commit carry damping on the new committed "
    "stiffness (COMMITTED_STIFFNESS_DAMPING)",
)
@pytest.mark.parametrize(("example", "case_id"), sorted(COMMITTED_STIFFNESS_DAMPING))
def test_committed_stiffness_damping_reactions_balance(
    example: str, case_id: int, tmp_path: Path
) -> None:
    path = EXAMPLES / f"{example}.osmodel"
    project = load_project(path)
    case = next(c for c in project.analyses if c.id == case_id)
    residuals, tolerance, _scale = _residuals(
        project, case, _solve(path, [case], tmp_path)[case_id]
    )
    worst = max(residuals)  # measured: COMMITTED_STIFFNESS_DAMPING[example, case_id]
    assert worst <= tolerance, f"{worst:.3g} (tolerance {tolerance:.1g})"
