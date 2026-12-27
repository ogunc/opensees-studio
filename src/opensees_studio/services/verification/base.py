"""What a verification case is, and the small models most cases start from.

A :class:`Case` builds a model with the public ``core`` API, solves it with the
runner the application uses and returns :class:`Check` objects: a computed
quantity beside its closed-form or published reference and the largest relative
error accepted.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

from opensees_studio.services.verification.sources import Citation

#: While ``recording`` runs: every project solved, in order, each one once.
_solved: list[Any] | None = None


@dataclass(frozen=True)
class Check:
    """One compared quantity."""

    quantity: str
    unit: str
    computed: float
    reference: float
    tolerance: float
    """Largest relative error accepted."""

    @property
    def error(self) -> float:
        if self.reference == 0.0:
            return abs(self.computed)
        return abs(self.computed - self.reference) / abs(self.reference)

    @property
    def passed(self) -> bool:
        return self.error <= self.tolerance


@dataclass(frozen=True)
class Case:
    """A verification case: a model, a reference and the quantities compared."""

    key: str
    title: str
    group: str
    reference: str
    """Where the closed form comes from."""
    model: str
    """What is built, in Markdown."""
    run: Callable[[], list[Check]]
    source: tuple[Citation, ...]
    """The publications the reference comes from; empty when it is derived here."""
    read: str = ""
    """Where the application shows the compared quantities, once the model is open."""
    models: tuple[str, ...] = ("",)
    """What tells apart the models the case solves, in the order it solves them."""


@dataclass
class Outcome:
    case: Case
    checks: list[Check] = field(default_factory=list)
    error: str = ""

    @property
    def passed(self) -> bool:
        return not self.error and all(check.passed for check in self.checks)


E = 200e9  # Pa

G = 77e9  # Pa

NU = 0.3


@contextmanager
def recording() -> Iterator[list[Any]]:
    """Collect the projects that :func:`run_case` solves inside the ``with`` block.

    The project itself is kept, not a copy, so at the end it has every case the
    verification added to it.
    """
    global _solved
    _solved = []
    try:
        yield _solved
    finally:
        _solved = None


def run_case(project: Any, case: Any) -> Any:
    from opensees_studio.services.opensees_runner import OpenSeesRunner

    if _solved is not None and not any(project is known for known in _solved):
        _solved.append(project)
    project.validate_references()
    return OpenSeesRunner(project).run(case)


def frame_2d(
    nodes: list[tuple[float, float]],
    *,
    restraints: dict[int, tuple[bool, bool, bool]],
    area: float,
    inertia: float,
    shear_area: float | None = None,
    rho: float = 0.0,
    masses: dict[int, float] | None = None,
    geom_transf: str = "Linear",
) -> Any:
    """A 2D frame in the X-Z plane: consecutive nodes joined by members, ids from 1."""
    from opensees_studio.core import ElasticBeamColumn, ElasticSection, Node, Project

    built = []
    for k, (x, z) in enumerate(nodes, start=1):
        fixed = restraints.get(k, (False, False, False))
        mass = (masses or {}).get(k, 0.0)
        built.append(
            Node(
                id=k,
                coords=(x, 0.0, z),
                restraint=(fixed[0], False, fixed[1], False, fixed[2], False),
                mass=(mass, 0.0, mass, 0.0, 0.0, 0.0),
            )
        )
    section = ElasticSection(
        id=1,
        name="S",
        E=E,
        A=area,
        Iz=inertia,
        G=G if shear_area is not None else None,
        As2=shear_area,
    )
    elements: list[Any] = [
        ElasticBeamColumn(
            id=k,
            nodes=(k, k + 1),
            section_id=1,
            rho=rho,
            consistent_mass=rho > 0,
            geom_transf=geom_transf,  # type: ignore[arg-type]
        )
        for k in range(1, len(nodes))
    ]
    return Project(ndm=2, ndf=3, nodes=built, sections=[section], elements=elements)


def static(project: Any, pattern: Any, **case_options: Any) -> Any:
    from opensees_studio.core import LinearTimeSeries, StaticCase

    project.time_series.append(LinearTimeSeries(id=1, name="Ramp"))
    project.load_patterns.append(pattern)
    case = StaticCase(id=1, name="Static", pattern_ids=[pattern.id], **case_options)
    project.analyses.append(case)
    return run_case(project, case)


def spring_mass(materials: list[Any], *, mass: float = 0.0, nodes: int = 2) -> Any:
    """Masses in a row along X, each held to the previous one by one bar per material.

    A bar is a unit length and a unit area, so a material's stress is the force of
    its spring and its strain the elongation. Only the X displacements are free.
    """
    from opensees_studio.core import Node, Project, TrussElement

    joints = [
        Node(
            id=k,
            coords=(float(k - 1), 0.0, 0.0),
            restraint=(k == 1, False, True, False, False, False),
            mass=(mass if k > 1 else 0.0, 0.0, 0.0, 0.0, 0.0, 0.0),
        )
        for k in range(1, nodes + 1)
    ]
    bars: list[Any] = [
        TrussElement(
            id=len(materials) * (k - 1) + m, nodes=(k, k + 1), area=1.0, material_id=mat.id
        )
        for k in range(1, nodes)
        for m, mat in enumerate(materials, start=1)
    ]
    return Project(ndm=2, ndf=2, nodes=joints, materials=materials, elements=bars)
