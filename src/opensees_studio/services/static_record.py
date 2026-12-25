"""What a static case records at each step, and the preloaded state it starts from.

A static case with ``exclude_preload`` reports its own load only: the state the
preloads left (read once, before the case's first step) is taken off every
step, so the case is the response of the preloaded structure (its P-Delta
stiffness) to the case's loads, and such cases add up in a combination as
first-order ones do.

This module calls OpenSees: it runs in the analysis child, never in the GUI.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import numpy as np

from opensees_studio.core.section_cuts import cut_resultant, section_cuts
from opensees_studio.core.storey_results import cut_force, storey_cuts

if TYPE_CHECKING:
    from opensees_studio.core import StaticCase
    from opensees_studio.services.opensees_runner import OpenSeesRunner


class StaticRecorder:
    """The arrays of :class:`~opensees_studio.services.results.StaticResults`, row by row."""

    def __init__(self, runner: OpenSeesRunner, case: StaticCase) -> None:
        self._runner = runner
        project = runner.project
        self._ndf = ndf = len(runner._dof_idx)
        n = case.n_steps
        self.node_disp = {node.id: np.zeros((n, ndf)) for node in project.nodes}
        self.node_reaction = {node.id: np.zeros((n, ndf)) for node in project.nodes}
        self.element_forces: dict[int, np.ndarray] = {}
        self.element_stresses: dict[int, np.ndarray] = {}
        self._cuts = storey_cuts(project) if project.storeys else []
        self._element_nodes = {el.id: el.nodes for el in project.elements}
        self._ndm = project.ndm
        self.storey_shear = {cut.storey_id: np.zeros((n, self._ndm)) for cut in self._cuts}
        self._section_cuts = section_cuts(project)
        self.section_cut_forces = {g.cut_id: np.zeros((n, 6)) for g in self._section_cuts}
        self._node_coords = {node.id: node.coords for node in project.nodes}
        self._n = n
        self._thermal = runner._thermal_end_forces(case)
        self._base: dict[str, dict[int, np.ndarray]] | None = None

    def fields(self) -> dict[str, dict[int, np.ndarray]]:
        return {
            "node_disp": self.node_disp,
            "node_reaction": self.node_reaction,
            "element_forces": self.element_forces,
            "element_stresses": self.element_stresses,
            "storey_shear": self.storey_shear,
            "section_cut_forces": self.section_cut_forces,
        }

    def take_base(self) -> None:
        """Read the preloaded state, to be taken off every step the case records."""
        n, self._n = self._n, 1
        saved = {name: dict(field) for name, field in self.fields().items()}
        for name, field in self.fields().items():
            field.clear()
            if name in ("node_disp", "node_reaction"):
                field.update({k: np.zeros((1, self._ndf)) for k in saved[name]})
            elif name == "storey_shear":
                field.update({k: np.zeros((1, self._ndm)) for k in saved[name]})
            elif name == "section_cut_forces":
                field.update({k: np.zeros((1, 6)) for k in saved[name]})
        self.record(0, thermal=False)
        self._base = {
            name: {k: v[0].copy() for k, v in f.items()} for name, f in self.fields().items()
        }
        for name, field in self.fields().items():
            field.clear()
            field.update(saved[name])
        self._n = n

    def record(self, step: int, *, thermal: bool = True) -> None:
        """Read the state after ``step`` into row ``step`` of every array."""
        runner, ops, ndf = self._runner, self._runner._ops, self._ndf
        ops.reactions()
        for node in runner.project.nodes:
            for j, dof in enumerate(range(1, ndf + 1)):
                self.node_disp[node.id][step, j] = ops.nodeDisp(node.id, dof) * runner._dof_sign[j]
            self.node_reaction[node.id][step, :] = (
                np.asarray(runner._node_reactions(node.id, ndf), dtype=float) * runner._dof_sign
            )
        for el in runner.project.elements:
            forces = runner._element_local_force(el.id)
            if el.id not in self.element_forces:
                self.element_forces[el.id] = np.zeros((self._n, len(forces)))
            self.element_forces[el.id][step, :] = forces
            if thermal and len(forces):  # a dry run (the script export) reads no forces
                for factor_of, fixed_end in self._thermal.get(el.id, ()):
                    self.element_forces[el.id][step, :] += factor_of(step) * fixed_end
            stresses = runner._element_stress_resultants(el.id)
            if stresses is not None:
                if el.id not in self.element_stresses:
                    self.element_stresses[el.id] = np.zeros(
                        (self._n, runner.STRESS_RESULTANTS), dtype=float
                    )
                self.element_stresses[el.id][step, :] = stresses
        # Storey shears from the global end forces of the members each storey
        # cut crosses (``eleForce`` is global, ``localForce`` is not).
        global_forces: dict[int, Any] = {}
        for cut in self._cuts:
            for element_id, _lower in cut.members:
                if element_id not in global_forces:
                    global_forces[element_id] = ops.eleForce(element_id)
            self.storey_shear[cut.storey_id][step, :] = cut_force(
                cut, self._element_nodes, global_forces, self._ndm
            )
        for geometry in self._section_cuts:
            for element_id, _positions in geometry.members:
                if element_id not in global_forces:
                    global_forces[element_id] = ops.eleForce(element_id)
            self.section_cut_forces[geometry.cut_id][step, :] = cut_resultant(
                geometry, self._element_nodes, global_forces, self._node_coords, self._ndm, ndf
            )

    def finish(self) -> None:
        """Take the preloaded state off every row, when :meth:`take_base` read one."""
        if self._base is None:
            return
        for name, field in self.fields().items():
            base = self._base[name]
            for key, rows in field.items():
                if key in base:
                    rows -= base[key]
