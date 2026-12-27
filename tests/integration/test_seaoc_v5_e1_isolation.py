"""SEAOC 2012 IBC SSDM Vol. 5, Design Example 1 (isolated building): the program against the manual.

The book values are the manual's (page numbers of Vol. 5). The program has
isolator elements but not the ASCE 7 Chapter 17 procedure: what is compared is
the bearings' loops and the linear isolation system's period, displacement and
torsion. See ``docs/validation/seaoc.md``.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.services import load_project
from opensees_studio.services.opensees_runner import OpenSeesRunner

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
STEPS = 50  # steps per amplitude of a cycle (examples.seaoc_v5_e1_lrb.CYCLE_STEPS)


def _loop(project, case) -> tuple[float, float]:  # type: ignore[no-untyped-def]
    """(effective stiffness, energy of the full cycle) of the isolation system."""
    result = OpenSeesRunner(project).run(case)
    cm = next(n.id for n in project.nodes if n.name == "CM")
    u = np.asarray(result.node_disp[cm])[:, 0]
    bases = [n.id for n in project.nodes if n.name.endswith("-base")]
    f = -sum(np.asarray(result.node_reaction[b])[:, 0] for b in bases)
    plus, minus = STEPS - 1, 3 * STEPS - 1  # +D and -D
    keff = (f[plus] - f[minus]) / (u[plus] - u[minus])
    energy = abs(np.trapezoid(f[plus:], u[plus:]))
    return float(keff), float(energy)


def _case(project, name: str):  # type: ignore[no-untyped-def]
    return next(c for c in project.analyses if c.name == name)


# ── Lead-rubber bearings ───────────────────────────────────────────────


def test_lead_rubber_composite_matches_table_1_1() -> None:
    project = load_project(EXAMPLES / "seaoc_v5_e1_lrb.osmodel")
    keff, energy = _loop(project, _case(project, "CYCLE 17"))
    assert keff == pytest.approx(160.0, rel=0.005)  # Table 1-1, p. 11
    assert energy == pytest.approx(41_456.0, rel=0.005)
    beta = energy / (2.0 * np.pi * keff * 17.0**2)
    assert beta == pytest.approx(0.143, abs=0.002)


@pytest.mark.parametrize(
    ("bound", "keff_book", "energy_book"),
    [("upper", 213.0, 36_304.0), ("lower", 145.0, 24_768.0)],
)
def test_lead_rubber_bounds_match_tables_1_9_and_1_10(
    bound: str, keff_book: float, energy_book: float
) -> None:
    from examples.seaoc_v5_e1_lrb import build_seaoc_v5_e1_lrb

    project = build_seaoc_v5_e1_lrb(bound)
    keff, energy = _loop(project, _case(project, "CYCLE 13.5"))
    assert keff == pytest.approx(keff_book, rel=0.005)  # Tables 1-9 and 1-10, p. 29
    assert energy == pytest.approx(energy_book, rel=0.005)


# ── Friction pendulum bearings ─────────────────────────────────────────

#: Figures 1-12 and 1-13 and p. 47, per kip of load: (μouter, D, F at D, k, E).
FP_TEST_LOOPS = [
    (0.084, 8.0, 0.128, 0.0160, 2.40),
    (0.076, 8.0, 0.120, 0.0150, 2.20),
    (0.084, 15.0, 0.170, 0.0113, 4.64),
    (0.076, 15.0, 0.162, 0.0108, 4.23),
]


@pytest.mark.parametrize(("mu_outer", "d", "force", "k", "energy"), FP_TEST_LOOPS)
def test_friction_pendulum_loops_match_figures_1_12_and_1_13(
    mu_outer: float, d: float, force: float, k: float, energy: float
) -> None:
    """The program's singleFPBearing works on the curved surface: 0.5 to 1.5 % stiffer."""
    from examples.seaoc_v5_e1_fp import P_AVG, build_seaoc_v5_e1_fp

    project = build_seaoc_v5_e1_fp(mu_outer)
    w = P_AVG * 32
    keff, e = _loop(project, _case(project, f"CYCLE {d:g}"))
    assert keff * d / w == pytest.approx(force, rel=0.02)
    assert keff / w == pytest.approx(k, rel=0.02)
    assert e / w == pytest.approx(energy, rel=0.01)


def test_friction_pendulum_system_stiffness_matches_p_47() -> None:
    """kDmax = 0.0160 x 370 x 32 = 189 k/in (p. 47) from the program's loop."""
    from examples.seaoc_v5_e1_fp import build_seaoc_v5_e1_fp

    project = build_seaoc_v5_e1_fp(0.084)
    keff, _ = _loop(project, _case(project, "CYCLE 8"))
    assert keff == pytest.approx(189.0, rel=0.01)


def test_bispec_sample_base_shear_matches_p_22() -> None:
    """Table 1-5 bearing (μouter 0.05, Rinner 46 in): V = 0.168 W at 21.1 in.

    The program gives 0.172 W: OpenSees' singleFPBearing is 2 % above the
    manual's straight line (μ + D / R) W at this displacement (see the loops)."""
    from examples.seaoc_v5_e1_fp import P_AVG, build_seaoc_v5_e1_fp, equal_area_bilinear
    from examples.seaoc_v5_e1_lrb import cycle_cases

    mu, u_eq = equal_area_bilinear(0.05, r_inner=46.0)
    assert mu == pytest.approx(0.0417, abs=1e-4)  # p. 21
    assert u_eq == pytest.approx(0.718, abs=0.002)
    project = build_seaoc_v5_e1_fp(0.05, r_inner=46.0)
    project = cycle_cases(project, (21.1,), first_id=10)
    keff, _ = _loop(project, _case(project, "CYCLE 21.1"))
    assert keff * 21.1 / (P_AVG * 32) == pytest.approx(0.168, rel=0.025)


@pytest.mark.parametrize(("mu_outer", "ki", "mu"), [(0.102, 52.0, 0.097), (0.072, 64.0, 0.069)])
def test_friction_pendulum_link_inputs_match_table_1_18(
    mu_outer: float, ki: float, mu: float
) -> None:
    """The manual's ETABS stiffness is μ@u*EQ W / u*EQ (p. 38); the model's elastic
    stiffness is μ W / u*EQ because OpenSees adds W / R in parallel."""
    from examples.seaoc_v5_e1_fp import P_AVG, R_OUTER, equal_area_bilinear

    mu0, u_eq = equal_area_bilinear(mu_outer)
    assert mu0 == pytest.approx(mu, abs=0.001)
    assert (mu0 + u_eq / R_OUTER) * P_AVG / u_eq == pytest.approx(ki, rel=0.02)


# ── Code-minimum displacement and torsion (linear model) ────────────────


@pytest.fixture(scope="module")
def effective():  # type: ignore[no-untyped-def]
    from examples.seaoc_v5_e1_effective import build_seaoc_v5_e1_effective

    out = {}
    for level in ("DE", "MCE"):
        project = build_seaoc_v5_e1_effective(level)
        runner = OpenSeesRunner(project)
        out[level] = project, {c.name: runner.run(c) for c in project.analyses}
    return out


@pytest.mark.parametrize(("level", "period", "disp"), [("DE", 2.60, 11.3), ("MCE", 2.8, 20.8)])
def test_effective_period_and_displacement_match_p_46(effective, level, period, disp) -> None:  # type: ignore[no-untyped-def]
    project, results = effective[level]
    cm = next(n.id for n in project.nodes if n.name == "CM")
    t = float(results["Modal"].periods[0])
    assert t == pytest.approx(period, rel=0.02)  # Eq. 17.5-2 / 17.5-4
    assert float(results["RS X"].combined_disp[cm][0]) == pytest.approx(disp, rel=0.01)


def test_effective_base_shear_is_kdmin_dd(effective) -> None:  # type: ignore[no-untyped-def]
    """The spectrum analysis gives kDmin DD = 1940 kips; Eq. 17.5-7 takes kDmax DD
    (2158 kips) and §17.6.4.1 lets it be reduced by 10 % to 1942 kips (p. 47)."""
    project, results = effective["DE"]
    bases = [n.id for n in project.nodes if n.name.endswith("-base")]
    v = sum(float(results["RS X"].node_reaction[b][0]) for b in bases)
    assert v == pytest.approx(172.8 * 11.225, rel=0.005)
    assert v == pytest.approx(1942.0, rel=0.01)


def test_torsion_amplification_is_below_eq_17_5_5(effective) -> None:  # type: ignore[no-untyped-def]
    """DTD / DD at a corner: 1.15 by Eq. 17.5-5 (12.8 / 11.1, p. 47); the model's
    bearings, stiffer at the perimeter, give less."""
    project, results = effective["DE"]
    nodes = {n.name: n.id for n in project.nodes}
    static = results["TORSION X"]
    centre = np.atleast_2d(static.node_disp[nodes["CM"]])[-1][0]
    corner = np.atleast_2d(static.node_disp[nodes["B1"]])[-1][0]
    assert corner / centre == pytest.approx(1.103, abs=0.003)
    assert corner / centre < 1.0 + 900.0 * 12.0 * 90.0 / (2.0 * 1800.0**2)
