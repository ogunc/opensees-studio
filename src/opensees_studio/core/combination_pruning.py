"""Cases and combinations that need no computing: empty, or the same as another.

A generated set of combinations often names a load that the model does not
carry yet: "Create the missing load cases" makes an empty wind or earthquake
case, a code lists snow that the site has none of. Such a case adds nothing,
and a combination that uses it is either empty or, once the empty case is left
out, equal to another combination. Running or designing for it repeats work.

Nothing here deletes anything: the case and the combination stay in the
project, so once their loads are assigned they count again. :func:`prune` only
says what to leave out and why, and :func:`effective_project` is the project a
run or a design reads, with every reference to a case or a combination that is
left out taken out or pointed at its twin.

The rules are deliberately narrow, so the result never changes:

- A load pattern is *unloaded* when it is a plain pattern with no self weight
  and every load in it is zero. A static case is *empty* when every pattern in
  it is unloaded and no other case starts from it (``preload_case_ids``).
  Other case types are never empty.
- A static case is the *twin* of an earlier one when, with its unloaded
  patterns left out, every setting is the same (the factors, the solver, the
  notional load). Only a case that has an unloaded pattern can be a twin: two
  cases the user wrote the same are left alone.
- A combination is *empty* when every term it had pointed at an empty case or
  an empty combination, and the *twin* of another when, with those terms left
  out and twins replaced, it is the same type with the same terms. Again only a
  combination that lost or replaced a term can be a twin, so the same factors
  under two limit states (ULS ``G`` and SLS quasi-permanent ``G``) both stay.
- An envelope's zero counts: an empty case an envelope reads, directly or
  through an empty combination, is computed, because ``max(D, 0)`` is not ``D``.
- A combination is never compared with another after a change of sign or
  scale: ``+E`` and ``-E``, the ``+e`` and ``-e`` torsion cases and a combination
  that only looks dominated by another are all kept, because a design check is
  not linear in the forces (a smaller axial force can govern a concrete column,
  ``Cb`` depends on the shape of the moment diagram, P-Delta and tension-only
  members do not superpose).

This module is part of ``core``: no Qt, no openseespy.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from opensees_studio.core.combinations import CombinationTerm, LoadCombination

if TYPE_CHECKING:
    from opensees_studio.core.project import Project

# Fields of a load that say where it is, not how much it is.
_POSITION_FIELDS = frozenset(
    {
        "x",
        "x_start",
        "x_end",
        "dof",
        "alpha",
        "e_i",
        "e_mid",
        "e_j",
        "friction",
        "wobble",
        "long_term_loss",
    }
)
_LOAD_LISTS = (
    "nodal_loads",
    "element_loads",
    "point_loads",
    "distributed_loads",
    "surface_loads",
    "floor_loads",
    "imposed_displacements",
    "temperature_loads",
    "tendon_loads",
)
# What a case is compared on besides its loads; the name and the direct
# analysis tag (which names the combination it came from) are labels.
_CASE_LABEL_FIELDS = frozenset({"id", "name", "pattern_ids", "pattern_factors", "direct_analysis"})


def _magnitudes(load: Any) -> Iterable[float]:
    for name, value in load:
        if name in _POSITION_FIELDS or name.endswith("_id"):
            continue
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)):
            yield float(value)
        elif isinstance(value, tuple) and name == "forces":
            yield from (float(v) for v in value)


def pattern_has_loads(pattern: Any) -> bool:
    """True unless ``pattern`` is a plain pattern with nothing in it that pushes.

    A pattern of another type (a ground motion, a support motion) always counts.
    """
    if getattr(pattern, "type", "Plain") != "Plain":
        return True
    if getattr(pattern, "self_weight", 0.0):
        return True
    for attribute in _LOAD_LISTS:
        for load in getattr(pattern, attribute, ()):
            if any(v != 0.0 for v in _magnitudes(load)):
                return True
    return False


@dataclass
class Pruning:
    """What a run or a design leaves out, and why."""

    empty_cases: set[int] = field(default_factory=set)
    case_twins: dict[int, int] = field(default_factory=dict)
    """Case id → the earlier case it equals once its unloaded patterns are left out."""
    empty_combinations: set[int] = field(default_factory=set)
    combination_twins: dict[int, int] = field(default_factory=dict)
    """Combination id → the combination it equals once empty cases are left out."""

    @property
    def skipped_cases(self) -> set[int]:
        return self.empty_cases | set(self.case_twins)

    @property
    def skipped_combinations(self) -> set[int]:
        return self.empty_combinations | set(self.combination_twins)

    def __bool__(self) -> bool:
        return bool(self.skipped_cases or self.skipped_combinations)


def _case_key(case: Any, unloaded: set[int]) -> str:
    loads = sorted(
        (pid, round(case.factor_of(i), 12))
        for i, pid in enumerate(case.pattern_ids)
        if pid not in unloaded and case.factor_of(i) != 0.0
    )
    settings = {k: v for k, v in case.model_dump().items() if k not in _CASE_LABEL_FIELDS}
    tag = case.direct_analysis
    if tag is not None:
        settings["direct_analysis"] = {
            k: v for k, v in tag.model_dump().items() if k != "combination"
        }
    return json.dumps([loads, settings], sort_keys=True, default=str)


def _prune_cases(project: Project, pruning: Pruning, keep: frozenset[int]) -> None:
    # A pattern id that names no pattern is a model error for the run to report,
    # not an empty pattern.
    unloaded = {p.id for p in project.load_patterns if not pattern_has_loads(p)}
    preloads = {pid for c in project.analyses for pid in getattr(c, "preload_case_ids", ())}
    seen: dict[str, int] = {}
    pending: list[tuple[Any, str]] = []
    for case in project.analyses:
        if case.type != "Static" or case.id in preloads or case.id in keep:
            continue
        has_unloaded = any(pid in unloaded for pid in case.pattern_ids)
        if all(
            pid in unloaded or case.factor_of(i) == 0.0 for i, pid in enumerate(case.pattern_ids)
        ):
            pruning.empty_cases.add(case.id)
            continue
        key = _case_key(case, unloaded)
        if has_unloaded:
            pending.append((case, key))
        else:
            seen.setdefault(key, case.id)
    for case, key in pending:
        if key in seen:
            pruning.case_twins[case.id] = seen[key]
        else:
            seen[key] = case.id


def _reduced_terms(combo: LoadCombination, pruning: Pruning) -> tuple[list[CombinationTerm], bool]:
    """The terms of ``combo`` with empty ones dropped and twins replaced; True if any changed."""
    changed = False
    merged: dict[tuple[str, int], float] = {}
    for term in combo.terms:
        if term.source == "case":
            empty, twins = pruning.empty_cases, pruning.case_twins
        else:
            empty, twins = pruning.empty_combinations, pruning.combination_twins
        if term.ref_id in empty:
            changed = True
            continue
        ref = twins.get(term.ref_id, term.ref_id)
        changed = changed or ref != term.ref_id
        key = (term.source, ref)
        if combo.combination_type == "LinearAdd" and key in merged:
            merged[key] += term.factor
            changed = True
        elif key in merged:
            # Envelope, SRSS and Absolute Add do not sum a repeated term.
            if merged[key] != term.factor or combo.combination_type != "Envelope":
                return list(combo.terms), False
            changed = True
        else:
            merged[key] = term.factor
    terms = [
        CombinationTerm(source=source, ref_id=ref, factor=round(f, 12))  # type: ignore[arg-type]
        for (source, ref), f in merged.items()
    ]
    return terms, changed


def _combination_key(combo_type: str, terms: list[CombinationTerm]) -> str:
    items = sorted((t.source, t.ref_id, round(t.factor, 9)) for t in terms if t.factor != 0.0)
    return json.dumps([combo_type, items])


def _depths(project: Project) -> dict[int, int]:
    """How deep each combination nests (0: cases only); a cycle is left out."""
    by_id = {c.id: c for c in project.combinations}
    depth: dict[int, int] = {}
    visiting: set[int] = set()

    def visit(cid: int) -> int | None:
        if cid in depth:
            return depth[cid]
        combo = by_id.get(cid)
        if combo is None or cid in visiting:
            return None
        visiting.add(cid)
        level = 0
        for term in combo.terms:
            if term.source == "combination":
                sub = visit(term.ref_id)
                if sub is None:
                    visiting.discard(cid)
                    return None
                level = max(level, sub + 1)
        visiting.discard(cid)
        depth[cid] = level
        return level

    for combo in project.combinations:
        visit(combo.id)
    return depth


def _prune_combinations(project: Project, pruning: Pruning) -> None:
    depth = _depths(project)
    for level in sorted(set(depth.values())):
        combos = [c for c in project.combinations if depth.get(c.id) == level]
        seen: dict[str, int] = {}
        pending: list[tuple[LoadCombination, str]] = []
        for combo in combos:
            if not combo.terms:
                continue  # combination_problems reports it
            terms, changed = _reduced_terms(combo, pruning)
            if not terms:
                pruning.empty_combinations.add(combo.id)
                continue
            key = _combination_key(combo.combination_type, terms)
            if changed:
                pending.append((combo, key))
            else:
                seen.setdefault(key, combo.id)
        for combo, key in pending:
            if key in seen:
                pruning.combination_twins[combo.id] = seen[key]
            else:
                seen[key] = combo.id


def _cases_under(project: Project, source: str, ref_id: int, seen: set[int]) -> set[int]:
    """The case ids a term reads, through nested combinations."""
    if source == "case":
        return {ref_id}
    combo = next((c for c in project.combinations if c.id == ref_id), None)
    if combo is None or ref_id in seen:
        return set()
    seen.add(ref_id)
    found: set[int] = set()
    for term in combo.terms:
        found |= _cases_under(project, term.source, term.ref_id, seen)
    return found


def _envelope_zeros(project: Project, pruning: Pruning) -> set[int]:
    """The empty cases an envelope reads as a zero bound.

    An envelope of ``D`` and an empty case is ``max(D, 0)`` and ``min(D, 0)``:
    leaving the empty term out would change it, so its cases are computed.
    """
    needed: set[int] = set()
    for combo in project.combinations:
        if combo.combination_type != "Envelope" or combo.id in pruning.skipped_combinations:
            continue
        for term in combo.terms:
            empty = pruning.empty_cases if term.source == "case" else pruning.empty_combinations
            if term.ref_id in empty and term.factor != 0.0:
                needed |= _cases_under(project, term.source, term.ref_id, set())
    return needed & pruning.empty_cases


def prune(project: Project, keep_cases: Iterable[int] = ()) -> Pruning:
    """The empty cases and combinations of ``project`` and the ones equal to another.

    A case in ``keep_cases`` (one that has results already) is never left out:
    its own results are read. Nor is an empty case an envelope reads, directly or
    through an empty combination: its zero is one of the envelope's bounds.
    """
    keep = frozenset(keep_cases)
    while True:
        pruning = Pruning()
        _prune_cases(project, pruning, keep)
        _prune_combinations(project, pruning)
        zeros = _envelope_zeros(project, pruning) - keep
        if not zeros:
            return pruning
        keep |= zeros


def effective_project(project: Project, pruning: Pruning | None = None) -> Project:
    """``project`` with every combination reading only the cases a run computes.

    A term on an empty case or combination is left out and a term on a twin
    reads the twin it equals, so a combination gives the same numbers without
    the cases that are not run. ``project`` itself is not changed; when nothing
    is left out it is returned as it is.
    """
    pruning = prune(project) if pruning is None else pruning
    if not pruning:
        return project
    rewritten = []
    for combo in project.combinations:
        terms, changed = _reduced_terms(combo, pruning)
        rewritten.append(combo.model_copy(update={"terms": terms}) if changed else combo)
    return project.model_copy(update={"combinations": rewritten})


def skip_reason(
    project: Project, pruning: Pruning, source: str, ref_id: int
) -> tuple[str, str] | None:
    """Why the case or combination ``ref_id`` is left out, or None when it is not.

    ``("empty", "")`` for an empty one, ``("twin", name)`` for one equal to ``name``.
    """
    pool: list[Any]
    if source == "case":
        empty, twins, pool = pruning.empty_cases, pruning.case_twins, list(project.analyses)
    else:
        empty, twins = pruning.empty_combinations, pruning.combination_twins
        pool = list(project.combinations)
    if ref_id in empty:
        return ("empty", "")
    twin = twins.get(ref_id)
    if twin is None:
        return None
    other = next((x for x in pool if x.id == twin), None)
    return ("twin", (other.name or str(twin)) if other is not None else str(twin))


def describe_skip(reason: tuple[str, str], source: str) -> str:
    """English text of a :func:`skip_reason`, for the run log."""
    kind, name = reason
    if kind == "twin":
        return f"same as '{name}'"
    return "no loads" if source == "case" else "only cases without loads"
