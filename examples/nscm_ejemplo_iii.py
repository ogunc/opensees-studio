"""The building of RNC-07 Anexo D Example III, designed to the NSCM (Managua, 2021) instead.

Run from the repository root:

    python examples/nscm_ejemplo_iii.py

Produces ``examples/nscm_ejemplo_iii.osmodel``: the same four-storey concrete
building as ``rnc07_ejemplo_iii`` (same frame, sections, stiffness and dead
load), with the seismic action of the Norma Sismorresistente para la Ciudad de
Managua (MTI, ED 140622) so the two codes can be compared side by side.

What changes with the NSCM:

- **Seismic weight** (Sec. 9.6): W = CM + 0.15 CV with the CV of Tabla 7.1.1
  on the live loads of the RNC-07 example (200 kg/m² on the floors and on the
  roof slab, a terrace), instead of the RNC-07 incidental live load (80 and
  40 kg/m²): 125.22 t per floor (121.40 t of dead load + 0.15 x 0.200 x
  127.17 m²) and 100.57 t on the roof (96.58 t + 0.15 x 0.200 x 133.16 m²).
- **Hazard and site**: a0 = 0.36667 g (Tabla 14.2, Managua, zone Z4), the
  example's soil II (Vs 360-750 m/s) is site class C (Tabla 6.3.1: Fas = 1.3,
  FSTc = 4/3), risk category II (I = 1).
- **System**: a0 >= 0.30 g puts the building in seismic design category D
  (Tabla 5.3.1), where Tabla 5.5.1 does not permit ordinary (C.7) or
  intermediate (C.6) concrete moment frames. The RNC-07 example's frame
  without special detailing (Q = 2) is not allowed here: the frame has to be a
  special concrete moment frame (C.5), R = 8, Ω0 = 3, Cd = 5.5, maximum storey
  drift 0.020. Regular, so Ro = R ΦP ΦE = 8.
- **Static method** (8.2.1): Cs = β A0 / Ro = 0.143 on the plateau with
  Ta = 0.0466 hn^0.9 = 0.397 s (Tabla 8.2.2, below FSTc Tc = 0.4 s), k = 1, and
  the 5 % accidental eccentricity (Sec. 9.8): ±0.5 m for X, ±0.6 m for Y.
  ``EQ X ±e`` and ``EQ Y ±e``.
- **Modal spectral method** (8.2.2): ``Modal`` (12 modes) and ``RS X`` /
  ``RS Y``, CQC (8.2.2.5) on the NSCM design spectrum A(T) / Ro, each scaled
  up to 100 % of the static base shear (Ec. 8.2-14, ``scale_factor``).
- **Drift** (Sec. 10.2): δ = Cd δe / I = 5.5 δe against 0.020 h.
- **Combinations** (7.5.1, 7.5.4): the NSCM LRFD set on the same gravity
  cases (``DEAD``, ``LIVE``, ``ROOF LIVE`` as CVT) and the wind cases
  (``WIND ±X``, ``WIND ±Y``: the NSCM has no wind chapter, so the wind of the
  RNC-07 model, Managua zone 1, closed building, as V with the NSCM factors), with Ev = 0.2 a0 Fas CM
  folded into the dead-load factor (1.2 + 0.095 and 0.9 - 0.095) and the
  100 % + 30 % rule; the RNC-07 bars pass Design → Concrete Frame Check here
  too, but not the special frame rules: the design settings choose the special
  moment frame, so Design → Concrete Reinforcement Design designs the bars and
  hoops to ACI 318 Chapter 18 (capacity shear, confinement, strong column, joints).
- **Footings**: the same assumed soil as the RNC-07 model (qa = 2 kg/cm², Df =
  1.5 m) and starting footings, the soil with the NSCM ASD combinations (7.6.1,
  7.6.5) and the concrete with the LRFD ones. Neither ACI 318-19 18.13 nor
  ASCE 7 12.13 asks the spread footings of a special frame for the
  overstrength Ω0 (the code combinations, without the 25 % overturning
  reduction of ASCE 7 12.13.4); what Chapter 18 adds is that the column bars
  are developed in tension into the footing with 90° hooks turned towards the
  column's centre (18.13.2.2), which Design → Footings checks with ldh once the
  column bars are designed, and no tie beams on site class C (12.13.8.2).

``tests/integration/test_nscm_ejemplo_iii.py`` checks these numbers and the
comparison with the RNC-07 model.
"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from opensees_studio.console import use_utf8_streams
from opensees_studio.core import (
    ModalCase,
    NodalLoad,
    PlainLoadPattern,
    Project,
    ProjectMeta,
    ResponseSpectrumCase,
    StaticCase,
    UnitSystem,
)
from opensees_studio.core.equivalent_lateral import (
    ElfParameters,
    equivalent_lateral_forces,
    nodal_forces,
)
from opensees_studio.core.mass_source import effective_nodal_masses
from opensees_studio.core.nscm import approximate_period, site_amplification
from opensees_studio.core.project import DesignBasis
from opensees_studio.core.target_spectrum import TargetSpectrum, target_to_case_spectrum
from opensees_studio.core.warehouse import portable
from opensees_studio.services import load_project, save_project

if __package__:
    from .rnc07_ejemplo_iii import (
        Z_LINES,
        build_frame,
        code_combinations,
        footing_design,
        gravity_loads,
        wind_loads,
    )
else:
    from rnc07_ejemplo_iii import (
        Z_LINES,
        build_frame,
        code_combinations,
        footing_design,
        gravity_loads,
        wind_loads,
    )

#: W = CM + 0.15 CV per floor, tonnes-force (see the docstring).
FLOOR_WEIGHTS = (125.22, 125.22, 125.22, 100.57)

A0 = 0.36667  # g, Tabla 14.2, Managua
SITE_CLASS = "C"
RISK_CATEGORY = "II"
RO = 8.0  # Tabla 5.5.1 C.5, special concrete moment frame, regular
CD = 5.5
DRIFT_LIMIT = 0.020
ECCENTRICITY = 0.05  # Sec. 9.8
#: Ta = Ct hn^x for a concrete moment frame (Tabla 8.2.2), seconds.
PERIOD = portable(approximate_period("concrete_mrf", Z_LINES[-1]))
#: Ec. 8.2-14: Vb / Vt of the modal cases (their CQC base shear falls below the
#: static one); ``tests/integration/test_nscm_ejemplo_iii.py`` recomputes them.
RS_SCALE = {1: 1.231, 2: 1.203}


#: What the general notes of the drawings state (sheet S-001).
DESIGN_BASIS = DesignBasis(
    seismic_code="NSCM, NORMA SISMORRESISTENTE PARA LA CIUDAD DE MANAGUA (MTI, ED 140622)",
    seismic_parameters=(
        "a0 = 0.36667 g (Z4), SITIO C (Fas = 1.3), CATEGORÍA DE RIESGO II (I = 1), "
        "CDS D, PÓRTICO ESPECIAL DE CONCRETO Ro = 8, Ω0 = 3, Cd = 5.5"
    ),
    wind_code="RNC-07, TÍTULO IV (ARTS. 44-58)",
    wind_parameters=(
        "ZONA 1, VR = 30 m/s (GRUPO B), TERRENO R3, TOPOGRAFÍA T3 (FTR = 0.88), "
        "CONSTRUCCIÓN CERRADA"
    ),
    combinations="NSCM 7.5 (LRFD), Ev = 0.2 a0 Fas CM",
    live_load="ENTREPISOS Y AZOTEA (TERRAZA) CV = 200 kg/m²",
)


def elf_parameters() -> ElfParameters:
    return ElfParameters(
        code="nscm2021",
        period=PERIOD,
        sds=0.0,
        sd1=0.0,
        r=RO,
        a0=A0,
        soil=SITE_CLASS,
        importance_class=RISK_CATEGORY,
        approximate_period=PERIOD,
        eccentricity_ratio=ECCENTRICITY,
    )


#: (case name, axis 0 = X / 1 = Y, eccentricity sign)
STATIC_CASES: tuple[tuple[str, int, int], ...] = (
    ("EQ X +e", 0, 1),
    ("EQ X -e", 0, -1),
    ("EQ Y +e", 1, 1),
    ("EQ Y -e", 1, -1),
)


def build_nscm_example() -> Project:
    project = build_frame(FLOOR_WEIGHTS)
    project = project.model_copy(
        update={
            "meta": ProjectMeta(
                name="NSCM Managua: edificio del Ejemplo III del RNC-07",
                description=(
                    "Edificio de concreto de 4 niveles del RNC-07 Anexo D Ejemplo III, "
                    "con la acción sísmica de la NSCM (Managua)."
                ),
                location="Managua",
                units=UnitSystem.SI_M_N,
                display_units=UnitSystem.MKS_M_TONF,
                design_basis=DESIGN_BASIS,
            ),
            # Seismic design category D: special RC moment frame (Tabla 5.5.1 C.5),
            # so Design → Concrete Reinforcement Design applies ACI 318 Chapter 18.
            "design": project.design.model_copy(
                update={
                    "concrete": project.design.concrete.model_copy(
                        update={"frame_system": "special"}
                    )
                }
            ),
        }
    )
    masses = effective_nodal_masses(project)
    params = elf_parameters()
    patterns: list[PlainLoadPattern] = []
    cases: list[StaticCase | ModalCase | ResponseSpectrumCase] = []
    for pid, (name, axis, sign) in enumerate(STATIC_CASES, start=1):
        result = equivalent_lateral_forces(project, axis, params, masses=masses)
        forces = nodal_forces(project, result, sign, ECCENTRICITY, masses=masses)
        patterns.append(
            PlainLoadPattern(
                id=pid,
                name=name,
                time_series_id=1,
                nodal_loads=[
                    NodalLoad(node_id=n, forces=tuple(portable(v) for v in f))  # type: ignore[arg-type]
                    for n, f in sorted(forces.items())
                ],
            )
        )
        cases.append(StaticCase(id=pid, name=name, pattern_ids=[pid]))

    target = TargetSpectrum(
        id=1,
        name="NSCM Managua, site C, Ro = 8",
        kind="nscm2021",
        a0=A0,
        soil=SITE_CLASS,
        importance_class=RISK_CATEGORY,
        reduction=RO,
    )
    spectrum = target_to_case_spectrum(target, 1, units=project.meta.units)
    # Sampled ordinates to 12 digits: their last digit differs between CI runners.
    spectrum = spectrum.model_copy(
        update={
            "periods": [portable(v) for v in spectrum.periods],
            "accelerations": [portable(v) for v in spectrum.accelerations],
        }
    )
    modal_id = len(cases) + 1
    cases.append(ModalCase(id=modal_id, name="Modal", n_modes=12))
    for offset, (name, direction) in enumerate((("RS X", 1), ("RS Y", 2)), start=1):
        cases.append(
            ResponseSpectrumCase(
                id=modal_id + offset,
                name=name,
                modal_case_id=modal_id,
                spectrum_id=1,
                direction=direction,
                combination="CQC",
                scale_factor=RS_SCALE[direction],
            )
        )
    gravity, gravity_cases = gravity_loads(project, len(patterns) + 1, len(cases) + 1)
    cases.extend(gravity_cases)
    wind, wind_cases = wind_loads(project, len(patterns) + len(gravity) + 1, len(cases) + 1)
    cases.extend(wind_cases)
    seismic = {pid: name for pid, (name, _axis, _sign) in enumerate(STATIC_CASES, start=1)}
    combinations = code_combinations(
        "nscm",
        {
            "D": [gravity_cases[0].id],
            "L": [gravity_cases[1].id],
            "Lr": [gravity_cases[2].id],
            "W": [c.id for c in wind_cases],
            "E": list(seismic),
        },
        {cid: name.split()[1] for cid, name in seismic.items()},
        {c.id: c.name for c in cases},
        # Ev = 0.2 a0 Fas CM (Ec. 7.8-4), folded into the dead-load factor.
        {"a0_fas": portable(A0 * site_amplification(A0, SITE_CLASS))},
        peak_cases=tuple(c.id for c in wind_cases),
    )
    return project.model_copy(
        update={
            "load_patterns": patterns + gravity + wind,
            "combinations": combinations,
            "design": footing_design(project, project.design, combinations),
            "target_spectra": [target],
            "spectra": [spectrum],
            "analyses": cases,
        }
    )


def main() -> None:
    project = build_nscm_example()
    project = Project.model_validate(project.model_dump(by_alias=True))
    project.validate_references()
    print(
        f"Built '{project.meta.name}' — {len(project.nodes)} nodes, "
        f"{len(project.elements)} elements, {len(project.analyses)} cases."
    )
    out_path = Path(__file__).with_suffix(".osmodel")
    save_project(project, out_path)
    print(f"Saved -> {out_path}")
    restored = load_project(out_path)
    restored.validate_references()
    assert restored.model_dump(by_alias=True) == project.model_dump(by_alias=True)
    print("Round-trip OK.")


if __name__ == "__main__":
    use_utf8_streams()
    main()
