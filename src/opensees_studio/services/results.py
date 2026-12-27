"""Analysis result containers.

Returned by ``OpenSeesRunner.run()``. These are plain dataclasses with
NumPy arrays — Pydantic is intentionally avoided here because results
are produced in bulk, never validated, and never persisted as JSON
(time-history series go to HDF5).

One result kind per analysis case kind. They share no base
class; consumers dispatch on ``isinstance`` (or on a separate ``kind``
attribute). Avoid premature abstraction — these are leaf data, not a
type hierarchy.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

if TYPE_CHECKING:
    from opensees_studio.core.accidental_torsion import FloorTorque
    from opensees_studio.services.energy import EnergyBalance


@dataclass
class StaticResults:
    """Outputs of a static analysis.

    For multi-step (pushover) runs, the *_history arrays carry one row
    per step; for a single-step run, they have one row.
    """

    case_id: int
    case_name: str
    n_steps: int
    node_disp: dict[int, np.ndarray] = field(default_factory=dict)
    """node_id → array of shape (n_steps, ndf), values in project units."""
    node_reaction: dict[int, np.ndarray] = field(default_factory=dict)
    """node_id → array of shape (n_steps, ndf), reaction forces."""
    element_forces: dict[int, np.ndarray] = field(default_factory=dict)
    """element_id → array of shape (n_steps, n_force_components)."""
    element_stresses: dict[int, np.ndarray] = field(default_factory=dict)
    """element_id → shape (n_steps, 8) section stress resultants of a shell.

    In the order OpenSees reports them, averaged over the element's gauss
    points: ``N11, N22, N12`` (membrane, force per unit length), ``M11, M22,
    M12`` (bending, moment per unit length) and ``V13, V23`` (transverse shear,
    force per unit length), in the element's local frame. Empty for element
    types that do not report them (bars, trusses, zero-length).

    A model that reports no resultants at all (bars, or a case whose element
    types have no section response) leaves this empty; an element that does
    report them always does, whatever the solution algorithm — the runner reads
    the response after ``ops.reactions()``, which is what makes OpenSees
    materialise the section state of a `Linear` solve.
    """
    storey_shear: dict[int, np.ndarray] = field(default_factory=dict)
    """storey_id → shape (n_steps, ndm) storey shear: the global force the members
    cut just above the level below the storey carry (see
    :mod:`core.storey_results`). Empty when the project defines no storeys."""
    section_cut_forces: dict[int, np.ndarray] = field(default_factory=dict)
    """section_cut_id → shape (n_steps, 6) global resultant (Fx, Fy, Fz, Mx, My, Mz)
    of the cut (:mod:`core.section_cuts`). Empty when the project defines none."""
    wall_forces: dict[int, np.ndarray] = field(default_factory=dict)
    """Only on a bound of a combination: pier and spandrel forces by segment key.
    A case's own come from its ``element_forces`` (:mod:`services.wall_forces`)."""
    warnings: list[str] = field(default_factory=list)
    """What the run wants read: a Linear case solved by Newton because of one-sided
    support springs, and how many of those springs let go (lift-off)."""

    def disp(self, node_id: int, dof: int, step: int = -1) -> float:
        """Convenience: scalar displacement at ``node_id``/``dof``/``step``."""
        return float(self.node_disp[node_id][step, dof - 1])


@dataclass
class PushoverResults:
    """Outputs of a monotonic displacement-controlled pushover.

    ``control_disp`` and ``base_shear`` arrays are paired step-by-step
    and ready to plot as an X-Y curve. Per-node displacement history is
    also stored so users can sanity-check drifts at other floors.
    """

    case_id: int
    case_name: str
    n_steps: int
    control_node: int
    control_dof: int
    control_disp: np.ndarray  # shape (n_steps + 1,), includes t=0
    base_shear: np.ndarray  # shape (n_steps + 1,), signed
    node_disp: dict[int, np.ndarray] = field(default_factory=dict)
    """node_id → shape (n_steps + 1, ndf) displacement history."""
    element_forces: dict[int, np.ndarray] = field(default_factory=dict)
    """element_id → shape (n_steps + 1, n_components) local-force history."""
    element_stresses: dict[int, np.ndarray] = field(default_factory=dict)
    """element_id → shape (n_steps + 1, 8) shell stress resultants, as in
    :attr:`StaticResults.element_stresses`."""
    load_factor: np.ndarray | None = None
    """shape (n_steps + 1,): the pseudo-time of the displacement control at each step
    (0 at step 0), the load factor of a reference pattern on a Linear series of
    factor 1; each reference pattern acts with its series at this time. None in a
    result stored before 0.0.84: its reference patterns' span loads are not known."""
    warnings: list[str] = field(default_factory=list)
    """What the run wants read: the steps a fallback algorithm saved, and where the
    push stopped when nothing converged."""


@dataclass
class BucklingResults:
    """Outputs of a linear buckling analysis (:class:`~opensees_studio.core.BucklingCase`).

    Mode ``k`` buckles at ``load_factors[k - 1]`` times the reference load.
    ``mode_shapes`` has the layout of :attr:`ModalResults.mode_shapes`
    (1-indexed, node id to an ndf-vector in OpenSees' DOF order with the global
    sign), scaled so that the largest component is 1.
    """

    case_id: int
    case_name: str
    load_factors: np.ndarray
    """Shape (n_modes,), ascending, every one positive."""
    mode_shapes: dict[int, dict[int, np.ndarray]] = field(default_factory=dict)
    axial_forces: dict[int, float] = field(default_factory=dict)
    """element_id → axial force under the reference load (tension positive), for
    each frame and truss: the critical axial force of mode k is ``λk`` times it."""
    solver: str = ""
    """``dense`` (LAPACK) or ``sparse`` (ARPACK, shift-invert)."""
    n_equations: int = 0
    warnings: list[str] = field(default_factory=list)


@dataclass
class ModalResults:
    """Outputs of an eigenvalue analysis."""

    case_id: int
    case_name: str
    eigenvalues: np.ndarray
    """Shape (n_modes,). Units: rad²/s² (OpenSees convention)."""
    mode_shapes: dict[int, dict[int, np.ndarray]] = field(default_factory=dict)
    """mode_number (1-indexed) → node_id → ndf-vector, sign-normalized (largest absolute
    component positive, ties within 1e-9 broken by the lowest DOF index)."""
    solver: str = ""
    """Eigen solver actually used (``fullGenLapack`` or ``genBandArpack``)."""
    n_free_dof: int = 0
    """Unrestrained nodal DOF count that drove the solver routing."""

    @property
    def angular_frequencies(self) -> np.ndarray:
        """Shape (n_modes,). Units: rad/s."""
        return np.sqrt(np.abs(self.eigenvalues))

    @property
    def frequencies(self) -> np.ndarray:
        """Shape (n_modes,). Units: Hz."""
        return self.angular_frequencies / (2.0 * np.pi)

    @property
    def periods(self) -> np.ndarray:
        """Shape (n_modes,). Units: s."""
        omega = self.angular_frequencies
        # Avoid divide-by-zero for rigid-body modes.
        return np.where(omega > 0, 2.0 * np.pi / omega, np.inf)


@dataclass
class TransientResults:
    """Outputs of a time-history analysis.

    Time-history series live in an HDF5 file, not in memory. Use the
    accessor methods to pull what you need into NumPy.
    """

    case_id: int
    case_name: str
    h5_path: Path
    n_steps: int
    """Steps actually completed; every history array has this many rows."""
    dt: float
    n_steps_requested: int
    """Steps the case asked for (``TransientCase.n_steps``)."""
    warnings: list[str] = field(default_factory=list)
    """What the run wants read: the steps a fallback algorithm saved."""

    @property
    def early_stop(self) -> bool:
        """True when the run stopped before the requested number of steps."""
        return self.n_steps < self.n_steps_requested

    def steps_summary(self) -> str:
        """Step count for titles and labels; names an early stop when there is one."""
        if self.early_stop:
            return f"{self.n_steps} of {self.n_steps_requested} steps, stopped early"
        return f"{self.n_steps} steps"

    def time(self) -> np.ndarray:
        """Time vector of shape (n_steps,)."""
        import h5py

        with h5py.File(self.h5_path, "r") as f:
            return f["time"][:]

    def node_disp_history(self, node_id: int) -> np.ndarray:
        """Return shape-(n_steps, ndf) displacement history for ``node_id``."""
        return self._node_history(node_id, "disp")

    def node_vel_history(self, node_id: int) -> np.ndarray:
        """Return shape-(n_steps, ndf) velocity history for ``node_id``."""
        return self._node_history(node_id, "vel")

    def node_accel_history(self, node_id: int) -> np.ndarray:
        """Return shape-(n_steps, ndf) acceleration history for ``node_id``."""
        return self._node_history(node_id, "accel")

    def _node_history(self, node_id: int, kind: str) -> np.ndarray:
        import h5py

        with h5py.File(self.h5_path, "r") as f:
            key = f"nodes/{node_id}/{kind}"
            if key not in f:
                raise KeyError(
                    f"No '{kind}' history recorded for node {node_id}. "
                    f"Re-run the analysis with the current OpenSeesRunner.",
                )
            return f[key][:]

    def node_reaction_history(self, node_id: int) -> np.ndarray:
        """Return shape-(n_steps, ndf) reaction history of a support ``node_id``.

        The force the support carries in the dynamic state: the static reaction
        plus the damping and inertia forces of the members (and of the joint's own
        mass) at the support, OpenSees' ``reactionIncInertia``.
        """
        return self._node_history(node_id, "reaction")

    @property
    def node_reaction(self) -> dict[int, np.ndarray]:
        """Support node id → its reaction history (see :meth:`node_reaction_history`).

        Empty for a result stored before 0.0.88, which recorded no reactions.
        """
        import h5py

        with h5py.File(self.h5_path, "r") as f:
            if "nodes" not in f:
                return {}
            return {
                int(nid): np.asarray(group["reaction"][:], dtype=float)
                for nid, group in f["nodes"].items()
                if "reaction" in group
            }

    def element_force_history(self, element_id: int) -> np.ndarray:
        """Return shape-(n_steps, n_force_components) force history."""
        import h5py

        with h5py.File(self.h5_path, "r") as f:
            return f[f"elements/{element_id}/forces"][:]

    def energy(self) -> EnergyBalance | None:
        """The energy balance of the run, or None when the case did not record it."""
        import h5py

        from opensees_studio.services.energy import read_energy

        if not self.h5_path.exists():
            return None
        with h5py.File(self.h5_path, "r") as f:
            return read_energy(f)

    def element_forces_at(self, step: int = -1) -> dict[int, np.ndarray]:
        """Element id → force vector at one recorded step (``-1`` is the last one)."""
        import h5py

        row = step % max(self.n_steps, 1)
        with h5py.File(self.h5_path, "r") as f:
            if "elements" not in f:
                return {}
            return {
                int(eid): np.asarray(group["forces"][row], dtype=float)
                for eid, group in f["elements"].items()
            }


@dataclass
class SpectrumDirectionResult:
    """What one direction of a response spectrum case gave, before they are combined."""

    direction: int
    modes: list[Any] = field(default_factory=list)
    """List of ModeContribution for this direction."""
    torsion_disp: dict[int, np.ndarray] = field(default_factory=dict)
    """node_id → 3-vector: displacement under the accidental torques (signed, static)."""
    torques: list[FloorTorque] = field(default_factory=list)
    """The accidental torque of each floor; empty without accidental eccentricity."""
    damping_ratio: float | None = None
    """Damping the CQC correlation used (None for SRSS)."""


@dataclass
class ResponseSpectrumResults:
    """Outputs of a response-spectrum analysis (modal combination).

    All values are PEAK responses (positive by definition — SRSS/CQC
    sign is lost in the combination). Per-mode metadata is preserved
    so users can inspect modal participation. Reactions, element forces and
    shell stress resultants are the modal combination of the response to each
    mode's equivalent static load; a result stored before they existed has
    them empty.
    """

    case_id: int
    case_name: str
    direction: int
    combination: str  # "SRSS" or "CQC"
    combined_disp: dict[int, np.ndarray] = field(default_factory=dict)
    """node_id → 3-vector of peak combined translational displacements."""
    modes: list = field(default_factory=list)
    """List of ModeContribution; per-mode period, Γ, M_eff, Sa(T), …"""
    solver: str = ""
    """Eigen solver the underlying modal analysis actually used."""
    node_reaction: dict[int, np.ndarray] = field(default_factory=dict)
    """node_id → peak combined reaction (one value per DOF)."""
    element_forces: dict[int, np.ndarray] = field(default_factory=dict)
    """element_id → peak combined ``localForce`` (a positive magnitude per component)."""
    element_stresses: dict[int, np.ndarray] = field(default_factory=dict)
    """element_id → peak combined shell stress resultants."""
    wall_forces: dict[int, np.ndarray] = field(default_factory=dict)
    """Pier or spandrel key (:mod:`core.wall_segments`) → the peak combined forces at its cuts."""
    damping_ratio: float | None = None
    """Damping the CQC correlation used (None for SRSS)."""
    warnings: list[str] = field(default_factory=list)
    """Closely spaced modes under SRSS, damping substitutions."""
    directions: list[SpectrumDirectionResult] = field(default_factory=list)
    """Each direction of the case, the first being ``direction`` with ``modes``.
    Empty for a case with one direction and no accidental torsion: use :meth:`parts`."""
    directional_combination: str = "SRSS"
    """How the directions were joined: "SRSS" or "ABS"."""
    orthogonal_factor: float = 0.3
    """ABS only: the share of the other directions."""

    def parts(self) -> list[SpectrumDirectionResult]:
        """Every direction of the case (one, from ``direction`` and ``modes``, for a plain one)."""
        return self.directions or [
            SpectrumDirectionResult(self.direction, self.modes, damping_ratio=self.damping_ratio)
        ]

    def direction_label(self) -> str:
        """``DOF 1``, or ``DOF 1 and 2 (SRSS)`` / ``DOF 1 and 2 (100 % + 30 %)``."""
        parts = self.parts()
        listed = " and ".join(str(p.direction) for p in parts)
        if len(parts) == 1:
            return f"DOF {listed}"
        rule = (
            f"100 % + {100 * self.orthogonal_factor:g} %"
            if self.directional_combination.upper() == "ABS"
            else "SRSS"
        )
        return f"DOF {listed} ({rule})"


@dataclass
class InfluenceLineResults:
    """Every response of a unit load walked along a path (one row per stop).

    ``node_disp``, ``node_reaction`` and ``element_forces`` have the layout of
    :class:`StaticResults` with the step axis replaced by the stop: row ``k`` is
    the response with the load at stop ``k``. ``distances`` is each stop's
    distance along the path, ``element_ids`` / ``fractions`` where it is.
    A column of any of them is an influence line.
    """

    case_id: int
    case_name: str
    distances: np.ndarray
    element_ids: np.ndarray
    fractions: np.ndarray
    load: float = -1.0
    direction: str = "Z"
    node_disp: dict[int, np.ndarray] = field(default_factory=dict)
    node_reaction: dict[int, np.ndarray] = field(default_factory=dict)
    element_forces: dict[int, np.ndarray] = field(default_factory=dict)

    @property
    def n_steps(self) -> int:
        return int(self.distances.size)


@dataclass
class CombinationResults:
    """A load combination evaluated from stored case results (no solver run).

    ``max`` and ``min`` are ordinary one-step :class:`StaticResults`, so every
    static view (deformed shape, force diagram, shell contours, tables) can show
    either bound. A single-valued combination (Linear Add of static cases) has
    the same numbers in both.

    Element forces are bounded as *internal* forces, the sign a force diagram
    draws (OpenSees ``localForce`` with the end-j half reversed, the axial force
    tension positive): the diagram of ``max`` is the upper envelope, that of
    ``min`` the lower one. The tables show those bounds per component.
    """

    combination_id: int
    combination_name: str
    combination_type: str
    """One of ``core.combinations.COMBINATION_TYPES``."""
    max: StaticResults
    min: StaticResults
    single_valued: bool
    case_ids: list[int] = field(default_factory=list)
    """Analysis cases whose results went in, nested combinations included."""
    missing_fields: list[str] = field(default_factory=list)
    """Result fields left out because some included case does not provide them."""
    warnings: list[str] = field(default_factory=list)
    governing: dict[str, dict[str, dict[int, list[str]]]] = field(default_factory=dict)
    """An envelope's ``{"max"|"min": {field: {id: [name per component]}}}``: the case or
    combination that gives each value of that bound, in the bound's own sign
    convention (internal forces for element forces, like the bounds before the
    tables turn them back). Empty for any other combination type."""

    def governing_of(self, bound: str, field_name: str, key: int) -> list[str]:
        """Names that give each component of ``bound`` of ``field_name`` at ``key`` (or ``[]``)."""
        return list(self.governing.get(bound, {}).get(field_name, {}).get(key, []))

    @property
    def case_id(self) -> int:
        """The combination id (a result title reads ``#id`` like a case's)."""
        return self.combination_id

    @property
    def case_name(self) -> str:
        return self.combination_name

    def bound(self, which: str) -> StaticResults:
        """``"max"`` or ``"min"``."""
        if which not in ("max", "min"):
            raise ValueError(f"Unknown bound {which!r}: use 'max' or 'min'.")
        return self.max if which == "max" else self.min


def eigen_solver_note(results: object) -> str | None:
    """Run log line naming the eigen solver a modal or spectrum result used, else ``None``."""
    from opensees_studio.core.modal import dense_eigen_max_free_dof

    if isinstance(results, ModalResults) and results.solver:
        return (
            f"Eigen solver: {results.solver} ({results.n_free_dof} free DOF, "
            f"dense at or below {dense_eigen_max_free_dof()})."
        )
    if isinstance(results, ResponseSpectrumResults) and results.solver:
        return f"Eigen solver: {results.solver}."
    return None


@dataclass
class IdaResults:
    """Outputs of an incremental dynamic analysis: one IM-EDP point per level run.

    The points are in the order they ran (the levels, then the bisections
    between the last level that stood and the first that collapsed);
    :meth:`curve` sorts them by intensity.
    """

    case_id: int
    case_name: str
    transient_case_id: int
    im_label: str
    scale_factors: np.ndarray
    im: np.ndarray
    edp: np.ndarray
    """Largest peak storey drift ratio of each level (``inf`` when it did not converge)."""
    collapsed: np.ndarray
    """True where the run stopped early or the EDP passed ``collapse_drift``."""
    collapse_drift: float
    warnings: list[str] = field(default_factory=list)

    def curve(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(IM, EDP, collapsed) sorted by IM."""
        order = np.argsort(self.im, kind="stable")
        return self.im[order], self.edp[order], self.collapsed[order]

    def collapse_im(self) -> float | None:
        """The smallest IM that collapsed, or None when every level stood."""
        failed = self.im[self.collapsed]
        return float(failed.min()) if failed.size else None
