"""Energy balance of a time-history analysis.

At every committed step of a transient case with ``energy_balance`` on, the
runner calls :meth:`EnergyTracker.step`, which adds the work done over the
step to five running totals (all in the project's force times length):

* **input**: the work of the applied load, read from OpenSees as each node's
  unbalanced load (``nodeUnbalance``). Under a ``UniformExcitation`` that is
  the effective earthquake load ``-M r üg`` (r the influence vector) (relative formulation), plus any
  load held constant by the preload (gravity);
* **kinetic**: ``½ vᵀ M v`` of the nodal masses, relative velocities;
* **deformation**: the work of the elements' resisting forces
  (``globalForce``), elastic strain energy plus hysteretic energy;
* **damping**: the work of the Rayleigh damping forces, the elements'
  ``rayleighForces`` plus ``αM M v`` of the nodal masses;
* **error**: input minus the other three.

Each work increment is a trapezoid, ``½ (f₀ + f₁)·(u₁ - u₀)``, the same rule
the Newmark average-acceleration method satisfies, so a linear model with
Rayleigh damping closes to round-off. Modal damping (``modalDamping``) has no
force OpenSees reports: with it, the damping energy is what closes the
balance, and the results say so (``damping_from_balance``). Element mass
(``-mass`` or ``rho`` on an element) is not counted in the kinetic energy.

No Qt; OpenSees is reached only through the ``ops`` module handed in.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

#: The datasets of the HDF5 group ``energy``, in this order.
ENERGY_TERMS = ("input", "kinetic", "deformation", "damping", "error")


@dataclass
class _ElementPlan:
    tag: int
    index: np.ndarray
    response: str


@dataclass
class EnergyTracker:
    """Running energy totals of one transient run (see the module docstring)."""

    ops: Any
    alpha_m: float = 0.0
    stiffness_damping: bool = False
    damping_from_balance: bool = False
    skipped_elements: list[int] = field(default_factory=list)
    _mass: np.ndarray = field(default_factory=lambda: np.zeros(0))
    _nodes: list[int] = field(default_factory=list)
    _elements: list[_ElementPlan] = field(default_factory=list)
    _rows: list[tuple[float, ...]] = field(default_factory=list)
    _totals: np.ndarray = field(default_factory=lambda: np.zeros(3))
    _last: tuple[np.ndarray, ...] = ()

    @classmethod
    def start(
        cls, ops: Any, *, alpha_m: float, stiffness_damping: bool, modal_damping: bool
    ) -> EnergyTracker:
        """Map every node and element of the built model and take the state at t = 0."""
        tracker = cls(
            ops,
            alpha_m=float(alpha_m),
            stiffness_damping=stiffness_damping,
            damping_from_balance=modal_damping,
        )
        tracker._plan()
        tracker._last = tracker._state()
        tracker._rows.append(
            (float(ops.getTime()), 0.0, tracker._kinetic(tracker._last[1]), 0.0, 0.0)
        )
        return tracker

    def _plan(self) -> None:
        ops = self.ops
        self._nodes = [int(n) for n in ops.getNodeTags()]
        offsets: dict[int, np.ndarray] = {}
        masses: list[float] = []
        for n in self._nodes:
            ndf = len(ops.nodeDisp(n))
            offsets[n] = len(masses) + np.arange(ndf)
            mass = list(ops.nodeMass(n) or [])
            masses += (mass + [0.0] * ndf)[:ndf]
        self._mass = np.asarray(masses, dtype=float)
        for tag in ops.getEleTags():
            index = np.concatenate([offsets[int(n)] for n in ops.eleNodes(tag)])
            for response in ("globalForce", "force"):
                values = ops.eleResponse(tag, response)
                if values is not None and len(values) == len(index):
                    self._elements.append(_ElementPlan(int(tag), index, response))
                    break
            else:
                self.skipped_elements.append(int(tag))

    def _vector(self, read: str) -> np.ndarray:
        getter = getattr(self.ops, read)
        return np.concatenate([np.asarray(getter(n), dtype=float) for n in self._nodes])

    def _state(self) -> tuple[np.ndarray, ...]:
        ops = self.ops
        u = self._vector("nodeDisp")
        v = self._vector("nodeVel")
        load = self._vector("nodeUnbalance")
        internal = np.zeros_like(u)
        damping = self.alpha_m * self._mass * v
        for el in self._elements:
            np.add.at(internal, el.index, ops.eleResponse(el.tag, el.response))
            if self.stiffness_damping or self.alpha_m:
                forces = ops.eleResponse(el.tag, "rayleighForces")
                if forces is not None and len(forces) == len(el.index):
                    np.add.at(damping, el.index, forces)
        return u, v, load, internal, damping

    def _kinetic(self, v: np.ndarray) -> float:
        return float(0.5 * np.dot(self._mass * v, v))

    def step(self) -> None:
        """Add the work done since the last call (call it after every committed step)."""
        now = self._state()
        du = now[0] - self._last[0]
        for k, slot in enumerate((2, 3, 4)):
            self._totals[k] += 0.5 * float(np.dot(now[slot] + self._last[slot], du))
        self._last = now
        input_, deformation, damping = (float(x) for x in self._totals)
        time = float(self.ops.getTime())
        self._rows.append((time, input_, self._kinetic(now[1]), deformation, damping))

    def table(self) -> dict[str, np.ndarray]:
        """``time`` and every term of :data:`ENERGY_TERMS`, one row per step and t = 0."""
        time, input_, kinetic, deformation, damping = np.array(self._rows, dtype=float).T
        if self.damping_from_balance:
            damping = input_ - kinetic - deformation
        error = input_ - kinetic - deformation - damping
        return {
            "time": time,
            "input": input_,
            "kinetic": kinetic,
            "deformation": deformation,
            "damping": damping,
            "error": error,
        }

    def write(self, h5: Any) -> None:
        """Store the table as the group ``energy`` of an open HDF5 file."""
        group = h5.create_group("energy")
        for name, data in self.table().items():
            group.create_dataset(name, data=data)
        group.attrs["damping_from_balance"] = bool(self.damping_from_balance)
        group.attrs["skipped_elements"] = np.asarray(self.skipped_elements, dtype=np.int64)


@dataclass(frozen=True)
class EnergyBalance:
    """The energy table of a run as read back from its HDF5 file."""

    time: np.ndarray
    input: np.ndarray
    kinetic: np.ndarray
    deformation: np.ndarray
    damping: np.ndarray
    error: np.ndarray
    damping_from_balance: bool
    skipped_elements: tuple[int, ...]

    def relative_error(self) -> float:
        """Largest ``|error|`` over the run divided by the largest input energy."""
        scale = float(np.max(np.abs(self.input))) if self.input.size else 0.0
        if scale == 0.0:
            return 0.0
        return float(np.max(np.abs(self.error))) / scale


def read_energy(h5: Any) -> EnergyBalance | None:
    """The ``energy`` group of an open HDF5 file, or None when the run did not record it."""
    if "energy" not in h5:
        return None
    group = h5["energy"]
    return EnergyBalance(
        time=group["time"][:],
        **{name: group[name][:] for name in ENERGY_TERMS},
        damping_from_balance=bool(group.attrs.get("damping_from_balance", False)),
        skipped_elements=tuple(int(t) for t in group.attrs.get("skipped_elements", ())),
    )


def start_energy(ops: Any, case: Any) -> EnergyTracker | None:
    """A tracker for a ``TransientCase`` with ``energy_balance`` on, else None."""
    if not getattr(case, "energy_balance", False):
        return None
    betas = (
        case.rayleigh_beta_k,
        case.rayleigh_beta_k_init,
        case.rayleigh_beta_k_comm,
        case.rayleigh_mode1_damping or 0.0,
    )
    return EnergyTracker.start(
        ops,
        alpha_m=case.rayleigh_alpha_m,
        stiffness_damping=any(b for b in betas),
        modal_damping=case.modal_damping is not None,
    )
