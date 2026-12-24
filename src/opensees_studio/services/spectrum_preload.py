"""The static response to each mode's load of a structure under its preloads.

A response spectrum case on a modal case with preloads (a gravity load with
P-Delta, say) takes the modes of the loaded structure, and the forces of each
mode must come from the same stiffness: the tangent stiffness under the
preloads, with its geometric part. So each mode's equivalent load is applied on
top of the preloaded state, solved with that stiffness (``Linear -factorOnce``,
factorised once at the preloaded state), and its response is what changed from
that state: the preload's own forces are not part of the earthquake. The load
is then taken off again with the same stiffness, which brings the structure
back to the preloaded state before the next mode.

This module calls OpenSees: it runs in the analysis child, never in the GUI.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import numpy as np

if TYPE_CHECKING:
    from opensees_studio.services.opensees_runner import OpenSeesRunner

Field = dict[int, np.ndarray]


def _state(runner: OpenSeesRunner, ndf: int) -> dict[str, Field]:
    runner._ops.reactions()
    forces: Field = {}
    stresses: Field = {}
    for el in runner.project.elements:
        forces[el.id] = np.asarray(runner._element_local_force(el.id), dtype=float)
        resultants = runner._element_stress_resultants(el.id)
        if resultants is not None:
            stresses[el.id] = np.asarray(resultants, dtype=float)
    return {
        "node_reaction": {
            n.id: np.asarray(runner._node_reactions(n.id, ndf), dtype=float)
            for n in runner.project.nodes
        },
        "element_forces": forces,
        "element_stresses": stresses,
    }


def load_label(mode: int) -> str:
    """What a static load of a spectrum case is: a mode's, or key 0, the accidental torsion."""
    return f"mode {mode}" if mode else "the accidental torsion"


def _displacements(runner: OpenSeesRunner, ndf: int) -> Field:
    return {
        n.id: np.array(runner._ops.nodeDisp(n.id), dtype=float)[:ndf] * runner._dof_sign
        for n in runner.project.nodes
    }


def _difference(after: dict[str, Field], before: dict[str, Field]) -> dict[str, Field]:
    return {
        name: {key: value - before[name][key] for key, value in field.items()}
        for name, field in after.items()
    }


def preloaded_modal_responses(
    runner: OpenSeesRunner, loads_by_mode: dict[int, dict[int, np.ndarray]], constraints: Any
) -> dict[str, dict[int, Field]]:
    """Reactions, element forces and shell resultants of each mode, as increments.

    Same layout as ``OpenSeesRunner._modal_static_responses``; the preloads have
    already run and been locked (``loadConst``). ``constraints`` is the handler
    for the solves.
    """
    ops = runner._ops
    ndf = len(runner._dof_idx)
    out: dict[str, dict[int, Field]] = {
        "node_reaction": {},
        "element_forces": {},
        "element_stresses": {},
        "node_disp": {},
    }
    ops.wipeAnalysis()
    series = runner._next_extra_series
    runner._next_extra_series += 1
    ops.timeSeries("Constant", series)
    ops.system("UmfPack")
    ops.numberer("RCM")
    ops.constraints(constraints)
    ops.test("NormDispIncr", 1.0e-12, 10)
    ops.algorithm("Linear", "-factorOnce")
    ops.integrator("LoadControl", 1.0)
    ops.analysis("Static")
    base = _state(runner, ndf)
    rest = _displacements(runner, ndf) if 0 in loads_by_mode else {}
    for mode, loads in loads_by_mode.items():
        tag = runner._next_extra_pattern
        runner._next_extra_pattern += 1
        ops.pattern("Plain", tag, series)
        for nid, vec in loads.items():
            full = np.zeros(ndf)
            full[: vec.size] = vec
            # Mode shapes carry global signs; OpenSees takes its own.
            ops.load(nid, *[float(x) for x in full * runner._dof_sign])
        if ops.analyze(1) != 0:
            raise RuntimeError(f"The static solve for the load of {load_label(mode)} failed.")
        if mode == 0:
            moved = _displacements(runner, ndf)
            out["node_disp"][mode] = {nid: u - rest[nid] for nid, u in moved.items()}
        for name, field in _difference(_state(runner, ndf), base).items():
            out[name][mode] = field
        ops.remove("loadPattern", tag)
        if ops.analyze(1) != 0:
            raise RuntimeError(f"Taking the load of {load_label(mode)} off again failed.")
    ops.wipeAnalysis()
    return out
