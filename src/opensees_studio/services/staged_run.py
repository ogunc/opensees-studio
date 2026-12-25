"""Staged construction: the run of a :class:`~opensees_studio.core.StagedCase`.

The functions take the :class:`~opensees_studio.services.opensees_runner.OpenSeesRunner`
that builds the model (``runner``): its OpenSees module, project, frame plan and
emitters. ``OpenSeesRunner._run_staged`` calls :func:`run_staged`.
"""

from __future__ import annotations

import itertools
from typing import Any

import numpy as np

from opensees_studio.core import (
    BeamWithHingesElement,
    CorotTrussElement,
    DispBeamColumn,
    ElasticBeamColumn,
    ForceBeamColumn,
    StagedCase,
    TrussElement,
)
from opensees_studio.core.analysis import test_args
from opensees_studio.core.diaphragms import constrained_node_ids, rigid_diaphragms
from opensees_studio.core.staging import late_joints, stage_plan
from opensees_studio.services.results import StaticResults


def run_staged(runner: Any, case: StagedCase) -> StaticResults:
    """Staged construction: one static result row per stage (see :class:`StagedCase`).

    The model is built whole, then the elements of later stages are removed
    and the joints only they reach are held still in every free DOF. At each
    stage the new joints are released (and, with ``new_joints="follow"``,
    placed by the rigid continuation of an active joint they connect to), the
    new elements are added back on their design chord, stress-free
    (:func:`emit_on_design_chord`), removed ones are
    taken out, and the stage's patterns are applied in ``n_steps`` and locked
    with ``loadConst``.
    """
    ops = runner._ops
    plan = stage_plan(runner.project, case)
    if plan.errors:
        raise ValueError("\n".join(plan.errors))
    # A joint held still until its elements are built cannot be in a constraint.
    tied: set[int] = set()
    for mp in runner.project.mp_constraints:
        tied |= {mp.retained_node, mp.constrained_node}
    for diaphragm in rigid_diaphragms(runner.project):
        tied |= {diaphragm.retained_node, *constrained_node_ids(runner.project, diaphragm)}
    for link in runner.project.rigid_links:
        tied |= {link.retained_node, link.constrained_node}
    conflict = sorted(late_joints(runner.project, plan) & tied)
    if conflict:
        raise ValueError(
            f"Staged case {case.id}: joint(s) {', '.join(map(str, conflict[:8]))} appear "
            "in a later stage and are in a constraint, diaphragm or rigid link: build "
            "them from the start."
        )
    elements = {el.id: el for el in runner.project.elements}
    for eid in sorted(plan.staged):
        member = runner._frame_plan.members.get(eid)
        if member is not None and tuple(member.nodes) != tuple(elements[eid].nodes):
            raise ValueError(
                f"Staged case {case.id}: member {eid} has end releases or rigid end zones "
                "(hidden joints), which a construction stage cannot add or remove yet. "
                "Build it from the start, or model the release another way."
            )
    ndf = len(runner._dof_idx)
    node_ids = [n.id for n in runner.project.nodes]
    restraint = {
        n.id: [bool(n.restraint[runner._dof_idx[d]]) for d in range(ndf)]
        for n in runner.project.nodes
    }
    held: dict[int, list[int]] = {}  # node -> solver DOFs (1-based) held by the stage logic

    def touched(active: set[int]) -> set[int]:
        return {n for eid in active for n in getattr(elements[eid], "nodes", ())}

    def hold(nodes: set[int]) -> None:
        for nid in sorted(nodes):
            if nid in held:
                continue
            dofs = [d + 1 for d in range(ndf) if not restraint[nid][d]]
            if dofs:
                ops.fix(nid, *[1 if (d + 1) in dofs else 0 for d in range(ndf)])
            held[nid] = dofs

    def release(nid: int) -> None:
        for dof in held.pop(nid, []):
            ops.remove("sp", nid, dof)

    active = set(plan.initial)
    for eid in sorted(set(elements) - active):
        ops.remove("element", eid)
    hold(set(node_ids) - touched(active) & touched(set(elements)))

    n_stages = len(case.stages)
    timed = case.time_dependent
    constant_tag = 0
    if timed:
        # Time is the concrete's age: loads act at once (a constant series)
        # and stay while the stage's duration passes with creep on.
        constant_tag = max((ts.id for ts in runner.project.time_series), default=0) + 1
        ops.timeSeries("Constant", constant_tag)
        ops.setTime(case.start_time)
    node_disp = {nid: np.zeros((n_stages, ndf)) for nid in node_ids}
    node_reaction = {nid: np.zeros((n_stages, ndf)) for nid in node_ids}
    element_forces: dict[int, np.ndarray] = {}
    element_stresses: dict[int, np.ndarray] = {}
    notes = list(runner._case_notes)
    done_patterns: set[int] = set()
    total_steps = sum(stage.n_steps for stage in case.stages)
    completed = 0
    for k, stage in enumerate(case.stages):
        label = f"stage {k + 1}" + (f" ({stage.name})" if stage.name else "")
        new = [eid for eid in plan.added[k] if eid not in active]
        fresh = touched(set(new)) - touched(active)
        # Joints that appear with this stage: released, and placed at their design
        # position (OpenSees records it when the element is added) or rigidly.
        placed = (
            place_new_joints(runner, fresh, new, touched(active), elements)
            if case.new_joints == "follow"
            else {}
        )
        for nid in sorted(fresh & set(held)):
            release(nid)
        for nid, values in placed.items():
            for dof, value in enumerate(values, start=1):
                ops.setNodeDisp(nid, dof, float(value), "-commit")
        for eid in new:
            runner._emit_staged_element(elements[eid])
        active |= set(new)
        gone = [eid for eid in plan.removed[k] if eid in active]
        for eid in gone:
            ops.remove("element", eid)
        active -= set(gone)
        orphans = touched(set(gone)) - touched(active)
        hold(orphans)

        ids = [pid for pid in stage.pattern_ids if pid not in done_patterns]
        runner._self_weight_scope = set(new) | (set(plan.initial) if k == 0 else set())
        try:
            if ids and timed:
                patterns = {p.id: p for p in runner.project.load_patterns}
                for pid in ids:
                    runner._emit_pattern(
                        patterns[pid].model_copy(update={"time_series_id": constant_tag})
                    )
            elif ids:
                runner._emit_patterns_for_case(ids)
        finally:
            runner._self_weight_scope = None
        done_patterns |= set(ids)
        ops.wipeAnalysis()
        if timed:
            ops.setCreep(0)
            setup_staged_analysis(runner, case, 0.0)
            staged_step(runner, label, 1, 1)
            completed += 1
            if stage.duration > 0.0:
                ops.setCreep(1)
                times = np.geomspace(1.0, stage.duration + 1.0, stage.time_steps + 1) - 1.0
                for step, (t0, t1) in enumerate(itertools.pairwise(times)):
                    ops.integrator(case.integrator, float(t1 - t0))
                    staged_step(runner, label, step + 1, stage.time_steps)
                ops.setCreep(0)
            runner._progress(min(completed, total_steps), total_steps)
        else:
            setup_staged_analysis(runner, case, 1.0 / stage.n_steps if ids else 0.0)
            steps = stage.n_steps if ids else 1
            for step in range(steps):
                staged_step(runner, label, step + 1, steps)
                completed += 1
                runner._progress(min(completed, total_steps), total_steps)
            ops.loadConst("-time", 0.0)
        ops.reactions()
        for nid in node_ids:
            if nid in held:
                continue  # not built yet (or taken away): no displacement, no reaction
            for j in range(ndf):
                node_disp[nid][k, j] = ops.nodeDisp(nid, j + 1) * runner._dof_sign[j]
            node_reaction[nid][k, :] = (
                np.asarray(runner._node_reactions(nid, ndf), dtype=float) * runner._dof_sign
            )
        for eid in sorted(active):
            forces = runner._element_local_force(eid)
            if eid not in element_forces:
                element_forces[eid] = np.zeros((n_stages, len(forces)))
            element_forces[eid][k, :] = forces
            stresses = runner._element_stress_resultants(eid)
            if stresses is not None:
                if eid not in element_stresses:
                    element_stresses[eid] = np.zeros((n_stages, runner.STRESS_RESULTANTS))
                element_stresses[eid][k, :] = stresses
    return StaticResults(
        case_id=case.id,
        case_name=case.name,
        n_steps=n_stages,
        node_disp=node_disp,
        node_reaction=node_reaction,
        element_forces=element_forces,
        element_stresses=element_stresses,
        warnings=notes,
    )


#: What OpenSees adds stress-free on joints that have moved: a frame (its geometric
#: transformation) and a truss record the joints' displacement when they are added and
#: subtract it. A corotational truss does not (:func:`emit_unstrained_corot_truss`
#: cancels the strain of that displacement instead), nor does a shell or a link: they
#: are added as they always were.
RECORDS_INITIAL_DISPLACEMENT = (
    ElasticBeamColumn,
    ForceBeamColumn,
    DispBeamColumn,
    BeamWithHingesElement,
    TrussElement,
)


def emit_on_design_chord(runner: Any, element: Any) -> None:
    """Add a stage's element so that it starts stress-free on its design chord.

    OpenSees subtracts the displacement the element's joints already have, so it
    starts stress-free, but it also builds the chord from the joints' coordinates
    plus that displacement: a member built on moved joints took the moved length and
    direction, its loads (given in its design local axes) turned with it, and its end
    forces balanced about the moved chord, not about the joints (``staged_frame``'s
    reactions missed its loads by 1.9e-7). While the element is added each moved
    joint stands at its coordinates minus its displacement, so the chord OpenSees
    records is the design one; then the joint goes back.
    """
    if isinstance(element, CorotTrussElement):
        emit_unstrained_corot_truss(runner, element)
        return
    if not isinstance(element, RECORDS_INITIAL_DISPLACEMENT):
        runner._emit_element(element)
        return
    ops = runner._ops
    ndm = runner.project.ndm
    moved: dict[int, list[float]] = {}
    for nid in dict.fromkeys(getattr(element, "nodes", ())):
        disp = [float(ops.nodeDisp(nid, d + 1)) for d in range(ndm)]
        if any(disp):
            coords = [float(v) for v in ops.nodeCoord(nid)]
            moved[nid] = coords
            for d in range(ndm):
                ops.setNodeCoord(nid, d + 1, coords[d] - disp[d])
    try:
        runner._emit_element(element)
    finally:
        for nid, coords in moved.items():
            for d in range(ndm):
                ops.setNodeCoord(nid, d + 1, coords[d])


def corot_truss_strain(ops: Any, nodes: tuple[int, int], ndm: int) -> float:
    """The engineering strain a ``corotTruss`` between ``nodes`` would start with now.

    ``corotTruss`` takes its length from the joints' coordinates and its strain from
    their whole displacement, so a member added on joints that have moved starts
    stretched by what they moved apart.
    """
    xi, xj = (np.asarray(ops.nodeCoord(n), dtype=float)[:ndm] for n in nodes)
    ui, uj = (np.array([float(ops.nodeDisp(n, d + 1)) for d in range(ndm)]) for n in nodes)
    length = float(np.linalg.norm(xj - xi))
    return (float(np.linalg.norm((xj + uj) - (xi + ui))) - length) / length


def emit_unstrained_corot_truss(runner: Any, element: CorotTrussElement) -> None:
    """Add a stage's corotational truss so that it starts stress-free.

    OpenSees' ``corotTruss`` records no initial displacement (a ``truss`` or a frame
    does): added on joints that have moved, it carried the force of their relative
    displacement from the first step (4.98e4 N in slice 22's check). Its material is
    wrapped in an ``InitStrainMaterial`` that takes that strain off, so the member
    starts at zero force on its design length and direction, as a truss does.

    ``InitStrainMaterial`` commits its material at the opposite strain when it is
    made: an inelastic material that this strain takes past its elastic range would
    not come back to zero. That is checked on a spare copy and refused.
    """
    ops = runner._ops
    nodes = (element.nodes[0], element.nodes[1])
    strain = corot_truss_strain(ops, nodes, runner.project.ndm)
    if strain == 0.0:
        runner._emit_element(element)
        return
    tags = runner._frame_plan.material_tags
    tag, probe, reference = tags.take(), tags.take(), tags.take()
    ops.uniaxialMaterial("InitStrainMaterial", probe, element.material_id, -strain)
    ops.uniaxialMaterial("InitStrainMaterial", reference, element.material_id, 0.0)
    ops.testUniaxialMaterial(probe)
    ops.setStrain(strain)
    left = float(ops.getStress())
    ops.testUniaxialMaterial(reference)
    ops.setStrain(strain)
    full = float(ops.getStress())
    if abs(left) > UNSTRAINED_TOLERANCE * abs(full):
        raise ValueError(
            f"Corotational truss {element.id} is added by a stage on joints that have "
            f"moved apart by a strain of {strain:.3g}, past the elastic range of its "
            f"material {element.material_id}, so it cannot start stress-free. Build it "
            "in an earlier stage, or make it a Truss."
        )
    ops.uniaxialMaterial("InitStrainMaterial", tag, element.material_id, -strain)
    runner._emit_element(element.model_copy(update={"material_id": tag}))


#: The force a corotational truss may keep at the stage that adds it, as a fraction of
#: the force its joints' displacement would give it.
UNSTRAINED_TOLERANCE = 1e-9


def staged_step(runner: Any, label: str, step: int, steps: int) -> None:
    status = runner._ops.analyze(1)
    if status != 0:
        raise RuntimeError(
            f"Staged analysis failed in {label}, step {step}/{steps} "
            f"(ops.analyze returned {status})."
        )


def setup_staged_analysis(runner: Any, case: StagedCase, increment: float) -> None:
    """The case's solver objects, with a load increment for this stage."""
    ops = runner._ops
    ops.system(case.system, *case.system_args)
    ops.numberer(case.numberer)
    runner._constraints(case)
    ops.test(case.test, *test_args(case.test, case.tolerance, case.max_iter, case.test_norm))
    ops.algorithm(case.algorithm, *case.algorithm_args)
    ops.integrator(case.integrator, increment)
    ops.analysis("Static")


def place_new_joints(
    runner: Any,
    fresh: set[int],
    new_elements: list[int],
    anchored: set[int],
    elements: dict[int, Any],
) -> dict[int, list[float]]:
    """Solver displacements of the joints a stage creates: a rigid continuation.

    Each new joint takes the motion of the active joint it is built from (a
    breadth-first walk through the stage's new elements): the same rotation
    and the translation ``u + theta x (x_new - x_old)`` (small rotations). A
    group with no active joint stays at zero.
    """
    ops = runner._ops
    ndf = runner.project.ndf
    slots = runner._dof_idx
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in runner.project.nodes}
    neighbours: dict[int, set[int]] = {}
    for eid in new_elements:
        nodes = list(getattr(elements[eid], "nodes", ()))
        for a in nodes:
            neighbours.setdefault(a, set()).update(b for b in nodes if b != a)

    def motion(nid: int) -> np.ndarray:
        full = np.zeros(6)
        for d in range(ndf):
            full[slots[d]] = float(ops.nodeDisp(nid, d + 1)) * runner._dof_sign[d]
        return full

    state: dict[int, np.ndarray] = {}
    queue = [n for n in sorted(anchored) if n in neighbours]
    for n in queue:
        state[n] = motion(n)
    while queue:
        current = queue.pop(0)
        for nxt in sorted(neighbours.get(current, ())):
            if nxt in state or nxt not in fresh:
                continue
            base = state[current]
            theta = base[3:]
            arm = coords[nxt] - coords[current]
            moved = np.zeros(6)
            moved[:3] = base[:3] + np.cross(theta, arm)
            moved[3:] = theta
            state[nxt] = moved
            queue.append(nxt)
    out: dict[int, list[float]] = {}
    for nid in fresh:
        if nid not in state:
            continue
        full = state[nid]
        out[nid] = [full[slots[d]] * runner._dof_sign[d] for d in range(ndf)]
    return out
