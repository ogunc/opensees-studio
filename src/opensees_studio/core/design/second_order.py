"""Whether the demands of a steel check carry second-order effects (AISC 360 C1).

AISC 360 Chapter C asks for P-Δ and P-δ in the required strengths. The member
check adds P-δ with B1; P-Δ has to come from the analysis: a static case with
P-Delta, a static case on a P-Delta preload's stiffness, or a response
spectrum on a modal case preloaded with P-Delta. B2 of Appendix 8 is not
computed, so a check whose load sets have none of these says so. No Qt, no
OpenSees.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING, Any

from opensees_studio.core.analysis import ResponseSpectrumCase, StaticCase
from opensees_studio.core.preloads import modal_case_of, preload_history

if TYPE_CHECKING:
    from opensees_studio.core.project import Project


def carries_p_delta(project: Project, case: Any) -> bool:
    """Whether ``case``'s results include the P-Δ effect of the structure."""
    if isinstance(case, StaticCase):
        if case.p_delta:
            return True
        return case.exclude_preload and any(
            p.p_delta for p in preload_history(project.analyses, case)
        )
    if isinstance(case, ResponseSpectrumCase):
        modal = modal_case_of(project.analyses, case)
        return modal is not None and any(
            p.p_delta for p in preload_history(project.analyses, modal)
        )
    return False


def _cases_of(project: Project, source: str, ref_id: int, seen: frozenset[int]) -> Iterable[Any]:
    if source == "case":
        yield from (c for c in project.analyses if c.id == ref_id)
        return
    if ref_id in seen:
        return
    combination = next((c for c in project.combinations if c.id == ref_id), None)
    if combination is None:
        return
    for term in combination.terms:
        yield from _cases_of(project, term.source, term.ref_id, seen | {ref_id})


def missing_second_order_note(project: Project, load_sets: Iterable[Any]) -> str | None:
    """A note when no case behind ``load_sets`` carries P-Δ, else None."""
    cases = [
        case
        for load_set in load_sets
        for case in _cases_of(project, load_set.source, load_set.ref_id, frozenset())
    ]
    if not cases or any(carries_p_delta(project, case) for case in cases):
        return None
    return (
        "No load set carries second-order effects: AISC 360 Chapter C (C1) asks for "
        "P-Δ in the required strengths, and B2 of Appendix 8 is not computed here. Use "
        "Design → Direct Analysis Method, or P-Delta in the analysis cases (a static "
        "case, or a P-Delta preload of the modal case of a spectrum)."
    )
