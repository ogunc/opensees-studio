"""Three structures, defined once in SI (m, N, kg, s) and written in any unit system.

Between them they hold frames, a truss, a fibre section, joint masses (with
rotational mass), span loads (uniform, point, trapezoidal), a temperature load,
support springs and a zero-length spring, self weight, and static, modal,
pushover and time history cases. :func:`build` writes one of them in a unit
system: every number is the SI value times its dimension's scale, taken from
``core.units`` (length, force, mass, gravity), so the three are the same
structure in every system.

The solver tolerances are written in the system too (a displacement increment
in its length, an energy in its force times length): the same structure
converges in the same iterations, which is what makes a nonlinear run
comparable to the last digits.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from opensees_studio.core import (
    Concrete02,
    ElasticBeamColumn,
    ElasticSection,
    ElasticUniaxial,
    FiberSection,
    ForceBeamColumn,
    LinearTimeSeries,
    ModalCase,
    NodalLoad,
    Node,
    PathTimeSeries,
    PlainLoadPattern,
    Project,
    ProjectMeta,
    PushoverCase,
    RectangularPatch,
    StaticCase,
    Steel02,
    StraightLayer,
    TransientCase,
    TrussElement,
    UniformElementLoad,
    UniformExcitationPattern,
    UnitSystem,
    ZeroLengthElement,
)
from opensees_studio.core.loads import (
    PointElementLoad,
    TemperatureLoad,
    TrapezoidalElementLoad,
)
from opensees_studio.core.units import force_scale, gravity, length_scale, mass_scale

SI = UnitSystem.SI_M_N
G_SI = 9.80665


@dataclass(frozen=True)
class Scale:
    """How many of the target system's units one SI unit is."""

    length: float
    force: float
    mass: float
    gravity: float
    units: UnitSystem = SI

    @classmethod
    def to(cls, units: UnitSystem) -> Scale:
        return cls(
            units=units,
            length=length_scale(SI, units),
            force=force_scale(SI, units),
            mass=mass_scale(SI, units),
            gravity=gravity(units),
        )

    @property
    def stress(self) -> float:
        return self.force / self.length**2

    @property
    def moment(self) -> float:
        return self.force * self.length

    def area(self, value: float) -> float:
        return value * self.length**2

    def inertia(self, value: float) -> float:
        return value * self.length**4


# ── model 1: a 2D frame with a brace ──────────────────────────────────────
def frame_2d(s: Scale) -> Project:
    """A one-bay portal (X-Z plane) with a truss brace, springs and every span load."""
    L, F = s.length, s.force
    h, b = 3.0, 6.0
    nodes = [
        Node(id=1, coords=(0.0, 0.0, 0.0), restraint=(True, False, True, False, True, False)),
        Node(
            id=2,
            coords=(b * L, 0.0, 0.0),
            restraint=(True, False, False, False, False, False),
            spring=(0.0, 0.0, 5.0e7 * F / L, 0.0, 2.0e7 * s.moment, 0.0),
        ),
        Node(id=3, coords=(0.0, 0.0, h * L), mass=(4000 * s.mass, 0, 4000 * s.mass, 0, 0, 0)),
        Node(
            id=4,
            coords=(b * L, 0.0, h * L),
            mass=(4000 * s.mass, 0, 4000 * s.mass, 0, 50.0 * s.mass * L**2, 0),
        ),
    ]
    column = ElasticSection(
        id=1,
        E=2.0e11 * s.stress,
        A=s.area(0.012),
        Iz=s.inertia(2.5e-4),
        unit_weight=78500 * F / L**3,
    )
    beam = ElasticSection(
        id=2,
        E=2.0e11 * s.stress,
        A=s.area(0.010),
        Iz=s.inertia(3.0e-4),
        unit_weight=78500 * F / L**3,
    )
    elements = [
        ElasticBeamColumn(id=1, nodes=(1, 3), section_id=1, rho=94.2 * s.mass / L),
        ElasticBeamColumn(id=2, nodes=(2, 4), section_id=1, rho=94.2 * s.mass / L),
        ElasticBeamColumn(id=3, nodes=(3, 4), section_id=2, rho=78.5 * s.mass / L),
        TrussElement(id=4, nodes=(1, 4), area=s.area(1.5e-3), material_id=1, rho=11.8 * s.mass / L),
    ]
    gravity_loads = PlainLoadPattern(
        id=1,
        name="Loads",
        time_series_id=1,
        self_weight=1.0,
        nodal_loads=[NodalLoad(node_id=3, forces=(20e3 * F, 0, -10e3 * F, 0, 5e3 * s.moment, 0))],
        element_loads=[UniformElementLoad(element_id=3, wy=-12e3 * F / L)],
        point_loads=[PointElementLoad(element_id=3, py=-30e3 * F, x=0.3)],
        distributed_loads=[
            TrapezoidalElementLoad(
                element_id=1, x_start=0.2, x_end=0.9, wy_start=2e3 * F / L, wy_end=6e3 * F / L
            )
        ],
        temperature_loads=[
            TemperatureLoad(element_id=3, alpha=1.2e-5, uniform=25.0, gradient_y=10.0 / L)
        ],
    )
    record = [
        round(0.3 * np.sin(2 * np.pi * 1.7 * k * 0.01) * np.exp(-0.4 * k * 0.01), 6)
        for k in range(300)
    ]
    return Project(
        meta=ProjectMeta(name="Frame 2D"),
        ndm=2,
        ndf=3,
        nodes=nodes,
        materials=[ElasticUniaxial(id=1, E=2.0e11 * s.stress)],
        sections=[column, beam],
        elements=elements,
        time_series=[
            LinearTimeSeries(id=1),
            PathTimeSeries(id=2, dt=0.01, values=record, factor=s.gravity),
        ],
        load_patterns=[
            gravity_loads,
            UniformExcitationPattern(id=2, name="Ground", direction=1, accel_series_id=2),
        ],
        analyses=[
            StaticCase(id=1, name="Static", pattern_ids=[1]),
            ModalCase(id=2, name="Modal", n_modes=3),
            TransientCase(
                id=3,
                name="Ground motion",
                pattern_ids=[2],
                dt=0.01,
                n_steps=300,
                rayleigh_mode1_damping=0.05,
                algorithm="Linear",
                integrator="Newmark",
                integrator_params=(0.5, 0.25),
            ),
        ],
    )


# ── model 2: a fibre section cantilever pushed over ───────────────────────
def fibre_cantilever(s: Scale) -> Project:
    """A reinforced concrete column of fibres: gravity, then a pushover."""
    L, F = s.length, s.force
    height, side, cover, bar = 3.5, 0.5, 0.05, 4.9e-4
    half, core = side / 2 * L, (side / 2 - cover) * L
    fc = -30e6 * s.stress
    section = FiberSection(
        id=1,
        patches=[
            RectangularPatch(
                material_id=1, n_fib_y=12, n_fib_z=2, y_i=-half, z_i=-half, y_j=half, z_j=half
            )
        ],
        layers=[
            StraightLayer(
                material_id=2,
                n_bars=3,
                bar_area=s.area(bar),
                y_start=y,
                z_start=core,
                y_end=y,
                z_end=-core,
            )
            for y in (-core, core)
        ],
    )
    return Project(
        meta=ProjectMeta(name="Fibre cantilever"),
        ndm=2,
        ndf=3,
        nodes=[
            Node(id=1, coords=(0, 0, 0), restraint=(True, False, True, False, True, False)),
            Node(id=2, coords=(0, 0, height * L)),
        ],
        materials=[
            Concrete02(
                id=1,
                fpc=fc,
                epsc0=-0.002,
                fpcu=0.2 * fc,
                epsU=-0.01,
                lambda_=0.1,
                ft=-0.1 * fc,
                Ets=-0.1 * fc / 0.002,
            ),
            Steel02(id=2, Fy=420e6 * s.stress, E0=2.0e11 * s.stress, b=0.01),
        ],
        sections=[section],
        elements=[ForceBeamColumn(id=1, nodes=(1, 2), section_id=1, integration_points=5)],
        time_series=[LinearTimeSeries(id=1), LinearTimeSeries(id=2)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=2, forces=(0, 0, -900e3 * F, 0, 0, 0))],
            ),
            PlainLoadPattern(
                id=2,
                time_series_id=2,
                nodal_loads=[NodalLoad(node_id=2, forces=(10e3 * F, 0, 0, 0, 0, 0))],
            ),
        ],
        analyses=[
            StaticCase(
                id=1,
                name="Gravity",
                pattern_ids=[1],
                n_steps=10,
                load_factor_increment=0.1,
                algorithm="Newton",
                test="NormDispIncr",
                tolerance=1e-8 * L,
                max_iter=20,
            ),
            PushoverCase(
                id=2,
                name="Push",
                preload_case_ids=[1],
                pattern_ids=[2],
                control_node=2,
                control_dof=1,
                target_disp=0.035 * L,
                step_size=0.001 * L,
                base_nodes=[1],
                algorithm="Newton",
                test="EnergyIncr",
                tolerance=1e-14 * s.moment,
                max_iter=30,
            ),
        ],
    )


# ── model 3: a space frame on a zero-length spring ────────────────────────
def space_frame(s: Scale) -> Project:
    """A 3D one-bay, one-storey frame; one column stands on a six-way spring."""
    L, F, M = s.length, s.force, s.mass
    h, a, c = 3.2, 5.0, 4.0
    base = [(0, 0), (a, 0), (a, c), (0, c)]
    fixed = (True,) * 6
    nodes = [
        Node(id=i + 1, coords=(x * L, y * L, 0.0), restraint=fixed)
        for i, (x, y) in enumerate(base[:3])
    ]
    nodes.append(Node(id=4, coords=(0.0, c * L, 0.0)))  # on the spring
    nodes.append(Node(id=9, coords=(0.0, c * L, 0.0), restraint=fixed))  # the ground
    rot = 2500.0 * M * L**2
    nodes += [
        Node(
            id=5 + i,
            coords=(x * L, y * L, h * L),
            mass=(6000 * M, 6000 * M, 6000 * M, rot, rot, 2 * rot),
        )
        for i, (x, y) in enumerate(base)
    ]
    section = ElasticSection(
        id=1,
        E=3.0e10 * s.stress,
        A=s.area(0.16),
        Iz=s.inertia(2.1e-3),
        Iy=s.inertia(1.6e-3),
        G=1.25e10 * s.stress,
        J=s.inertia(3.2e-3),
    )
    columns = [ElasticBeamColumn(id=i + 1, nodes=(i + 1, i + 5), section_id=1) for i in range(4)]
    beams = [
        ElasticBeamColumn(id=5 + i, nodes=(5 + i, 5 + (i + 1) % 4), section_id=1) for i in range(4)
    ]
    springs = [ElasticUniaxial(id=1, E=4.0e8 * F / L), ElasticUniaxial(id=2, E=9.0e7 * s.moment)]
    spring = ZeroLengthElement(
        id=20, nodes=(9, 4), material_ids=(1, 1, 1, 2, 2, 2), dofs=(1, 2, 3, 4, 5, 6)
    )
    return Project(
        meta=ProjectMeta(name="Space frame"),
        ndm=3,
        ndf=6,
        nodes=nodes,
        materials=springs,
        sections=[section],
        elements=[*columns, *beams, spring],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                time_series_id=1,
                nodal_loads=[
                    NodalLoad(
                        node_id=6, forces=(40e3 * F, 15e3 * F, -20e3 * F, 0, 0, 8e3 * s.moment)
                    ),
                    NodalLoad(node_id=8, forces=(0, -25e3 * F, 0, 3e3 * s.moment, 0, 0)),
                ],
                element_loads=[
                    UniformElementLoad(element_id=5, wy=-9e3 * F / L),
                    UniformElementLoad(element_id=6, wz=-7e3 * F / L, wy=-2e3 * F / L),
                ],
            )
        ],
        analyses=[
            StaticCase(id=1, name="Static", pattern_ids=[1]),
            ModalCase(id=2, name="Modal", n_modes=4),
        ],
    )


MODELS: dict[str, Callable[[Scale], Project]] = {
    "frame_2d": frame_2d,
    "fibre_cantilever": fibre_cantilever,
    "space_frame": space_frame,
}


def build(name: str, units: UnitSystem) -> Project:
    """Model ``name`` written in ``units``."""
    project = MODELS[name](Scale.to(units))
    project.meta.units = units
    return project


# ── a steel portal for the design checks ──────────────────────────────────
def steel_portal(s: Scale) -> Project:
    """A 2D steel portal of AISC shapes on footings, for the steel and footing checks."""
    from opensees_studio.core.aisc import get_shape, shape_to_elastic_section
    from opensees_studio.core.design.footing import FootingDesign
    from opensees_studio.core.design.settings import DesignSettings

    L, F = s.length, s.force
    E, G = 2.0e11 * s.stress, 7.7e10 * s.stress
    units = s.units

    def section(section_id: int, name: str) -> ElasticSection:
        return shape_to_elastic_section(
            get_shape(name),
            elastic_modulus=E,
            shear_modulus=G,
            section_id=section_id,
            units=units,
            ndm=2,
        )

    def footing(node_id: int) -> FootingDesign:
        return FootingDesign(
            node_id=node_id,
            length_x=1.8 * L,
            width_y=1.6 * L,
            thickness=0.5 * L,
            column_x=0.4 * L,
            column_y=0.4 * L,
            soil_cover=0.6 * L,
            fc=25e6 * s.stress,
            fy=420e6 * s.stress,
            cover=0.075 * L,
            bar_x_diameter=0.016 * L,
            bar_x_spacing=0.2 * L,
            bar_y_diameter=0.016 * L,
            bar_y_spacing=0.2 * L,
            concrete_weight=23600 * F / L**3,
            soil_weight=18000 * F / L**3,
            bearing_allowable=150e3 * s.stress,
        )

    pinned = (True, False, True, False, False, False)
    return Project(
        meta=ProjectMeta(name="Steel portal"),
        ndm=2,
        ndf=3,
        nodes=[
            Node(id=1, coords=(0, 0, 0), restraint=pinned),
            Node(id=2, coords=(9.0 * L, 0, 0), restraint=pinned),
            Node(id=3, coords=(0, 0, 4.5 * L)),
            Node(id=4, coords=(9.0 * L, 0, 4.5 * L)),
        ],
        sections=[section(1, "W14X90"), section(2, "W21X44")],
        elements=[
            ElasticBeamColumn(id=1, nodes=(1, 3), section_id=1),
            ElasticBeamColumn(id=2, nodes=(2, 4), section_id=1),
            ElasticBeamColumn(id=3, nodes=(3, 4), section_id=2),
        ],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                name="Gravity and wind",
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=3, forces=(45e3 * F, 0, 0, 0, 0, 0))],
                element_loads=[UniformElementLoad(element_id=3, wy=-30e3 * F / L)],
            )
        ],
        analyses=[StaticCase(id=1, name="Strength", pattern_ids=[1])],
        design=DesignSettings(footings=[footing(1), footing(2)]),
    )


MODELS_FOR_DESIGN: dict[str, Callable[[Scale], Project]] = {"steel_portal": steel_portal}


def build_for_design(name: str, units: UnitSystem) -> Project:
    project = MODELS_FOR_DESIGN[name](Scale.to(units))
    project.meta.units = units
    return project
