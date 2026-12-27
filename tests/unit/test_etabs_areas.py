"""ETABS walls, floors, mass source, modal and spectrum cases from a ``.e2k``.

The fixture is hand-written (no file ETABS saved enters the repository): two
storeys of six concrete columns, beams round two 240 in bays, a 10 in wall on
grid line 1 at x = 0, one 6 in floor over both bays on each storey, a load set,
a mass source, a modal case and spectrum cases on a tabulated spectrum and on
a code spectrum.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from opensees_studio.core.analysis import ModalCase, ResponseSpectrumCase
from opensees_studio.core.geometry.elements import ShellMITC4Element
from opensees_studio.core.loads import PlainLoadPattern
from opensees_studio.core.units import UnitSystem
from opensees_studio.core.wall_segments import wall_segments
from opensees_studio.services.etabs_floors import SLAB_PATTERN
from opensees_studio.services.etabs_text import import_e2k, inside, parse_e2k
from tests.e2k_text import MAT_ON_SPRINGS, WALLS_FLOORS, write_e2k


@pytest.fixture(scope="module")
def fixture(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return write_e2k(tmp_path_factory.mktemp("e2k"), "walls_floors", WALLS_FLOORS)


@pytest.fixture(scope="module")
def imported(fixture: Path):  # type: ignore[no-untyped-def]
    return import_e2k(fixture)


def _pattern(project, name: str) -> PlainLoadPattern:  # type: ignore[no-untyped-def]
    pattern = next(p for p in project.load_patterns if p.name == name)
    assert isinstance(pattern, PlainLoadPattern)
    return pattern


def test_an_area_record_keeps_its_points_and_storey_offsets() -> None:
    e2k = parse_e2k('$ AREA CONNECTIVITIES\n  AREA "W1" PANEL 4 "1" "6" "6" "1" 1 1 0 0\n')
    (record,) = e2k.records("AREA CONNECTIVITIES", "AREA")
    assert record.kind == "PANEL"
    assert record.names == ["W1", "1", "6", "6", "1"]
    assert record.numbers == ["4", "1", "1", "0", "0"]


def test_repeated_keys_are_kept_in_order() -> None:
    e2k = parse_e2k('$ FUNCTIONS\n  FUNCTION "F" TIMEVAL 0 VALUE 1 TIMEVAL 2 VALUE 3\n')
    (record,) = e2k.records("FUNCTIONS")
    assert record.pairs == [("TIMEVAL", "0"), ("VALUE", "1"), ("TIMEVAL", "2"), ("VALUE", "3")]


def test_a_point_on_an_edge_or_inside_counts_as_inside() -> None:
    square = [(0.0, 0.0), (2.0, 0.0), (2.0, 2.0), (0.0, 2.0)]
    assert inside((1.0, 1.0), square, 1e-9)
    assert inside((2.0, 1.0), square, 1e-9)
    assert not inside((3.0, 1.0), square, 1e-9)


def test_each_storey_of_a_wall_is_a_shell_that_run_meshes(imported) -> None:  # type: ignore[no-untyped-def]
    project = imported.project
    shells = [e for e in project.elements if isinstance(e, ShellMITC4Element)]
    assert len(shells) == 2
    coords = {n.id: n.coords for n in project.nodes}
    assert {coords[n][0] for s in shells for n in s.nodes} == {0.0}  # on grid line x = 0
    assert {coords[n][2] for n in shells[0].nodes} == {0.0, 168.0}
    assert all(s.mesh_size == pytest.approx(1 / 0.0254) for s in shells)  # 1 m in inches


def test_the_walls_keep_their_pier_labels(imported) -> None:  # type: ignore[no-untyped-def]
    piers = [(s.label, s.storey, s.kind) for s in wall_segments(imported.project)]
    assert piers == [("P1", "Story1", "pier"), ("P1", "Story2", "pier")]


def test_a_floor_over_two_bays_loads_both(imported) -> None:  # type: ignore[no-untyped-def]
    live = _pattern(imported.project, "Live")
    assert len(live.floor_loads) == 4  # two bays on each of two storeys
    assert {load.value for load in live.floor_loads} == {0.0004}


def test_a_load_set_goes_into_its_patterns(imported) -> None:  # type: ignore[no-untyped-def]
    finishes = _pattern(imported.project, "SDead")
    assert [load.value for load in finishes.floor_loads] == [0.0001, 0.0001]  # Story1 only


def test_a_wall_load_is_a_pressure_on_its_shells(imported) -> None:  # type: ignore[no-untyped-def]
    wind = _pattern(imported.project, "Wind")
    assert [(s.value, s.direction) for s in wind.surface_loads] == [(0.0002, "X")] * 2


def test_the_slab_weight_joins_the_cases_with_self_weight(imported) -> None:  # type: ignore[no-untyped-def]
    project = imported.project
    slab = _pattern(project, SLAB_PATTERN)
    assert [load.value for load in slab.floor_loads] == pytest.approx([6 * 8.68e-5] * 4)
    cases = {c.name: c for c in project.analyses}
    names = {p.id: p.name for p in project.load_patterns}
    assert [names[i] for i in cases["Dead"].pattern_ids] == ["Dead", SLAB_PATTERN]
    assert [names[i] for i in cases["Live"].pattern_ids] == ["Live"]
    assert [names[i] for i in cases["1.4D"].pattern_ids] == [
        "Dead x 1.4",
        "Live x 1.4",
        f"{SLAB_PATTERN} x 1.4",
    ]
    # A case's scale factor reaches the floor loads of its copy of the pattern.
    copy = _pattern(project, "Live x 1.4")
    assert [load.value for load in copy.floor_loads] == pytest.approx([0.00056] * 4)


def test_the_floor_ties_its_storey_into_one_diaphragm(imported) -> None:  # type: ignore[no-untyped-def]
    project = imported.project
    assert len(project.diaphragms) == 2
    assert all(len(d.constrained_nodes) == 5 for d in project.diaphragms)  # six joints


def test_a_floor_without_a_diaphragm_is_made_rigid_in_its_plane(tmp_path: Path) -> None:
    # ETABS stiffens a deck or slab in its plane whether or not DIAPH is given.
    text = WALLS_FLOORS
    old = 'AREAASSIGN  "F1"  "Story2"  SECTION "Slab6"  DIAPH "D1"'
    assert old in text
    path = tmp_path / "no_diaph.e2k"
    path.write_text(
        text.replace(old, 'AREAASSIGN  "F1"  "Story2"  SECTION "Slab6"'), encoding="utf-8"
    )
    imported = import_e2k(path)
    assert len(imported.project.diaphragms) == 2
    assert all(len(d.constrained_nodes) == 5 for d in imported.project.diaphragms)
    assert any("1 floor(s) without a diaphragm" in note for note in imported.notes)


def test_the_mass_source_counts_its_patterns_and_the_slab(imported) -> None:  # type: ignore[no-untyped-def]
    project = imported.project
    source = project.mass_source
    assert source is not None and not source.element_self_mass
    names = {p.id: p.name for p in project.load_patterns}
    assert [(names[e.pattern_id], e.factor) for e in source.patterns] == [
        ("SDead", 1.0),
        ("Live", 0.25),
        (SLAB_PATTERN, 1.0),
    ]


def test_modal_and_spectrum_cases_come_across(imported) -> None:  # type: ignore[no-untyped-def]
    project = imported.project
    cases = {c.name: c for c in project.analyses}
    modal = cases["Modal"]
    assert isinstance(modal, ModalCase) and modal.n_modes == 6
    x, y = cases["SpecX"], cases["SpecY"]
    assert isinstance(x, ResponseSpectrumCase) and isinstance(y, ResponseSpectrumCase)
    assert (x.direction, x.combination, x.modal_case_id) == (1, "CQC", modal.id)
    assert (y.direction, y.combination) == (2, "SRSS")
    (spectrum,) = project.spectra
    assert spectrum.periods[1:] == [0.5, 1.0, 3.0]
    assert spectrum.accelerations[1] == pytest.approx(386.09)


def test_what_cannot_come_across_is_counted(imported) -> None:  # type: ignore[no-untyped-def]
    assert "SpecCode" not in {c.name for c in imported.project.analyses}
    assert imported.dropped["null area object"] == 1
    assert imported.dropped["spectrum case on a function that was not imported"] == 1
    assert (
        imported.dropped["spectrum function of type ASCE 7-16 (only tabulated user spectra)"] == 1
    )


def test_a_floor_on_an_area_spring_is_a_shell_on_its_spring_bed(tmp_path: Path) -> None:
    imported = import_e2k(write_e2k(tmp_path, "mat_on_springs", MAT_ON_SPRINGS))
    project = imported.project
    (mat,) = [e for e in project.elements if isinstance(e, ShellMITC4Element)]
    assert mat.mesh_size is not None
    (spring,) = project.area_springs
    assert spring.element_id == mat.id
    # 20000 kN/m³ in the file's kN and m, soil under the mat, which lifts off freely.
    assert project.meta.units is UnitSystem.SI_M_KN
    assert spring.stiffness == pytest.approx(20000.0)
    assert (spring.direction, spring.side, spring.behaviour) == (
        "normal",
        "negative",
        "compression",
    )
    # The corners were given clockwise: the shell turns them so its normal is +Z.
    xyz = [next(n.coords for n in project.nodes if n.id == k) for k in mat.nodes]
    twice_area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(xyz, xyz[1:] + xyz[:1], strict=True))
    assert twice_area > 0
    assert not imported.dropped
    assert not any("no vertical support" in note for note in imported.notes)


def test_a_preset_p_delta_becomes_the_preload_of_the_modal_case(tmp_path: Path) -> None:
    from opensees_studio.core.analysis import StaticCase
    from opensees_studio.services.etabs_pdelta import PRESET_CASE

    text = WALLS_FLOORS.replace(
        "$ LOAD CASES",
        '$ ANALYSIS OPTIONS\n  PDELTA  METHOD "ITERATIVE"  TOL 0.0002\n'
        '  PDELTA  LOAD "Dead"  FACTOR 1.2\n  PDELTA  LOAD "Live"  FACTOR 1\n\n$ LOAD CASES',
    )
    path = tmp_path / "p_delta.e2k"
    path.write_text(text, encoding="utf-8")
    imported = import_e2k(path)
    project = imported.project
    (preset,) = [c for c in project.analyses if c.name == PRESET_CASE]
    assert isinstance(preset, StaticCase) and preset.p_delta
    names = {p.id: p.name for p in project.load_patterns}
    loads = dict(zip((names[i] for i in preset.pattern_ids), preset.pattern_factors, strict=True))
    # Dead carries self weight, so the slab's weight joins it at Dead's factor.
    assert loads == {"Dead": 1.2, "Live": 1.0, SLAB_PATTERN + " x 1.2": 1.0}
    (modal,) = [c for c in project.analyses if isinstance(c, ModalCase)]
    assert modal.preload_case_ids == [preset.id]
    # Every linear static case on the preset reports its own loads on that stiffness.
    statics = [c for c in project.analyses if isinstance(c, StaticCase) and c is not preset]
    assert statics and all(c.preload_case_ids == [preset.id] and c.exclude_preload for c in statics)
    assert any(PRESET_CASE in note for note in imported.notes)
