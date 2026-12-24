"""Linear dynamic analysis: modes, time histories and response spectra."""

from __future__ import annotations

import math
from typing import Any, Literal

import numpy as np

from opensees_studio.services.verification.base import (
    Case,
    Check,
    E,
    frame_2d,
    run_case,
    spring_mass,
)
from opensees_studio.services.verification.references import ground_acceleration, piecewise_exact
from opensees_studio.services.verification.sources import (
    NIGAM_JENNINGS,
    THOMSON,
    WILSON_CQC,
    Citation,
)


def sdof_project() -> tuple[Any, float, float]:
    """A massless cantilever column with a lumped mass on top: k = 3EI/L³."""
    L, A, I, m = 3.0, 0.01, 8e-5, 5000.0  # noqa: E741
    project = frame_2d(
        [(0.0, 0.0), (0.0, L)],
        restraints={1: (True, True, True)},
        area=A,
        inertia=I,
        masses={2: m},
    )
    # Only the lateral mass: the axial mode would otherwise be mode 1's neighbour.
    project.nodes[1].mass = (m, 0.0, 0.0, 0.0, 0.0, 0.0)
    return project, m, 3 * E * I / L**3


def _sdof_period() -> list[Check]:
    from opensees_studio.core import ModalCase

    project, m, k = sdof_project()
    case = ModalCase(id=1, name="Modal", n_modes=1)
    project.analyses.append(case)
    r = run_case(project, case)
    return [Check("Period", "s", float(r.periods[0]), 2 * math.pi * math.sqrt(m / k), 1e-9)]


def _cantilever_modes() -> list[Check]:
    from opensees_studio.core import ModalCase

    L, b, h, rho, n = 4.0, 0.1, 0.2, 7850.0, 20
    A, I = b * h, b * h**3 / 12  # noqa: E741
    project = frame_2d(
        [(L * k / n, 0.0) for k in range(n + 1)],
        restraints={1: (True, True, True)},
        area=A,
        inertia=I,
        rho=rho * A,
    )
    case = ModalCase(id=1, name="Modal", n_modes=2)
    project.analyses.append(case)
    r = run_case(project, case)
    beta = (1.875104068711961, 4.694091132974175)
    exact = [(bl**2 / (2 * math.pi * L**2)) * math.sqrt(E * I / (rho * A)) for bl in beta]
    return [
        Check("Frequency, mode 1", "Hz", float(r.frequencies[0]), exact[0], 1e-4),
        Check("Frequency, mode 2", "Hz", float(r.frequencies[1]), exact[1], 1e-4),
    ]


def _step_load() -> list[Check]:
    from opensees_studio.core import ConstantTimeSeries, NodalLoad, PlainLoadPattern, TransientCase

    project, m, k = sdof_project()
    F = 10e3
    period = 2 * math.pi * math.sqrt(m / k)
    dt = period / 400
    project.time_series.append(ConstantTimeSeries(id=1, name="Step"))
    project.load_patterns.append(
        PlainLoadPattern(
            id=1,
            name="Step",
            time_series_id=1,
            nodal_loads=[NodalLoad(node_id=2, forces=(F, 0.0, 0.0, 0.0, 0.0, 0.0))],
        )
    )
    case = TransientCase(id=1, name="Step", pattern_ids=[1], dt=dt, n_steps=600, algorithm="Linear")
    project.analyses.append(case)
    r = run_case(project, case)
    history = r.node_disp_history(2)[:, 0]
    return [
        Check("Peak displacement (2 F / k)", "m", float(np.max(history)), 2 * F / k, 1e-3),
        Check("Static offset (mean of one cycle)", "m", float(np.mean(history[:400])), F / k, 1e-2),
    ]


def _spectrum_sdof() -> list[Check]:
    from opensees_studio.core import ModalCase, ResponseSpectrum, ResponseSpectrumCase

    project, m, k = sdof_project()
    sa = 3.0
    project.spectra.append(
        ResponseSpectrum(id=1, name="Flat", periods=[0.01, 10.0], accelerations=[sa, sa])
    )
    project.analyses.append(ModalCase(id=1, name="Modal", n_modes=1))
    case = ResponseSpectrumCase(id=2, name="RSX", modal_case_id=1, spectrum_id=1, direction=1)
    project.analyses.append(case)
    r = run_case(project, case)
    omega2 = k / m
    return [
        Check("Peak displacement (Sa / ω²)", "m", float(r.combined_disp[2][0]), sa / omega2, 1e-9),
        Check("Base shear (m Sa)", "N", float(abs(r.node_reaction[1][0])), m * sa, 1e-9),
    ]


def _damped_free_vibration() -> list[Check]:
    from opensees_studio.core import (
        ConstantTimeSeries,
        NodalLoad,
        PlainLoadPattern,
        StaticCase,
        TransientCase,
    )

    project, m, k = sdof_project()
    F, zeta = 10e3, 0.05
    omega = math.sqrt(k / m)
    damped = 2 * math.pi / (omega * math.sqrt(1 - zeta**2))
    per_cycle = 400
    project.time_series.append(ConstantTimeSeries(id=1, name="Hold"))
    pull = NodalLoad(node_id=2, forces=(F, 0.0, 0.0, 0.0, 0.0, 0.0))
    project.load_patterns.append(
        PlainLoadPattern(id=1, name="Pull", time_series_id=1, nodal_loads=[pull])
    )
    case = TransientCase(
        id=2,
        name="Free vibration",
        dt=damped / per_cycle,
        n_steps=5 * per_cycle,
        algorithm="Linear",
        preload_case_ids=[1],
        remove_patterns=[1],
        rayleigh_beta_k=2 * zeta / omega,
    )
    project.analyses += [StaticCase(id=1, name="Pull", pattern_ids=[1]), case]
    history = run_case(project, case).node_disp_history(2)[:, 0]
    # The history starts at the first step, not at t = 0.
    first, fifth = history[per_cycle - 1], history[5 * per_cycle - 1]
    decrement = 2 * math.pi * zeta / math.sqrt(1 - zeta**2)
    return [
        Check("Peak after one cycle, u0 e^(-δ)", "m", first, F / k * math.exp(-decrement), 1e-3),
        Check(
            "Logarithmic decrement over cycles 1 to 5",
            "-",
            math.log(first / fifth) / 4,
            decrement,
            1e-3,
        ),
    ]


def _harmonic_load() -> list[Check]:
    from opensees_studio.core import NodalLoad, PlainLoadPattern, TransientCase, TrigTimeSeries

    zeta, F = 0.05, 10e3
    checks = []
    for ratio, label in ((0.5, "half the natural frequency"), (1.0, "resonance"), (2.0, "twice")):
        project, m, k = sdof_project()
        omega = math.sqrt(k / m)
        period = 2 * math.pi / (ratio * omega)
        steps, cycles = 400, int(40 * max(ratio, 1.0))
        project.time_series.append(
            TrigTimeSeries(id=1, name="Sine", t_end=2 * cycles * period, period=period)
        )
        shake = NodalLoad(node_id=2, forces=(F, 0.0, 0.0, 0.0, 0.0, 0.0))
        project.load_patterns.append(
            PlainLoadPattern(id=1, name="Shake", time_series_id=1, nodal_loads=[shake])
        )
        case = TransientCase(
            id=1,
            name="Harmonic",
            pattern_ids=[1],
            dt=period / steps,
            n_steps=cycles * steps,
            algorithm="Linear",
            rayleigh_alpha_m=2 * zeta * omega,
        )
        project.analyses.append(case)
        last = run_case(project, case).node_disp_history(2)[-steps:, 0]
        amplitude = F / k / math.hypot(1 - ratio**2, 2 * zeta * ratio)
        checks.append(
            Check(f"Steady amplitude at {label}", "m", float(np.max(np.abs(last))), amplitude, 2e-3)
        )
    return checks


def shear_chain() -> tuple[Any, float, float]:
    """Two equal masses on two equal springs: the two-storey shear building."""
    from opensees_studio.core import ElasticUniaxial

    m, k = 20e3, 8e6
    return spring_mass([ElasticUniaxial(id=1, name="k", E=k)], mass=m, nodes=3), m, k


def _two_storey_spectrum() -> list[Check]:
    from opensees_studio.core import ModalCase, ResponseSpectrum, ResponseSpectrumCase

    zeta, sa = 0.05, 3.0
    project, m, k = shear_chain()
    project.spectra.append(
        ResponseSpectrum(id=1, name="Flat", periods=[0.01, 10.0], accelerations=[sa, sa])
    )
    modal = ModalCase(id=1, name="Modal", n_modes=2)
    names: tuple[Literal["SRSS", "CQC"], ...] = ("SRSS", "CQC")
    rules = [
        ResponseSpectrumCase(
            id=2 + i,
            name=rule,
            modal_case_id=1,
            spectrum_id=1,
            direction=1,
            combination=rule,
            damping_ratio=zeta,
        )
        for i, rule in enumerate(names)
    ]
    project.analyses += [modal, *rules]
    modes = run_case(project, modal)
    root = math.sqrt(5.0)
    omegas = [math.sqrt(k / m * (3 - root) / 2), math.sqrt(k / m * (3 + root) / 2)]
    # Shapes (1, φ) with φ = (1 ± √5)/2: modal masses m (1 + φ)² / (1 + φ²).
    masses = [m * (1 + p) ** 2 / (1 + p**2) for p in ((1 + root) / 2, (1 - root) / 2)]
    shears = [mass * sa for mass in masses]
    r = omegas[0] / omegas[1]
    rho = 8 * zeta**2 * (1 + r) * r**1.5 / ((1 - r**2) ** 2 + 4 * zeta**2 * r * (1 + r) ** 2)
    # Both modes push the base the same way, so the CQC cross term adds.
    cqc = math.sqrt(shears[0] ** 2 + shears[1] ** 2 + 2 * rho * shears[0] * shears[1])
    base = [float(abs(run_case(project, rule).node_reaction[1][0])) for rule in rules]
    return [
        Check("Period, mode 1", "s", float(modes.periods[0]), 2 * math.pi / omegas[0], 1e-9),
        Check("Period, mode 2", "s", float(modes.periods[1]), 2 * math.pi / omegas[1], 1e-9),
        Check("Base shear, SRSS", "N", base[0], math.hypot(*shears), 1e-9),
        Check("Base shear, CQC", "N", base[1], cqc, 1e-9),
    ]


def torsion_floor() -> tuple[Any, dict[str, float]]:
    """A rigid 8 x 6 m floor on four equal corner columns, and its closed-form constants."""
    from opensees_studio.core import (
        ElasticBeamColumn,
        ElasticSection,
        Node,
        Project,
        ProjectMeta,
        ResponseSpectrum,
        RigidDiaphragm,
        Storey,
        UnitSystem,
    )

    a, b, h, m, sa = 4.0, 3.0, 3.0, 40e3, 3.0
    e_mod, inertia, g_mod, j = 25e9, 6.75e-4, 10e9, 1.1e-3
    corners = [(-a, -b), (a, -b), (a, b), (-a, b)]
    nodes = [
        Node(id=i, coords=(x, y, 0.0), restraint=(True,) * 6)
        for i, (x, y) in enumerate(corners, start=1)
    ]
    nodes += [Node(id=i, coords=(x, y, h)) for i, (x, y) in enumerate(corners, start=5)]
    # Its own rotational mass: the floor is a slab of uniform weight.
    spin = m * ((2 * a) ** 2 + (2 * b) ** 2) / 12
    nodes.append(Node(id=9, coords=(0.0, 0.0, h), mass=(m, m, 0.0, 0.0, 0.0, spin)))
    project = Project(
        meta=ProjectMeta(name="torsion floor", units=UnitSystem.SI_M_N),
        nodes=nodes,
        elements=[ElasticBeamColumn(id=i, nodes=(i, i + 4), section_id=1) for i in range(1, 5)],
        sections=[
            ElasticSection(id=1, name="col", E=e_mod, A=0.09, Iz=inertia, Iy=inertia, G=g_mod, J=j)
        ],
        storeys=[Storey(id=1, name="Floor", elevation=h)],
        diaphragms=[RigidDiaphragm(id=1, retained_node=9, constrained_nodes=(5, 6, 7, 8))],
        spectra=[ResponseSpectrum(id=1, name="Flat", periods=[0.01, 10.0], accelerations=[sa, sa])],
    )
    # The slab holds the joints in its plane only: each column is a cantilever.
    k = 3 * e_mod * inertia / h**3
    twist = 4 * k * (a**2 + b**2) + 4 * g_mod * j / h
    return project, {"a": a, "b": b, "k": k, "twist": twist, "V": m * sa}


def _torsion_and_directions() -> list[Check]:
    from opensees_studio.core import ModalCase, ResponseSpectrumCase, SpectrumDirection
    from opensees_studio.services.reaction_totals import spectrum_totals

    ratio = 0.05
    project, c = torsion_floor()
    project.analyses.append(ModalCase(id=1, name="Modal", n_modes=3))
    common: dict[str, Any] = dict(modal_case_id=1, spectrum_id=1, direction=1)
    both = [SpectrumDirection(direction=2, spectrum_id=1)]
    cases = [
        ResponseSpectrumCase(id=2, name="X", accidental_eccentricity=ratio, **common),
        ResponseSpectrumCase(
            id=3, name="XY SRSS", accidental_eccentricity=ratio, other_directions=both, **common
        ),
        ResponseSpectrumCase(
            id=4,
            name="XY 100+30",
            accidental_eccentricity=ratio,
            other_directions=both,
            directional_combination="ABS",
            **common,
        ),
    ]
    project.analyses += cases
    one, srss, share = (run_case(project, case) for case in cases)
    # Torque of each direction, and the X shear of a corner column under it.
    torque_x, torque_y = c["V"] * ratio * 2 * c["b"], c["V"] * ratio * 2 * c["a"]
    per_torque = c["k"] * c["b"] / c["twist"]
    along = c["V"] / 4 + torque_x * per_torque
    across = torque_y * per_torque
    totals = spectrum_totals(project, one)
    assert totals is not None
    return [
        Check("Accidental torque, spectrum in X", "N·m", float(totals[5]), torque_x, 1e-9),
        Check("Corner column shear, X", "N", float(one.node_reaction[1][0]), along, 1e-6),
        Check(
            "Corner column shear, X and Y by SRSS",
            "N",
            float(srss.node_reaction[1][0]),
            math.hypot(along, across),
            1e-6,
        ),
        Check(
            "Corner column shear, 100 % + 30 %",
            "N",
            float(share.node_reaction[1][0]),
            max(along + 0.3 * across, across + 0.3 * along),
            1e-6,
        ),
    ]


def _elastic_ground_motion() -> list[Check]:
    from opensees_studio.core import (
        ElasticUniaxial,
        PathTimeSeries,
        TransientCase,
        UniformExcitationPattern,
    )

    m, period, zeta = 10e3, 0.5, 0.05
    omega = 2 * math.pi / period
    record_dt, record = ground_acceleration()
    project = spring_mass([ElasticUniaxial(id=1, name="k", E=m * omega**2)], mass=m)
    project.time_series.append(
        PathTimeSeries(id=1, name="ag", dt=record_dt, values=[float(a) for a in record])
    )
    project.load_patterns.append(
        UniformExcitationPattern(id=1, name="Quake", direction=1, accel_series_id=1)
    )
    dt = record_dt / 10
    case = TransientCase(
        id=1,
        name="Quake",
        pattern_ids=[1],
        dt=dt,
        n_steps=10 * (len(record) - 1),
        algorithm="Linear",
        rayleigh_alpha_m=2 * zeta * omega,
    )
    project.analyses.append(case)
    r = run_case(project, case)
    disp, velocity = piecewise_exact(record, record_dt, omega, zeta)
    ours = r.node_disp_history(2)[:, 0]
    return [
        Check(
            "Peak relative displacement",
            "m",
            float(np.max(np.abs(ours))),
            float(np.max(np.abs(disp))),
            2e-3,
        ),
        Check(
            "Peak relative velocity",
            "m/s",
            float(np.max(np.abs(r.node_vel_history(2)[:, 0]))),
            float(np.max(np.abs(velocity))),
            2e-3,
        ),
        Check("Displacement at the end of the record", "m", float(ours[-1]), float(disp[-1]), 1e-2),
    ]


CASES: list[Case] = [
    Case(
        "V-10",
        "SDOF period",
        "Dynamics, modal",
        "T = 2π √(m/k), k = 3EI/L³.",
        "Massless 2D cantilever column, L = 3 m, with m = 5 t lumped at the top (lateral).",
        _sdof_period,
        source=(
            Citation(
                THOMSON,
                item="example 1.2-2",
                page="6",
                checked="ANSYS Verification Manual VM45, which cites it for the same kind of problem",
            ),
        ),
        read="case *Modal*: period of mode 1",
    ),
    Case(
        "V-11",
        "Cantilever natural frequencies",
        "Dynamics, modal",
        "f = (βL)²/(2πL²) √(EI/ρA), βL = 1.8751, 4.6941.",
        "2D steel cantilever 0.1 × 0.2 m, L = 4 m in 20 members, consistent mass.",
        _cantilever_modes,
        source=(),
        read="case *Modal*: frequencies of modes 1 and 2",
    ),
    Case(
        "V-12",
        "SDOF under a step load",
        "Dynamics, time history",
        "Undamped step response: u(t) = F/k (1 - cos ωt), peak 2F/k.",
        "The V-10 oscillator, F = 10 kN applied at t = 0, Newmark average acceleration, "
        "Δt = T/400.",
        _step_load,
        source=(
            Citation(
                THOMSON,
                item="article 4.3",
                page="102",
                checked="ANSYS Verification Manual VM75, which cites it for the same kind of problem",
            ),
        ),
        read="case *Step*: history of the displacement Ux of joint N2",
    ),
    Case(
        "V-13",
        "Response spectrum of an SDOF",
        "Dynamics, response spectrum",
        "u = Sa/ω², V = m·Sa.",
        "The V-10 oscillator under a flat spectrum Sa = 3 m/s² in X.",
        _spectrum_sdof,
        source=(),
        read="case *RSX*: displacement Ux of joint N2, reaction Fx of joint N1",
    ),
    Case(
        "V-30",
        "Damped free vibration",
        "Dynamics, time history",
        "u(t) decays by e^(-δ) per cycle, δ = 2πζ/√(1 - ζ²).",
        "The V-10 oscillator pulled by 10 kN (static preload) and released; ζ = 5 % as "
        "stiffness-proportional Rayleigh damping, five cycles.",
        _damped_free_vibration,
        source=(
            Citation(
                THOMSON,
                item="example 2.3-1",
                page="45",
                checked="ANSYS Verification Manual VM72, which cites it for the same kind of problem",
            ),
        ),
        read="case *Free vibration*: history of the displacement Ux of joint N2",
    ),
    Case(
        "V-31",
        "Harmonic load and resonance",
        "Dynamics, time history",
        "Steady amplitude (F/k) / √((1 - r²)² + (2ζr)²), r = 0.5, 1 and 2.",
        "The V-10 oscillator under F sin ωt, F = 10 kN, ζ = 5 % as mass-proportional Rayleigh "
        "damping, run until the transient has died out.",
        _harmonic_load,
        source=(),
        read="case *Harmonic*: history of the displacement Ux of joint N2, its amplitude in the last cycle",
        models=("half the natural frequency", "resonance", "twice the natural frequency"),
    ),
    Case(
        "V-32",
        "Two-storey shear building: modes, SRSS and CQC",
        "Dynamics, response spectrum",
        "ω² = (k/m)(3 ∓ √5)/2; base shear of a mode Mn Sa; SRSS, and CQC with the "
        "correlation for equal damping of Wilson, Der Kiureghian and Bayo.",
        "Two masses of 20 t on two springs of 8 MN/m, flat spectrum Sa = 3 m/s², ζ = 5 %.",
        _two_storey_spectrum,
        source=(
            Citation(
                WILSON_CQC,
                item="equation 14",
                page="191",
                checked="read in the copy of the paper that the US NRC publishes (ML060870067); its scan is poor, so the formula itself could not be read in full",
            ),
        ),
        read="case *Modal*: periods; cases *SRSS* and *CQC*: reaction Fx of joint N1",
    ),
    Case(
        "V-38",
        "Rigid floor: accidental torsion and two directions",
        "Dynamics, response spectrum",
        "Base shear V = m Sa, accidental torque T = V 0.05 L (L across the earthquake), shared by "
        "k = 3EI/h³ and Kθ = Σk(x² + y²) + ΣGJ/h; the directions by SRSS and by 100 % + 30 %.",
        "A rigid 8 × 6 m floor of 40 t on four equal corner columns 3 m tall, hinged to the "
        "floor out of its plane; flat spectrum Sa = 3 m/s².",
        _torsion_and_directions,
        source=(),
        read="cases *X*, *XY SRSS* and *XY 100+30*: reaction Fx of joint N1; Results, Reaction totals: ΣMz",
    ),
    Case(
        "V-33",
        "Elastic oscillator under a ground motion",
        "Dynamics, time history",
        "Exact solution for a piecewise-linear ground acceleration (Nigam and Jennings 1969), "
        "computed without OpenSees.",
        "T = 0.5 s, ζ = 5 %, 12 s of a synthetic record (five sines under an envelope, peak about "
        "0.3 g, Δt = 0.01 s) as uniform excitation, Newmark with Δt = 1 ms.",
        _elastic_ground_motion,
        source=(
            Citation(
                NIGAM_JENNINGS,
                page="909-922",
                checked="library record of the California Institute of Technology (the paper itself was not read)",
            ),
        ),
        read="case *Quake*: histories of the displacement and velocity Ux of joint N2",
    ),
]
