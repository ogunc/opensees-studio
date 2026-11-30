"""The plan of one storey of masonry walls as SVG, for the simplified check's memory.

:func:`storey_plan_svg` draws the walls of a storey seen from above, each as a
band as thick as the wall, coloured by the ratio the simplified check gave it
(green up to 1, red above, grey for a wall that carries no load), with its name
and ratio, the overall dimensions of the plan and the X and Y axes. The drawing
is plain SVG text: the HTML memory embeds it, the Markdown one saves it next to
the file, and the PDF writer (``views.report_pdf``) renders it. No Qt.
"""

from __future__ import annotations

import html
import math
from collections.abc import Sequence

from opensees_studio.core.masonry.walls import MasonryWall

OK_COLOUR = "#2ca02c"
FAIL_COLOUR = "#d62728"
IDLE_COLOUR = "#9a9a9a"
_WIDTH_PX = 640.0
_MARGIN_PX = 60.0


def _g(value: float) -> str:
    return f"{value:.4g}"


def storey_plan_svg(
    walls: Sequence[MasonryWall],
    ratios: dict[int, float],
    *,
    title: str = "",
    length_unit: str = "m",
) -> str:
    """The plan of ``walls`` with each wall's ratio (``ratios[wall.id]``, the larger of X and Y)."""
    if not walls:
        return ""
    xs = [p[0] for w in walls for p in (w.start, w.end)]
    ys = [p[1] for w in walls for p in (w.start, w.end)]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    span = max(x1 - x0, y1 - y0, 1e-9)
    scale = (_WIDTH_PX - 2 * _MARGIN_PX) / span
    width = (x1 - x0) * scale + 2 * _MARGIN_PX
    height = (y1 - y0) * scale + 2 * _MARGIN_PX + (24.0 if title else 0.0)
    top = 24.0 if title else 0.0

    def px(x: float, y: float) -> tuple[float, float]:
        return (_MARGIN_PX + (x - x0) * scale, top + _MARGIN_PX + (y1 - y) * scale)

    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" height="{height:.0f}" '
        f'viewBox="0 0 {width:.1f} {height:.1f}" font-family="sans-serif">',
        f'<rect x="0" y="0" width="{width:.1f}" height="{height:.1f}" fill="white"/>',
    ]
    if title:
        out.append(
            f'<text x="{width / 2:.1f}" y="18" font-size="15" text-anchor="middle" '
            f'font-weight="bold">{html.escape(title)}</text>'
        )
    # Overall dimensions under and left of the plan.
    ax, ay = px(x0, y0)
    bx, _ = px(x1, y0)
    _, cy = px(x0, y1)
    dim_y = ay + 28
    out.append(
        f'<line x1="{ax:.1f}" y1="{dim_y:.1f}" x2="{bx:.1f}" y2="{dim_y:.1f}" '
        'stroke="#555" stroke-width="0.8"/>'
    )
    out.append(
        f'<text x="{(ax + bx) / 2:.1f}" y="{dim_y + 14:.1f}" font-size="11" '
        f'text-anchor="middle" fill="#555">{_g(x1 - x0)} {html.escape(length_unit)}</text>'
    )
    dim_x = ax - 28
    out.append(
        f'<line x1="{dim_x:.1f}" y1="{cy:.1f}" x2="{dim_x:.1f}" y2="{ay:.1f}" '
        'stroke="#555" stroke-width="0.8"/>'
    )
    out.append(
        f'<text x="{dim_x - 6:.1f}" y="{(ay + cy) / 2:.1f}" font-size="11" text-anchor="middle" '
        f'fill="#555" transform="rotate(-90 {dim_x - 6:.1f} {(ay + cy) / 2:.1f})">'
        f"{_g(y1 - y0)} {html.escape(length_unit)}</text>"
    )
    # The axes, at the lower left corner.
    ox, oy = 14.0, height - 14.0
    out.append(
        f'<line x1="{ox}" y1="{oy}" x2="{ox + 30}" y2="{oy}" stroke="#d62728" stroke-width="1.5"/>'
        f'<text x="{ox + 34}" y="{oy + 4}" font-size="11" fill="#d62728">X</text>'
        f'<line x1="{ox}" y1="{oy}" x2="{ox}" y2="{oy - 30}" stroke="#2ca02c" stroke-width="1.5"/>'
        f'<text x="{ox - 4}" y="{oy - 34}" font-size="11" fill="#2ca02c">Y</text>'
    )
    for wall in walls:
        (sx, sy), (ex, ey) = px(*wall.start), px(*wall.end)
        ratio = ratios.get(wall.id)
        if not wall.load_bearing or ratio is None:
            colour = IDLE_COLOUR
        else:
            colour = FAIL_COLOUR if ratio > 1.0 + 1e-9 else OK_COLOUR
        thick = max(wall.thickness * scale, 3.0)
        out.append(
            f'<line x1="{sx:.1f}" y1="{sy:.1f}" x2="{ex:.1f}" y2="{ey:.1f}" stroke="{colour}" '
            f'stroke-width="{thick:.1f}" stroke-linecap="square"/>'
        )
        mx, my = (sx + ex) / 2, (sy + ey) / 2
        angle = math.degrees(math.atan2(ey - sy, ex - sx))
        if angle > 90.0 or angle < -90.0:
            angle += 180.0
        label = wall.name or f"Wall {wall.id}"
        if ratio is not None:
            label += f" ({ratio:.2f})"
        out.append(
            f'<text x="{mx:.1f}" y="{my - thick / 2 - 4:.1f}" font-size="10" text-anchor="middle" '
            f'transform="rotate({angle:.1f} {mx:.1f} {my:.1f})">{html.escape(label)}</text>'
        )
    out.append("</svg>")
    return "".join(out)


__all__ = ["FAIL_COLOUR", "IDLE_COLOUR", "OK_COLOUR", "storey_plan_svg"]
