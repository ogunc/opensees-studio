"""How far each accepted step of a nonlinear case is from equilibrium.

OpenSees accepts a step once its convergence test passes. A test on the
displacement increment (``NormDispIncr``, the default) can pass while a joint is
still out of balance: slice 22 found 8.59 kN of 279 kN left at step 2824 of
``rc_frame_3d``'s X history. The runner asks OpenSees, after every accepted step
of a static case solved by iteration, a pushover and a time history, what is left
unbalanced at the joints that are not supports (``reactions``, with ``-dynamic``
in a time history so inertia and damping count), and the result carries a warning
when a step is off by more than :data:`UNBALANCE_LIMIT` of its largest force.

The unbalance of a step is the largest translational component, in any global
direction, of the force left at a free joint. Joints tied by a multi-point
constraint (equalDOF, rigid link, rigid diaphragm) are summed per direction they
share first, since each carries its part of the constraint force and only their
sum balances. A degree of freedom that is fixed, or a joint held by an imposed
displacement or a support motion (with its hidden nodes), is a support: its
reaction is real and makes the step's scale instead, the largest support reaction
component of the step. A step whose reactions all but vanish (a time history
crossing zero) is measured against :data:`SCALE_FLOOR` of the case's largest one,
so round-off there is not read as a step out of balance.

An inelastic time history damped on the committed stiffness is not measured: its
reactions, taken after OpenSees has committed the step, carry damping on the
end-of-step stiffness while the step was solved on the start-of-step one, which
differs from equilibrium by a few percent (``tests/integration/test_equilibrium.py``,
``COMMITTED_STIFFNESS_DAMPING``) whatever the solver did. That result carries
:func:`committed_damping_note` instead.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from opensees_studio.core import ImposedSupportMotionPattern, Project
from opensees_studio.core.number_format import format_number

#: A step is reported when the force left unbalanced at a free joint exceeds this
#: fraction of the step's largest support reaction (0.1 %). A converged step leaves
#: far less: the equilibrium audit holds every iterated step of every example to
#: 1e-5 of the case's largest force (``ITERATED``), so the limit sits a hundred
#: times above what the solver's own tolerance leaves and still flags a step well
#: below what an engineer would notice in a reaction (slice 22's step: 3 %).
UNBALANCE_LIMIT = 1e-3
#: A step's scale is at least this fraction of the case's largest support reaction.
SCALE_FLOOR = 1e-2
#: The element types whose state is linear in the displacements.
ELASTIC_TYPES = frozenset({"ElasticBeamColumn", "Truss", "CorotTruss", "ShellMITC4", "Quad"})
#: The material types that stay elastic.
ELASTIC_MATERIALS = frozenset({"Elastic", "ElasticIsotropic"})

ADVICE = (
    "Choose a force-based convergence test (NormUnbalance or NormDispAndUnbalance) or a "
    "tighter tolerance, and run the case again."
)


def inelastic(project: Project) -> bool:
    """Whether an element of ``project`` can leave the elastic range."""
    materials = {m.id: m for m in project.materials}
    for element in project.elements:
        if element.type not in ELASTIC_TYPES:
            return True
        material = materials.get(int(getattr(element, "material_id", 0) or 0))
        if material is not None and getattr(material, "type", "Elastic") not in ELASTIC_MATERIALS:
            return True
    return False


def committed_stiffness_damping(project: Project, case: Any) -> bool:
    """Whether ``case`` is an inelastic time history damped on the committed stiffness
    (``rayleigh_beta_k_comm``, or the mode-1 damping, which goes on it)."""
    if getattr(case, "type", None) != "Transient":
        return False
    damped = bool(getattr(case, "rayleigh_beta_k_comm", 0.0)) or (
        getattr(case, "rayleigh_mode1_damping", None) is not None
    )
    return damped and inelastic(project)


def committed_damping_note() -> str:
    """The note of a time history :func:`committed_stiffness_damping` holds for."""
    return (
        "The recorded support reactions of this inelastic time history include Rayleigh "
        "damping on the stiffness at the end of each step, while the step was solved with "
        "the stiffness at its start: they may differ from equilibrium by a few percent. "
        "Displacements, velocities, accelerations and member forces are not affected; the "
        "balance of each step is not checked for this case."
    )


def unbalance_warning(ratios: Sequence[float], first_step: int = 1) -> str | None:
    """The warning for steps whose ``ratios`` (unbalance over scale, one per accepted
    step, the first being step ``first_step``) exceed :data:`UNBALANCE_LIMIT`."""
    values = np.asarray(ratios, dtype=float)
    over = np.flatnonzero(values > UNBALANCE_LIMIT)
    if not len(over):
        return None
    worst = int(over[np.argmax(values[over])])
    count = len(over)
    steps = "1 step was" if count == 1 else f"{count} of {len(values)} steps were"
    return (
        f"{steps} accepted out of balance by more than "
        f"{format_number(UNBALANCE_LIMIT * 100)} % of the step's largest support reaction; "
        f"the largest, {format_number(float(values[worst]) * 100)} %, at step "
        f"{worst + first_step}. The convergence test passed while a joint was still "
        f"unbalanced, so the results at those steps are approximate. {ADVICE}"
    )


class StepBalance:
    """Measures each accepted step of one case; :meth:`notes` gives its warning."""

    def __init__(
        self,
        ops: Any,
        project: Project,
        attached: Mapping[int, Sequence[Any]],
        *,
        dynamic: bool,
        first_step: int = 1,
        computed: bool = False,
    ) -> None:
        """``computed``: OpenSees has already formed the reactions this measure needs
        after each step (a time history's ``reactionIncInertia`` recorder does it as
        the step commits), so :meth:`measure` does not ask again."""
        self._ops = ops
        self._dynamic = dynamic
        self._computed = computed
        self._first_step = first_step
        self._unbalance: list[float] = []
        self._scale: list[float] = []
        ndm = project.ndm
        # A restraint is a support in the directions it fixes (``getFixedDOFs`` below);
        # an imposed displacement or a support motion holds the whole joint.
        held: set[int] = set()
        for pattern in project.load_patterns:
            held.update(d.node_id for d in getattr(pattern, "imposed_displacements", ()) or ())
            if isinstance(pattern, ImposedSupportMotionPattern):
                held.update(pattern.node_ids)
        held_tags = {t for nid in held for t in (nid, *(e.tag for e in attached.get(nid, ())))}
        self._tags = [int(t) for t in ops.getNodeTags()]
        index = {tag: i for i, tag in enumerate(self._tags)}
        n = len(self._tags)
        #: support[i, d]: the reaction of node i in direction d is a support's.
        self._support = np.zeros((n, ndm), dtype=bool)
        for tag in held_tags:
            if tag in index:
                self._support[index[tag], :] = True
        for tag in ops.getFixedNodes():
            if int(tag) in index:
                for dof in ops.getFixedDOFs(int(tag)):
                    if 1 <= int(dof) <= ndm:
                        self._support[index[int(tag)], int(dof) - 1] = True
        # Per direction, the nodes a constraint ties in that direction share a group.
        parent = [list(range(n)) for _ in range(ndm)]

        def find(d: int, i: int) -> int:
            while parent[d][i] != i:
                parent[d][i] = parent[d][parent[d][i]]
                i = parent[d][i]
            return i

        for retained in ops.getRetainedNodes():
            for constrained in ops.getConstrainedNodes(int(retained)):
                r, c = index.get(int(retained)), index.get(int(constrained))
                if r is None or c is None:
                    continue
                for dof in ops.getConstrainedDOFs(int(constrained), int(retained)):
                    if 1 <= int(dof) <= ndm:
                        d = int(dof) - 1
                        parent[d][find(d, c)] = find(d, r)
        self._groups = np.array([[find(d, i) for d in range(ndm)] for i in range(n)], dtype=int)
        self._groups = self._groups.reshape(n, ndm)
        # A group holding a support's reaction in a direction is a support there.
        self._support_group = np.zeros((n, ndm), dtype=bool)
        for d in range(ndm):
            self._support_group[np.unique(self._groups[self._support[:, d], d]), d] = True
        self._ndm = ndm
        #: Without a constraint every node is its own group: no sums to form.
        self._grouped = bool((self._groups != np.arange(n)[:, None]).any())
        self._free = ~self._support_group

    def measure(self) -> None:
        """Record the unbalance and the scale of the step just accepted."""
        ops = self._ops
        if not self._computed:
            if self._dynamic:
                ops.reactions("-dynamic")
            else:
                ops.reactions()
        ndm = self._ndm
        forces = np.array([ops.nodeReaction(tag)[:ndm] for tag in self._tags], dtype=float)
        forces = forces.reshape(len(self._tags), ndm)
        scale = float(np.abs(forces[self._support]).max(initial=0.0))
        if self._grouped:
            worst = 0.0
            for d in range(ndm):
                sums = np.bincount(self._groups[:, d], forces[:, d], minlength=len(self._tags))
                worst = max(worst, float(np.abs(sums[self._free[:, d]]).max(initial=0.0)))
        else:
            worst = float(np.abs(forces[self._free]).max(initial=0.0))
        self._unbalance.append(worst)
        self._scale.append(scale)

    def ratios(self) -> list[float]:
        """Per measured step, the unbalance over the step's scale (0 without a scale)."""
        if not self._scale:
            return []
        scales = np.asarray(self._scale)
        floor = SCALE_FLOOR * float(scales.max())
        scales = np.maximum(scales, floor)
        out = np.zeros(len(scales))
        positive = scales > 0.0
        out[positive] = np.asarray(self._unbalance)[positive] / scales[positive]
        return [float(v) for v in out]

    def notes(self) -> list[str]:
        """The warning for the steps measured, or nothing."""
        warning = unbalance_warning(self.ratios(), self._first_step)
        return [warning] if warning else []


class NoBalance:
    """Stands in for :class:`StepBalance` where nothing is measured (a dry run, a mock,
    a linear solve); ``notes`` are what the result says instead."""

    def __init__(self, notes: Sequence[str] = ()) -> None:
        self._notes = list(notes)

    def measure(self) -> None:
        """Nothing to record."""

    def ratios(self) -> list[float]:
        """No step was measured."""
        return []

    def notes(self) -> list[str]:
        """The notes given, or nothing."""
        return list(self._notes)


def balance_notes(results: Any) -> list[str]:
    """The notes of this module that ``results`` carries: the warning for steps accepted
    out of balance and the note on committed-stiffness damping. A result written before
    they existed carries neither."""
    note = committed_damping_note()
    return [
        text
        for text in getattr(results, "warnings", None) or ()
        if text == note or "accepted out of balance by more than" in text
    ]
