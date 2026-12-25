"""Pier and spandrel forces of a coupled shell wall against statics (examples/coupled_shell_wall)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core.wall_segments import wall_segments
from opensees_studio.services import load_project
from opensees_studio.services.combination import combine_results
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.result_store import load_results, write_results
from opensees_studio.services.wall_forces import wall_force_table, wall_forces

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "coupled_shell_wall.osmodel"
LEVELS = [f"Story{k}" for k in range(1, 6)]


@pytest.fixture(scope="module")
def run():  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLE)
    results = {c.id: OpenSeesRunner(project).run(c) for c in project.analyses}
    segments = {(s.label, s.storey): s for s in wall_segments(project)}
    return project, results, segments


def _rows(run, case: int, label: str, storey: str) -> np.ndarray:  # type: ignore[no-untyped-def]
    project, results, segments = run
    rows = wall_forces(project, results[case])[segments[(label, storey)].key]
    return rows.reshape(-1, 6) / 1000.0  # kN, m


def test_the_example_has_two_piers_and_a_spandrel_per_storey(run) -> None:  # type: ignore[no-untyped-def]
    _project, _results, segments = run
    assert set(segments) == {(label, s) for label in ("P1", "P2", "S1") for s in LEVELS}
    first = segments[("P1", "Story1")]
    assert (first.start.length, first.start.thickness) == pytest.approx((3.0, 0.25))
    assert first.span == pytest.approx(3.2)
    beam = segments[("S1", "Story1")]
    assert (beam.start.length, beam.span) == pytest.approx((1.0, 1.5))


def test_the_storey_shear_goes_through_the_piers(run) -> None:  # type: ignore[no-untyped-def]
    """Below the door head the two piers carry the whole earthquake above, at every cut."""
    forces = [900.0 * k / 15.0 for k in range(1, 6)]
    for k, storey in enumerate(LEVELS):
        above = sum(forces[k:])
        shears = [_rows(run, 3, label, storey)[:, 1] for label in ("P1", "P2")]
        total = shears[0] + shears[1]
        # Every cut in the clear height of the door (0 to 1.65 m), exactly.
        assert total[:4] == pytest.approx(np.full(4, -above), rel=1e-6)
        # At the floor line the beam's push cancels out; its two inner joints hold 2/16 of
        # the floor's load, which the roof beam brings to the piers just below the cut.
        inner = forces[k] * 2.0 / 16.0
        if storey == "Story5":
            assert total[-1] == pytest.approx(-(above - inner), rel=1e-6)
        else:
            assert total[-1] == pytest.approx(-above, rel=0.06)


def test_the_overturning_moment_is_the_pier_moments_and_the_couple(run) -> None:  # type: ignore[no-untyped-def]
    left, right = _rows(run, 3, "P1", "Story1")[0], _rows(run, 3, "P2", "Story1")[0]
    overturning = sum(900.0 * k / 15.0 * 3.2 * k for k in range(1, 6))
    # Axes: 1 up, 2 = +X. Piers centred at x = 1.5 and 6.25, P in compression.
    assert left[0] + right[0] == pytest.approx(0.0, abs=1e-6)
    couple = right[0] * (6.25 - 1.5)
    assert -(left[5] + right[5]) + couple == pytest.approx(overturning, rel=1e-6)


def test_the_beams_shears_add_up_to_the_axial_force_of_the_pier(run) -> None:  # type: ignore[no-untyped-def]
    axial = _rows(run, 3, "P1", "Story1")[0, 0]
    shears = sum(_rows(run, 3, "S1", s)[0, 1] for s in LEVELS)
    assert axial == pytest.approx(shears, rel=1e-6)
    beam = _rows(run, 3, "S1", "Story2")
    # No load across the beam: constant shear, M linear over the clear span, less the
    # couple of the floor's horizontal load (2/16 of 120 kN) on its top edge.
    assert beam[0, 1] == pytest.approx(beam[-1, 1], rel=1e-6)
    assert beam[-1, 5] - beam[0, 5] == pytest.approx(-beam[0, 1] * 1.5 - 15.0 * 0.5, rel=1e-6)


def test_the_gravity_load_reaches_the_base(run) -> None:  # type: ignore[no-untyped-def]
    total = sum(_rows(run, 2, label, "Story1")[0, 0] for label in ("P1", "P2"))
    assert total == pytest.approx(5 * 12.0 * 8.0, rel=1e-6)


def test_the_spectrum_combines_the_forces_of_each_mode(run) -> None:  # type: ignore[no-untyped-def]
    """A whole wall as one pier has the base shear, the modes' M_eff Sa combined."""
    project, _results, _segments = run
    one = next(c for c in project.analyses if c.id == 5).model_copy(update={"combination": "SRSS"})
    whole = project.model_copy(deep=True)
    for shell in whole.elements:
        shell.pier, shell.spandrel = "W", None
    (base, *_rest) = wall_segments(whole)
    got = OpenSeesRunner(whole).run(one)
    shears = [m.effective_mass * m.sa_at_period for m in got.modes]
    assert got.wall_forces[base.key][1] == pytest.approx(
        np.sqrt(np.sum(np.square(shears))), rel=1e-6
    )
    # Peaks of the parts: at least the peak of the whole, one mode dominating.
    parts = sum(_rows(run, 5, label, "Story1")[0, 1] for label in ("P1", "P2"))
    assert parts == pytest.approx(got.wall_forces[base.key][1] / 1000.0, rel=0.02)


def _table_p(project, results) -> dict[str, dict[str, float]]:  # type: ignore[no-untyped-def]
    """Pier → bound → P at the base, in the units of the table."""
    table = wall_force_table(results, project)
    p = next(k for k, name in enumerate(table.columns) if name.startswith("P ["))
    out: dict[str, dict[str, float]] = {}
    for row in table.rows:
        if row[0] == "Story1" and row[2] == "Pier" and row[3] == "Bottom":
            out.setdefault(row[1], {})["" if p == 4 else row[4]] = row[p]
    return out


def test_the_table_shows_the_axial_force_tension_positive(run) -> None:  # type: ignore[no-untyped-def]
    """The earthquake pulls one pier up and pushes the other down: P is what the supports
    hold them with, downwards positive."""
    project, results, segments = run
    shown = _table_p(project, results[3])
    held = {}
    for label in ("P1", "P2"):
        start = segments[(label, "Story1")].start
        ids = {project.element(eid).nodes[i] for eid, at in start.members for i in at}
        held[label] = -sum(float(results[3].node_reaction[n][-1][2]) for n in ids)
    assert held["P1"] * held["P2"] < 0.0
    scale = shown["P1"][""] / held["P1"]
    assert scale > 0.0
    assert shown["P2"][""] == pytest.approx(scale * held["P2"], rel=1e-6)
    # The largest P of an envelope is the largest tension.
    both = combine_results(project, 7, results)
    key = segments[("P1", "Story1")].key
    bounds = _table_p(project, both)["P1"]
    assert bounds["Max"] >= bounds["Min"]
    assert bounds["Max"] == pytest.approx(-scale * wall_forces(project, both.min)[key][0])
    assert bounds["Min"] == pytest.approx(-scale * wall_forces(project, both.max)[key][0])
    # A response spectrum has magnitudes only.
    assert _table_p(project, results[5])["P1"][""] > 0.0


def test_combinations_and_the_stored_results_keep_them(run, tmp_path) -> None:  # type: ignore[no-untyped-def]
    project, results, segments = run
    key = segments[("P1", "Story1")].key
    static = combine_results(project, 3, results)
    parts = [wall_forces(project, results[c])[key] for c in (1, 2, 3)]
    assert wall_forces(project, static.max)[key] == pytest.approx(
        1.4 * parts[0] + 0.5 * parts[1] + parts[2], rel=1e-9, abs=1e-9
    )
    both = combine_results(project, 7, results)
    peak = wall_forces(project, results[5])[key]
    assert wall_forces(project, both.max)[key] - wall_forces(project, both.min)[
        key
    ] == pytest.approx(2.0 * peak, rel=1e-9, abs=1e-9)
    assert both.missing_fields == []
    entry = write_results(results[5], tmp_path)
    back = load_results(entry, tmp_path)
    assert back.wall_forces[key] == pytest.approx(peak, rel=0, abs=0)
