"""Nonlinear dynamic analysis: yielding, friction and large displacements in time."""

from __future__ import annotations

import math

import numpy as np

from opensees_studio.services.verification.base import Case, Check, run_case, spring_mass
from opensees_studio.services.verification.references import (
    elastoplastic_history,
    ground_acceleration,
)
from opensees_studio.services.verification.sources import (
    BIGGS,
    THOMSON,
    TSE,
    Citation,
)


def _elastoplastic_step() -> list[Check]:
    from opensees_studio.core import (
        ConstantTimeSeries,
        ElasticPP,
        NodalLoad,
        PlainLoadPattern,
        TransientCase,
    )

    m, period = 10e3, 0.5
    k = m * (2 * math.pi / period) ** 2
    F, ratio = 40e3, 0.75  # the load is 75 % of the yield force
    fy = F / ratio
    project = spring_mass([ElasticPP(id=1, name="EPP", E=k, epsy_pos=fy / k)], mass=m)
    project.time_series.append(ConstantTimeSeries(id=1, name="Step"))
    push = NodalLoad(node_id=2, forces=(F, 0.0, 0.0, 0.0, 0.0, 0.0))
    project.load_patterns.append(
        PlainLoadPattern(id=1, name="Step", time_series_id=1, nodal_loads=[push])
    )
    dt = period / 1000
    case = TransientCase(
        id=1, name="Step", pattern_ids=[1], dt=dt, n_steps=4000, tolerance=1e-12, max_iter=50
    )
    project.analyses.append(case)
    u = run_case(project, case).node_disp_history(2)[:, 0]
    # The first peak: undamped, the later ones are equal to it but for round-off.
    top = int(np.argmax(np.diff(u) < 0.0))
    uy = fy / k
    ductility = 1 / (2 * (1 - ratio))
    # From the peak it unloads elastically and swings about um - (fy - F) / k.
    low = ductility * uy - 2 * (fy - F) / k
    return [
        Check("Ductility, 1 / (2 (1 - F/Fy))", "-", float(u[top]) / uy, ductility, 1e-3),
        Check("Lowest point of the later swing", "m", float(np.min(u[top:])), low, 1e-3),
    ]


def _friction_decay() -> list[Check]:
    from opensees_studio.core import (
        ConstantTimeSeries,
        ElasticPP,
        ElasticUniaxial,
        NodalLoad,
        PlainLoadPattern,
        StaticCase,
        TransientCase,
    )

    m, period = 10e3, 1.0
    k = m * (2 * math.pi / period) ** 2
    friction, start = 2e3, 0.1
    stick = 1000 * k
    project = spring_mass(
        [
            ElasticUniaxial(id=1, name="Spring", E=k),
            ElasticPP(id=2, name="Friction", E=stick, epsy_pos=friction / stick),
        ],
        mass=m,
    )
    project.time_series.append(ConstantTimeSeries(id=1, name="Hold"))
    pull = NodalLoad(node_id=2, forces=(k * start + friction, 0.0, 0.0, 0.0, 0.0, 0.0))
    project.load_patterns.append(
        PlainLoadPattern(id=1, name="Pull", time_series_id=1, nodal_loads=[pull])
    )
    steps = 4000
    release = TransientCase(
        id=2,
        name="Release",
        dt=period / steps,
        n_steps=3 * steps + steps // 4,
        tolerance=1e-12,
        max_iter=50,
        preload_case_ids=[1],
        remove_patterns=[1],
    )
    hold = StaticCase(
        id=1, name="Pull", pattern_ids=[1], algorithm="Newton", tolerance=1e-10, max_iter=50
    )
    project.analyses += [hold, release]
    u = run_case(project, release).node_disp_history(2)[:, 0]
    drop = 4 * friction / k
    peaks = [float(np.max(u[n * steps - steps // 4 : n * steps + steps // 4])) for n in (1, 2, 3)]
    return [
        Check(f"Peak of cycle {n}, u0 - {4 * n} Ff / k", "m", peak, start - n * drop, 2e-3)
        for n, peak in enumerate(peaks, start=1)
    ]


def _pendulum() -> list[Check]:
    from opensees_studio.core import (
        ConstantTimeSeries,
        CorotTrussElement,
        ElasticUniaxial,
        NodalLoad,
        Node,
        PlainLoadPattern,
        Project,
        TransientCase,
    )

    length, m, g = 1.0, 100.0, 9.80665
    # Released from the horizontal: T = 4 √(L/g) K(sin 45°), K by the arithmetic-geometric mean.
    a, b = 1.0, math.cos(math.pi / 4)
    for _ in range(20):
        a, b = (a + b) / 2, math.sqrt(a * b)
    period = 4 * math.sqrt(length / g) * math.pi / (2 * a)
    project = Project(
        ndm=2,
        ndf=2,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=(True, False, True, False, False, False)),
            Node(id=2, coords=(length, 0.0, 0.0), mass=(m, 0.0, m, 0.0, 0.0, 0.0)),
        ],
        materials=[ElasticUniaxial(id=1, name="Rod", E=2e7)],
        elements=[CorotTrussElement(id=1, nodes=(1, 2), area=1.0, material_id=1)],
        time_series=[ConstantTimeSeries(id=1, name="Gravity")],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                name="Weight",
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=2, forces=(0.0, 0.0, -m * g, 0.0, 0.0, 0.0))],
            )
        ],
    )
    steps = 4000
    case = TransientCase(
        id=1,
        name="Swing",
        pattern_ids=[1],
        dt=period / steps,
        n_steps=steps,
        tolerance=1e-10,
        max_iter=50,
    )
    project.analyses.append(case)
    r = run_case(project, case)
    u = r.node_disp_history(2)
    # Through the vertical at T/4 and 3T/4: the time between them is half a period.
    x = length + u[:, 0]
    crossings = np.nonzero(np.diff(np.sign(x)))[0]
    times = [case.dt * (i + 1 + x[i] / (x[i] - x[i + 1])) for i in crossings]
    speed = float(np.max(np.hypot(*r.node_vel_history(2)[:, :2].T)))
    return [
        Check("Period, 4 √(L/g) K(sin 45°)", "s", 2 * (times[1] - times[0]), period, 1e-3),
        Check("Speed at the lowest point, √(2 g L)", "m/s", speed, math.sqrt(2 * g * length), 1e-3),
        Check("Lowest point", "m", float(-np.min(u[:, 1])), length, 1e-3),
    ]


def _elastoplastic_ground_motion() -> list[Check]:
    from opensees_studio.core import (
        ElasticPP,
        PathTimeSeries,
        TransientCase,
        UniformExcitationPattern,
    )

    m, period, zeta, yield_accel = 10e3, 0.5, 0.05, 1.5
    omega = 2 * math.pi / period
    record_dt, record = ground_acceleration()
    spring = ElasticPP(id=1, name="EPP", E=m * omega**2, epsy_pos=yield_accel / omega**2)
    project = spring_mass([spring], mass=m)
    project.time_series.append(
        PathTimeSeries(id=1, name="ag", dt=record_dt, values=[float(a) for a in record])
    )
    project.load_patterns.append(
        UniformExcitationPattern(id=1, name="Quake", direction=1, accel_series_id=1)
    )
    case = TransientCase(
        id=1,
        name="Quake",
        pattern_ids=[1],
        dt=record_dt / 10,
        n_steps=10 * (len(record) - 1),
        tolerance=1e-12,
        max_iter=50,
        rayleigh_alpha_m=2 * zeta * omega,
        energy_balance=True,
    )
    project.analyses.append(case)
    r = run_case(project, case)
    ours = r.node_disp_history(2)[:, 0]
    disp, force, dissipated = elastoplastic_history(
        record, record_dt, omega=omega, zeta=zeta, yield_accel=yield_accel
    )
    energy = r.energy()
    # Deformation energy at the end: what yielding dissipated plus what the spring still stores.
    stored = force[-1] ** 2 / (2 * omega**2)
    uy = yield_accel / omega**2
    return [
        Check(
            "Ductility demand",
            "-",
            float(np.max(np.abs(ours))) / uy,
            float(np.max(np.abs(disp))) / uy,
            5e-3,
        ),
        Check("Displacement at the end of the record", "m", float(ours[-1]), float(disp[-1]), 1e-2),
        Check(
            "Hysteretic and strain energy",
            "J",
            float(energy.deformation[-1]),
            m * (dissipated + stored),
            5e-3,
        ),
        Check(
            "Energy balance: largest error over the input energy",
            "-",
            float(np.max(np.abs(energy.error)) / np.max(np.abs(energy.input))),
            0.0,
            1e-3,
        ),
    ]


CASES: list[Case] = [
    Case(
        "V-34",
        "Elastoplastic oscillator under a sudden load",
        "Nonlinear dynamics, material",
        "Energy balance (Biggs 1964): ductility μ = 1 / (2 (1 - F/Fy)); after the peak it swings "
        "elastically down to um - 2 (Fy - F)/k.",
        "T = 0.5 s, elastic-perfectly plastic spring, F = 0.75 Fy applied at t = 0 and held, "
        "undamped, Δt = T/1000.",
        _elastoplastic_step,
        source=(
            Citation(
                BIGGS,
                item="article 2.7",
                page="69",
                checked="ANSYS Verification Manual VM80, which cites it for the same kind of problem",
            ),
        ),
        read="case *Step*: history of the displacement Ux of joint N2; ductility is its peak over Fy/k",
    ),
    Case(
        "V-35",
        "Free vibration with Coulomb friction",
        "Nonlinear dynamics, friction",
        "Each cycle takes 4 Ff/k off the amplitude: a straight line, not an exponential.",
        "T = 1 s, a spring in parallel with a rigid-plastic friction bar of 2 kN (1000 times as "
        "stiff as the spring), pulled 100 mm and released.",
        _friction_decay,
        source=(
            Citation(
                TSE,
                item="case 1",
                page="175",
                checked="ANSYS Verification Manual VM73, which cites it for the same kind of problem",
            ),
        ),
        read="case *Release*: history of the displacement Ux of joint N2",
    ),
    Case(
        "V-36",
        "Pendulum released from the horizontal",
        "Nonlinear dynamics, geometry",
        "T = 4 √(L/g) K(sin θ0/2), 18 % longer than the small-swing period; v = √(2gL) at the bottom.",
        "A 100 kg mass on a corotational bar of 1 m, released at θ0 = 90° under gravity, "
        "Δt = T/4000.",
        _pendulum,
        source=(
            Citation(
                THOMSON,
                item="example 5.4-1",
                page="138",
                checked="ANSYS Verification Manual VM91, which cites it for the same kind of problem",
            ),
        ),
        read="case *Swing*: histories of the displacement and velocity of joint N2 (Check Model reports one free motion: it is the swing itself)",
    ),
    Case(
        "V-37",
        "Elastoplastic oscillator under a ground motion",
        "Nonlinear dynamics, material",
        "Central differences with a step 200 times smaller than the record's, computed without "
        "OpenSees; and the energy balance of the run closes.",
        "The V-33 oscillator and record with a yield strength of 1.5 m/s² times the mass, elastic-perfectly "
        "plastic.",
        _elastoplastic_ground_motion,
        source=(),
        read="case *Quake*: history of the displacement Ux of joint N2, and the energy balance",
    ),
]
