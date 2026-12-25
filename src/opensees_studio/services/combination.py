"""Evaluate load combinations from stored analysis-case results.

The math lives in :mod:`opensees_studio.core.combinations`; this module turns
result objects into its bounds and back. Nothing here runs OpenSees: the case
results come from earlier runs (``services.result_store.load_results``).

Element forces are combined as internal forces. OpenSees ``localForce`` reports
the end-j half of a two-node element with the sign of the force *on* the
element, so a diagram reverses it (``extract_diagram_data``); the combination
does the same before taking a maximum or minimum, otherwise the "max" diagram
would draw the end-j minimum. A sum is unaffected either way.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np

from opensees_studio.core import Project
from opensees_studio.core.combinations import (
    FIELD_LABELS,
    RESULT_FIELDS,
    CombinedResponse,
    LoadCombination,
    ResponseBounds,
    combination_order,
    combination_problems,
    combine,
    required_case_ids,
    superposition_warnings,
)
from opensees_studio.services.element_forces import AXIAL_SIGN, axial_indices
from opensees_studio.services.results import (
    CombinationResults,
    ResponseSpectrumResults,
    StaticResults,
)
from opensees_studio.services.wall_forces import wall_forces

CombinableResults = StaticResults | ResponseSpectrumResults


class MissingCaseResultsError(LookupError):
    """The combination needs cases that have no current results."""

    def __init__(self, combination_name: str, case_ids: list[int]) -> None:
        self.case_ids = list(case_ids)
        super().__init__(
            f"Combination '{combination_name}' needs results of case(s) "
            f"{', '.join(str(c) for c in self.case_ids)}: run them first."
        )


def _two_node_ids(project: Project) -> dict[int, Any]:
    """The two-node elements, by id."""
    return {el.id: el for el in project.elements if len(el.nodes) == 2}


def _flip_end_j(forces: dict[int, np.ndarray], two_node: dict[int, Any]) -> dict[int, np.ndarray]:
    """Reverse the end-j half of each two-node element's force vector, and turn a frame
    member's or truss's axial force tension positive at both ends (the diagram's sign,
    ``element_forces.AXIAL_SIGN``), so an envelope's maximum is the largest tension.

    Its own inverse: applied to ``localForce`` it gives internal forces, applied
    to internal forces it gives ``localForce`` back.
    """
    out: dict[int, np.ndarray] = {}
    for eid, vec in forces.items():
        vec = np.asarray(vec, dtype=float).copy()
        if eid in two_node and vec.size % 2 == 0:
            vec[vec.size // 2 :] *= -1.0
            axial = axial_indices(two_node[eid], vec.size)
            if axial is not None:
                vec[list(axial)] *= AXIAL_SIGN
        out[eid] = vec
    return out


def case_bounds(project: Project, results: CombinableResults) -> ResponseBounds:
    """The bounds of one case's results: final step of a static case, ``±peak`` of a spectrum.

    A spectrum gives every field it holds as a peak magnitude (displacements,
    reactions, element forces, shell resultants): the bounds are ``+peak`` and
    ``-peak``.
    """
    if isinstance(results, StaticResults):
        fields: dict[str, dict[int, np.ndarray]] = {}
        for name in RESULT_FIELDS:
            values = getattr(results, name)
            fields[name] = {k: np.atleast_2d(v)[-1].astype(float) for k, v in values.items()}
        fields["wall_forces"] = wall_forces(project, results)
        fields["element_forces"] = _flip_end_j(fields["element_forces"], _two_node_ids(project))
        return ResponseBounds.single(fields)
    if isinstance(results, ResponseSpectrumResults):
        # A field a stored result lacks (one written before reactions and
        # element forces existed) is left out, and the combination reports it.
        fields = {
            name: {k: np.asarray(v, dtype=float) for k, v in values.items()}
            for name, values in (
                ("node_disp", results.combined_disp),
                ("node_reaction", results.node_reaction),
                ("element_forces", results.element_forces),
                ("element_stresses", results.element_stresses),
                ("wall_forces", results.wall_forces),
            )
            if values
        }
        return ResponseBounds.peaks(fields)
    raise TypeError(
        f"{type(results).__name__} cannot be combined: only static and response spectrum "
        "results can."
    )


def _static_bound(
    project: Project,
    combination_id: int,
    name: str,
    fields: dict[str, dict[int, np.ndarray]],
) -> StaticResults:
    """One bound as a one-step :class:`StaticResults` (forces back to ``localForce``)."""
    per_field = {
        key: {k: np.asarray(v, dtype=float).reshape(1, -1) for k, v in fields.get(key, {}).items()}
        for key in RESULT_FIELDS
    }
    per_field["element_forces"] = {
        k: v.reshape(1, -1)
        for k, v in _flip_end_j(
            {k: v.ravel() for k, v in per_field["element_forces"].items()},
            _two_node_ids(project),
        ).items()
    }
    return StaticResults(
        case_id=combination_id,
        case_name=name,
        n_steps=1,
        node_disp=per_field.get("node_disp", {}),
        node_reaction=per_field.get("node_reaction", {}),
        element_forces=per_field.get("element_forces", {}),
        element_stresses=per_field.get("element_stresses", {}),
        wall_forces=per_field.get("wall_forces", {}),
        storey_shear=per_field.get("storey_shear", {}),
        section_cut_forces=per_field.get("section_cut_forces", {}),
    )


Governing = tuple[dict[str, dict[int, np.ndarray]], dict[str, dict[int, np.ndarray]]]
"""Per bound (upper, lower), field and id: the name that gives each value (object arrays)."""


def _governing_names(
    project: Project,
    combo: LoadCombination,
    response: CombinedResponse,
    nested: Mapping[int, Governing],
) -> Governing:
    """The case or combination that gives each value of envelope ``combo``.

    A term that is itself an envelope hands down its own governing names, so an
    envelope of envelopes names the combination underneath. A negative factor
    swaps the bounds of the term it scales, so its names swap too.
    """
    names = []
    for term in combo.terms:
        if term.source == "case":
            case = next((c for c in project.analyses if c.id == term.ref_id), None)
            names.append((case.name if case is not None else "") or f"case {term.ref_id}")
        else:
            sub = next((c for c in project.combinations if c.id == term.ref_id), None)
            names.append((sub.name if sub is not None else "") or f"combination {term.ref_id}")

    def names_of(i: int, field_name: str, key: int, width: int, upper: bool) -> np.ndarray:
        term = combo.terms[i]
        sub = nested.get(term.ref_id) if term.source == "combination" else None
        if sub is not None:
            side = sub[0] if (term.factor >= 0) == upper else sub[1]
            values = side.get(field_name, {}).get(key)
            if values is not None and values.size >= width:
                return values[:width]
        return np.full(width, names[i], dtype=object)

    out: Governing = ({}, {})
    for side, indices in ((0, response.governing_upper), (1, response.governing_lower)):
        for field_name, per_id in indices.items():
            target = out[side].setdefault(field_name, {})
            for key, index in per_id.items():
                width = int(index.size)
                choices = np.stack(
                    [names_of(i, field_name, key, width, side == 0) for i in range(len(names))]
                )
                target[key] = choices[index, np.arange(width)]
    return out


def _governing_by_bound(governing: Governing | None) -> dict[str, dict[str, dict[int, list[str]]]]:
    """``{"max"|"min": {field: {id: [name per component]}}}``, empty for no envelope."""
    if governing is None:
        return {}
    return {
        bound: {
            field_name: {key: [str(n) for n in values] for key, values in per_id.items()}
            for field_name, per_id in side.items()
        }
        for bound, side in zip(("max", "min"), governing, strict=True)
    }


def combine_results(
    project: Project,
    combination_id: int,
    case_results: Mapping[int, CombinableResults],
) -> CombinationResults:
    """Evaluate combination ``combination_id`` from ``case_results`` (case id → results).

    Nested combinations are evaluated first, in dependency order.

    Raises:
        ValueError: the combination cannot be combined (a missing or
            non-combinable case, no terms, a cycle).
        MissingCaseResultsError: a case it needs has no entry in ``case_results``.
    """
    target = project.combination(combination_id)
    problems: list[str] = []
    order = []
    try:
        order = combination_order(project, combination_id)
    except ValueError as exc:
        problems.append(str(exc))
    existing = {c.id for c in project.combinations}
    for cid in order or [combination_id]:
        # A missing nested combination is reported by the one that includes it.
        if cid in existing:
            problems.extend(combination_problems(project, project.combination(cid)))
    if problems:
        raise ValueError("\n".join(dict.fromkeys(problems)))

    needed = required_case_ids(project, combination_id)
    missing = [cid for cid in needed if cid not in case_results]
    if missing:
        raise MissingCaseResultsError(target.name, missing)

    case_bound = {cid: case_bounds(project, case_results[cid]) for cid in needed}
    combo_response: dict[int, CombinedResponse] = {}
    governing: dict[int, Governing] = {}
    warnings: list[str] = []
    for cid in order:
        combo = project.combination(cid)
        terms = [
            (
                term.factor,
                case_bound[term.ref_id]
                if term.source == "case"
                else combo_response[term.ref_id].bounds,
            )
            for term in combo.terms
        ]
        response = combine(combo.combination_type, terms)
        combo_response[cid] = response
        if combo.combination_type == "Envelope":
            governing[cid] = _governing_names(project, combo, response, governing)
        warnings.extend(superposition_warnings(project, combo))
        if response.missing_fields:
            listed = ", ".join(FIELD_LABELS[f] for f in response.missing_fields)
            warnings.append(
                f"Combination '{combo.name}' has no {listed}: an included case does not provide "
                "them (a response spectrum result stored before it had forces: run the case again)."
            )
    for cid in needed:
        results = case_results[cid]
        if isinstance(results, ResponseSpectrumResults):
            warnings.extend(results.warnings)

    final = combo_response[combination_id]
    bounds = final.bounds
    return CombinationResults(
        combination_id=target.id,
        combination_name=target.name,
        combination_type=target.combination_type,
        max=_static_bound(project, target.id, f"{target.name} (max)", bounds.upper),
        min=_static_bound(project, target.id, f"{target.name} (min)", bounds.lower),
        single_valued=bounds.single_valued,
        case_ids=needed,
        missing_fields=list(final.missing_fields),
        warnings=list(dict.fromkeys(warnings)),
        governing=_governing_by_bound(governing.get(combination_id)),
    )
