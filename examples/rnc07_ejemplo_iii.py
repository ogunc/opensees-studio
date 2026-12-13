"""RNC-07 Anexo D, Examples III and IV: the four-storey concrete building of Managua.

Run from the repository root:

    python examples/rnc07_ejemplo_iii.py

Produces ``examples/rnc07_ejemplo_iii.osmodel``: the worked example of the
Nicaraguan building code RNC-07 (Anexo D, pp. 139-156), a four-storey flat
building in Managua, rebuilt so its numbers can be compared with the code's.

Plan (every floor), two bays of 6 m along X (axes A-C) and two of 5 m along Y
(axes 1-3), storeys 2.70 m (10.8 m in all)::

    y
    10 C-1 ── T-2 ── C-1 ── T-2 ── C-1   3     C-1 columns 55 x 55 cm
       T-1           T-1           T-1         T-1 beams 30 x 60 cm, along Y
     5 C-1 ── T-2 ──  ●  ── T-2 ── C-1   2     T-2 beams 25 x 60 cm, along X
       T-1           T-1           T-1         ● retained node of the floor
     0 C-1 ── T-2 ── C-1 ── T-2 ── C-1   1       diaphragm (centre of mass)
       A      6      B      12     C  x

What the code's example gives and where it is here:

- **Weights** (Tablas 1D and 2D): 131.57 t per floor and 101.95 t on the roof,
  the roof weight the force table uses (Tabla 2D adds up to 96.67 t). The
  0.40 m waffle slab is not modelled: each floor is a rigid diaphragm whose
  retained node, at the centre of the 12 x 10 m plan, carries the weight of the
  floor as a typed mass with its polar inertia. The members carry no mass.
  The model is in N and kg and shows tonf, as the code does (Options → Set Display Units).
- **Static method** (Art. 32, Ec. 11): zone C, soil II (S = 1.5, Tabla 2),
  Group B, Q = 2 (Art. 21), Ω = 2, regular. ``EQ X`` and ``EQ Y`` are the
  forces with c = S a0 (the floor of Ec. 3 governs); ``EQ X T ±e`` and ``EQ Y T
  ±e`` the forces reduced with the period (Art. 32 b, Ec. 13, T = 0.39 s and
  0.34 s of the example's Tabla 3D, both on the plateau), with the accidental
  eccentricity of 0.1 b (Ec. 15) to each side: ±1.0 m for X, ±1.2 m for Y.
- **Modal spectral method** (Example IV, Art. 33): ``Modal`` (12 modes) and
  ``RS X`` / ``RS Y``, SRSS as the example combines them, on the reduced
  design spectrum of Art. 33 (``RNC-07 reduced``, a / (Ω Q')).

a0 is 0.31 g, the value the example states (p. 143). The example computes c
with 0.30 (c = 0.45) but the period-reduced forces with 0.31 (a / (Ω Q') =
0.314); with 0.31 throughout, c is 0.465 and the static forces here are 3.3 %
above the example's table. The period-reduced forces, the eccentricities and
the 0.8 a W0 / (Ω Q') = 124.7 t of Art. 33 a match it.

The example gives neither f'c nor E. The frame uses f'c = 280 kg/cm², E =
15100 √f'c = 252,670 kg/cm², and the gross sections, so its periods and
displacements are close to the example's, not equal to them.
``tests/integration/test_rnc07_ejemplo_iii.py`` compares both.
"""

from __future__ import annotations

from pathlib import Path

from opensees_studio.core import (
    CoordinateGridSystem,
    ElasticBeamColumn,
    ElasticSection,
    GridLine,
    GridSystem,
    LinearTimeSeries,
    ModalCase,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    ProjectMeta,
    ResponseSpectrumCase,
    RigidDiaphragm,
    StaticCase,
    UnitSystem,
    make_grid_lines,
)
from opensees_studio.core.equivalent_lateral import (
    ElfParameters,
    equivalent_lateral_forces,
    nodal_forces,
)
from opensees_studio.core.mass_source import effective_nodal_masses
from opensees_studio.core.storeys import storeys_from_grid
from opensees_studio.core.target_spectrum import TargetSpectrum, target_to_case_spectrum
from opensees_studio.core.warehouse import portable
from opensees_studio.services import load_project, save_project

X_LINES = (0.0, 6.0, 12.0)  # axes A, B, C
Y_LINES = (0.0, 5.0, 10.0)  # axes 1, 2, 3
Z_LINES = (0.0, 2.7, 5.4, 8.1, 10.8)
AXIS_X = ("A", "B", "C")
AXIS_Y = ("1", "2", "3")

#: Seismic weight of each floor in tonnes-force (Tabla 1D, and the roof of the
#: force table). The model is in N and kg, so a floor of W tonnes-force has a
#: mass of 1000 W kg; it shows tonnes-force, as the code does.
FLOOR_WEIGHTS = (131.57, 131.57, 131.57, 101.95)

#: f'c = 280 kg/cm²: E = 15100 √f'c = 252,670 kg/cm² (rounded), in Pa; ν = 0.2.
E = portable(2.5267e9 * 9.80665)
G_SHEAR = portable(E / 2.4)

A0 = 0.31
SOIL = "II"
Q = 2.0
#: Periods of the example's Tabla 3D (Rayleigh, Ec. 12), seconds.
PERIOD_X, PERIOD_Y = 0.39, 0.34
ECCENTRICITY = 0.10  # Art. 32 d, Ec. 15: 0.1 b

COLUMN, BEAM_X, BEAM_Y = 1, 2, 3


def _rectangle(b: float, h: float) -> dict[str, float]:
    """A, I and the St Venant J of a ``b`` wide, ``h`` deep rectangle.

    A horizontal member's local z is vertical, so it bends in the vertical plane
    about local y: the depth goes in ``Iy`` (as ``core.building`` does).
    """
    long_side, short_side = max(b, h), min(b, h)
    ratio = short_side / long_side
    j = long_side * short_side**3 * (1.0 / 3.0 - 0.21 * ratio * (1.0 - ratio**4 / 12.0))
    return {
        "A": portable(b * h),
        "Iy": portable(b * h**3 / 12.0),
        "Iz": portable(h * b**3 / 12.0),
        "J": portable(j),
    }


def _section(sid: int, name: str, b: float, h: float) -> ElasticSection:
    return ElasticSection(id=sid, name=name, E=E, G=G_SHEAR, **_rectangle(b, h))


def build_frame(floor_weights: tuple[float, ...] = FLOOR_WEIGHTS) -> Project:
    """The frame, the floors and their masses (tonnes-force each), without loads or cases."""
    nodes: list[Node] = []
    joint: dict[tuple[int, int, int], int] = {}
    nid = 1
    for k, z in enumerate(Z_LINES):
        for j, y in enumerate(Y_LINES):
            for i, x in enumerate(X_LINES):
                nodes.append(
                    Node(
                        id=nid,
                        name=f"{AXIS_X[i]}{AXIS_Y[j]}-{k}",
                        coords=(x, y, z),
                        restraint=(True,) * 6 if k == 0 else (False,) * 6,
                    )
                )
                joint[(i, j, k)] = nid
                nid += 1

    # The retained node of each floor at the centre of the plan, with the floor's
    # mass and its polar inertia m (Lx² + Ly²) / 12 over the 12 x 10 m plan.
    lx, ly = X_LINES[-1] - X_LINES[0], Y_LINES[-1] - Y_LINES[0]
    retained: list[int] = []
    for k, (z, weight) in enumerate(zip(Z_LINES[1:], floor_weights, strict=True), start=1):
        m = portable(1000.0 * weight)
        inertia = portable(m * (lx**2 + ly**2) / 12.0)
        nodes.append(
            Node(
                id=nid,
                name=f"CM{k}",
                coords=(X_LINES[1], Y_LINES[1], z),
                mass=(m, m, 0.0, 0.0, 0.0, inertia),
            )
        )
        retained.append(nid)
        nid += 1

    elements: list[ElasticBeamColumn] = []
    eid = 1

    def add(ni: int, nj: int, section: int, name: str) -> None:
        nonlocal eid
        elements.append(ElasticBeamColumn(id=eid, name=name, nodes=(ni, nj), section_id=section))
        eid += 1

    nx, ny = len(X_LINES), len(Y_LINES)
    for k in range(1, len(Z_LINES)):
        for j in range(ny):
            for i in range(nx):
                add(joint[(i, j, k - 1)], joint[(i, j, k)], COLUMN, f"C{k}-{AXIS_X[i]}{AXIS_Y[j]}")
        for j in range(ny):
            for i in range(nx - 1):
                add(
                    joint[(i, j, k)],
                    joint[(i + 1, j, k)],
                    BEAM_X,
                    f"T2-{k}-{AXIS_Y[j]}{AXIS_X[i]}{AXIS_X[i + 1]}",
                )
        for i in range(nx):
            for j in range(ny - 1):
                add(
                    joint[(i, j, k)],
                    joint[(i, j + 1, k)],
                    BEAM_Y,
                    f"T1-{k}-{AXIS_X[i]}{AXIS_Y[j]}{AXIS_Y[j + 1]}",
                )

    grid = CoordinateGridSystem(
        name="Global",
        grid=GridSystem(
            x_grid_lines=[GridLine(id=a, ordinate=x) for a, x in zip(AXIS_X, X_LINES, strict=True)],
            y_grid_lines=[GridLine(id=a, ordinate=y) for a, y in zip(AXIS_Y, Y_LINES, strict=True)],
            z_grid_lines=make_grid_lines("Z", list(Z_LINES)),
        ),
    )
    storeys = storeys_from_grid(grid)

    return Project(
        meta=ProjectMeta(
            name="RNC-07 Anexo D, Ejemplo III / IV",
            description=(
                "Edificio de concreto de 4 niveles, Managua (RNC-07 Anexo D, pp. 139-156)."
            ),
            location="Managua",
            units=UnitSystem.SI_M_N,
            display_units=UnitSystem.MKS_M_TONF,
        ),
        ndm=3,
        ndf=6,
        coord_systems=[grid],
        storeys=storeys,
        nodes=nodes,
        sections=[
            _section(COLUMN, "C-1 55x55", 0.55, 0.55),
            _section(BEAM_X, "T-2 25x60", 0.25, 0.60),
            _section(BEAM_Y, "T-1 30x60", 0.30, 0.60),
        ],
        elements=elements,
        diaphragms=[
            RigidDiaphragm(id=s.id, name=f"D{s.id}", retained_node=r, storey_id=s.id)
            for s, r in zip(storeys, retained, strict=True)
        ],
        time_series=[LinearTimeSeries(id=1, name="Ramp")],
    )


def elf_parameters(period: float | None) -> ElfParameters:
    """RNC-07 Art. 32 for zone C, soil II, Group B, Q = 2, regular; ``period`` for Ec. 13."""
    return ElfParameters(
        code="rnc07",
        period=period or 1.0,
        sds=0.0,
        sd1=0.0,
        r=Q,
        a0=A0,
        soil=SOIL,
        importance_class="B",
        zone="C",
        use_period=period is not None,
        eccentricity_ratio=ECCENTRICITY,
    )


#: (case name, axis 0 = X / 1 = Y, period for Ec. 13 or None, eccentricity sign)
STATIC_CASES: tuple[tuple[str, int, float | None, int], ...] = (
    ("EQ X", 0, None, 0),
    ("EQ Y", 1, None, 0),
    ("EQ X T +e", 0, PERIOD_X, 1),
    ("EQ X T -e", 0, PERIOD_X, -1),
    ("EQ Y T +e", 1, PERIOD_Y, 1),
    ("EQ Y T -e", 1, PERIOD_Y, -1),
)


def build_example() -> Project:
    project = build_frame()
    masses = effective_nodal_masses(project)
    patterns: list[PlainLoadPattern] = []
    cases: list[StaticCase | ModalCase | ResponseSpectrumCase] = []
    for pid, (name, axis, period, sign) in enumerate(STATIC_CASES, start=1):
        result = equivalent_lateral_forces(project, axis, elf_parameters(period), masses=masses)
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
        name="RNC-07 reduced",
        kind="rnc07",
        a0=A0,
        zone="C",
        soil=SOIL,
        importance_class="B",
        reduction=Q,
        regularity="regular",
    )
    spectrum = target_to_case_spectrum(target, 1, units=project.meta.units)
    modal_id = len(cases) + 1
    cases.append(ModalCase(id=modal_id, name="Modal", n_modes=12))
    cases.append(
        ResponseSpectrumCase(
            id=modal_id + 1,
            name="RS X",
            modal_case_id=modal_id,
            spectrum_id=1,
            direction=1,
            combination="SRSS",
        )
    )
    cases.append(
        ResponseSpectrumCase(
            id=modal_id + 2,
            name="RS Y",
            modal_case_id=modal_id,
            spectrum_id=1,
            direction=2,
            combination="SRSS",
        )
    )
    return project.model_copy(
        update={
            "load_patterns": patterns,
            "target_spectra": [target],
            "spectra": [spectrum],
            "analyses": cases,
        }
    )


def main() -> None:
    project = build_example()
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
    main()
