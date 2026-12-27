"""The plan of a wall with flanges (T, L, C, I or box) and its biaxial strength.

A pier of shells may turn a corner. Its horizontal cut is a set of lines with a
thickness (:attr:`core.wall_segments.WallCut.traces`): the lines along the wall's
main direction are its **webs**, the others its **flanges**. The shells meet at
their mid-planes, so a web that ends on a flange is taken to the flange's outer
face and the flange starts at the web's face, which gives the true area.

- Effective flange (ACI 318-19 18.10.5.2): from the face of a web, at most half the
  distance to the next web (two webs of one pier share the flange between them) and
  a quarter of the height of the wall above the section.
- Strength with axial force and bending about both axes (22.4): for each direction of
  the neutral axis the strain compatibility and stress block of
  :func:`core.design.aci318.interaction_curve`, with φ of Table 21.2.2 and φPn,max;
  at a factored axial force these give a closed contour of (My, Mz), and the ratio is
  that of the demand to the contour along its own direction.

Coordinates: ``y`` along the webs and ``z`` across, from a point the caller chooses.
``My = ΣF y`` and ``Mz = ΣF z`` with compression positive: a positive one
compresses the side of positive ``y`` or ``z``. No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from opensees_studio.core.design.aci318 import EPS_CU, RcSection, balanced_depth, phi_ceiling

Trace = tuple[float, float, float, float, float]
"""``y1, z1, y2, z2, thickness`` of one straight piece of the cut."""

_ALONG = 0.02
"""Sine of the largest angle between a web and the wall's main direction."""


@dataclass(frozen=True)
class Leg:
    """A straight wall in plan, between its two ends."""

    start: tuple[float, float]
    end: tuple[float, float]
    thickness: float

    @property
    def length(self) -> float:
        return math.dist(self.start, self.end)

    @property
    def direction(self) -> tuple[float, float]:
        size = self.length
        return (self.end[0] - self.start[0]) / size, (self.end[1] - self.start[1]) / size

    def at(self, s: float, offset: float = 0.0) -> tuple[float, float]:
        """The point ``s`` from the start and ``offset`` to the left of the leg."""
        dy, dz = self.direction
        return self.start[0] + s * dy - offset * dz, self.start[1] + s * dz + offset * dy


@dataclass(frozen=True)
class FlangePart:
    """The effective stretch of a flange on one side of a web."""

    leg: Leg
    free_start: bool
    """Whether its start (end) is a free end of the wall."""
    free_end: bool


@dataclass(frozen=True)
class WallShape:
    webs: tuple[Leg, ...]
    """To the outer faces of the flanges they end on, the longest first."""
    flanges: tuple[Leg, ...]
    """Whole, as the shells are."""
    parts: tuple[FlangePart, ...]
    """The effective flanges, from the faces of the webs."""

    @property
    def web(self) -> Leg:
        return self.webs[0]

    @property
    def web_area(self) -> float:
        return sum(leg.length * leg.thickness for leg in self.webs)

    @property
    def flange_area(self) -> float:
        """Of the whole flanges: ``Acv`` for the shear across the webs."""
        return sum(leg.length * leg.thickness for leg in self.flanges)

    def end_flange(self, side: float) -> tuple[float, float]:
        """``(width, thickness)`` of the flange at the end of the web on ``side``.

        The width is the effective flange with the web between; zeros without one.
        """
        end = max(self.web.start, self.web.end) if side > 0 else min(self.web.start, self.web.end)
        found, thickness = 0.0, 0.0
        for part in self.parts:
            near = min((part.leg.start, part.leg.end), key=lambda p: math.dist(p, end))
            reach = self.web.thickness / 2.0 + part.leg.thickness
            if math.dist(near, end) <= 1.05 * reach:
                found += part.leg.length
                thickness = max(thickness, part.leg.thickness)
        return (found + self.web.thickness, thickness) if found else (0.0, 0.0)


def _merged(traces: Sequence[Trace], tol: float) -> list[Leg]:
    """Collinear, touching pieces of one thickness joined into legs."""
    legs = []
    for y1, z1, y2, z2, t in traces:
        ends = sorted(((y1, z1), (y2, z2)), key=lambda p: (round(p[0] / tol), p[1]))
        legs.append(Leg(ends[0], ends[1], t))
    legs.sort(key=lambda leg: (leg.start, leg.end))
    joined = True
    while joined:
        joined = False
        for i, a in enumerate(legs):
            for j, b in enumerate(legs):
                if i == j or math.dist(a.end, b.start) > tol:
                    continue
                (ay, az), (by, bz) = a.direction, b.direction
                if abs(ay * bz - az * by) > 1e-3 or abs(a.thickness - b.thickness) > tol:
                    continue
                legs[i] = Leg(a.start, b.end, a.thickness)
                del legs[j]
                joined = True
                break
            if joined:
                break
    return legs


def _crossing(leg: Leg, other: Leg, tol: float) -> float | None:
    """Where ``other`` meets ``leg``: the distance from the start of ``leg``."""
    (dy, dz), (oy, oz) = leg.direction, other.direction
    det = dy * oz - dz * oy
    if abs(det) < 1e-6:
        return None
    ry, rz = other.start[0] - leg.start[0], other.start[1] - leg.start[1]
    s = (ry * oz - rz * oy) / det
    u = (ry * dz - rz * dy) / det
    inside = -tol <= s <= leg.length + tol and -tol <= u <= other.length + tol
    return s if inside else None


def wall_shape(traces: Sequence[Trace], reach: float) -> WallShape:
    """The webs and flanges of a cut, the flanges effective up to ``reach`` from a web's face."""
    size = max(math.dist(t[:2], t[2:4]) for t in traces)
    tol = 1e-4 * size
    legs = _merged(traces, tol)
    raw_webs = [leg for leg in legs if abs(leg.direction[1]) < _ALONG]
    flanges = [leg for leg in legs if abs(leg.direction[1]) >= _ALONG]
    webs = []
    for web in raw_webs:
        before = after = 0.0
        for flange in flanges:
            s = _crossing(web, flange, tol)
            if s is not None and s <= tol:
                before = max(before, flange.thickness / 2.0)
            if s is not None and s >= web.length - tol:
                after = max(after, flange.thickness / 2.0)
        webs.append(Leg(web.at(-before), web.at(web.length + after), web.thickness))
    parts: list[FlangePart] = []
    for flange in flanges:
        half = flange.thickness / 2.0
        zones = []
        for web in raw_webs:
            s = _crossing(flange, web, tol)
            if s is not None:
                zones.append((s - web.thickness / 2.0, s + web.thickness / 2.0))
        zones.sort()
        if not zones:
            continue  # it only touches other flanges
        for k in range(len(zones) + 1):
            low = zones[k - 1][1] if k > 0 else 0.0
            high = zones[k][0] if k < len(zones) else flange.length
            if high - low <= max(tol, 0.01 * half):
                continue
            if k == 0:
                stretches = [(max(low, high - reach), high)]
            elif k == len(zones):
                stretches = [(low, min(high, low + reach))]
            elif high - low <= 2.0 * reach:
                stretches = [(low, high)]
            else:
                stretches = [(low, low + reach), (high - reach, high)]
            for a, b in stretches:
                parts.append(
                    FlangePart(
                        leg=Leg(flange.at(a), flange.at(b), flange.thickness),
                        free_start=k == 0 and a <= tol,
                        free_end=k == len(zones) and b >= flange.length - tol,
                    )
                )
    webs.sort(key=lambda leg: (-round(leg.length / tol), leg.start))
    return WallShape(webs=tuple(webs), flanges=tuple(flanges), parts=tuple(parts))


def leg_fibres(leg: Leg, strips: int, layers: int) -> np.ndarray:
    """``(y, z, area)`` rows: ``strips`` along the leg by ``layers`` across it."""
    along = (np.arange(strips) + 0.5) / strips * leg.length
    across = ((np.arange(layers) + 0.5) / layers - 0.5) * leg.thickness
    s, o = np.meshgrid(along, across, indexing="ij")
    dy, dz = leg.direction
    y = leg.start[0] + s * dy - o * dz
    z = leg.start[1] + s * dz + o * dy
    area = np.full(s.size, leg.length * leg.thickness / (strips * layers))
    return np.column_stack([y.ravel(), z.ravel(), area])


@dataclass(frozen=True)
class BiaxialStrength:
    """Design strengths of a section for every direction and depth of the neutral axis."""

    axial: np.ndarray
    """φPn, ``(directions, depths)``, rising with the depth."""
    about_y: np.ndarray
    about_z: np.ndarray

    def contour(self, pu: float) -> np.ndarray:
        """The closed line of ``(φMy, φMz)`` at the axial force ``pu``; empty beyond it."""
        points = []
        for p, y, z in zip(self.axial, self.about_y, self.about_z, strict=True):
            if not p[0] <= pu <= p[-1]:
                return np.zeros((0, 2))
            k = min(int(np.searchsorted(p, pu, side="right")), len(p) - 1)
            step = p[k] - p[k - 1]
            t = (pu - p[k - 1]) / step if step > 0.0 else 0.0
            points.append((y[k - 1] + t * (y[k] - y[k - 1]), z[k - 1] + t * (z[k] - z[k - 1])))
        return np.asarray(points)

    def ratio(self, pu: float, my: float, mz: float) -> float:
        """Demand over strength along the demand's own direction; ``inf`` beyond the axial range."""
        contour = self.contour(pu)
        if not len(contour):
            return math.inf
        size = math.hypot(my, mz)
        if size == 0.0:
            return 0.0
        uy, uz = my / size, mz / size
        best = 0.0
        for a, b in zip(contour, np.roll(contour, -1, axis=0), strict=True):
            # a + t (b - a) = r u
            ey, ez = b[0] - a[0], b[1] - a[1]
            det = uz * ey - uy * ez
            if abs(det) < 1e-30:
                continue
            t = (uy * a[1] - uz * a[0]) / det
            if -1e-9 <= t <= 1.0 + 1e-9:
                best = max(best, (a[0] + t * ey) * uy + (a[1] + t * ez) * uz)
        return size / best if best > 0.0 else math.inf


def biaxial_strength(
    section: RcSection, *, directions: int = 48, depths: int = 90
) -> BiaxialStrength:
    """The surface of ``section``, its moments about the origin of its fibres."""
    conc, bars = section.concrete, section.bars
    cap = section.pn_max
    axial, about_y, about_z = [], [], []
    for k in range(directions):
        angle = 2.0 * math.pi * k / directions
        u = np.array([math.cos(angle), math.sin(angle)])
        along_c, along_s = conc[:, :2] @ u, bars[:, :2] @ u
        top = float(along_c.max())
        depth_c, depth_s = top - along_c, top - along_s
        height = float(depth_c.max())
        c = np.append(np.geomspace(1e-4 * height, 50.0 * height, depths), 0.0)[:, None]
        c[-1] = balanced_depth(section, depth_s)
        a = section.beta1 * c
        push = 0.85 * section.fc * conc[:, 2] * (depth_c <= a)
        strain = EPS_CU * (c - depth_s) / c
        stress = np.clip(strain * section.es, -section.fy, section.fy)
        steel = (stress - 0.85 * section.fc * (depth_s <= a)) * bars[:, 2]
        phi = np.array([section.phi(float(e)) for e in -strain.min(axis=1)])
        nominal = push.sum(axis=1) + steel.sum(axis=1)
        phi = np.minimum(phi, phi_ceiling(section, nominal, nominal[-1]))[:-1]
        push, steel = push[:-1], steel[:-1]  # the balanced point only sets the ceiling
        p = phi * nominal[:-1]
        y = phi * (push @ conc[:, 0] + steel @ bars[:, 0])
        z = phi * (push @ conc[:, 1] + steel @ bars[:, 1])
        # Pure tension first; φPn,max cuts the top.
        tension = -0.9 * section.fy * bars[:, 2]
        p = np.concatenate([[tension.sum()], np.minimum(p, cap)])
        y = np.concatenate([[tension @ bars[:, 0]], y])
        z = np.concatenate([[tension @ bars[:, 1]], z])
        order = np.argsort(p, kind="stable")
        axial.append(p[order])
        about_y.append(y[order])
        about_z.append(z[order])
    return BiaxialStrength(np.array(axial), np.array(about_y), np.array(about_z))


__all__ = [
    "BiaxialStrength",
    "FlangePart",
    "Leg",
    "Trace",
    "WallShape",
    "biaxial_strength",
    "leg_fibres",
    "wall_shape",
]
