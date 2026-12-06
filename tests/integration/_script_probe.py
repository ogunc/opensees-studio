"""Run an exported OpenSeesPy script and keep the state it reaches, for the parity test.

Usage: ``python _script_probe.py <script> <project> <case id> <out.npz>``, in a
fresh interpreter (one OpenSees domain, and the script's eigen call is the first
of its process, as in the application's child).

The probe wraps ``ops.analyze`` (and, for a pushover, ``ops.reactions``, which
the runner calls after each step it keeps) and ``ops.eigen``, then runs the
script unchanged. At each kept step it reads what the application stores for
that case type, with the runner's own readers where the runner combines
OpenSees' numbers (a joint's reaction with its hidden nodes', a corotational
truss's axial force): displacements, reactions and element end forces of a
static, staged or influence line step; displacements, reactions, base shear
and local forces of a pushover step; displacements, velocities, accelerations
and local forces of a transient step (every ``stride``-th committed step of a
long history, and the last); eigenvalues and eigenvectors of an eigen call. A
static script's ``heated_end_forces`` (the end forces of the members under a
temperature load, as the script reports them) is kept per step as well.
"""

from __future__ import annotations

import json
import runpy
import sys
from typing import Any

import numpy as np
import openseespy.opensees as ops

from opensees_studio.services import load_project
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.opensees_script import _CallRecorder
from opensees_studio.services.truss_forces import element_end_forces

#: A transient keeps about this many node-steps; a longer history is sampled.
NODE_STEPS = 200_000


def main(script: str, project_path: str, case_id: int, out: str) -> None:
    project = load_project(project_path)
    case = next(c for c in project.analyses if c.id == case_id)
    kind = type(case).__name__
    reader = OpenSeesRunner(project, ops_module=_CallRecorder())
    reader.build(case)  # the hidden nodes and the DOF map, without OpenSees
    reader._ops = ops
    ndf = len(reader._dof_idx)
    nodes = [n.id for n in project.nodes]
    elements = [e.id for e in project.elements]
    transient = kind == "TransientCase"
    stride = (
        max(1, -(-case.n_steps * len(nodes) // NODE_STEPS)) if transient else 1  # ceil
    )
    kept: dict[str, list[Any]] = {"step": [], "time": [], "disp": [], "vel": [], "accel": []}
    kept.update({"react": []})
    forces: dict[int, list[list[float]]] = {e: [] for e in elements}
    eigens: list[dict[str, Any]] = []
    committed = [0]

    def vector(read: Any, nid: int) -> list[float]:
        return [read(nid, d) for d in range(1, ndf + 1)]

    def local_force(eid: int) -> list[float]:
        if eid in reader._corot_ids:
            return list(element_end_forces(ops, eid, reader._corot_ids, project.ndm))
        try:
            return list(ops.eleResponse(eid, "localForce") or [])
        except Exception:
            return []

    def pushover_force(eid: int) -> list[float]:
        try:
            values = ops.eleResponse(eid, "localForce")
        except Exception:
            values = []
        return list(values or ops.eleForce(eid))

    def keep(step: int) -> None:
        kept["step"].append(step)
        kept["time"].append(ops.getTime())
        kept["disp"].append([vector(ops.nodeDisp, n) for n in nodes])
        if transient:
            kept["vel"].append([vector(ops.nodeVel, n) for n in nodes])
            kept["accel"].append([vector(ops.nodeAccel, n) for n in nodes])
            for e in elements:
                forces[e].append(local_force(e))
            return
        kept["react"].append([reader._node_reactions(n, ndf) for n in nodes])
        read = pushover_force if kind == "PushoverCase" else reader._element_local_force
        for e in elements:
            forces[e].append(list(read(e) or []))

    real_analyze, real_reactions, real_eigen = ops.analyze, ops.reactions, ops.eigen

    def analyze(*args: Any) -> int:
        status = real_analyze(*args)
        if status != 0 or kind == "PushoverCase":
            return status
        if transient:
            if len(args) < 2:
                return status  # a static preload step
            committed[0] += 1
            if committed[0] % stride and committed[0] != case.n_steps:
                return status
            keep(committed[0])
            return status
        real_reactions()
        keep(len(kept["step"]))
        return status

    def reactions(*args: Any) -> None:
        real_reactions(*args)
        if kind == "PushoverCase":
            keep(len(kept["step"]))

    def eigen(*args: Any) -> Any:
        values = real_eigen(*args)
        listed = [float(v) for v in (values if hasattr(values, "__len__") else [values])]
        shapes = [
            [vector(lambda n, d, m=m: ops.nodeEigenvector(n, m, d), n) for n in nodes]
            for m in range(1, len(listed) + 1)
        ]
        eigens.append({"values": listed, "shapes": shapes})
        return values

    ops.analyze, ops.reactions, ops.eigen = analyze, reactions, eigen
    namespace = runpy.run_path(script, run_name="__main__")
    # A heated member's end forces as the script reports them, one row per step.
    heated: dict[int, list[list[float]]] = {}
    for step in namespace.get("heated_end_forces", []):
        for e, values in step.items():
            heated.setdefault(int(e), []).append([float(v) for v in values])

    n = len(kept["step"])
    arrays = {
        "step": np.asarray(kept["step"], dtype=int),
        "time": np.asarray(kept["time"], dtype=float),
        "eigens": np.asarray(json.dumps(eigens)),
    }
    for key in ("disp", "vel", "accel", "react"):
        if kept[key]:
            arrays[key] = np.asarray(kept[key], dtype=float).reshape(n, len(nodes), ndf)
    for e, rows in forces.items():
        width = max((len(r) for r in rows), default=0)
        arrays[f"force_{e}"] = np.array(
            [r + [np.nan] * (width - len(r)) for r in rows], dtype=float
        ).reshape(n, width)
    for e, rows in heated.items():
        arrays[f"heated_{e}"] = np.asarray(rows, dtype=float)
    np.savez(out, **arrays)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4])
