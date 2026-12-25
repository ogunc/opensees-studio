"""SEAOC 2012 IBC Structural/Seismic Design Manual, Vol. 5, Design Example 1: effective linear isolation.

Run from the repository root:

    python examples/seaoc_v5_e1_effective.py

Produces ``examples/seaoc_v5_e1_effective.osmodel``: the lead-rubber isolation
system of ``seaoc_v5_e1_lrb`` with each bearing replaced by its effective
(secant) stiffness, the linear model behind the code-minimum calculations of
ASCE 7 Chapter 17 that Section 7.2.1 of the example works by hand (pp. 45-47),
so the program's modal and response spectrum analysis can be compared with
them. The program does not implement Chapter 17 (the damping coefficients B,
the iteration on DD and DM, the minimum forces): those are inputs here, taken
from the manual. ``docs/validation/seaoc.md`` has the comparison and
``tests/integration/test_seaoc_v5_e1_isolation.py`` checks it. Pages are those
printed in Vol. 5.

**Stiffness** (p. 46). At the converged design displacement DD = 11.3 in the
isolation system's minimum effective stiffness is kDmin = 172.8 k/in, at DM =
20.8 in kMmin = 150.2 k/in. The manual gives the system's stiffness only; the
model shares it among the bearings in the ratio of their nominal secant
stiffness at that displacement (Table 1-1: an LRB has Qd / D + K2, a plain
bearing 3.9 k/in), which keeps the lead-rubber bearings at the perimeter
stiffer, as they are. ``build_seaoc_v5_e1_effective(level="MCE")`` is the
model at DM.

**Spectrum.** The ASCE 7 design spectrum (SDS = 1.0 g, SD1 = 0.6 g) divided by
BD = 1.38 for βD = 16 % (p. 46; for the MCE, SMS = 1.5 g, SM1 = 0.9 g and BM =
1.20 for βM = 10 %).

**Cases.** ``Modal`` (TD, Eq. 17.5-2); ``RS X``, the spectrum along X: the
displacement of the floor is DD (Eq. 17.5-1) and the base shear kDmin DD;
``TORSION X``: the force Vb = 1942 kips of p. 47 at the centre of mass with the
5 % accidental eccentricity (e = 90 in, p. 47) as a moment Vb e: the
displacement of a corner bearing over the centre's is the factor
1 + y 12 e / (b² + d²) of Eq. 17.5-5.
"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from opensees_studio.console import use_utf8_streams
from opensees_studio.core import (
    ElasticUniaxial,
    LinearTimeSeries,
    ModalCase,
    NodalLoad,
    PlainLoadPattern,
    Project,
    StaticCase,
    TwoNodeLinkElement,
)
from opensees_studio.core.analysis import ResponseSpectrumCase
from opensees_studio.core.loads import ResponseSpectrum
from opensees_studio.core.warehouse import portable
from opensees_studio.services import load_project, save_project

if __package__:
    from .seaoc_v5_e1_lrb import (
        BOUNDS,
        COLUMNS,
        KV_LRB,
        KV_NR,
        LRB_POINTS,
        WEIGHT_LR,
        G,
        grid_name,
        isolation_frame,
    )
else:
    from seaoc_v5_e1_lrb import (
        BOUNDS,
        COLUMNS,
        KV_LRB,
        KV_NR,
        LRB_POINTS,
        WEIGHT_LR,
        G,
        grid_name,
        isolation_frame,
    )

#: (displacement, kmin, kmax, B, short-period and 1-s spectral accelerations), p. 46.
LEVELS: dict[str, tuple[float, float, float, float, float, float]] = {
    "DE": (11.3, 172.8, 191.0, 1.38, 1.00, 0.60),
    "MCE": (20.8, 150.2, 166.0, 1.20, 1.50, 0.90),
}
VB = 1942.0  # kips, kDmax DD x 0.9 (p. 47)
ECCENTRICITY = 90.0  # in, 5 % of 1800 in (p. 47)
K_ROTATION = 1.0e8  # kip-in/rad: the floor does not tilt on the bearings
K_TORSION = 1.0  # kip-in/rad: a bearing has next to no torsional stiffness


def spectrum(sds: float, sd1: float, b: float) -> tuple[list[float], list[float]]:
    """ASCE 7 §11.4.6 spectrum in in/s², divided by the damping coefficient ``b``."""
    ts = sd1 / sds
    t0 = 0.2 * ts
    periods = [0.01, t0, ts] + [round(ts + 0.1 * i, 2) for i in range(1, 55)]
    accel = []
    for t in periods:
        sa = sds * (0.4 + 0.6 * t / t0) if t < t0 else (sds if t <= ts else sd1 / t)
        accel.append(portable(sa * G / b))
    return periods, accel


def bearing_stiffness(displacement: float, total: float) -> dict[bool, float]:
    """Effective stiffness of an LRB (True) and an NR (False) summing to ``total``."""
    nominal = BOUNDS["nominal"]
    lrb = nominal["qd"] / displacement + nominal["k2"]
    nr = nominal["k_nr"]
    n_lrb = len(LRB_POINTS)
    scale = total / (n_lrb * lrb + (len(COLUMNS) - n_lrb) * nr)
    return {True: portable(lrb * scale), False: portable(nr * scale)}


def build_seaoc_v5_e1_effective(level: str = "DE") -> Project:
    displacement, kmin, _kmax, b, sds, sd1 = LEVELS[level]
    k = bearing_stiffness(displacement, kmin)
    nodes, project = isolation_frame(
        f"SEAOC 2012 IBC SSDM Vol. 5, Example 1: effective linear isolation ({level})",
        "The lead-rubber isolation system with the bearings' effective stiffness "
        "(SEAOC Vol. 5 Design Example 1, code-minimum calculations).",
        WEIGHT_LR,
    )
    materials = [
        ElasticUniaxial(id=1, name="LRB vertical", E=KV_LRB),
        ElasticUniaxial(id=2, name="NR vertical", E=KV_NR),
        ElasticUniaxial(id=3, name=f"LRB keff at {displacement:g} in", E=k[True]),
        ElasticUniaxial(id=4, name=f"NR keff at {displacement:g} in", E=k[False]),
        ElasticUniaxial(id=5, name="Rotation", E=K_ROTATION),
        ElasticUniaxial(id=6, name="Torsion", E=K_TORSION),
    ]
    by_name = {n.name: n.id for n in nodes}
    elements = []
    for x, y in COLUMNS:
        name = grid_name(x, y)
        lrb = (x, y) in LRB_POINTS
        elements.append(
            TwoNodeLinkElement(
                id=len(elements) + 1,
                name=f"{'LRB' if lrb else 'NR'} {name}",
                nodes=(by_name[f"{name}-base"], by_name[name]),
                material_ids=(1 if lrb else 2, 3 if lrb else 4, 3 if lrb else 4, 6, 5, 5),
                dirs=(1, 2, 3, 4, 5, 6),
                orient=(0.0, 0.0, 1.0, 1.0, 0.0, 0.0),
            )
        )
    cm = by_name["CM"]
    periods, accel = spectrum(sds, sd1, b)
    return project.model_copy(
        update={
            "materials": materials,
            "elements": elements,
            "time_series": [LinearTimeSeries(id=1, name="Ramp")],
            "load_patterns": [
                PlainLoadPattern(
                    id=1,
                    name="TORSION X",
                    time_series_id=1,
                    nodal_loads=[
                        NodalLoad(
                            node_id=cm,
                            forces=(VB, 0.0, 0.0, 0.0, 0.0, portable(VB * ECCENTRICITY)),
                        )
                    ],
                )
            ],
            "spectra": [
                ResponseSpectrum(
                    id=1,
                    name=f"ASCE 7 {level} / B = {b}",
                    periods=periods,
                    accelerations=accel,
                    damping_ratio=0.05,
                )
            ],
            "analyses": [
                StaticCase(id=1, name="TORSION X", pattern_ids=[1]),
                ModalCase(id=2, name="Modal", n_modes=3),
                ResponseSpectrumCase(
                    id=3,
                    name="RS X",
                    modal_case_id=2,
                    spectrum_id=1,
                    direction=1,
                    combination="CQC",
                ),
            ],
        }
    )


def main() -> Path:
    out = Path(__file__).with_suffix(".osmodel")
    project = build_seaoc_v5_e1_effective()
    save_project(project, out)
    again = load_project(out)
    assert len(again.elements) == len(project.elements)
    print(f"Wrote {out} ({len(project.nodes)} nodes, {len(project.elements)} elements).")
    return out


if __name__ == "__main__":
    use_utf8_streams()
    main()
