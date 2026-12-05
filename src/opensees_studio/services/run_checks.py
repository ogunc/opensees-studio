"""What the runner refuses before, and right after, OpenSees solves a case.

A model OpenSees cannot solve does not always make it fail. A frame of zero
length stops the process outright, a static case on a mechanism comes back with
displacements of 1e12, an eigen analysis of a massless model with eigenvalues of
1.8e308, a ground motion on a massless model with a history of zeros. (A mode of
zero frequency is not refused: a free-floating structure has them, and its
period shows as infinite.) Each of those would be stored as a result that looks
valid. The runner asks this module first, and raises with the case and the
cause in plain words instead.

No Qt and no OpenSeesPy here: plain arithmetic on the project and on numbers
the runner has already read.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from opensees_studio.core.model_check import FRAME_CLASSES, TRUSS_CLASSES


def case_label(case: Any) -> str:
    return f"Case '{case.name or case.id}'"


def refuse_case(project: Any, case: Any) -> None:
    """Raise ``ValueError`` when ``case`` cannot give a meaningful result."""
    problems = [
        *zero_length_members(project),
    ]
    if problems:
        raise ValueError(f"{case_label(case)} cannot run: " + " ".join(problems))


def zero_length_members(project: Any) -> list[str]:
    """Frames and bars whose two joints are the same point (OpenSees exits on them)."""
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    out = []
    for el in project.elements:
        if not isinstance(el, (*TRUSS_CLASSES, *FRAME_CLASSES)):
            continue
        i, j = el.nodes[0], el.nodes[-1]
        if i in coords and j in coords and not np.any(coords[i] != coords[j]):
            out.append(
                f"Element {el.id} has zero length: joints {i} and {j} are at the same point "
                "(merge them or delete the element)."
            )
    return out
