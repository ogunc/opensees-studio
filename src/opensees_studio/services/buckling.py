"""Linear buckling: ``(K + λ KG) φ = 0`` on the model the runner built.

OpenSees has no buckling command, so the eigenproblem is assembled here from
what OpenSees does give:

* ``K``, the elastic stiffness over the independent equations, captured through
  the ``PythonSparse`` system at the unloaded state (as the stability check
  does), so a member with a PDelta or Corotational transformation contributes
  its first-order stiffness only;
* the axial force of every frame and truss under the reference load, from a
  first-order linear static solve;
* the constraint transformation ``T`` (node DOFs from independent equations).
  The same ``PythonSparse`` callback writes chosen solution vectors and the
  node displacements OpenSees derives from them give ``T`` column by column:
  every DOF of a node depends on the equations of one node only (OpenSees'
  Transformation handler does not chain constraints), so two probes per DOF
  slot are enough, one with ones and one with each equation's number. A last
  random probe checks the result.

``KG`` is the consistent geometric stiffness of a beam under an axial force
``N`` (tension positive), the classical ``N/(30 l)`` matrix in each bending
plane, written in global coordinates with ``P = I - e eᵀ`` and ``S θ = θ × e``
so that it needs only the member's axis. A truss gets the string term ``N/l P``
alone. Elements of other kinds (shells, links, zero-length springs) add no
geometric stiffness. The member's length is measured between its joints: a
rigid end zone is not taken off.

This module calls OpenSees: it runs in the analysis child, never in the GUI.
"""

from __future__ import annotations

import contextlib
from typing import Any

import numpy as np

from opensees_studio.core import BucklingCase, StaticCase
from opensees_studio.core.modal import normalize_mode_sign
from opensees_studio.services.results import BucklingResults

#: Up to this many equations the eigenproblem is solved dense (LAPACK).
DENSE_MAX_EQUATIONS = 2_000

#: Largest accepted relative error of the probed transformation.
T_CHECK_TOLERANCE = 1e-9

_BEAM_TYPES = ("Beam",)
_TRUSS_TYPES = ("Truss",)


class _Probe:
    """``PythonSparse`` solver: keep the first matrix, answer each solve with the next vector."""

    def __init__(self, vectors: list[np.ndarray] | None = None) -> None:
        self.vectors = list(vectors or [])
        self.calls = 0
        self.matrix: Any = None
        self.num_eqn = 0
        self.error: str | None = None

    def solve(self, **kwargs: Any) -> int:
        try:
            n = int(kwargs["num_eqn"])
            if self.calls == 0:
                self.num_eqn = n
                nnz = int(kwargs["nnz"])
                values = np.frombuffer(kwargs["values"], dtype=np.float64, count=nnz).copy()
                pointer = _int_buffer(kwargs["index_ptr"], n + 1)
                indices = _int_buffer(kwargs["indices"], nnz)
                stored = int(pointer[-1])
                import scipy.sparse as sp  # type: ignore[import-untyped]

                matrix = sp.csr_matrix((values[:stored], indices[:stored], pointer), shape=(n, n))
                matrix.sum_duplicates()
                self.matrix = matrix
            x = np.frombuffer(memoryview(kwargs["x"]).cast("B"), dtype=np.float64, count=n)
            vector = self.vectors[self.calls] if self.calls < len(self.vectors) else None
            x[:] = 0.0 if vector is None else vector
        except Exception as exc:  # pragma: no cover - a broken engine build
            self.error = f"PythonSparse callback failed: {exc}"
            return -1
        finally:
            self.calls += 1
        return 0


def _int_buffer(buffer: Any, count: int) -> np.ndarray:
    size = np.frombuffer(buffer, dtype=np.uint8).size
    dtype = np.int32 if size == count * 4 else np.int64
    return np.frombuffer(buffer, dtype=dtype, count=count).astype(np.int64)


class _Layout:
    """Every OpenSees node's DOFs as rows ``index * ndf + slot``."""

    def __init__(self, ops: Any, ndf: int) -> None:
        self.ndf = ndf
        self.tags = [int(t) for t in ops.getNodeTags()]
        self.row_of = {tag: i * ndf for i, tag in enumerate(self.tags)}
        self.coords = {tag: np.asarray(ops.nodeCoord(tag), dtype=float) for tag in self.tags}

    @property
    def rows(self) -> int:
        return len(self.tags) * self.ndf

    def displacements(self, ops: Any) -> np.ndarray:
        out = np.zeros(self.rows)
        for tag in self.tags:
            values = ops.nodeDisp(tag)
            start = self.row_of[tag]
            out[start : start + len(values)] = values
        return out


def _slot_classes(ops: Any, layout: _Layout, n: int) -> dict[int, np.ndarray]:
    """The equations grouped by the DOF slot they belong to."""
    slot_of = np.full(n, -1, dtype=int)
    for tag in layout.tags:
        for k, eq in enumerate(ops.nodeDOFs(tag)):
            eq = int(eq)
            if 0 <= eq < n and slot_of[eq] < 0:
                slot_of[eq] = k
    if np.any(slot_of < 0):
        raise RuntimeError("Buckling: an equation belongs to no node DOF.")
    return {k: np.flatnonzero(slot_of == k) for k in sorted(set(slot_of.tolist()))}


#: Size of a probe: small enough that no material leaves its elastic range.
PROBE = 1e-10


def _probe_vectors(n: int, classes: dict[int, np.ndarray]) -> list[np.ndarray]:
    vectors: list[np.ndarray] = []
    for eqs in classes.values():
        ones = np.zeros(n)
        ones[eqs] = PROBE
        coded = np.zeros(n)
        coded[eqs] = (eqs + 1.0) * PROBE
        vectors.extend([ones, coded])
    rng = np.random.default_rng(20261215)
    vectors.append(rng.uniform(0.5, 1.5, n) * PROBE)
    return vectors


def _transformation(responses: list[np.ndarray], n: int, n_classes: int) -> Any:
    """``T`` (layout rows x equations) from the probe responses."""
    import scipy.sparse as sp

    rows: list[np.ndarray] = []
    cols: list[np.ndarray] = []
    vals: list[np.ndarray] = []
    for k in range(n_classes):
        ones, coded = responses[2 * k], responses[2 * k + 1]
        scale = max(float(np.max(np.abs(ones))), PROBE)
        hit = np.flatnonzero(np.abs(ones) > 1e-12 * scale)
        eq = np.rint(coded[hit] / ones[hit]).astype(np.int64) - 1
        if np.any(eq < 0) or np.any(eq >= n):
            raise RuntimeError("Buckling: the constraint transformation could not be read.")
        rows.append(hit)
        cols.append(eq)
        vals.append(ones[hit] / PROBE)
    size = responses[0].size
    return sp.csr_matrix(
        (np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), shape=(size, n)
    )


def _beam_block(n_force: float, axis: np.ndarray, length: float, rotations: bool) -> np.ndarray:
    """Consistent geometric stiffness of a member in global DOFs (translations, rotations)."""
    dim = axis.size
    p = np.eye(dim) - np.outer(axis, axis)
    if not rotations:
        g = n_force / length * p
        return np.block([[g, -g], [-g, g]])
    if dim == 3:
        # S θ = θ × e
        ex, ey, ez = axis
        s = -np.array([[0.0, -ez, ey], [ez, 0.0, -ex], [-ey, ex, 0.0]])
        pr = p
    else:
        s = np.array([[-axis[1]], [axis[0]]])
        pr = np.ones((1, 1))
    a = 6.0 / (5.0 * length) * p
    b = 0.1 * s
    c = 2.0 * length / 15.0 * pr
    d = -length / 30.0 * pr
    block = np.block([[a, b, -a, b], [b.T, c, -b.T, d], [-a, -b, a, -b], [b.T, d, -b.T, c]])
    return n_force * block


def _geometric_stiffness(
    ops: Any, layout: _Layout, ndm: int, ndf: int
) -> tuple[Any, dict[int, float], int]:
    """``KG`` over the layout rows, each member's axial force, and how many elements add none."""
    import scipy.sparse as sp

    rotations = (ndm == 2 and ndf >= 3) or (ndm == 3 and ndf >= 6)
    trans = list(range(ndm))
    rot = [2] if ndm == 2 else [3, 4, 5]
    rows: list[np.ndarray] = []
    cols: list[np.ndarray] = []
    vals: list[np.ndarray] = []
    axial: dict[int, float] = {}
    skipped = 0
    for tag in ops.getEleTags():
        tag = int(tag)
        kind = str(ops.eleType(tag))
        beam = any(k in kind for k in _BEAM_TYPES)
        truss = any(k in kind for k in _TRUSS_TYPES)
        nodes = [int(t) for t in ops.eleNodes(tag)]
        if not (beam or truss) or len(nodes) != 2:
            skipped += 1
            continue
        delta = layout.coords[nodes[1]][:ndm] - layout.coords[nodes[0]][:ndm]
        length = float(np.linalg.norm(delta))
        if length <= 0.0:
            skipped += 1
            continue
        basic = ops.eleResponse(tag, "basicForce")
        n_force = float(basic[0]) if len(basic) else 0.0
        axial[tag] = n_force
        if n_force == 0.0:
            continue
        with_rot = beam and rotations
        block = _beam_block(n_force, delta / length, length, with_rot)
        slots = trans + rot if with_rot else trans
        index = np.array(
            [layout.row_of[node] + slot for node in nodes for slot in slots], dtype=np.int64
        )
        rows.append(np.repeat(index, index.size))
        cols.append(np.tile(index, index.size))
        vals.append(block.ravel())
    size = layout.rows
    if not vals:
        return sp.csr_matrix((size, size)), axial, skipped
    matrix = sp.csr_matrix(
        (np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), shape=(size, size)
    )
    return matrix, axial, skipped


def _eigen(k: Any, kg: Any, n_modes: int) -> tuple[np.ndarray, np.ndarray, str]:
    """The smallest positive λ of ``K φ = -λ KG φ`` and their vectors (columns)."""
    import scipy.linalg as la  # type: ignore[import-untyped]
    import scipy.sparse.linalg as sla  # type: ignore[import-untyped]

    n = k.shape[0]
    a = -0.5 * (kg + kg.T)
    b = 0.5 * (k + k.T)
    if n <= DENSE_MAX_EQUATIONS:
        try:
            mu, vectors = la.eigh(a.toarray(), b.toarray())
        except la.LinAlgError as exc:
            raise RuntimeError(_SINGULAR) from exc
        solver = "dense"
    else:
        try:
            count = min(n_modes, n - 2)
            mu, vectors = sla.eigsh(
                a.tocsc(), k=count, M=b.tocsc(), which="LA", v0=np.ones(n), tol=1e-12
            )
        except Exception as exc:
            raise RuntimeError(_SINGULAR + f" ({exc})") from exc
        solver = "sparse"
    scale = float(np.max(np.abs(mu))) if mu.size else 0.0
    keep = np.flatnonzero(mu > 1e-12 * scale) if scale > 0.0 else np.array([], dtype=int)
    order = keep[np.argsort(-mu[keep])][:n_modes]
    return 1.0 / mu[order], vectors[:, order], solver


_SINGULAR = (
    "Buckling: the elastic stiffness is singular, so the structure is a mechanism "
    "before any load acts. Run Analyze → Check Model Stability to find where."
)


def run_buckling(runner: Any, case: BucklingCase) -> BucklingResults:
    """Run ``case`` on the model ``runner`` has built (``runner.build(case)``)."""
    ops = runner._ops
    project = runner.project
    ndm, ndf = project.ndm, project.ndf
    runner._emit_patterns_for_case(case.pattern_ids, case.pattern_factors)
    layout = _Layout(ops, ndf)

    # 1. K at the unloaded state, and the probes that read T.
    probe = _Probe()
    ops.system("PythonSparse", {"solver": probe, "scheme": "CSR"})
    ops.constraints("Transformation")
    ops.numberer("Plain")
    ops.test("NormDispIncr", 1e-8, 1)
    ops.algorithm("Linear")
    ops.integrator("LoadControl", 0.0)
    ops.analysis("Static")
    if ops.analyze(1) != 0 or probe.matrix is None:
        raise RuntimeError(probe.error or "Buckling: the stiffness matrix could not be read.")
    k = probe.matrix
    n = probe.num_eqn
    if n == 0:
        raise RuntimeError("Buckling: the model has no free degree of freedom.")
    classes = _slot_classes(ops, layout, n)
    vectors = _probe_vectors(n, classes)
    # The last solve takes the model back to where it started.
    probe.vectors = [np.zeros(n), *vectors, -np.sum(vectors, axis=0)]
    responses: list[np.ndarray] = []
    before = layout.displacements(ops)
    for _ in range(len(vectors) + 1):
        if ops.analyze(1) != 0:
            raise RuntimeError(probe.error or "Buckling: a probe solve failed.")
        after = layout.displacements(ops)
        responses.append(after - before)
        before = after
    t = _transformation(responses, n, len(classes))
    check = t @ (vectors[-1] / PROBE)
    expected = responses[len(vectors) - 1] / PROBE
    error = float(np.max(np.abs(check - expected))) if check.size else 0.0
    if error > T_CHECK_TOLERANCE * max(float(np.max(np.abs(expected))), 1.0):
        raise RuntimeError(
            "Buckling: the model's constraints chain (a constrained joint retained by "
            "another constrained joint), which this analysis does not support."
        )
    with contextlib.suppress(Exception):
        ops.wipeAnalysis()

    # 2. The first-order axial forces under the reference load.
    runner._case_notes = list(runner._model_notes)
    static = StaticCase(
        id=case.id,
        name=case.name,
        pattern_ids=list(case.pattern_ids),
        pattern_factors=list(case.pattern_factors),
        algorithm="Linear",
        system="SparseGeneral",
        constraints="Transformation",
    )
    runner._setup_analysis(static)
    status = ops.analyze(1)
    if status != 0:
        raise RuntimeError(
            f"Buckling: the static solve under the reference load failed ({status}). "
            + _SINGULAR.removeprefix("Buckling: ")
        )
    kg_full, axial, skipped = _geometric_stiffness(ops, layout, ndm, ndf)
    kg = (t.T @ kg_full @ t).tocsr()
    warnings = list(runner._case_notes)
    if skipped:
        warnings.append(
            f"{skipped} element(s) that are not frames or trusses (shells, links, springs) "
            "add no geometric stiffness."
        )
    if kg.nnz == 0 or not np.any(kg.data):
        raise RuntimeError(
            "Buckling: no frame or truss carries axial force under the reference load."
        )

    # 3. The eigenproblem.
    factors, shapes, solver = _eigen(k, kg, case.n_modes)
    if factors.size == 0:
        warnings.append(
            "No positive load factor: the reference load puts no member in compression "
            "that could buckle (reverse the load to check the other sign)."
        )
    project_nodes = [node.id for node in project.nodes]
    mode_shapes: dict[int, dict[int, np.ndarray]] = {}
    for mode in range(factors.size):
        full = t @ shapes[:, mode]
        peak = float(np.max(np.abs(full))) or 1.0
        shape = {
            nid: full[layout.row_of[nid] : layout.row_of[nid] + ndf] / peak * runner._dof_sign
            for nid in project_nodes
            if nid in layout.row_of
        }
        mode_shapes[mode + 1] = normalize_mode_sign(shape)
    element_ids = {el.id for el in project.elements}
    return BucklingResults(
        case_id=case.id,
        case_name=case.name,
        load_factors=np.asarray(factors, dtype=float),
        mode_shapes=mode_shapes,
        axial_forces={tag: f for tag, f in axial.items() if tag in element_ids},
        solver=solver,
        n_equations=n,
        warnings=warnings,
    )
