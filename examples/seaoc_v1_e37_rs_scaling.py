"""SEAOC 2012 IBC Structural/Seismic Design Manual, Vol. 1, Design Example 37: scaling of modal response spectrum results.

Run from the repository root:

    python examples/seaoc_v1_e37_rs_scaling.py

Produces ``examples/seaoc_v1_e37_rs_scaling.osmodel``: a building with the
example's weight and periods, its equivalent lateral force (ELF) cases and its
modal response spectrum cases on the example's design spectrum, so Design →
Storey Seismic Checks computes the scale factor of each spectrum case.
``docs/validation/seaoc.md`` has the comparison and
``tests/integration/test_seaoc_v1_e37_rs_scaling.py`` checks it (also with the
manual's own modal base shears). Only numbers and page references of the
manual are reproduced here, never its text or figures.

**Data** (Vol. 1, Design Example 37, pp. 108-111). R = 8, Cd = 5, Ie = 1.5,
Tx = 0.95 s, Ty = 0.70 s, Ta = 0.61 s, Cu = 1.4, W = 86,050 kips, the DBE
spectrum of Table 37-1 (2/3 of the MCE one, Sa from 0.426 g at 0.025 s to
0.100 g at 4 s), S1 = 0.601 g, SD1 = 0.401 g, SDS = 0.935 g (pp. 109-110).
Modal base shears of the manual's building with R = Ie = 1: 32,867 kips (X)
and 36,049 kips (Y).

**Assumptions.** The manual's building is not given, only W and its periods.
The model is one storey 12 ft high: a column fixed at the base whose top
(the floor, with the whole mass W / g in X and Y) can only translate
horizontally, with its two bending stiffnesses chosen so that the periods are
Tx = 0.95 s and Ty = 0.70 s. All the mass is in those two modes, so its
modal base shear is Sa(T) W, larger than the manual's (90 % mass
participation in a multi-storey building). The spectrum cases read Table
37-1's DBE column divided by R / Ie (the program's scale check takes the
spectrum as the design spectrum and the case's scale factor as the code
scaling only). The ELF cases use T = min(T, Cu Ta) = 0.854 s along X (the
manual rounds it to 0.86 s) and 0.70 s along Y; TL = 8 s (not given, no
effect). SDC D. Units: kip, in, s.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from opensees_studio.console import use_utf8_streams
from opensees_studio.core import (
    ElasticBeamColumn,
    ElasticSection,
    LinearTimeSeries,
    ModalCase,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    ProjectMeta,
    ResponseSpectrum,
    ResponseSpectrumCase,
    StaticCase,
    UnitSystem,
)
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.design.storey_checks_model import StoreyCheckSettings
from opensees_studio.core.equivalent_lateral import (
    ElfParameters,
    equivalent_lateral_forces,
    nodal_forces,
)
from opensees_studio.core.storeys import Storey
from opensees_studio.core.units import gravity
from opensees_studio.core.warehouse import portable
from opensees_studio.services import load_project, save_project

UNITS = UnitSystem.US_IN_KIP
G = gravity(UNITS)
FT = 12.0

#: Design Example 37 (pp. 108-110).
R, CD, IE = 8.0, 5.0, 1.5
TX, TY = 0.95, 0.70
TA, CU = 0.61, 1.4
W = 86_050.0  # kips
SDS, SD1, S1 = 0.935, 0.401, 0.601
TL = 8.0  # assumed
#: Table 37-1: period (s) and the DBE spectrum, 2/3 of the MCE one (g).
DBE = (
    (0.025, 0.426),
    (0.075, 0.722),
    (0.10, 0.867),
    (0.20, 0.935),
    (0.30, 0.927),
    (0.50, 0.807),
    (1.00, 0.401),
    (1.50, 0.266),
    (2.00, 0.200),
    (3.00, 0.133),
    (4.00, 0.100),
)

HEIGHT = 12.0 * FT
E = 29_000.0  # ksi, nominal (only E I matters)

#: ELF period per direction: T, capped at Cu Ta (§12.8.2).
ELF_PERIOD = {0: portable(min(TX, CU * TA)), 1: portable(min(TY, CU * TA))}


def _inertia(period: float, mass: float) -> float:
    """I of a column fixed at both ends (12 E I / h³) giving ``period`` to ``mass``."""
    omega = 2.0 * math.pi / period
    return portable(mass * omega * omega * HEIGHT**3 / (12.0 * E))


def _frame() -> Project:
    mass = portable(W / G)
    return Project(
        meta=ProjectMeta(
            name="SEAOC 2012 IBC SSDM Vol. 1, Example 37: response spectrum scaling",
            description=(
                "One-storey model with W = 86,050 kips, Tx = 0.95 s, Ty = 0.70 s, ELF and modal "
                "response spectrum cases (SEAOC Vol. 1 Design Example 37)."
            ),
            units=UNITS,
        ),
        ndm=3,
        ndf=6,
        nodes=[
            Node(id=1, name="Base", coords=(0.0, 0.0, 0.0), restraint=(True,) * 6),
            Node(
                id=2,
                name="Floor",
                coords=(0.0, 0.0, HEIGHT),
                # Only the two horizontal translations are free.
                restraint=(False, False, True, True, True, True),
                mass=(mass, mass, 0.0, 0.0, 0.0, 0.0),
            ),
        ],
        storeys=[Storey(id=1, name="Floor", elevation=HEIGHT)],
        sections=[
            # A vertical member's local z is global X at 0°: Iz bends it along
            # global Y, Iy along global X.
            ElasticSection(
                id=1,
                name="Storey",
                E=E,
                A=1.0e4,
                Iy=_inertia(TX, mass),
                Iz=_inertia(TY, mass),
                G=11_200.0,
                J=1.0e6,
            )
        ],
        elements=[ElasticBeamColumn(id=1, name="Storey", nodes=(1, 2), section_id=1)],
        time_series=[LinearTimeSeries(id=1, name="Ramp")],
        spectra=[
            ResponseSpectrum(
                id=1,
                name="Table 37-1 DBE / (R / Ie)",
                periods=[t for t, _sa in DBE],
                accelerations=[portable(sa * G * IE / R) for _t, sa in DBE],
                damping_ratio=0.05,
            )
        ],
    )


def elf_parameters(axis: int) -> ElfParameters:
    return ElfParameters(
        code="asce7_16",
        period=ELF_PERIOD[axis],
        sds=SDS,
        sd1=SD1,
        r=R,
        importance=IE,
        tl=TL,
        s1=S1,
    )


def build_seaoc_v1_e37() -> Project:
    project = _frame()
    patterns = []
    for axis, name in ((0, "EQ X"), (1, "EQ Y")):
        elf = equivalent_lateral_forces(project, axis, elf_parameters(axis))
        forces = nodal_forces(project, elf, 1, 0.0)
        patterns.append(
            PlainLoadPattern(
                id=axis + 1,
                name=name,
                time_series_id=1,
                nodal_loads=[
                    NodalLoad(node_id=n, forces=tuple(portable(v) for v in f))  # type: ignore[arg-type]
                    for n, f in sorted(forces.items())
                ],
            )
        )
    return project.model_copy(
        update={
            "load_patterns": patterns,
            "analyses": [
                StaticCase(id=1, name="EQ X", pattern_ids=[1]),
                StaticCase(id=2, name="EQ Y", pattern_ids=[2]),
                ModalCase(id=3, name="Modal", n_modes=2),
                ResponseSpectrumCase(
                    id=4, name="RS X", modal_case_id=3, spectrum_id=1, direction=1
                ),
                ResponseSpectrumCase(
                    id=5, name="RS Y", modal_case_id=3, spectrum_id=1, direction=2
                ),
            ],
            "design": DesignSettings(
                storey_checks=StoreyCheckSettings(code="asce7_16", cd=CD, category="D")
            ),
        }
    )


def main() -> Path:
    out = Path(__file__).with_suffix(".osmodel")
    project = build_seaoc_v1_e37()
    save_project(project, out)
    again = load_project(out)
    assert again.model_dump(by_alias=True) == project.model_dump(by_alias=True)
    print(f"Wrote {out} ({len(project.nodes)} nodes, {len(project.elements)} elements).")
    return out


if __name__ == "__main__":
    use_utf8_streams()
    main()
