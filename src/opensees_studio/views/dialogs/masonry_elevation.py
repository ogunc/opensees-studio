"""The elevation of one masonry wall: panels, openings, columns and beams.

:class:`WallElevation` draws a wall as seen from its left side (its start on
the left): the masonry panels in grey, the doors and windows blank with their
names, the confining columns (castillos) in red and the bond beams (dalas) in
blue, each as wide as the wall is thick. A wall whose top slopes is drawn
with that top, and its top beam follows it. The tool tip of a column or a beam
says why the code puts it there (:func:`reason_text`) and the clause.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QBrush, QColor, QMouseEvent, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from opensees_studio.core.masonry import Castillo, ConfinementLayout, Dala, MasonryWall
from opensees_studio.core.masonry import layout as rules
from opensees_studio.core.masonry.geometry import panel_outlines
from opensees_studio.views.i18n import tr

CASTILLO_COLOUR = QColor("#d62728")
DALA_COLOUR = QColor("#1f77b4")
PANEL_COLOUR = QColor("#d9d2c5")
OPENING_COLOUR = QColor("#ffffff")


def reason_text(rule: str) -> str:
    """What a rule key of the layout means, in the interface language."""
    texts = {
        rules.FREE_EDGE: tr("free edge of the wall"),
        rules.WALL_END: tr("end of the wall, in line with another"),
        rules.INTERSECTION: tr("another wall meets it"),
        rules.OPENING: tr("edge of a door or window"),
        rules.CASTILLO_SPACING: tr("maximum spacing of columns"),
        rules.MANUAL: tr("added by hand"),
        rules.FLOOR_LEVEL: tr("floor or roof"),
        rules.DALA_SPACING: tr("maximum spacing of beams up the wall"),
    }
    return texts.get(rule, rule)


def element_tip(item: Castillo | Dala) -> str:
    """The tool tip of a column or a beam: what it is, why, and the clause."""
    why = ", ".join(reason_text(r) for r in item.reasons)
    if isinstance(item, Castillo):
        head = tr("Confining column at {s} along the wall").format(s=f"{item.s:g}")
    else:
        head = tr("Bond beam at elevation {z}").format(z=f"{item.z:g}")
    clauses = "; ".join(item.clauses)
    return f"{head}\n{why}" + (f"\n{tr('Clause')}: {clauses}" if clauses else "")


def _near_outline(shape: QPolygonF, point: QPointF, reach: float) -> bool:
    """True when ``point`` is within ``reach`` pixels of an edge of ``shape``."""
    corners = [shape.at(i) for i in range(shape.count())]
    for a, b in zip(corners, [*corners[1:], corners[0]], strict=True):
        dx, dy = b.x() - a.x(), b.y() - a.y()
        length2 = dx * dx + dy * dy
        t = 0.0 if length2 == 0 else ((point.x() - a.x()) * dx + (point.y() - a.y()) * dy) / length2
        t = min(max(t, 0.0), 1.0)
        ex, ey = a.x() + t * dx - point.x(), a.y() + t * dy - point.y()
        if ex * ex + ey * ey <= reach * reach:
            return True
    return False


class WallElevation(QWidget):
    """A painted elevation of one wall and its confinement."""

    MARGIN = 14.0

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setMinimumSize(320, 160)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._wall: MasonryWall | None = None
        self._layout: ConfinementLayout | None = None
        #: Screen outline of each drawn column and beam, for the tool tips.
        self._hits: list[tuple[QPolygonF, Castillo | Dala]] = []

    def sizeHint(self) -> QSize:
        return QSize(520, 220)

    def set_wall(self, wall: MasonryWall | None, layout: ConfinementLayout | None) -> None:
        self._wall = wall
        self._layout = layout
        self.update()

    def hits(self) -> list[tuple[QPolygonF, Castillo | Dala]]:
        """The outlines the last paint gave each column and beam."""
        return list(self._hits)

    # ── painting ────────────────────────────────────────────────────
    def _scale(self, wall: MasonryWall) -> float:
        width = max(self.width() - 2 * self.MARGIN, 1.0)
        height = max(self.height() - 2 * self.MARGIN, 1.0)
        return min(width / wall.length, height / wall.max_height)

    def _point(self, wall: MasonryWall, s: float, z: float) -> QPointF:
        k = self._scale(wall)
        x0 = (self.width() - k * wall.length) / 2
        y_base = (self.height() + k * wall.max_height) / 2
        return QPointF(x0 + k * s, y_base - k * z)

    def _rect(self, wall: MasonryWall, s0: float, s1: float, z0: float, z1: float) -> QRectF:
        return QRectF(self._point(wall, s0, z1), self._point(wall, s1, z0))

    def _polygon(self, wall: MasonryWall, points: list[tuple[float, float]]) -> QPolygonF:
        return QPolygonF([self._point(wall, s, z) for s, z in points])

    def paintEvent(self, _event: object) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._hits = []
        wall = self._wall
        if wall is None:
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, tr("No wall selected"))
            return
        layout = self._layout
        painter.setPen(QPen(QColor("#8c8273"), 0.8))
        painter.setBrush(QBrush(PANEL_COLOUR))
        for outline in panel_outlines(wall, layout):
            painter.drawPolygon(self._polygon(wall, outline))
        painter.setBrush(QBrush(OPENING_COLOUR))
        painter.setPen(QPen(QColor("#555555"), 1.0, Qt.PenStyle.DashLine))
        for opening in wall.openings:
            rect = self._rect(wall, opening.x, opening.end, opening.sill, opening.top)
            painter.drawRect(rect)
            if opening.name:
                painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, opening.name)
        if layout is None:
            return
        half = wall.thickness / 2
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(DALA_COLOUR))
        t = wall.thickness
        for dala in layout.dalas_of(wall.id):
            h0, h1 = dala.z - wall.base, dala.z_at(dala.s1) - wall.base
            shape = self._polygon(
                wall,
                [
                    (dala.s0, max(h0 - t, 0.0)),
                    (dala.s1, max(h1 - t, 0.0)),
                    (dala.s1, h1),
                    (dala.s0, h0),
                ],
            )
            painter.drawPolygon(shape)
            self._hits.append((shape, dala))
        painter.setBrush(QBrush(CASTILLO_COLOUR))
        for castillo in layout.castillos_of(wall.id):
            s0 = min(max(castillo.s - half, 0.0), wall.length - t)
            s1 = s0 + t
            shape = self._polygon(
                wall, [(s0, 0.0), (s1, 0.0), (s1, wall.height_at(s1)), (s0, wall.height_at(s0))]
            )
            painter.drawPolygon(shape)
            self._hits.append((shape, castillo))

    # ── tool tips ───────────────────────────────────────────────────
    def item_at(self, point: QPointF) -> Castillo | Dala | None:
        """The column or beam drawn under ``point`` (columns first), or None."""
        grown = 3.0
        found: Castillo | Dala | None = None
        for shape, item in self._hits:
            if shape.containsPoint(point, Qt.FillRule.OddEvenFill) or _near_outline(
                shape, point, grown
            ):
                found = item  # later hits (the columns) are on top
        return found

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        item = self.item_at(event.position())
        if item is None:
            QToolTip.hideText()
        else:
            QToolTip.showText(event.globalPosition().toPoint(), element_tip(item), self)
        super().mouseMoveEvent(event)


__all__ = ["WallElevation", "element_tip", "reason_text"]
