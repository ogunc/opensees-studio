"""The bar bending schedule: every bar of the designed concrete members, ready to cut and bend.

From the bars Design → Concrete Reinforcement Design saved (beams and columns,
grouped into the types of :mod:`services.drawings.rc_members`) and the footings
of Design → Footings and Combined Footings. Equal bars of a type share a mark:
``V1-2`` is the second bar of beam ``V-1``, ``C3-1`` of column ``C-3``, ``Z2-1``
of footing ``Z-2``. The drawings print the same marks, because they draw the
pieces this module makes (:func:`beam_pieces`).

**Beams.** The bars that go through a face are the fewest of a span's three
zones; those of neighbouring spans run through the joint. They end with a 90°
hook in the outer columns, and ``ld`` past the face of an inner column where
the next span has fewer. A run longer than a commercial bar is lapped (class B):
the top bars at the middle of a span and the bottom ones over a support, or, in
a special moment frame, outside the joints and 2 h from their faces (18.6.3.3),
with the stirrups at the smaller of d/4 and 100 mm along the lap. The added bars
over an inner support are one piece from span to span.

**Columns.** One piece per storey, lapped (class B) over the floor, or in the
middle of the clear height in a special moment frame (18.7.4.4). The first piece
starts on the bottom mat of the footing with a 90° hook, the last ends with one
under the roof. Where the bars change, the larger ones cross the joint; bars
with no pair above end in a hook, and those with no pair below start ``ld``
under the floor. A column too short for its lap is crossed without one. The
ties go through the joints, at 200 mm at most (15.7.1.4).

**Footings.** Straight bars, cover to cover.

Left out, and said in the notes: walls, slabs, mats, pile caps and tanks (their
bars are not in the drawings yet), the cage of a pedestal that is not a column
of the model, and the ties inside a footing.

Lengths are in millimetres and masses in kilograms. No Qt.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from opensees_studio.core.design.bar_shapes import (
    CIRCULAR,
    CROSSTIE,
    DOUBLE_HOOKED,
    HOOKED,
    SPIRAL,
    STIRRUP,
    STRAIGHT,
    BarShape,
    StockOrder,
    bend_deduction,
    hook_leg,
    main_bend,
    mass_per_metre,
    stock_order,
)
from opensees_studio.core.design.rc_detail_model import RcColumnDetail
from opensees_studio.core.drawings.foundations import FootingType, bar_count, footing_types
from opensees_studio.core.units import UnitSystem, length_scale
from opensees_studio.services.drawings.rc_members import (
    BeamRun,
    ColumnType,
    ConcreteDrawing,
    concrete_drawing,
    round_up,
)
from opensees_studio.services.rc_detail_sections import bar as bar_of

FIRST_STIRRUP = 50.0
"""From the face of the column to the first stirrup, mm."""
JOINT_TIES = 200.0
"""Largest spacing of the ties in a beam-column joint (ACI 318-25 15.7.1.4), mm."""
LAP_STIRRUPS = 100.0
"""18.6.3.3: hoops along a lap at the smaller of d/4 and this, mm."""
FIT_STEP = 10.0
"""A dimension that has to fit inside the concrete is rounded down to this, mm."""
SAME_PLACE = 50.0
"""A column this close in plan to a support stands on its footing, mm."""
METRIC_STOCK = 12000.0
US_STOCK = 40.0 * 304.8
SHORTEST = 300.0
"""A column bar is not lapped where less than this would go on past the lap, mm."""


def _down(value: float, step: float = FIT_STEP) -> float:
    return math.floor(value / step + 1e-6) * step


# ─────────────────────────── the schedule ───────────────────────────
@dataclass
class BarRow:
    """Equal bars of one member type."""

    member: str
    """Mark of the beam, column or footing type (``V-1``)."""
    mark: str
    bar: str
    diameter: float
    shape: BarShape
    use: str
    """What the bar is (:data:`USES`)."""
    total: int
    """Bars in the whole structure."""
    members: int
    """How many members of the type have it."""

    @property
    def per_member(self) -> int | None:
        """Bars in each member; None when they do not all have the same number."""
        return self.total // self.members if self.total % self.members == 0 else None

    @property
    def cut_length(self) -> float:
        return self.shape.cut_length(self.diameter)

    @property
    def total_length(self) -> float:
        return self.cut_length * self.total

    @property
    def mass(self) -> float:
        return self.total_length / 1000.0 * mass_per_metre(self.diameter)


@dataclass(frozen=True)
class SizeTotal:
    """Every bar of one size."""

    bar: str
    diameter: float
    count: int
    length: float
    mass: float
    order: StockOrder


@dataclass
class BarSchedule:
    rows: list[BarRow] = field(default_factory=list)
    stock: float = METRIC_STOCK
    """Length of a commercial bar, mm."""
    notes: list[str] = field(default_factory=list)

    @property
    def mass(self) -> float:
        return sum(row.mass for row in self.rows)

    def sizes(self) -> list[SizeTotal]:
        """The totals per bar size, the smallest first, with the commercial bars to buy."""
        out = []
        for name in dict.fromkeys(r.bar for r in sorted(self.rows, key=lambda r: r.diameter)):
            rows = [r for r in self.rows if r.bar == name]
            # A spiral is bent from a coil: it is not cut from commercial bars.
            cut = [(r.cut_length, r.total) for r in rows if r.shape.kind != SPIRAL]
            out.append(
                SizeTotal(
                    name,
                    rows[0].diameter,
                    sum(r.total for r in rows),
                    sum(r.total_length for r in rows),
                    sum(r.mass for r in rows),
                    stock_order(cut, self.stock),
                )
            )
        return out


TOP = "Top, continuous"
BOTTOM = "Bottom, continuous"
TOP_ADDED = "Top, added at a support"
BOTTOM_ADDED = "Bottom, added at a support"
TOP_MIDDLE = "Top, added at midspan"
BOTTOM_MIDDLE = "Bottom, added at midspan"
SIDE = "Side faces (torsion)"
STIRRUPS = "Stirrups"
LEGS = "Stirrup legs"
VERTICAL = "Column bars"
STARTER = "Column bars from the footing"
TIES = "Column ties"
TIE_LEGS = "Crossties"
SPIRALS = "Spiral"
MAT_X = "Bottom mat, along X"
MAT_Y = "Bottom mat, along Y"
TOP_X = "Top mat, along X"
TOP_Y = "Top mat, along Y"

#: What a bar is, in the Spanish of the sheets and of the report.
USES = {
    TOP: "Superior corrida",
    BOTTOM: "Inferior corrida",
    TOP_ADDED: "Superior, bastón en apoyo",
    BOTTOM_ADDED: "Inferior, bastón en apoyo",
    TOP_MIDDLE: "Superior, adicional en el centro",
    BOTTOM_MIDDLE: "Inferior, adicional en el centro",
    SIDE: "Caras laterales (torsión)",
    STIRRUPS: "Estribos",
    LEGS: "Ramas de estribo",
    VERTICAL: "Longitudinal de columna",
    STARTER: "Longitudinal desde la zapata",
    TIES: "Aros de columna",
    TIE_LEGS: "Grapas",
    SPIRALS: "Espiral",
    MAT_X: "Parrilla inferior, en X",
    MAT_Y: "Parrilla inferior, en Y",
    TOP_X: "Parrilla superior, en X",
    TOP_Y: "Parrilla superior, en Y",
}


class _Rows:
    """The rows of one member type, equal bars added up."""

    def __init__(self, member: str) -> None:
        self.member = member
        self.rows: dict[tuple[str, str, BarShape], BarRow] = {}
        self.where: dict[tuple[str, str, BarShape], set[Any]] = {}

    def add(
        self,
        bar: str,
        diameter: float,
        shape: BarShape,
        use: str,
        count: int,
        where: Iterable[Any],
    ) -> str:
        """``count`` more bars in all, in the members ``where``; their mark."""
        key = (use, bar, shape)
        if key not in self.rows:
            mark = f"{self.member.replace('-', '')}-{len(self.rows) + 1}"
            self.rows[key] = BarRow(self.member, mark, bar, diameter, shape, use, 0, 1)
            self.where[key] = set()
        self.where[key].update(where)
        row = self.rows[key]
        row.total += count
        row.members = len(self.where[key])
        return row.mark


# ─────────────────────────── beams ───────────────────────────
@dataclass
class Piece:
    """Equal bars of a beam run, side by side, from ``a`` to ``b`` along it (mm)."""

    face: str
    """``top``, ``bottom`` or ``side``."""
    use: str
    bar: str
    diameter: float
    n: int
    a: float
    b: float
    hook_a: bool = False
    hook_b: bool = False
    mark: str = ""

    @property
    def added(self) -> bool:
        """In the second layer: it is not one of the bars that go through."""
        return self.use not in (TOP, BOTTOM, SIDE)

    def shape(self) -> BarShape:
        hooks = int(self.hook_a) + int(self.hook_b)
        length = self.b - self.a
        if hooks == 2:
            return BarShape(DOUBLE_HOOKED, (_down(length), hook_leg(self.diameter)))
        if hooks == 1:
            return BarShape(HOOKED, (round_up(length), hook_leg(self.diameter)))
        return BarShape(STRAIGHT, (round_up(length),))


@dataclass(frozen=True)
class StirrupLayout:
    """The stirrups of a span, from the left column's face."""

    positions: tuple[float, ...]
    end: int
    """Stirrups in each end zone."""
    lap: tuple[int, float] | None = None
    """(stirrups, spacing) along the laps of a special frame, when they are closer there."""


def joints_of(run: BeamRun) -> tuple[list[float], list[float]]:
    """Position of each joint of a run and the depth of its column, mm."""
    x = [s.start for s in run.spans] + [run.spans[-1].start + run.spans[-1].length]
    return x, [run.spans[0].left_column] + [s.right_column for s in run.spans]


def added_extension(run: BeamRun, diameter: float) -> float:
    """How far an added bar goes past the point it is needed to: max(d, 12 db) (9.7.3.3)."""
    return max(run.h - run.cover - diameter / 2.0, 12.0 * diameter)


def beam_pieces(run: BeamRun, drawing: ConcreteDrawing, stock: float) -> list[Piece]:
    """The longitudinal bars of ``run`` cut to pieces no longer than ``stock``."""
    out: list[Piece] = []
    for face in ("top", "bottom"):
        groups = [span.top if face == "top" else span.bottom for span in run.spans]
        use = TOP if face == "top" else BOTTOM
        through = [_through(g) for g in groups]
        out += _continuous(run, drawing, stock, face, use, through)
        out += _added(run, drawing, face, groups, through)
    if any(span.side is not None for span in run.spans):
        sides = [(2 * s.side[0], s.side[1]) if s.side else (0, "") for s in run.spans]
        out += _continuous(run, drawing, stock, "side", SIDE, sides)
    return out


def _through(groups: tuple[tuple[int, str], ...]) -> tuple[int, str]:
    """(count, bar) that go through a span: the fewest of its zones."""
    name = next((b for n, b in groups if n), groups[1][1])
    return min(n for n, _b in groups), name


def _continuous(
    run: BeamRun,
    drawing: ConcreteDrawing,
    stock: float,
    face: str,
    use: str,
    through: list[tuple[int, str]],
) -> list[Piece]:
    x, w = joints_of(run)
    last = len(run.spans) - 1
    # Bars k = 1, 2, … of each span joined with those of the next one with the same size.
    stretches: dict[tuple[int, int, str], int] = {}
    for k in range(1, max((n for n, _b in through), default=0) + 1):
        first = None
        for i, (n, name) in enumerate(through):
            if n < k:
                continue
            if first is None:
                first = i
            if i == last or through[i + 1][0] < k or through[i + 1][1] != name:
                key = (first, i, name)
                stretches[key] = stretches.get(key, 0) + 1
                first = None
    out: list[Piece] = []
    for (i, j, name), n in stretches.items():
        dev = drawing.developments[name]
        ld = dev.ld_top if face == "top" else dev.ld_bottom
        a = x[0] - w[0] / 2.0 + run.cover if i == 0 else min(x[i], x[i] + w[i] / 2.0 - ld)
        b = (
            x[-1] + w[-1] / 2.0 - run.cover
            if j == last
            else max(x[j + 1], x[j + 1] - w[j + 1] / 2.0 + ld)
        )
        whole = Piece(face, use, name, dev.diameter, n, a, b, i == 0, j == last)
        lap = dev.lap_top if face == "top" else dev.lap_bottom
        out += _lapped(whole, _lap_places(run, drawing.special, face, i, j, lap), lap, stock)
    return out


def _lap_places(run: BeamRun, special: bool, face: str, i: int, j: int, lap: float) -> list[float]:
    """Where bars from span ``i`` to span ``j`` may be lapped: the middle of each lap."""
    x, w = joints_of(run)
    out: list[float] = []
    for k in range(i, j + 1):
        left, right = x[k] + w[k] / 2.0, x[k + 1] - w[k + 1] / 2.0
        middle = (left + right) / 2.0
        if face != "bottom":
            out.append(middle)
        elif not special:
            if k > i:
                out.append(x[k])
        else:
            near = 2.0 * run.h + lap / 2.0
            if left + near < right - near:
                out += [left + near, right - near]
            else:
                out.append(middle)
    return out


def _lapped(piece: Piece, places: list[float], lap: float, stock: float) -> list[Piece]:
    """``piece`` as a chain of pieces that a commercial bar gives, lapped at ``places``.

    Each piece reaches the farthest place it can. Where no place is within reach
    it is cut at the length of the commercial bar.
    """
    d = piece.diameter
    hook = hook_leg(d) - bend_deduction(main_bend(d), d)
    out: list[Piece] = []
    a, hook_a = piece.a, piece.hook_a
    while True:
        rest = piece.b - a
        room = _down(_down(stock) - hook * (int(hook_a) + int(piece.hook_b)))
        if (rest if piece.hook_b and hook_a else round_up(rest)) <= room:
            out.append(
                Piece(
                    piece.face, piece.use, piece.bar, d, piece.n, a, piece.b, hook_a, piece.hook_b
                )
            )
            return out
        reach = a + _down(_down(stock) - (hook if hook_a else 0.0), 50.0)
        good = [p for p in places if p + lap / 2.0 <= reach + 1e-6 and p - lap / 2.0 > a + lap]
        end = max(good) + lap / 2.0 if good else reach
        if end - lap <= a:  # a commercial bar no longer than the lap: nothing sensible to cut
            out.append(
                Piece(
                    piece.face, piece.use, piece.bar, d, piece.n, a, piece.b, hook_a, piece.hook_b
                )
            )
            return out
        out.append(Piece(piece.face, piece.use, piece.bar, d, piece.n, a, end, hook_a, False))
        a, hook_a = end - lap, False


def _added(
    run: BeamRun,
    drawing: ConcreteDrawing,
    face: str,
    groups: list[tuple[tuple[int, str], tuple[int, str], tuple[int, str]]],
    through: list[tuple[int, str]],
) -> list[Piece]:
    x, w = joints_of(run)
    last = len(run.spans) - 1
    support, middle = (TOP_ADDED, TOP_MIDDLE) if face == "top" else (BOTTOM_ADDED, BOTTOM_MIDDLE)
    out: list[Piece] = []

    def extra(span: int, zone: int) -> tuple[int, str]:
        n, name = groups[span][zone]
        return n - through[span][0], name

    def add(
        n: int, name: str, use: str, a: float, b: float, hook_a: bool = False, hook_b: bool = False
    ) -> None:
        if n > 0:
            d = drawing.developments[name].diameter
            out.append(Piece(face, use, name, d, n, a, b, hook_a, hook_b))

    def cut_off(span: int, name: str, right_end: bool) -> float:
        """Where a bar over the support at one end of ``span`` stops, in the span."""
        reach = 0.25 * run.spans[span].length + added_extension(
            run, drawing.developments[name].diameter
        )
        return x[span + 1] - reach if right_end else x[span] + reach

    def anchored(joint: int, name: str, to_right: bool) -> float:
        """ld past the face where the bar is needed, at least across the column."""
        dev = drawing.developments[name]
        ld = dev.ld_top if face == "top" else dev.ld_bottom
        half = w[joint] / 2.0
        return x[joint] + max(half, ld - half) if to_right else x[joint] - max(half, ld - half)

    n, name = extra(0, 0)
    if n > 0:
        add(n, name, support, x[0] - w[0] / 2.0 + run.cover, cut_off(0, name, False), True, False)
    for joint in range(1, last + 1):
        (n_l, bar_l), (n_r, bar_r) = extra(joint - 1, 2), extra(joint, 0)
        n_l, n_r = max(n_l, 0), max(n_r, 0)
        both = min(n_l, n_r) if bar_l == bar_r else 0
        if both:
            add(
                both,
                bar_l,
                support,
                cut_off(joint - 1, bar_l, True),
                cut_off(joint, bar_l, False),
            )
        if n_l > both:
            add(
                n_l - both,
                bar_l,
                support,
                cut_off(joint - 1, bar_l, True),
                anchored(joint, bar_l, True),
            )
        if n_r > both:
            add(
                n_r - both,
                bar_r,
                support,
                anchored(joint, bar_r, False),
                cut_off(joint, bar_r, False),
            )
    n, name = extra(last, 2)
    if n > 0:
        end = x[-1] + w[-1] / 2.0 - run.cover
        add(n, name, support, cut_off(last, name, True), end, False, True)
    for k, span in enumerate(run.spans):
        n, name = extra(k, 1)
        if n > 0:
            ext = added_extension(run, drawing.developments[name].diameter)
            a = max(x[k] + 0.25 * span.length - ext, x[k] + w[k] / 2.0)
            b = min(x[k] + 0.75 * span.length + ext, x[k + 1] - w[k + 1] / 2.0)
            add(n, name, middle, a, b)
    return out


def lap_ranges(pieces: Iterable[Piece]) -> list[tuple[float, float]]:
    """(from, to) of every lap between the through bars, mm along the run."""
    chains: dict[tuple[str, str, int], list[Piece]] = {}
    for p in pieces:
        if not p.added:
            chains.setdefault((p.face, p.bar, p.n), []).append(p)
    out = set()
    for chain in chains.values():
        chain.sort(key=lambda p: p.a)
        for one, two in itertools.pairwise(chain):
            if one.a < two.a < one.b < two.b and not one.hook_b and not two.hook_a:
                out.add((two.a, one.b))
    return sorted(out)


def stirrup_layout(
    clear: float,
    spacing_end: float,
    spacing_middle: float,
    end_length: float,
    laps: Iterable[tuple[float, float]] = (),
    lap_spacing: float = 0.0,
) -> StirrupLayout:
    """The stirrups over the ``clear`` span: the first at 50 mm, closer over the end zones.

    ``laps`` (from the left face) get stirrups at ``lap_spacing`` where that is
    closer than the span's own (18.6.3.3).
    """
    zone = min(end_length, clear / 2.0)
    end: list[float] = []
    x = FIRST_STIRRUP
    while x <= zone + 1e-6:
        end.append(x)
        x += spacing_end
    start = end[-1] if end else 0.0
    middle: list[float] = []
    x = start + spacing_middle
    while x < clear - start - 1e-6:
        middle.append(x)
        x += spacing_middle
    lap_count = 0
    if 0.0 < lap_spacing < spacing_middle - 1e-6:
        for a, b in laps:
            low, high = max(a, start), min(b, clear - start)
            if high - low <= lap_spacing:
                continue
            middle = [p for p in middle if p < low - 1e-6 or p > high + 1e-6]
            steps = math.ceil((high - low) / lap_spacing - 1e-9)
            closer = [low + k * (high - low) / steps for k in range(steps + 1)]
            closer = [p for p in closer if start + 1e-6 < p < clear - start - 1e-6]
            lap_count += len(closer)
            middle += closer
        middle.sort()
    positions = tuple(end + middle + [clear - p for p in reversed(end)])
    return StirrupLayout(positions, len(end), (lap_count, lap_spacing) if lap_count else None)


def run_stirrups(
    run: BeamRun, drawing: ConcreteDrawing, pieces: Iterable[Piece]
) -> list[StirrupLayout]:
    """The stirrups of every span of ``run``, closer along its laps in a special frame."""
    x, w = joints_of(run)
    laps = lap_ranges(pieces) if drawing.special else []
    out = []
    for k, span in enumerate(run.spans):
        left, right = x[k] + w[k] / 2.0, x[k + 1] - w[k + 1] / 2.0
        db = max(
            (drawing.developments[b].diameter for n, b in (*span.top, *span.bottom) if n),
            default=0.0,
        )
        spacing = _down(min((run.h - run.cover - db / 2.0) / 4.0, LAP_STIRRUPS))
        inside = [(a - left, b - left) for a, b in laps if b > left and a < right]
        out.append(
            stirrup_layout(
                right - left,
                span.spacing_end,
                span.spacing_middle,
                span.end_length,
                inside,
                spacing,
            )
        )
    return out


def _tight_laps(run: BeamRun, pieces: list[Piece]) -> bool:
    """Whether a lap falls in a joint or within 2 h of its faces."""
    x, w = joints_of(run)
    return any(
        a < at + width / 2.0 + 2.0 * run.h - 1.0 and b > at - width / 2.0 - 2.0 * run.h + 1.0
        for a, b in lap_ranges(pieces)
        for at, width in zip(x, w, strict=True)
    )


@dataclass
class BeamBars:
    """The bars of a beam type with their marks: what its sheet draws."""

    pieces: list[Piece]
    stirrups: list[StirrupLayout]
    stirrup_marks: list[str]
    """Per span: the marks of its stirrup and of its extra legs, joined by ``+``."""
    rows: list[BarRow]


def beam_bars_of(run: BeamRun, drawing: ConcreteDrawing, stock: float) -> BeamBars:
    pieces = beam_pieces(run, drawing, stock)
    layouts = run_stirrups(run, drawing, pieces)
    rows = _Rows(run.mark)
    count = len(run.places)
    places = range(count)
    for piece in pieces:
        piece.mark = rows.add(
            piece.bar, piece.diameter, piece.shape(), piece.use, piece.n * count, places
        )
    marks = []
    for span, layout in zip(run.spans, layouts, strict=True):
        ds = tie_diameter(span.stirrup, drawing)
        shape = _hoop(run.b, run.h, run.cover, ds)
        total = len(layout.positions) * count
        mark = rows.add(span.stirrup, ds, shape, STIRRUPS, total, places)
        if span.legs > 2:
            leg = BarShape(CROSSTIE, (shape.dims[1],))
            mark += " + " + rows.add(span.stirrup, ds, leg, LEGS, total * (span.legs - 2), places)
        marks.append(mark)
    return BeamBars(pieces, layouts, marks, list(rows.rows.values()))


def _hoop(b: float, h: float, cover: float, diameter: float) -> BarShape:
    """The stirrup around the bars of a ``b`` by ``h`` section: ``cover`` is to the bars."""
    inset = 2.0 * (cover - diameter)
    return BarShape(STIRRUP, (_down(b - inset), _down(h - inset)))


def tie_diameter(name: str, drawing: ConcreteDrawing) -> float:
    mm = length_scale(UnitSystem.SI_MM_N, drawing.units)
    return bar_of(name, drawing.units).diameter / mm


# ─────────────────────────── columns ───────────────────────────
@dataclass
class _Storey:
    """A column between two joints of a stack, mm (z from the global origin)."""

    element: int
    ctype: ColumnType
    n: int
    bar: str
    z0: float
    z1: float
    clear: float
    """Clear height, from ``z0`` to the soffit of the deepest beam."""
    splice: float | None = None
    """Bottom of the lap in this storey; None: too short for one."""


@dataclass
class _Strand:
    """Equal column bars from ``a`` to ``b``, before they are cut at the laps."""

    bar: str
    n: int
    a: float
    b: float = 0.0
    hook_a: bool = False
    hook_b: bool = False
    from_base: bool = False


def _stacks(drawing: ConcreteDrawing) -> list[list[int]]:
    """The columns of the frame from the bottom up, one list per vertical line."""
    frame = drawing.frame
    typed = {eid for c in drawing.columns for eid in c.elements}
    stacks, seen = [], set()

    def lowest(eid: int) -> int:
        below = frame.joints[frame.column_ends(eid)[0]].below
        found = next((c for c in below if c in typed), None)
        return eid if found is None else lowest(found)

    for eid in sorted(typed):
        current: int | None = lowest(eid)
        if current in seen:
            continue
        stack: list[int] = []
        while current is not None and current not in seen:
            seen.add(current)
            stack.append(current)
            above = frame.joints[frame.column_ends(current)[1]].above
            current = next((c for c in above if c in typed), None)
        stacks.append(stack)
    return stacks


def _storeys(project: Any, drawing: ConcreteDrawing, stack: list[int], mm: float) -> list[_Storey]:
    types = {eid: c for c in drawing.columns for eid in c.elements}
    out: list[_Storey] = []
    for eid in stack:
        bottom, top = drawing.frame.column_ends(eid)
        ctype = types[eid]
        z0, z1 = (project.node(n).coords[2] / mm for n in (bottom, top))
        clear = drawing.frame.column_clear_height(eid) / mm
        storey = _Storey(eid, ctype, ctype.detail.bar_count, ctype.detail.bar, z0, z1, clear)
        lap = drawing.developments[storey.bar].lap_bottom
        if drawing.special:
            if lap <= clear / 2.0:
                storey.splice = z0 + (clear - lap) / 2.0
        elif clear >= lap:
            storey.splice = z0
        out.append(storey)
    return out


def _lap_of(drawing: ConcreteDrawing, one: str, two: str) -> float:
    """Class B lap of two bars; of different sizes, 25.5.2.2."""
    a, b = drawing.developments[one], drawing.developments[two]
    if a.diameter > b.diameter:
        a, b = b, a
    return max(b.ld_bottom, a.lap_bottom) if one != two else a.lap_bottom


def _strands(
    storeys: list[_Storey], drawing: ConcreteDrawing, base: float | None, cover: float
) -> list[_Strand]:
    """The bars of a stack before they are cut: where they start and end."""
    first = storeys[0]
    start = first.z0 if base is None else base
    active = [_Strand(first.bar, first.n, start, hook_a=base is not None, from_base=True)]
    done: list[_Strand] = []
    for below, above in itertools.pairwise(storeys):
        joint = above.z0
        pairs = min(below.n, above.n)
        # The bars of the column below with no pair above end hooked in the joint.
        surplus = below.n - pairs
        while surplus > 0 and active:
            strand = active.pop()
            ended = min(strand.n, surplus)
            done.append(
                _Strand(
                    strand.bar,
                    ended,
                    strand.a,
                    joint - cover,
                    strand.hook_a,
                    True,
                    strand.from_base,
                )
            )
            surplus -= ended
            if strand.n > ended:
                strand.n -= ended
                active.append(strand)
        if above.bar != below.bar:
            # The larger bars cross the joint: the lap is above it, or in the column below.
            larger_below = (
                drawing.developments[below.bar].diameter >= drawing.developments[above.bar].diameter
            )
            host = above if larger_below else below
            at = host.splice if host.splice is not None else joint
            lap = _lap_of(drawing, below.bar, above.bar)
            crossed = 0
            for strand in active:
                crossed += strand.n
                if strand.a < at - 1e-6:
                    strand.b = at + lap
                    done.append(strand)
            replaced = _Strand(above.bar, crossed, at)
            if at <= start + 1e-6:  # no bar below to lap with: it starts at the base
                replaced.a, replaced.hook_a, replaced.from_base = start, base is not None, True
            active = [replaced]
        if above.n > pairs:
            ld = drawing.developments[above.bar].ld_bottom
            active.append(_Strand(above.bar, above.n - pairs, joint - ld))
    for strand in active:
        strand.b, strand.hook_b = storeys[-1].z1 - cover, True
        done.append(strand)
    return [s for s in done if s.n > 0 and s.b > s.a]


def _column_pieces(
    strand: _Strand, storeys: list[_Storey], drawing: ConcreteDrawing, stock: float
) -> list[Piece]:
    """``strand`` cut at the laps of the storeys it crosses."""
    dev = drawing.developments[strand.bar]
    lap = dev.lap_bottom
    whole = Piece(
        "column", VERTICAL, strand.bar, dev.diameter, strand.n, strand.a, strand.b,
        strand.hook_a, strand.hook_b,
    )  # fmt: skip
    out: list[Piece] = []
    a, hook_a = strand.a, strand.hook_a
    for storey in storeys:
        at = storey.splice
        if at is None or storey.bar != strand.bar or at + lap > strand.b - SHORTEST:
            continue
        if at <= a + 1e-6 or (a == strand.a and not strand.from_base and at - a < 2.0 * lap):
            continue
        out.append(
            Piece("column", VERTICAL, strand.bar, dev.diameter, strand.n, a, at + lap, hook_a)
        )
        a, hook_a = at, False
    out.append(
        Piece(
            "column",
            VERTICAL,
            strand.bar,
            dev.diameter,
            strand.n,
            a,
            strand.b,
            hook_a,
            whole.hook_b,
        )
    )
    # A storey higher than a commercial bar needs another lap, wherever it falls.
    return [cut for piece in out for cut in _lapped(piece, [], lap, stock)]


def column_tie_count(
    storey_clear: float, joint: float, detail: RcColumnDetail, mm: float, lap: float
) -> int:
    """Ties of one column: along the clear height and through the joint over it (mm)."""
    spacing = detail.spacing / mm
    if detail.spacing_end is None or detail.end_length is None:
        # The first and the last at half a spacing from the floor and the soffit (10.7.6.2).
        count = max(math.ceil(storey_clear / spacing - 1e-6), 2)
        through = min(spacing, JOINT_TIES)
    else:
        through = detail.spacing_end / mm
        middle = (storey_clear - lap) / 2.0
        layout = stirrup_layout(
            storey_clear,
            through,
            spacing,
            detail.end_length / mm,
            [(middle, middle + lap)] if lap <= storey_clear / 2.0 else [],
            through,
        )
        count = len(layout.positions)
    if joint > 0.0:
        count += max(math.floor(joint / through + 1e-6), 2)  # 15.7.1.3: at least two
    return count


@dataclass(frozen=True)
class _Base:
    """A column's place on a footing, mm."""

    x: float
    y: float
    bottom: float
    """Level of its underside."""
    mat: float
    """From the underside to the top of the bottom mat."""


def _bases(project: Any, mm: float) -> list[_Base]:
    """Every column on a designed footing."""
    design = getattr(project, "design", None)
    if design is None:
        return []
    nodes = {n.id: n for n in project.nodes}
    out: list[_Base] = []

    def add(node_id: int, below: float, footing: Any) -> None:
        if node_id in nodes:
            x, y, z = (float(v) for v in nodes[node_id].coords)
            mat = footing.cover + footing.bar_x_diameter + footing.bar_y_diameter
            out.append(_Base(x / mm, y / mm, (z - below) / mm, mat / mm))

    for f in design.footings:
        add(f.node_id, 0.0 if f.support_at_base else f.pedestal_height + f.thickness, f)
    for c in design.combined_footings:
        for col in c.columns:
            add(col.node_id, col.pedestal_height + c.thickness, c)
    return out


def _base_under(bases: list[_Base], at: tuple[float, float, float]) -> _Base | None:
    """The footing under a column whose lower end is ``at``: its support, or straight below it.

    With the soil modelled the support is the underside of the footing, and the column
    of the model may start higher, at the tie beams.
    """
    x, y, z = at
    below = [
        b
        for b in bases
        if math.hypot(b.x - x, b.y - y) <= SAME_PLACE and b.bottom <= z + SAME_PLACE
    ]
    return max(below, key=lambda b: b.bottom, default=None)


def _column_rows(
    project: Any, drawing: ConcreteDrawing, stock: float, notes: list[str]
) -> dict[str, _Rows]:
    mm = length_scale(UnitSystem.SI_MM_N, drawing.units)
    bases = _bases(project, mm)
    rows = {c.mark: _Rows(c.mark) for c in drawing.columns}
    found: list[tuple[_Storey, Piece, bool]] = []
    without_base = 0
    unspliced = 0
    for stack in _stacks(drawing):
        storeys = _storeys(project, drawing, stack, mm)
        if drawing.special:
            unspliced += sum(1 for s in storeys if s.splice is None)
        x, y, z = project.node(drawing.frame.column_ends(stack[0])[0]).coords
        base = _base_under(bases, (x / mm, y / mm, z / mm))
        without_base += base is None
        start = None if base is None else base.bottom + base.mat
        cover = max(storeys[-1].ctype.cover, 0.0)
        for strand in _strands(storeys, drawing, start, cover):
            for piece in _column_pieces(strand, storeys, drawing, stock):
                same = [s for s in storeys if s.bar == piece.bar and s.z1 > piece.a + 1e-6]
                owner = same[0] if same else storeys[-1]
                found.append((owner, piece, piece.hook_a))
    # The long bars of every type first, so its marks start with them.
    for owner, piece, starter in found:
        use = STARTER if starter else VERTICAL
        rows[owner.ctype.mark].add(
            piece.bar, piece.diameter, piece.shape(), use, piece.n, [owner.element]
        )
    for ctype in drawing.columns:
        _tie_rows(rows[ctype.mark], ctype, drawing, mm)
    if without_base:
        notes.append(WITHOUT_BASE)
    if unspliced:
        notes.append(UNSPLICED)
    return rows


def _tie_rows(rows: _Rows, ctype: ColumnType, drawing: ConcreteDrawing, mm: float) -> None:
    detail: RcColumnDetail = ctype.detail
    ds = tie_diameter(detail.tie, drawing)
    lap = drawing.developments[detail.bar].lap_bottom
    along_z, along_y = ctype.legs(drawing)
    for eid in ctype.elements:
        clear = drawing.frame.column_clear_height(eid) / mm
        joint = drawing.frame.members[eid].length / mm - clear
        if detail.n_round is not None:
            across = _down(ctype.b - 2.0 * (ctype.cover - ds))
            if detail.spiral:
                shape = BarShape(
                    SPIRAL, (across, detail.spacing / mm, round_up(clear + joint, 10.0))
                )
                rows.add(detail.tie, ds, shape, SPIRALS, 1, [eid])
                continue
            count = column_tie_count(clear, joint, detail, mm, lap)
            rows.add(detail.tie, ds, BarShape(CIRCULAR, (across,)), TIES, count, [eid])
            continue
        count = column_tie_count(clear, joint, detail, mm, lap)
        hoop = _hoop(ctype.b, ctype.h, ctype.cover, ds)
        rows.add(detail.tie, ds, hoop, TIES, count, [eid])
        for legs, length in ((len(along_z) - 2, hoop.dims[1]), (len(along_y) - 2, hoop.dims[0])):
            if legs > 0:
                rows.add(
                    detail.tie, ds, BarShape(CROSSTIE, (length,)), TIE_LEGS, count * legs, [eid]
                )


# ─────────────────────────── footings ───────────────────────────
def _size_name(diameter: float, units: UnitSystem) -> str:
    """The bar's name as the concrete members write it (``φ16``, ``#5``)."""
    if units.name.startswith("US_"):
        return f"#{round(diameter / 25.4 * 8.0)}"
    return f"φ{diameter:.0f}"


def footing_bars(ftype: FootingType, units: UnitSystem) -> list[BarRow]:
    """The bars of a footing type: its marks go on the detail sheet too."""
    rows = _Rows(ftype.mark)
    count = len(ftype.nodes) if ftype.kind == "isolated" else 1
    along_x, along_y = ftype.length, ftype.width
    layers = [(MAT_X, ftype.bar_x, along_x, along_y), (MAT_Y, ftype.bar_y, along_y, along_x)]
    if ftype.top_bar is not None:
        layers.append((TOP_X, ftype.top_bar, along_x, along_y))
        if ftype.kind == "isolated":
            layers.append((TOP_Y, ftype.top_bar, along_y, along_x))
    for use, (diameter, spacing), length, across in layers:
        n = bar_count(across, ftype.cover, spacing)
        shape = BarShape(STRAIGHT, (_down(length - 2.0 * ftype.cover),))
        if n > 0:
            rows.add(_size_name(diameter, units), diameter, shape, use, n * count, range(count))
    return list(rows.rows.values())


# ─────────────────────────── everything ───────────────────────────
BASIS = (
    "Dimensions are out to out and the cut length is along the centre line of the bar, with "
    "the bends and hooks of ACI 318 Tables 25.3.1 and 25.3.2."
)
LEFT_OUT = (
    "Not included: walls, slabs, mats, pile caps and tanks, the cage of the pedestals that are "
    "not columns of the model, the ties inside the footings and the site waste."
)
WITHOUT_BASE = (
    "Some columns have no footing designed: their bars start at the base level, without the "
    "part inside the foundation."
)
UNSPLICED = (
    "Some columns are too short for a lap in the middle half of their clear height (18.7.4.4): "
    "their bars go through without one."
)
TIGHT_LAPS = "Some beam laps do not fit between the 2 h from both column faces (18.6.3.3): use couplers there."
TOO_LONG = "Some bars are longer than the commercial length: they need a coil or a coupler."

#: The notes in the Spanish of the sheets and the report.
NOTES_ES = {
    BASIS: "Las dimensiones son exteriores y el largo de corte es por el eje de la barra, con los "
    "dobleces y ganchos de ACI 318 Tablas 25.3.1 y 25.3.2.",
    LEFT_OUT: "No se incluyen: muros, losas, losas de fundación, cabezales y tanques, la armadura de los "
    "pedestales que no son columnas del modelo, los aros dentro de las zapatas ni el desperdicio de obra.",
    WITHOUT_BASE: "Algunas columnas no tienen zapata diseñada: sus barras empiezan en el nivel de base, "
    "sin la parte dentro de la cimentación.",
    UNSPLICED: "Algunas columnas son muy cortas para un traslape en la mitad central de su altura libre "
    "(18.7.4.4): sus barras pasan sin traslape.",
    TIGHT_LAPS: "Algunos traslapes de viga no caben entre los 2 h de ambas caras de columna (18.6.3.3): "
    "usar ahí conectores mecánicos.",
    TOO_LONG: "Algunas barras son más largas que la varilla comercial: necesitan rollo o conector mecánico.",
}


def stock_length(project: Any) -> float:
    """Length of the commercial bars of ``project``, mm."""
    design = getattr(project, "design", None)
    length = getattr(design, "bar_stock_length", None) if design is not None else None
    units = project.meta.units
    if length is None:
        return US_STOCK if units.name.startswith("US_") else METRIC_STOCK
    return float(length * length_scale(units, UnitSystem.SI_MM_N))


def has_bar_schedule(project: Any) -> bool:
    """Whether there is any designed bar to list."""
    design = getattr(project, "design", None)
    if design is None:
        return False
    if design.footings or design.combined_footings:
        return True
    return bool(project.ndm == 3 and design.concrete is not None and design.concrete.members)


def bar_schedule(
    project: Any, stock: float | None = None, *, drawing: ConcreteDrawing | None = None
) -> BarSchedule:
    """Every bar of the designed beams, columns and footings of ``project``.

    ``stock`` is the length of a commercial bar in mm (:func:`stock_length` by default).
    """
    length = stock if stock is not None else stock_length(project)
    schedule = BarSchedule(stock=length)
    if drawing is None:
        drawing = concrete_drawing(project)
    notes: list[str] = []
    if drawing is not None:
        for run in drawing.beams:
            bars = beam_bars_of(run, drawing, length)
            schedule.rows += bars.rows
            if drawing.special and _tight_laps(run, bars.pieces) and TIGHT_LAPS not in notes:
                notes.append(TIGHT_LAPS)
        for rows in _column_rows(project, drawing, length, notes).values():
            schedule.rows += rows.rows.values()
    for ftype in footing_types(project):
        schedule.rows += footing_bars(ftype, project.meta.units)
    if schedule.rows:
        if any(r.cut_length > length and r.shape.kind != SPIRAL for r in schedule.rows):
            notes.append(TOO_LONG)
        schedule.notes = [BASIS, *notes, LEFT_OUT]
    return schedule


__all__ = [
    "NOTES_ES",
    "USES",
    "BarRow",
    "BarSchedule",
    "BeamBars",
    "Piece",
    "SizeTotal",
    "StirrupLayout",
    "bar_schedule",
    "beam_bars_of",
    "beam_pieces",
    "footing_bars",
    "has_bar_schedule",
    "stirrup_layout",
    "stock_length",
]
