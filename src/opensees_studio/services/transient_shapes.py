"""The deformed shapes of a transient result, every one at the same scale.

A video of a response is read by comparing its frames, so the scale belongs to
the video and not to the frame: :class:`TransientShapes` holds the displacements
of the whole run, suggests one scale from the largest of a range of steps, and
gives the true displacements of any step at whatever scale it is asked for.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from opensees_studio.core import Project
from opensees_studio.core.plane import translation_from_dofs
from opensees_studio.services.deformation import DeformationSource
from opensees_studio.services.frame_curves import frame_basis, frame_curves_from_dofs
from opensees_studio.services.results import TransientResults

#: The largest displacement of the range is drawn this long, as a share of the model's diagonal.
PEAK_FRACTION = 0.10


class TransientShapes:
    """The nodal displacements of ``results``, read once, step by step."""

    def __init__(self, project: Project, results: TransientResults) -> None:
        self._project = project
        self._dofs: dict[int, np.ndarray] = {}
        for node in project.nodes:
            try:
                self._dofs[node.id] = np.asarray(results.node_disp_history(node.id), dtype=float)
            except (KeyError, OSError):
                continue  # a node the run did not record stays where it is
        self.time = np.asarray(results.time(), dtype=float)
        self._rows = {node.id: row for row, node in enumerate(project.nodes)}
        self._basis = frame_basis(project)

    @property
    def n_steps(self) -> int:
        """How many steps every node has."""
        return min([len(self.time), *(len(h) for h in self._dofs.values())])

    def displacements(self, step: int) -> np.ndarray:
        """The true translation of every joint at ``step``, shape (nodes, 3)."""
        project = self._project
        out = np.zeros((len(project.nodes), 3), dtype=float)
        for nid, history in self._dofs.items():
            out[self._rows[nid]] = translation_from_dofs(history[step], project.ndm, project.ndf)
        return out

    def peak(self, first: int = 0, last: int | None = None) -> float:
        """The largest joint displacement from step ``first`` to ``last``, both included."""
        stop = self.n_steps if last is None else last + 1
        ndm = max(1, min(3, int(self._project.ndm)))
        largest = 0.0
        for history in self._dofs.values():
            part = history[first:stop, :ndm]
            if part.size:
                largest = max(largest, float(np.linalg.norm(part, axis=1).max()))
        return largest

    def auto_scale(self, first: int = 0, last: int | None = None) -> float:
        """One scale for the range: its largest displacement is ``PEAK_FRACTION`` of the model.

        1 when nothing moves or the model has no extent.
        """
        coords = np.array([n.coords for n in self._project.nodes], dtype=float)
        if len(coords) < 2:
            return 1.0
        diagonal = float(np.linalg.norm(coords.max(axis=0) - coords.min(axis=0)))
        peak = self.peak(first, last)
        return diagonal * PEAK_FRACTION / peak if peak > 0.0 and diagonal > 0.0 else 1.0

    def at_step(self, step: int, scale: float) -> DeformationSource:
        """What the renderer draws at ``step``: the true displacements, times ``scale``."""
        snapshot: dict[int, Any] = {nid: history[step] for nid, history in self._dofs.items()}
        return DeformationSource(
            displacements=self.displacements(step),
            node_id_to_row=dict(self._rows),
            scale=scale,
            frame_curves=frame_curves_from_dofs(self._project, snapshot, basis=self._basis),
        )
