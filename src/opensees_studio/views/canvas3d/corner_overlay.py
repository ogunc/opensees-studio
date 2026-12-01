"""Small text pinned to a corner of a viewport: the case or load pattern label and the keys.

The lines are painted by Qt, with the application's own font at its own size, on
a translucent backing, and put on the plotter as a picture measured in device
pixels. So the text is as big as the rest of the interface whatever the zoom, the
model or the display scaling, VTK blends the backing with the scene (a Qt label
over the render window is not blended on Windows), and a screenshot or an
exported video frame carries it.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSettings, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter
from PySide6.QtWidgets import QApplication

from opensees_studio.views.canvas3d.style import RenderStyle, legible

Corner = Literal["top-left", "top-right", "bottom-left"]

#: Where View → Show Case Label is kept (QSettings key): on every start, for every project.
CASE_LABEL_KEY = "showCaseLabel"

#: Logical pixels: from the viewport's edges, and inside the backing.
MARGIN = 10.0
PADDING_X = 8.0
PADDING_Y = 4.0

#: The text may take this share of the viewport's width; longer text is elided.
MAX_WIDTH_FRACTION = 0.4
MIN_WIDTH = 120.0

#: Opacity of the backing (0 to 255): the scene shows through, the text stays readable.
BACKING_ALPHA = 190


@dataclass(frozen=True)
class Run:
    """A piece of a line in one colour; ``None`` is the style's ink."""

    text: str
    color: str | None = None


Line = Sequence[Run]


def case_label_enabled() -> bool:
    """Whether View → Show Case Label is ticked (it is until the user unticks it)."""
    return str(QSettings().value(CASE_LABEL_KEY, "true")).lower() != "false"


def remember_case_label(on: bool) -> None:
    """Keep the choice of View → Show Case Label for the next session."""
    QSettings().setValue(CASE_LABEL_KEY, "true" if on else "false")


def elide_line(line: Line, metrics: QFontMetricsF, width: float) -> list[Run]:
    """``line`` cut to ``width`` logical pixels, ending in an ellipsis when it was longer."""
    total = sum(metrics.horizontalAdvance(run.text) for run in line)
    if total <= width:
        return list(line)
    out: list[Run] = []
    left = width - metrics.horizontalAdvance("…")
    for run in line:
        advance = metrics.horizontalAdvance(run.text)
        if advance <= left:
            out.append(run)
            left -= advance
            continue
        text = run.text
        while text and metrics.horizontalAdvance(text) > left:
            text = text[:-1]
        out.append(Run(text.rstrip() + "…", run.color))
        break
    return out


class CornerOverlay:
    """Lines of text in one corner of ``plotter``'s viewport.

    ``size`` is the picture's size in device pixels, (0, 0) while nothing is shown.
    """

    def __init__(self, plotter: Any, corner: Corner) -> None:
        self._plotter = plotter
        self._corner = corner
        self._actor: Any = None
        self._lines: list[list[Run]] = []
        self._on = True
        self._drawn: tuple[Any, ...] | None = None
        self.size: tuple[int, int] = (0, 0)
        #: The lines as drawn (elided to the viewport).
        self.shown: list[str] = []

    @property
    def lines(self) -> list[str]:
        """The text of every line, before it is elided."""
        return ["".join(run.text for run in line) for line in self._lines]

    @property
    def visible(self) -> bool:
        """True while the overlay is on the plotter."""
        return self._actor is not None

    def set_lines(self, lines: Sequence[Line]) -> None:
        """Replace the text; no lines removes the overlay. :meth:`update` draws it."""
        self._lines = [list(line) for line in lines if line]

    def set_on(self, on: bool) -> None:
        """Hide the overlay without forgetting its text. :meth:`update` draws it."""
        self._on = on

    def update(self, style: RenderStyle, viewport_width: float, dpr: float) -> None:
        """Draw the lines for a viewport ``viewport_width`` logical pixels wide."""
        if not self._lines or not self._on:
            self.remove()
            return
        font = QApplication.font()
        limit = round(max(MIN_WIDTH, viewport_width * MAX_WIDTH_FRACTION))
        key = (
            tuple(tuple(line) for line in self._lines),
            style.label_ink,
            style.label_paper,
            font.toString(),
            limit,
            dpr,
        )
        if key == self._drawn:
            return
        self.remove()
        self._add_actor(self._paint(style, font, limit, dpr), round(MARGIN * dpr))
        self._drawn = key

    def remove(self) -> None:
        """Take the overlay off the plotter."""
        if self._actor is not None:
            self._plotter.renderer.RemoveViewProp(self._actor)
        self._actor = None
        self._drawn = None
        self.size = (0, 0)
        self.shown = []

    # ── drawing ─────────────────────────────────────────────────────
    def _paint(self, style: RenderStyle, font: QFont, limit: float, dpr: float) -> QImage:
        metrics = QFontMetricsF(font)
        room = limit - 2.0 * PADDING_X
        lines = [elide_line(line, metrics, room) for line in self._lines]
        self.shown = ["".join(run.text for run in line) for line in lines]
        widths = [sum(metrics.horizontalAdvance(run.text) for run in line) for line in lines]
        width = math.ceil((max(widths) + 2.0 * PADDING_X) * dpr)
        height = math.ceil((metrics.height() * len(lines) + 2.0 * PADDING_Y) * dpr)
        image = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
        image.setDevicePixelRatio(dpr)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        paper = QColor(style.label_paper)
        paper.setAlpha(BACKING_ALPHA)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(paper)
        painter.drawRoundedRect(QRectF(0.0, 0.0, width / dpr, height / dpr), 4.0, 4.0)
        painter.setFont(font)
        for row, (line, line_width) in enumerate(zip(lines, widths, strict=True)):
            right = self._corner == "top-right"
            x = width / dpr - PADDING_X - line_width if right else PADDING_X
            baseline = PADDING_Y + row * metrics.height() + metrics.ascent()
            for run in line:
                ink = run.color or style.label_ink
                painter.setPen(QColor(legible(ink, style.label_paper, 4.5)))
                painter.drawText(QPointF(x, baseline), run.text)
                x += metrics.horizontalAdvance(run.text)
        painter.end()
        return image.convertToFormat(QImage.Format.Format_RGBA8888)

    def _add_actor(self, image: QImage, margin: int) -> None:
        # vtkmodules, not the ``vtk`` shim: the frozen bundle leaves the shim out.
        from vtkmodules.util.numpy_support import numpy_to_vtk
        from vtkmodules.vtkCommonCore import vtkFloatArray, vtkPoints
        from vtkmodules.vtkCommonDataModel import vtkCellArray, vtkImageData, vtkPolyData
        from vtkmodules.vtkRenderingCore import (
            vtkPolyDataMapper2D,
            vtkTexture,
            vtkTexturedActor2D,
        )

        width, height = image.width(), image.height()
        raw = np.frombuffer(image.constBits(), dtype=np.uint8)
        pixels = raw.reshape(height, image.bytesPerLine())[:, : 4 * width]
        pixels = pixels.reshape(height, width, 4)[::-1].copy()  # VTK counts rows upwards
        data = vtkImageData()
        data.SetDimensions(width, height, 1)
        data.GetPointData().SetScalars(numpy_to_vtk(pixels.reshape(-1, 4), deep=True))
        texture = vtkTexture()
        texture.SetInputData(data)
        texture.SetInterpolate(False)  # one texel per device pixel
        texture.SetColorModeToDirectScalars()

        right = self._corner == "top-right"
        top = self._corner != "bottom-left"
        x0 = float(-margin - width if right else margin)
        y0 = float(-margin - height if top else margin)
        points = vtkPoints()
        coords = vtkFloatArray()
        coords.SetNumberOfComponents(2)
        quad = vtkCellArray()
        quad.InsertNextCell(4)
        for k, (u, v) in enumerate(((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))):
            points.InsertNextPoint(x0 + u * width, y0 + v * height, 0.0)
            coords.InsertNextTuple2(u, v)
            quad.InsertCellPoint(k)
        poly = vtkPolyData()
        poly.SetPoints(points)
        poly.SetPolys(quad)
        poly.GetPointData().SetTCoords(coords)
        mapper = vtkPolyDataMapper2D()
        mapper.SetInputData(poly)
        actor = vtkTexturedActor2D()
        actor.SetMapper(mapper)
        actor.SetTexture(texture)
        # The corner is a fraction of the viewport, so a resize moves the picture
        # along with it; the points above are device pixels from that corner.
        position = actor.GetPositionCoordinate()
        position.SetCoordinateSystemToNormalizedViewport()
        position.SetValue(1.0 if right else 0.0, 1.0 if top else 0.0, 0.0)
        actor.SetPickable(False)
        actor.GetProperty().SetDisplayLocationToForeground()
        self._plotter.renderer.AddViewProp(actor)
        self._actor = actor
        self.size = (width, height)
