"""SEAOC 2012 IBC SSDM Vol. 4, Design Examples 8 and 9 (base plates): the program against the manual.

The book values are the manual's (page numbers of Vol. 4); the comparison and
the reasons for the differences are in ``docs/validation/seaoc.md``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core.design.base_plate import bearing_limit, check_base_plate
from opensees_studio.services import load_project
from opensees_studio.services.base_plates import check_bases, column_bases, plate_for
from opensees_studio.services.opensees_runner import OpenSeesRunner

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
E8, E9 = "seaoc_v4_e8_smf_base", "seaoc_v4_e9_brbf_base"


@pytest.fixture(scope="module")
def model():  # type: ignore[no-untyped-def]
    plates, report = {}, {}
    for stem in (E8, E9):
        project = load_project(EXAMPLES / f"{stem}.osmodel")
        runner = OpenSeesRunner(project)
        results = {case.id: runner.run(case) for case in project.analyses}
        (base,) = column_bases(project, project.design)
        (design,) = project.design.base_plates
        plates[stem] = plate_for(base, design, project.meta.units)
        (report[stem],) = check_bases(project, results, project.design)
    return plates, report


def _check(result, name: str):  # type: ignore[no-untyped-def]
    return next(c for c in result.checks if c.name == name)


def test_the_service_reads_the_manual_demands(model) -> None:  # type: ignore[no-untyped-def]
    _plates, report = model
    assert report[E8].support == "fixed"
    assert report[E9].support == "pinned"
    assert report[E8].demands == pytest.approx((142.0, 13_860.0, 358.0))  # pp. 257-258
    assert report[E9].demands == pytest.approx((-802.0, 0.0, 0.0))  # Table 9-1


def test_example_8_large_moment_method(model) -> None:  # type: ignore[no-untyped-def]
    plates, _report = model
    plate = plates[E8]
    assert bearing_limit(plate) == pytest.approx(3.315, abs=1e-3)  # fp(max), p. 259
    out = check_base_plate(plate, pu=142.0, mu=13_860.0, vu=358.0)
    assert out.eccentricity == pytest.approx(97.6, abs=0.05)  # p. 259
    assert out.bearing_length == pytest.approx(5.85, abs=0.005)  # Y, p. 260
    assert out.anchor_tension == pytest.approx(478.62, rel=1e-3)  # Tu, p. 260
    # Four rods take Tu: 120 kips each against φRn = 133 kips of a 2 in Gr. 55 rod.
    assert _check(out, "Anchor rod steel in tension").ratio == pytest.approx(
        120.0 / 133.0, abs=0.01
    )
    # tp of the compression side (p. 262, 3.42 in); the program keeps the larger of the
    # two sides, with DG1's 2.11 taken exactly as sqrt(4 / 0.9) = 2.108.
    assert _check(out, "Plate thickness").value == "tp,req = 3.413"


@pytest.mark.xfail(
    strict=True,
    reason="the manual designs the plate for the tension side only (2.56 in, from tests, p. 262) "
    "and uses 2 3/4 in; the program follows DG1 and takes the compression side too (3.42 in)",
)
def test_example_8_plate_of_the_manual_passes(model) -> None:  # type: ignore[no-untyped-def]
    plates, _report = model
    out = check_base_plate(plates[E8], pu=142.0, mu=13_860.0, vu=358.0)
    assert _check(out, "Plate thickness").ratio <= 1.0


def test_example_9_plate(model) -> None:  # type: ignore[no-untyped-def]
    plates, _report = model
    plate = plates[E9]
    compression = check_base_plate(plate, pu=1656.0)
    assert (
        _check(compression, "Plate thickness (bearing)").value == "tp,req = 2.261"
    )  # 2.26, p. 287
    uplift = check_base_plate(plate, pu=-802.0)
    assert uplift.row_tension == pytest.approx((401.0, 401.0))  # 133.6 kips per rod, p. 292
    assert (
        _check(uplift, "Plate thickness (tension side)").ratio < 1.0
    )  # stress 25 < 50 ksi in the manual


@pytest.mark.xfail(
    strict=True,
    reason="the manual sizes the 1 1/2 in Gr. 105 rods with 0.9 Fy As = 133 kips (p. 292); ACI 318 "
    "17.6.1 gives φ Nsa = 0.75 x 0.75 Ab x futa = 124 kips < 133.6",
)
def test_example_9_rods_of_the_manual_pass(model) -> None:  # type: ignore[no-untyped-def]
    plates, _report = model
    uplift = check_base_plate(plates[E9], pu=-802.0)
    assert _check(uplift, "Anchor rod steel in tension").ratio <= 1.0
