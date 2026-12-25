"""Pattern (alternated) live load: the live load on some bays only, as cases of their own.

A continuous beam or slab does not see its largest moments with the live load everywhere.
ACI 318 6.4.2 loads a span and the alternate ones for the positive moment, and the two
spans next to a support for the negative one; 6.4.3.3 does the same with the panels of a
two-way slab. :func:`plan_pattern_live_load` writes those arrangements of a live case:

* The **bays** of each level lie between the lines of its columns, walls and supports, in
  the two plan directions of its beams; a cantilever beyond the last line is a bay too.
* Per direction, the odd bays and the even ones, and, with three bays or more, every pair
  of adjacent bays (one of every three left unloaded). With bays in both directions, also
  the two checkerboards.
* Each arrangement copies the live patterns with every load times the part of it in loaded
  bays: a load on a line between two bays takes the mean of both.
* The **envelope** of the full live load and the arrangements takes the live case's place
  in the combinations, so no result is less than under the full load.

Everything generated is recorded in ``DesignSettings.pattern_live_load``, and planning
again replaces it. No Qt, no OpenSees.
"""

from __future__ import annotations

import itertools
import math
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import numpy as np

from opensees_studio.core.analysis import ResponseSpectrumCase, StaticCase
from opensees_studio.core.combinations import CombinationTerm, LoadCombination, guess_load_role
from opensees_studio.core.design.live_load_model import PatternedLiveCase, PatternLiveLoad
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.loads import PlainLoadPattern
from opensees_studio.core.tributary_areas import _Structure

if TYPE_CHECKING:
    from opensees_studio.core.project import Project

PREFIX = "PLL"
"""First word of what is generated. No load role has it, so the combination generators
do not take an arrangement for a live load of its own."""

_MERGE = 0.1
"""Support lines closer than this part of the widest bay are one line."""

_LOAD_FIELDS: dict[str, tuple[str, ...]] = {
    "element_loads": ("wx", "wy", "wz"),
    "point_loads": ("px", "py", "pz"),
    "distributed_loads": ("wx_start", "wx_end", "wy_start", "wy_end", "wz_start", "wz_end"),
    "surface_loads": ("value",),
    "floor_loads": ("value",),
}


@dataclass(frozen=True)
class Arrangement:
    """One way of loading the bays, by the bay's number in X and in Y."""

    name: str
    x: int = 0
    y: int = 0
    every: int = 1
    keep: frozenset[int] = frozenset({0})
    """Bay ``(i, j)`` is loaded when ``(x i + y j) mod every`` is one of these."""

    def loaded(self, i: int, j: int) -> bool:
        return (self.x * i + self.y * j) % self.every in self.keep


@dataclass
class _Bays:
    """The bays of one level in one plan direction."""

    lines: list[tuple[float, float]]
    """Lowest and highest coordinate of the supports of each line."""
    ids: list[int] = field(default_factory=list)
    """Bays that exist: 0 before the first line, ``k`` after the k-th."""

    def at(self, value: float, tol: float) -> list[int]:
        """Numbers, from 0, of the bays a coordinate is in; both of them on a line."""
        found: list[int] = []
        for number, bay in enumerate(self.ids):
            low = self.lines[bay - 1][0] - tol if bay > 0 else -math.inf
            high = self.lines[bay][1] + tol if bay < len(self.lines) else math.inf
            if low <= value <= high:
                found.append(number)
        return found or [0]


@dataclass
class PatternLivePlan:
    """The project's lists as they would be; nothing is applied yet."""

    patterns: list[Any]
    cases: list[Any]
    combinations: list[LoadCombination]
    design: DesignSettings | None
    arrangements: list[tuple[str, int]] = field(default_factory=list)
    """Name and case id of each arrangement made."""
    bays: list[tuple[float, int, int]] = field(default_factory=list)
    """Elevation, bays in X and bays in Y of each level."""
    changed: int = 0
    """Combinations that read an envelope now."""
    notes: list[str] = field(default_factory=list)

    def apply(self, project: Project) -> None:
        """Write the plan into ``project`` (scripts and tests, no undo)."""
        project.load_patterns[:] = self.patterns
        project.analyses[:] = self.cases
        project.combinations[:] = self.combinations
        project.design = self.design


class BayGrid:
    """The bays of every level of a model, and which ones a load is in."""

    def __init__(self, project: Project) -> None:
        self._structure = s = _Structure(project)
        self._coords = s.coords
        self._elements = {e.id: e for e in project.elements}
        self.angle = self._angle()
        c, sn = math.cos(self.angle), math.sin(self.angle)
        self._axes = np.array([[c, sn, 0.0], [-sn, c, 0.0]])
        self.levels: dict[float, tuple[_Bays, _Bays]] = {}
        members: dict[float, list[list[int]]] = defaultdict(list)
        for line in s.lines:
            level = self._level(members, line.level)
            members[level] += [[int(n) for n in e.nodes] for e in line.elements]
        for slab in s.slabs.values():
            nodes = [int(n) for n in slab.nodes]
            members[self._level(members, float(self._coords[nodes[0]][2]))].append(nodes)
        for pattern in project.load_patterns:
            for load in getattr(pattern, "floor_loads", ()):
                nodes = [int(n) for n in load.nodes if n in self._coords]
                if nodes:
                    level = self._level(members, float(self._coords[nodes[0]][2]))
                    members[level].append(nodes)
        size = max(
            (float(np.ptp([p[k] for p in self._coords.values()])) for k in range(3)), default=1.0
        )
        self.tol = 1e-4 * (size or 1.0)
        for level in sorted(members):
            self.levels[level] = self._bays_of(level, members[level])

    # ── geometry ──
    def _angle(self) -> float:
        """Plan angle of the beams (of the slab edges without them), in [0°, 90°)."""
        totals: dict[int, float] = defaultdict(float)

        def add(a: int, b: int) -> None:
            run = self._coords[b] - self._coords[a]
            length = float(np.hypot(run[0], run[1]))
            if length > self._structure.tol:
                angle = math.degrees(math.atan2(run[1], run[0])) % 90.0
                totals[round(angle * 2.0) % 180] += length

        for line in self._structure.lines:
            add(line.nodes[0], line.nodes[-1])
        if not totals:
            for slab in self._structure.slabs.values():
                nodes = [int(n) for n in slab.nodes]
                for a, b in zip(nodes, [*nodes[1:], nodes[0]], strict=True):
                    add(a, b)
        if not totals:
            return 0.0
        return math.radians(max(sorted(totals), key=lambda k: totals[k]) / 2.0)

    def _level(self, levels: Iterable[float], z: float) -> float:
        tol = 100.0 * self._structure.tol
        return next((v for v in levels if abs(v - z) <= tol), z)

    def _plan(self, point: np.ndarray) -> np.ndarray:
        return np.asarray(self._axes @ point)

    def _bays_of(self, level: float, members: list[list[int]]) -> tuple[_Bays, _Bays]:
        s = self._structure
        nodes = {n for group in members for n in group}
        walls = [(a, b) for a, b in s.walls if abs(float(a[2]) - level) <= self.tol]
        columns = {n for n in nodes if n in s.columns_below}
        held = {n for n in nodes if n in s.held} - columns
        in_line: set[int] = set()
        for slab in s.slabs.values():
            corners = [int(n) for n in slab.nodes]
            for a, b in zip(corners, [*corners[1:], corners[0]], strict=True):
                if a in held and b in held:  # an edge held all along is a wall
                    in_line |= {a, b}
                    walls.append((self._coords[a], self._coords[b]))
        points = [self._plan(self._coords[n]) for n in columns | (held - in_line)]
        out: list[_Bays] = []
        for k in range(2):
            values = [float(p[k]) for p in points]
            for start, end in walls:
                p, q = self._plan(start), self._plan(end)
                if abs(p[k] - q[k]) <= 0.1 * abs(p[1 - k] - q[1 - k]):
                    values += [float(p[k]), float(q[k])]
            bays = _Bays(self._lines(values))
            if bays.lines:
                found: set[int] = set(range(1, len(bays.lines)))
                for group in members:
                    middle = float(np.mean([self._plan(self._coords[n])[k] for n in group]))
                    if middle < bays.lines[0][0] - self.tol:
                        found.add(0)
                    elif middle > bays.lines[-1][1] + self.tol:
                        found.add(len(bays.lines))
                bays.ids = sorted(found)
            out.append(bays)
        return out[0], out[1]

    def _lines(self, values: list[float]) -> list[tuple[float, float]]:
        ordered = sorted(values)
        if not ordered:
            return []
        widest = max((b - a for a, b in itertools.pairwise(ordered)), default=0.0)
        gap = max(self.tol, _MERGE * widest)
        lines = [[ordered[0], ordered[0]]]
        for value in ordered[1:]:
            if value - lines[-1][1] <= gap:
                lines[-1][1] = value
            else:
                lines.append([value, value])
        return [(a, b) for a, b in lines]

    # ── loads ──
    def share(self, nodes: Iterable[int], arrangement: Arrangement) -> float:
        """The part, 0 to 1, of a load on these joints that is in loaded bays."""
        points = [self._coords[int(n)] for n in nodes if int(n) in self._coords]
        if not points or not self.levels:
            return 1.0
        middle = np.mean(points, axis=0)
        level = min(self.levels, key=lambda v: abs(v - float(middle[2])))
        u, v = self._plan(middle)
        first, second = self.levels[level]
        cells = [
            (i, j) for i in first.at(float(u), self.tol) for j in second.at(float(v), self.tol)
        ]
        return sum(arrangement.loaded(i, j) for i, j in cells) / len(cells)

    def crosses(self, nodes: Iterable[int]) -> bool:
        """Whether a load on these joints reaches over more than one bay."""
        points = [self._coords[int(n)] for n in nodes if int(n) in self._coords]
        if len(points) < 2 or not self.levels:
            return False
        level = min(self.levels, key=lambda v: abs(v - float(points[0][2])))
        for k, bays in enumerate(self.levels[level]):
            values = [float(self._plan(p)[k]) for p in points]
            if any(
                min(values) < low - self.tol and max(values) > high + self.tol
                for low, high in bays.lines
            ):
                return True
        return False

    def element_nodes(self, element_id: int) -> list[int]:
        element = self._elements.get(element_id)
        return [int(n) for n in element.nodes] if element is not None else []

    def arrangements(
        self, *, adjacent: bool = True, checkerboard: bool = True
    ) -> list[Arrangement]:
        """The arrangements worth analysing for these bays."""
        counts = [
            max((len(bays[k].ids) for bays in self.levels.values()), default=0) for k in range(2)
        ]
        out: list[Arrangement] = []
        for axis, count, x, y in (("X", counts[0], 1, 0), ("Y", counts[1], 0, 1)):
            if count < 2:
                continue
            out += [
                Arrangement(f"{axis} alternate {r + 1}", x, y, 2, frozenset({r})) for r in range(2)
            ]
            if adjacent and count > 2:
                out += [
                    Arrangement(f"{axis} adjacent {r + 1}", x, y, 3, frozenset({r, (r + 1) % 3}))
                    for r in range(3)
                ]
        if checkerboard and min(counts) > 1:
            out += [Arrangement(f"checkerboard {r + 1}", 1, 1, 2, frozenset({r})) for r in range(2)]
        return out


# ─────────────────────────── loads of an arrangement ───────────────────────────
def _loads(
    grid: BayGrid, pattern: PlainLoadPattern, arrangement: Arrangement, share: float
) -> dict[str, list[Any]]:
    """The pattern's loads under the arrangement, by the pattern's list name."""
    out: dict[str, list[Any]] = {}
    nodal = []
    for load in pattern.nodal_loads:
        f = share * grid.share([load.node_id], arrangement)
        if f > 0.0:
            nodal.append(load.model_copy(update={"forces": tuple(f * v for v in load.forces)}))
    if nodal:
        out["nodal_loads"] = nodal
    for name, fields in _LOAD_FIELDS.items():
        found = []
        for load in getattr(pattern, name):
            nodes = load.nodes if name == "floor_loads" else grid.element_nodes(load.element_id)
            f = share * grid.share(nodes, arrangement)
            if f > 0.0:
                found.append(load.model_copy(update={k: f * getattr(load, k) for k in fields}))
        if found:
            out[name] = found
    return out


def _crossing(grid: BayGrid, pattern: PlainLoadPattern) -> int:
    loads = [
        grid.element_nodes(x.element_id)
        for n in _LOAD_FIELDS
        if n != "floor_loads"
        for x in getattr(pattern, n)
    ]
    return sum(grid.crosses(nodes) for nodes in [*loads, *(x.nodes for x in pattern.floor_loads)])


# ─────────────────────────── the project ───────────────────────────
def without_pattern_live_load(project: Project) -> PatternLivePlan:
    """The project's lists with nothing generated: the combinations read the live case again."""
    chosen = project.design.pattern_live_load if project.design is not None else None
    made = chosen.made if chosen is not None else []
    sources = {m.envelope_id: m.case_id for m in made}
    case_ids = {i for m in made for i in m.arrangement_ids}
    pattern_ids = {i for m in made for i in m.pattern_ids}
    combinations = []
    for combo in project.combinations:
        if combo.id in sources:
            continue
        if any(t.source == "combination" and t.ref_id in sources for t in combo.terms):
            terms = [
                CombinationTerm(ref_id=sources[t.ref_id], factor=t.factor)
                if t.source == "combination" and t.ref_id in sources
                else t
                for t in combo.terms
            ]
            combo = combo.model_copy(update={"terms": terms})
        combinations.append(combo)
    design = project.design
    if design is not None and chosen is not None:
        design = design.model_copy(update={"pattern_live_load": None})
    return PatternLivePlan(
        [p for p in project.load_patterns if p.id not in pattern_ids],
        [c for c in project.analyses if c.id not in case_ids],
        combinations,
        design,
    )


def _lateral(
    combo: LoadCombination, cases: dict[int, Any], combinations: dict[int, LoadCombination]
) -> bool:
    """Whether wind or earthquake acts in the combination, or in one it adds."""
    for term in combo.terms:
        if term.source == "combination":
            inner = combinations.get(term.ref_id)
            others = {k: c for k, c in combinations.items() if k != term.ref_id}
            if inner is None or _lateral(inner, cases, others):
                return True
            continue
        case = cases.get(term.ref_id)
        if isinstance(case, ResponseSpectrumCase):
            return True
        if guess_load_role(getattr(case, "name", "") or "") in ("W", "E"):
            return True
    return False


def patternable_cases(project: Project) -> list[StaticCase]:
    """The static cases an arrangement can be made of, without the ones already made."""
    chosen = project.design.pattern_live_load if project.design is not None else None
    made = {i for m in (chosen.made if chosen else []) for i in m.arrangement_ids}
    return [c for c in project.analyses if isinstance(c, StaticCase) and c.id not in made]


def guessed_pattern_cases(project: Project) -> list[int]:
    """The floor live load cases, by their names."""
    return [c.id for c in patternable_cases(project) if guess_load_role(c.name) == "L"]


def plan_pattern_live_load(project: Project, settings: PatternLiveLoad) -> PatternLivePlan:
    """The arrangements of ``settings``, their envelopes and the combinations that read them.

    What an earlier plan made is taken away first. ``settings.made`` is ignored: the
    returned plan's design settings carry the new one.

    Raises:
        ValueError: when a chosen case cannot be alternated.
    """
    plan = without_pattern_live_load(project)
    grid = BayGrid(project)
    plan.bays = [(level, len(x.ids), len(y.ids)) for level, (x, y) in grid.levels.items()]
    arrangements = grid.arrangements(adjacent=settings.adjacent, checkerboard=settings.checkerboard)
    # The ids start after every one in use, those being replaced included.
    next_pattern = max((p.id for p in project.load_patterns), default=0) + 1
    next_case = max((c.id for c in project.analyses), default=0) + 1
    next_combo = max((c.id for c in project.combinations), default=0) + 1
    cases = {c.id: c for c in plan.cases}
    patterns = {p.id: p for p in plan.patterns}
    made: list[PatternedLiveCase] = []
    for case_id in settings.case_ids:
        case = cases.get(case_id)
        if not isinstance(case, StaticCase):
            raise ValueError(f"Live case {case_id} is not a static case.")
        label = case.name or f"#{case.id}"
        sources = [patterns[i] for i in case.pattern_ids if i in patterns]
        for pattern in sources:
            if not isinstance(pattern, PlainLoadPattern) or pattern.self_weight:
                raise ValueError(
                    f"Case '{label}' is not a live load alone: its pattern "
                    f"'{pattern.name}' cannot be alternated."
                )
        crossing = sum(_crossing(grid, p) for p in sources)
        if crossing:
            plan.notes.append(
                f"{crossing} load(s) of '{label}' reach over more than one bay and are placed "
                "whole by their middle: divide them at the supports."
            )
        seen = [_key({p.id: _loads(grid, p, _FULL, settings.share) for p in sources})]
        arrangement_ids: list[int] = []
        pattern_ids: list[int] = []
        for arrangement in arrangements:
            loads = {p.id: _loads(grid, p, arrangement, settings.share) for p in sources}
            key = _key(loads)
            if key in seen or not any(loads.values()):
                continue
            seen.append(key)
            name = f"{PREFIX} {label} {arrangement.name}"
            new_ids, factors = [], []
            for index, pattern in enumerate(sources):
                if not loads[pattern.id]:
                    continue
                suffix = f" ({pattern.name or pattern.id})" if len(sources) > 1 else ""
                plan.patterns.append(
                    PlainLoadPattern.model_validate(
                        {
                            "id": next_pattern,
                            "name": name + suffix,
                            "time_series_id": pattern.time_series_id,
                            **loads[pattern.id],
                        }
                    )
                )
                new_ids.append(next_pattern)
                factors.append(case.factor_of(index))
                next_pattern += 1
            update = {"id": next_case, "name": name, "pattern_ids": new_ids}
            update["pattern_factors"] = [] if not case.pattern_factors else factors
            plan.cases.append(case.model_copy(update=update, deep=True))
            plan.arrangements.append((name, next_case))
            arrangement_ids.append(next_case)
            pattern_ids += new_ids
            next_case += 1
        if not arrangement_ids:
            plan.notes.append(f"'{label}' has a single loaded bay: there is nothing to alternate.")
            continue
        envelope = LoadCombination(
            id=next_combo,
            name=f"{PREFIX} {label} envelope",
            combination_type="Envelope",
            terms=[CombinationTerm(ref_id=i) for i in (case.id, *arrangement_ids)],
        )
        next_combo += 1
        plan.changed += _read_envelope(plan, case.id, envelope.id, cases, settings)
        plan.combinations.append(envelope)
        made.append(
            PatternedLiveCase(
                case_id=case.id,
                envelope_id=envelope.id,
                arrangement_ids=arrangement_ids,
                pattern_ids=pattern_ids,
            )
        )
    if made:
        if not plan.changed:
            plan.notes.append(
                "No combination adds these live cases, so nothing is designed with the "
                "arrangements yet: generate the combinations and open this again."
            )
        stored = settings.model_copy(update={"made": made})
        plan.design = (plan.design or DesignSettings()).model_copy(
            update={"pattern_live_load": stored}
        )
    return plan


_FULL = Arrangement("full")


def _key(loads: dict[int, dict[str, list[Any]]]) -> str:
    return repr(loads)


def _read_envelope(
    plan: PatternLivePlan,
    case_id: int,
    envelope_id: int,
    cases: dict[int, Any],
    settings: PatternLiveLoad,
) -> int:
    """Put the envelope in the live case's place; how many combinations changed."""
    changed = 0
    combinations = {c.id: c for c in plan.combinations}
    for index, combo in enumerate(plan.combinations):
        if combo.combination_type != "LinearAdd" or combo.direct_analysis is not None:
            continue
        if not any(t.source == "case" and t.ref_id == case_id for t in combo.terms):
            continue
        if not settings.lateral and _lateral(combo, cases, combinations):
            continue
        terms = [
            CombinationTerm(source="combination", ref_id=envelope_id, factor=t.factor)
            if t.source == "case" and t.ref_id == case_id
            else t
            for t in combo.terms
        ]
        plan.combinations[index] = combo.model_copy(update={"terms": terms})
        changed += 1
    return changed


def pattern_envelopes(project: Any) -> set[int]:
    """Ids of the generated envelopes: unfactored live load, not a load set to design with."""
    design = getattr(project, "design", None)
    chosen = design.pattern_live_load if design is not None else None
    return {m.envelope_id for m in chosen.made} if chosen is not None else set()


def stale_note(project: Any) -> str:
    """Why the arrangements no longer match the model; '' when they do or there are none."""
    chosen = project.design.pattern_live_load if project.design is not None else None
    if chosen is None or not chosen.made:
        return ""
    try:
        plan = plan_pattern_live_load(project, chosen)
    except ValueError:
        return STALE

    stored = plan.design.pattern_live_load if plan.design is not None else None
    now = _contents(project.load_patterns, project.analyses, project.combinations, chosen.made)
    new = _contents(
        plan.patterns, plan.cases, plan.combinations, stored.made if stored is not None else []
    )
    return "" if now == new else STALE


def _contents(
    patterns: Iterable[Any],
    cases: Iterable[Any],
    combinations: Iterable[LoadCombination],
    made: list[PatternedLiveCase],
) -> tuple[Any, ...]:
    """What the arrangements hold, without ids or names, and the combinations that read them."""
    by_id = {p.id: p for p in patterns}
    case_by_id = {c.id: c for c in cases}
    envelopes = {m.envelope_id for m in made}
    loads = [by_id.get(i) for m in made for i in m.pattern_ids]
    arrangements = [case_by_id.get(i) for m in made for i in m.arrangement_ids]
    return (
        [None if p is None else p.model_dump(exclude={"id", "name"}) for p in loads],
        [None if c is None else c.pattern_factors for c in arrangements],
        {
            c.id
            for c in combinations
            if any(t.source == "combination" and t.ref_id in envelopes for t in c.terms)
        },
    )


STALE = (
    "The model, the live load or the combinations changed after the live load was alternated: "
    "open Define → Pattern Live Load and press OK."
)

__all__ = [
    "PREFIX",
    "STALE",
    "Arrangement",
    "BayGrid",
    "PatternLivePlan",
    "guessed_pattern_cases",
    "pattern_envelopes",
    "patternable_cases",
    "plan_pattern_live_load",
    "stale_note",
    "without_pattern_live_load",
]
