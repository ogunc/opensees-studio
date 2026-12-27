"""SEAOC 2012 IBC Structural/Seismic Design Manual, Vol. 1, Design Example 2: design response spectrum.

Run from the repository root:

    python examples/seaoc_v1_e2_spectrum.py

Produces ``examples/seaoc_v1_e2_spectrum.osmodel``: the ASCE 7 design
response spectrum of the example as a target spectrum (Define → Ground
Motions), the same curve as the tabulated spectrum a response spectrum case
reads, and a row of independent single-degree-of-freedom oscillators, one per
period of the example's table, so the modal response spectrum case shows the
spectrum through the analysis itself: each oscillator's peak displacement is
``Sa(T) g / ω²`` and its base shear ``m Sa(T) g``. ``docs/validation/seaoc.md``
has the comparison and ``tests/integration/test_seaoc_v1_e2_spectrum.py``
checks it. Only numbers and page references of the manual are reproduced here,
never its text or figures.

**Data** (Vol. 1, Design Example 2, pp. 3-5). SDS = 0.55 g, SD1 = 0.34 g,
TL = 8 s. The manual gives T0 = 0.12 s, Ts = 0.62 s and a table of Sa at
T = 0, 0.12, 0.62, 0.75, 1, 1.5, 2, 4, 8 and 10 s (p. 4).

**Assumptions** (the manual gives no structure). Each oscillator is a 10 ft
column fixed at the base whose top is free only to translate along X (the
vertical translation and the rotation of the top are restrained), so its
lateral stiffness is ``12 E I / h³`` and it has one degree of freedom. Each
carries a weight of 100 kips; ``I`` is chosen so that its period is the
tabulated one. T = 0 s has no oscillator (it would be rigid); the oscillator
at 0.05 s samples the rising branch instead. A ground beam joins the
fixed bases (it carries nothing) so the model is one structure. Units: kip, in, s.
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
    ModalCase,
    Node,
    Project,
    ProjectMeta,
    ResponseSpectrumCase,
    TargetSpectrum,
    UnitSystem,
    target_to_case_spectrum,
)
from opensees_studio.core.units import gravity
from opensees_studio.core.warehouse import portable
from opensees_studio.services import load_project, save_project

UNITS = UnitSystem.US_IN_KIP
G = gravity(UNITS)  # in/s²

#: Design Example 2 (p. 3).
SDS, SD1, TL = 0.55, 0.34, 8.0

#: The periods of the manual's table (p. 4) that an oscillator can have, plus
#: 0.05 s on the rising branch, seconds.
PERIODS = (0.05, 0.12, 0.62, 0.75, 1.0, 1.5, 2.0, 4.0, 8.0, 10.0)

E = 29_000.0  # ksi
HEIGHT = 120.0  # in, each oscillator
WEIGHT = 100.0  # kips, each oscillator
SPACING = 240.0  # in, between oscillators along X


def build_seaoc_v1_e2() -> Project:
    mass = portable(WEIGHT / G)
    nodes: list[Node] = []
    sections: list[ElasticSection] = []
    elements: list[ElasticBeamColumn] = []
    for k, period in enumerate(PERIODS, start=1):
        x = (k - 1) * SPACING
        base, top = 2 * k - 1, 2 * k
        nodes.append(
            Node(id=base, name=f"B{k}", coords=(x, 0.0, 0.0), restraint=(True,) * 6),
        )
        nodes.append(
            Node(
                id=top,
                name=f"T={period:g} s",
                coords=(x, 0.0, HEIGHT),
                # Only Ux is free: Uz and Ry restrained.
                restraint=(False, False, True, False, True, False),
                mass=(mass, 0.0, 0.0, 0.0, 0.0, 0.0),
            )
        )
        omega = 2.0 * math.pi / period
        stiffness = mass * omega * omega
        sections.append(
            ElasticSection(
                id=k,
                name=f"Oscillator T = {period:g} s",
                E=E,
                A=100.0,
                Iz=portable(stiffness * HEIGHT**3 / (12.0 * E)),
            )
        )
        elements.append(
            ElasticBeamColumn(id=k, name=f"T={period:g} s", nodes=(base, top), section_id=k)
        )
    # A ground beam joins the fixed bases, so Check Model sees one structure; both its
    # ends are fixed, so it carries nothing and changes no period.
    ground = len(PERIODS) + 1
    sections.append(ElasticSection(id=ground, name="Ground beam", E=E, A=100.0, Iz=1000.0))
    for k in range(1, len(PERIODS)):
        elements.append(
            ElasticBeamColumn(
                id=ground + k - 1,
                name=f"G{k}",
                nodes=(2 * k - 1, 2 * k + 1),
                section_id=ground,
            )
        )

    target = TargetSpectrum(
        id=1, name="Example 2 (SDS 0.55, SD1 0.34, TL 8)", kind="asce7_16", sds=SDS, sd1=SD1, tl=TL
    )
    spectrum = target_to_case_spectrum(target, 1, units=UNITS)
    spectrum = spectrum.model_copy(
        update={"accelerations": [portable(a) for a in spectrum.accelerations]}
    )
    return Project(
        meta=ProjectMeta(
            name="SEAOC 2012 IBC SSDM Vol. 1, Example 2: design response spectrum",
            description=(
                "ASCE 7 design response spectrum SDS = 0.55 g, SD1 = 0.34 g, TL = 8 s "
                "(SEAOC Vol. 1 Design Example 2), read by one oscillator per tabulated period."
            ),
            units=UNITS,
        ),
        ndm=2,
        ndf=3,
        nodes=nodes,
        sections=sections,
        elements=elements,
        target_spectra=[target],
        spectra=[spectrum],
        analyses=[
            ModalCase(id=1, name="Modal", n_modes=len(PERIODS)),
            ResponseSpectrumCase(
                id=2, name="RS X", modal_case_id=1, spectrum_id=1, direction=1, combination="CQC"
            ),
        ],
    )


def main() -> Path:
    out = Path(__file__).with_suffix(".osmodel")
    project = build_seaoc_v1_e2()
    save_project(project, out)
    again = load_project(out)
    assert again.model_dump(by_alias=True) == project.model_dump(by_alias=True)
    print(f"Wrote {out} ({len(project.nodes)} nodes, {len(project.elements)} elements).")
    return out


if __name__ == "__main__":
    use_utf8_streams()
    main()
