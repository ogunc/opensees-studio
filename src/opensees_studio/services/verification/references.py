"""Solutions computed without OpenSees, for the cases that have no closed form.

They share nothing with the application's solver: other algorithms, written here
in plain numpy, so an error in ours cannot hide in the reference.
"""

from __future__ import annotations

import math
from itertools import pairwise
from typing import Any

import numpy as np


def navier_plate_coefficient(terms: int = 199) -> float:
    """Centre deflection of a simply supported square plate under q, over q a⁴ / D.

    Navier's double sine series, odd terms up to ``terms``.
    """
    odd = np.arange(1, terms + 1, 2, dtype=float)
    sign = np.where(odd % 4 == 1, 1.0, -1.0)
    m, n = np.meshgrid(odd, odd)
    series = np.outer(sign, sign) / (m * n * (m**2 + n**2) ** 2)
    return float(16 / math.pi**6 * series.sum())


def ground_acceleration() -> tuple[float, Any]:
    """A synthetic record, ``(dt, m/s²)``: five sines under an envelope, 12 s, about 0.3 g."""
    dt = 0.01
    t = np.arange(0.0, 12.0 + dt / 2, dt)
    waves = ((0.9, 0.6), (1.7, 1.0), (2.3, 0.9), (3.1, 0.7), (5.3, 0.4))
    signal = sum(a * np.sin(2 * math.pi * f * t + 1.3 * k) for k, (f, a) in enumerate(waves))
    envelope = np.minimum(t / 2.0, 1.0) * np.minimum((12.0 - t) / 4.0, 1.0)
    return dt, np.round(signal * envelope, 6)


def piecewise_exact(record: Any, dt: float, omega: float, zeta: float) -> tuple[Any, Any]:
    """Relative displacement and velocity of an elastic oscillator at every record point.

    The exact solution between two points of a linearly interpolated ground
    acceleration, through the exponential of the state matrix augmented with the
    load and its slope (Nigam and Jennings 1969 give the same in closed form).
    """
    a = np.zeros((4, 4))
    a[0, 1] = 1.0
    a[1] = (-(omega**2), -2 * zeta * omega, -1.0, 0.0)
    a[2, 3] = 1.0
    step = np.eye(4)
    term = np.eye(4)
    for k in range(1, 30):
        term = term @ (a * dt) / k
        step = step + term
    state = np.zeros(4)
    disp, velocity = [0.0], [0.0]
    for now, after in pairwise(record):
        state[2:] = (now, (after - now) / dt)
        state = step @ state
        disp.append(float(state[0]))
        velocity.append(float(state[1]))
    return np.array(disp), np.array(velocity)


def elastoplastic_history(
    record: Any, dt: float, *, omega: float, zeta: float, yield_accel: float, substeps: int = 200
) -> tuple[Any, Any, float]:
    """An elastic-perfectly plastic oscillator by central differences, per unit mass.

    Returns the relative displacement and the restoring force at every record
    point, and the energy dissipated by yielding. Explicit integration with a
    very small step: no iteration and no tangent, unlike the application's
    Newmark and Newton.
    """
    h = dt / substeps
    k = omega**2
    c = 2 * zeta * omega
    u, before, plastic, dissipated = 0.0, 0.0, 0.0, 0.0
    disp, force = [0.0], [0.0]
    for now, after in pairwise(record):
        f = 0.0
        for j in range(substeps):
            f = k * (u - plastic)
            if abs(f) > yield_accel:
                slip = (abs(f) - yield_accel) / k * math.copysign(1.0, f)
                plastic += slip
                dissipated += yield_accel * abs(slip)
                f = math.copysign(yield_accel, f)
            ground = now + (after - now) * j / substeps
            ahead = (-ground - f + 2 * u / h**2 - before / h**2 + c * before / (2 * h)) / (
                1 / h**2 + c / (2 * h)
            )
            before, u = u, ahead
        disp.append(u)
        trial = k * (u - plastic)
        force.append(math.copysign(min(abs(trial), yield_accel), trial))
    return np.array(disp), np.array(force), dissipated
