"""The reference for span forces: the loaded member as one element, and split in ten.

A 3D frame of three fixed columns and two beams at 3 m: beam A along X (6 m)
and beam B along Y (4 m) meet at a corner column, so each one's bending puts
torsion into the other. Beam A carries a uniform load in both local planes;
beam B a point load at 0.35 of its span and a trapezoid from 0.2 to 0.8, both
also in both planes. In the split model each beam is ten elements carrying the
same loads, so the end forces of the pieces are the internal forces at the
tenths of the span, without any rebuilding from span loads.

:func:`span_errors` compares what the application reports along the single
element (:func:`~opensees_studio.services.element_forces.element_force_at`)
with those end forces, component by component.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import numpy as np

from opensees_studio.core import (
    ElasticBeamColumn,
    ElasticSection,
    LinearTimeSeries,
    Node,
    PlainLoadPattern,
    PointElementLoad,
    Project,
    ProjectMeta,
    TrapezoidalElementLoad,
    UniformElementLoad,
    UnitSystem,
)
from opensees_studio.services.element_forces import ForceComponent

FIXED = (True,) * 6
PIECES = 10
#: Beam -> (single element id, first piece id, node i, node j).
BEAMS = {"A": (10, 1001, 11, 12), "B": (20, 2001, 12, 13)}
COMPONENTS = (
    ForceComponent.V2,
    ForceComponent.V3,
    ForceComponent.T,
    ForceComponent.M2,
    ForceComponent.M3,
)
#: The reference tolerance: 1e-6 relative, or 1e-9 absolute near zero.
REL, ABS = 1e-6, 1e-9

# Local (x, y, z) loads on each beam.
UNIFORM_A = {"wy": -2.0, "wz": -10.0}
POINT_B = {"py": 3.0, "pz": -15.0, "x": 0.35}
TRAPEZOID_B = {
    "x_start": 0.2,
    "x_end": 0.8,
    "wy_start": 1.0,
    "wy_end": 0.0,
    "wz_start": -4.0,
    "wz_end": -8.0,
}

_COORDS = {
    1: (0.0, 0.0, 0.0),
    2: (6.0, 0.0, 0.0),
    3: (6.0, 4.0, 0.0),
    11: (0.0, 0.0, 3.0),
    12: (6.0, 0.0, 3.0),
    13: (6.0, 4.0, 3.0),
}


@dataclass
class Frame:
    """A built frame and what its beams are made of."""

    project: Project
    split: bool

    def pieces(self, beam: str) -> list[int]:
        single, first, _, _ = BEAMS[beam]
        return [first + k for k in range(PIECES)] if self.split else [single]


def frame(split: bool, *, section_id: int = 1) -> Frame:
    """The frame without loads or cases; beams in ten pieces when ``split``."""
    nodes = [
        Node(id=nid, coords=xyz, restraint=FIXED if xyz[2] == 0.0 else (False,) * 6)
        for nid, xyz in _COORDS.items()
    ]
    elements: list[Any] = [
        ElasticBeamColumn(id=1, nodes=(1, 11), section_id=section_id),
        ElasticBeamColumn(id=2, nodes=(2, 12), section_id=section_id),
        ElasticBeamColumn(id=3, nodes=(3, 13), section_id=section_id),
    ]
    for single, first, n_i, n_j in BEAMS.values():
        if not split:
            elements.append(ElasticBeamColumn(id=single, nodes=(n_i, n_j), section_id=section_id))
            continue
        a, b = np.asarray(_COORDS[n_i]), np.asarray(_COORDS[n_j])
        chain = [n_i]
        for k in range(1, PIECES):
            nid = first + 100 + k
            nodes.append(Node(id=nid, coords=tuple(float(v) for v in a + (b - a) * k / PIECES)))
            chain.append(nid)
        chain.append(n_j)
        for k in range(PIECES):
            elements.append(
                ElasticBeamColumn(
                    id=first + k, nodes=(chain[k], chain[k + 1]), section_id=section_id
                )
            )
    project = Project(
        meta=ProjectMeta(units=UnitSystem.SI_M_KN),
        ndm=3,
        ndf=6,
        nodes=nodes,
        sections=[
            ElasticSection(id=1, E=2.0e8, A=0.02, Iz=2.0e-4, Iy=1.0e-4, G=8.0e7, J=1.0e-4),
            ElasticSection(id=2, E=2.0e8, A=0.03, Iz=3.0e-4, Iy=1.5e-4, G=8.0e7, J=1.5e-4),
        ],
        elements=elements,
        time_series=[LinearTimeSeries(id=1)],
    )
    return Frame(project, split)


def span_pattern(
    built: Frame,
    pid: int,
    *,
    scale: float = 1.0,
    series: int = 1,
    beams: tuple[str, ...] = ("A", "B"),
) -> PlainLoadPattern:
    """The span loads of ``beams`` (times ``scale``) as one pattern of ``built``."""
    pattern = PlainLoadPattern(id=pid, name=f"SPAN{pid}", time_series_id=series)
    if "B" in beams:
        _beam_b_loads(built, pattern, scale)
    for eid in built.pieces("A") if "A" in beams else []:
        pattern.element_loads.append(
            UniformElementLoad(element_id=eid, **{k: scale * v for k, v in UNIFORM_A.items()})
        )
    return pattern


def _beam_b_loads(built: Frame, pattern: PlainLoadPattern, scale: float) -> None:
    pieces = built.pieces("B")
    n = len(pieces)
    x = POINT_B["x"]
    k = min(int(x * n), n - 1)
    pattern.point_loads.append(
        PointElementLoad(
            element_id=pieces[k],
            px=0.0,
            py=scale * POINT_B["py"],
            pz=scale * POINT_B["pz"],
            x=x * n - k,
        )
    )
    t = TRAPEZOID_B
    for k, eid in enumerate(pieces):
        a, b = k / n, (k + 1) / n
        lo, hi = max(a, t["x_start"]), min(b, t["x_end"])
        if hi <= lo:
            continue

        def at(s: float, key: str) -> float:
            f = (s - t["x_start"]) / (t["x_end"] - t["x_start"])
            return scale * (t[f"{key}_start"] + (t[f"{key}_end"] - t[f"{key}_start"]) * f)

        pattern.distributed_loads.append(
            TrapezoidalElementLoad(
                element_id=eid,
                x_start=min(max((lo - a) * n, 0.0), 1.0),
                x_end=min(max((hi - a) * n, 0.0), 1.0),
                wy_start=at(lo, "wy"),
                wy_end=at(hi, "wy"),
                wz_start=at(lo, "wz"),
                wz_end=at(hi, "wz"),
            )
        )


def reference_values(
    built: Frame, results: Any, beam: str, component: ForceComponent, row: int
) -> np.ndarray:
    """The internal force at the tenths of ``beam`` from the pieces' end forces (split model)."""
    from opensees_studio.services.element_forces import element_force_curve

    out = []
    for eid in built.pieces(beam):
        curve = element_force_curve(
            built.project, results, eid, component, step=row, stations=False
        )
        assert curve is not None, eid
        out.append(curve[1][0])
    out.append(curve[1][-1])
    return np.asarray(out)


def reported_values(
    built: Frame, results: Any, beam: str, component: ForceComponent, row: int
) -> np.ndarray:
    """What the application reports at the tenths of the single element of ``beam``."""
    from opensees_studio.services.element_forces import element_force_at

    (eid,) = built.pieces(beam)
    fractions = np.linspace(0.0, 1.0, PIECES + 1)
    values = element_force_at(built.project, results, eid, component, fractions, step=row)
    assert values is not None
    return values


def span_errors(
    single: Frame,
    single_results: Any,
    split: Frame,
    split_results: Any,
    *,
    row: int = -1,
    split_row: int | None = None,
    reported: Callable[..., np.ndarray] = reported_values,
) -> dict[tuple[str, str], float]:
    """``{(beam, component): largest error}`` with the error relative where the value is not ~0."""
    split_row = row if split_row is None else split_row
    out: dict[tuple[str, str], float] = {}
    for beam in BEAMS:
        for component in COMPONENTS:
            got = reported(single, single_results, beam, component, row)
            want = reference_values(split, split_results, beam, component, split_row)
            scale = max(float(np.max(np.abs(want))), 1.0)
            err = np.abs(got - want) / np.maximum(np.abs(want), scale * 1e-3)
            out[(beam, component.name)] = float(np.max(err))
    return out


def assert_matches(
    single: Frame,
    single_results: Any,
    split: Frame,
    split_results: Any,
    *,
    row: int = -1,
    split_row: int | None = None,
) -> None:
    """Every component of both beams within 1e-6 relative (1e-9 absolute near zero)."""
    split_row = row if split_row is None else split_row
    for beam in BEAMS:
        for component in COMPONENTS:
            got = reported_values(single, single_results, beam, component, row)
            want = reference_values(split, split_results, beam, component, split_row)
            np.testing.assert_allclose(
                got, want, rtol=REL, atol=ABS, err_msg=f"beam {beam} {component.name} row {row}"
            )


def midspan(built: Frame, results: Any, beam: str, component: ForceComponent, row: int) -> float:
    """The value at the middle of ``beam``: the reference (split) or what is reported (single)."""
    if built.split:
        return float(reference_values(built, results, beam, component, row)[PIECES // 2])
    return float(reported_values(built, results, beam, component, row)[PIECES // 2])


# ──────────────────────────── the cases ────────────────────────────
#: Lateral push at the corner joint where both beams meet, as a nodal load.
CORNER = 12


def _lateral(pid: int, fx: float, series: int = 1) -> PlainLoadPattern:
    from opensees_studio.core import NodalLoad

    return PlainLoadPattern(
        id=pid,
        name=f"LATERAL{pid}",
        time_series_id=series,
        nodal_loads=[NodalLoad(node_id=CORNER, forces=(fx, 0.0, 0.0, 0.0, 0.0, 0.0))],
    )


def static_case(split: bool) -> Frame:
    """Two factored patterns of span loads, a lateral load, four load steps."""
    from opensees_studio.core import StaticCase

    built = frame(split)
    built.project.load_patterns = [
        span_pattern(built, 1),
        span_pattern(built, 2, scale=0.5, beams=("A",)),
        _lateral(3, 8.0),
    ]
    built.project.analyses = [
        StaticCase(
            id=1,
            name="Static",
            pattern_ids=[1, 2, 3],
            pattern_factors=[1.2, 1.6, 1.0],
            n_steps=4,
            load_factor_increment=0.25,
        )
    ]
    return built


def load_control_case(split: bool) -> Frame:
    """A load-controlled push: span loads and a lateral load, Newton, ten steps."""
    from opensees_studio.core import StaticCase

    built = frame(split)
    built.project.load_patterns = [span_pattern(built, 1), _lateral(2, 20.0)]
    built.project.analyses = [
        StaticCase(
            id=1,
            name="Load control",
            pattern_ids=[1, 2],
            n_steps=10,
            load_factor_increment=0.1,
            algorithm="Newton",
        )
    ]
    return built


def tendon_case(split: bool) -> Frame:
    """A draped tendon in beam A, with friction, wobble and a long-term loss.

    The split model carries the tendon's equivalent loads (core.prestress) of the
    single member: the anchorage forces at the two joints and the same pressure
    and friction along every piece.
    """
    from opensees_studio.core import NodalLoad, StaticCase, TendonLoad
    from opensees_studio.core.prestress import tendon_equivalent_loads

    tendon = TendonLoad(
        element_id=BEAMS["A"][0],
        force=400.0,
        e_i=0.05,
        e_mid=-0.12,
        e_j=0.02,
        friction=0.2,
        wobble=0.002,
        long_term_loss=0.15,
    )
    single = frame(False)
    node_i, load_i, node_j, load_j, along = tendon_equivalent_loads(single.project, tendon)
    built = frame(split)
    pattern = PlainLoadPattern(id=1, name="PT", time_series_id=1)
    if split:
        pattern.nodal_loads = [
            NodalLoad(node_id=node_i, forces=tuple(float(v) for v in load_i)),
            NodalLoad(node_id=node_j, forces=tuple(float(v) for v in load_j)),
        ]
        pattern.element_loads = [
            UniformElementLoad(element_id=eid, wx=along.wx, wy=along.wy, wz=along.wz)
            for eid in built.pieces("A")
        ]
    else:
        pattern.tendon_loads = [tendon]
    built.project.load_patterns = [pattern, span_pattern(built, 2, beams=("B",))]
    built.project.analyses = [
        StaticCase(id=1, name="Prestress", pattern_ids=[1, 2], pattern_factors=[1.1, 1.3])
    ]
    return built


def staged_case(split: bool, *, self_weight: bool = False, moved: bool = False) -> Frame:
    """Three stages: a separate portal D loaded; beam B built and loaded; beam A loaded, pushed.

    Stage 1 loads only portal D (columns at y = 10, its own beam), so the joints of
    beam B have not moved when B is built in stage 2. Stage 3 adds the span load of
    beam A and a lateral load at the corner, where B already stands. With ``moved``
    the lateral load comes in stage 1 instead: B is built on a corner that has
    already moved, and must still start stress-free on its design chord, as one
    element and as ten.
    """
    from opensees_studio.core import ConstructionStage, Group, StagedCase

    built = frame(split)
    project = built.project
    project.nodes += [
        Node(id=4, coords=(0.0, 10.0, 0.0), restraint=FIXED),
        Node(id=5, coords=(6.0, 10.0, 0.0), restraint=FIXED),
        Node(id=14, coords=(0.0, 10.0, 3.0)),
        Node(id=15, coords=(6.0, 10.0, 3.0)),
    ]
    project.elements += [
        ElasticBeamColumn(id=4, nodes=(4, 14), section_id=1),
        ElasticBeamColumn(id=5, nodes=(5, 15), section_id=1),
        ElasticBeamColumn(id=30, nodes=(14, 15), section_id=1),
    ]
    project.groups = [Group(id=1, name="Beam B", element_ids=built.pieces("B"))]
    portal_d = PlainLoadPattern(
        id=1,
        name="D",
        time_series_id=1,
        element_loads=[UniformElementLoad(element_id=30, wy=1.5, wz=-6.0)],
    )
    project.load_patterns = [
        portal_d,
        span_pattern(built, 2, beams=("B",)),
        span_pattern(built, 3, beams=("A",)),
        _lateral(4, 6.0),
    ]
    stage_two = [2]
    if self_weight:
        # A stage weighs what it builds: this pattern, applied with beam B, weighs B only.
        for section in project.sections:
            section.unit_weight = 25.0
        project.load_patterns.append(
            PlainLoadPattern(id=5, name="WEIGHT", time_series_id=1, self_weight=1.0)
        )
        stage_two.append(5)
    project.analyses = [
        StagedCase(
            id=1,
            name="Staged",
            stages=[
                ConstructionStage(name="Portal D", pattern_ids=[1, 4] if moved else [1], n_steps=2),
                ConstructionStage(name="Beam B", add_group_ids=[1], pattern_ids=stage_two),
                ConstructionStage(name="Beam A", pattern_ids=[3] if moved else [3, 4], n_steps=3),
            ],
        )
    ]
    return built


def pushover_case(split: bool) -> Frame:
    """Gravity preload of span loads, then a push whose reference pattern is on the spans too."""
    from opensees_studio.core import PushoverCase, StaticCase

    built = frame(split)
    reference = span_pattern(built, 2, scale=0.2)
    reference.nodal_loads = _lateral(9, 10.0).nodal_loads
    built.project.load_patterns = [span_pattern(built, 1), reference]
    built.project.analyses = [
        StaticCase(id=1, name="Gravity", pattern_ids=[1], n_steps=2, load_factor_increment=0.5),
        PushoverCase(
            id=2,
            name="Push",
            pattern_ids=[2],
            preload_case_ids=[1],
            control_node=CORNER,
            control_dof=1,
            target_disp=0.012,
            step_size=0.001,
        ),
    ]
    return built


def transient_case(split: bool) -> Frame:
    """Span loads ramped in time (a Linear series) on a frame with lumped masses."""
    from opensees_studio.core import TransientCase

    built = frame(split)
    for node in built.project.nodes:
        if node.id in (11, 12, 13):  # the joints only: the pieces' nodes carry no mass
            node.mass = (2.0, 2.0, 2.0, 0.0, 0.0, 0.0)
    built.project.load_patterns = [span_pattern(built, 1), _lateral(2, 5.0)]
    built.project.analyses = [
        TransientCase(
            id=1,
            name="Ramp",
            pattern_ids=[1, 2],
            dt=0.01,
            n_steps=30,
            integrator="Newmark",
            integrator_params=(0.5, 0.25),
        )
    ]
    return built


def solve(built: Frame, case_id: int = 1) -> Any:
    """Run one case of ``built``."""
    from opensees_studio.services.opensees_runner import OpenSeesRunner

    case = next(c for c in built.project.analyses if c.id == case_id)
    return OpenSeesRunner(built.project).run(case)
