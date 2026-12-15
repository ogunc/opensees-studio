"""SEAOC 2012 IBC SSDM Vol. 1, Design Example 37 (scaling of modal results): the program against the manual.

The manual applies ASCE 7-10 §12.9.4.1: the modal base shear Vt is raised to
85 % of the ELF base shear V. The program applies ASCE 7-16 §12.9.1.4.1: to
100 % of V. With the manual's own Vt the program's factors are the manual's
divided by 0.85; that is an edition difference, asserted as such. The
example's model (one storey with the example's W and periods) gives its own
Vt, larger than the manual's building's; the manual's numbers are also fed to
the same check (``core.storey_checks.scale_check``) directly.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core.storey_checks import SpectrumShear, scale_check
from opensees_studio.services import load_project
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.storey_checks import storey_checks

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"

#: p. 109: Vt = VMODAL / (R / Ie), kips.
BOOK_VT = {"X": 6163.0, "Y": 6759.0}
#: p. 110: ELF V and the ASCE 7-10 force scale factors 0.85 V / Vt.
BOOK_V = {"X": 7486.0, "Y": 9207.0}
BOOK_FACTOR_7_10 = {"X": 1.03, "Y": 1.16}


@pytest.fixture(scope="module")
def model():  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLES / "seaoc_v1_e37_rs_scaling.osmodel")
    runner = OpenSeesRunner(project)
    results = {case.id: runner.run(case) for case in project.analyses}
    checks = storey_checks(project, results)
    assert checks is not None
    return project, results, {s.axis: s for s in checks.scales}


def test_vt_from_vmodal() -> None:
    """Vt = VMODAL / (R / Ie) (p. 109)."""
    ri = 8.0 / 1.5
    vt = {"X": 32_867.0 / ri, "Y": 36_049.0 / ri}
    assert vt == pytest.approx(BOOK_VT, abs=0.5)


def test_periods_of_the_model(model) -> None:  # type: ignore[no-untyped-def]
    _project, results, _scales = model
    periods = sorted(2.0 * math.pi / math.sqrt(v) for v in results[3].eigenvalues)
    assert periods == pytest.approx([0.70, 0.95])


def test_elf_base_shear(model) -> None:  # type: ignore[no-untyped-def]
    """V = Cs W with T = min(T, Cu Ta) (p. 110).

    X: the program takes Cu Ta = 0.854 s, the manual rounds it to 0.86 s and
    Cs to 0.087, so its V is 1.2 % lower; Y: within the rounding of Cs.
    """
    _project, _results, scales = model
    assert scales["X"].elf_shear == pytest.approx(BOOK_V["X"], rel=0.013)
    assert scales["Y"].elf_shear == pytest.approx(BOOK_V["Y"], rel=0.005)


def test_scale_factors_of_the_model(model) -> None:  # type: ignore[no-untyped-def]
    """All the mass is in the two modes: Vt = Sa(T) W Ie / R; X needs V / Vt, Y none."""
    _project, _results, scales = model
    sa_x = 0.807 + (0.95 - 0.5) / 0.5 * (0.401 - 0.807)  # Table 37-1, linear
    assert scales["X"].spectrum_shear == pytest.approx(sa_x * 86_050.0 * 1.5 / 8.0, rel=1e-4)
    assert scales["X"].needed == pytest.approx(scales["X"].elf_shear / scales["X"].spectrum_shear)
    assert not scales["X"].ok
    assert scales["Y"].needed == 1.0
    assert scales["Y"].ok


def test_scale_factors_with_the_manuals_vt(model) -> None:  # type: ignore[no-untyped-def]
    """ASCE 7-16 (100 % of V) against the manual's ASCE 7-10 (85 %): the factor over 0.85."""
    project, _results, scales = model
    settings = project.design.storey_checks
    for axis in ("X", "Y"):
        check = scale_check(
            settings, axis, BOOK_V[axis], SpectrumShear(f"RS {axis}", BOOK_VT[axis], 1.0)
        )
        assert check.target == BOOK_V[axis]
        assert 0.85 * check.needed == pytest.approx(BOOK_FACTOR_7_10[axis], abs=0.005)
        # With the program's own V (Cu Ta not rounded) the factor is a little higher.
        own = scale_check(
            settings, axis, scales[axis].elf_shear, SpectrumShear(axis, BOOK_VT[axis], 1.0)
        )
        assert own.needed == pytest.approx(scales[axis].elf_shear / BOOK_VT[axis])


@pytest.mark.xfail(
    strict=True,
    reason="scale_check takes the case's scale factor as the code scaling only; with the "
    "elastic spectrum and R / Ie typed as the scale factor (Ie / R = 0.1875, the note of "
    "p. 109) it asks for 1.0, which would drop the R / Ie reduction",
)
def test_scale_factor_typed_as_ie_over_r(model) -> None:  # type: ignore[no-untyped-def]
    project, _results, scales = model
    elastic = scales["X"].spectrum_shear * 8.0 / 1.5
    check = scale_check(
        project.design.storey_checks,
        "X",
        scales["X"].elf_shear,
        SpectrumShear("RS X", elastic * 1.5 / 8.0, 1.5 / 8.0),
    )
    assert check.needed == pytest.approx(
        1.5 / 8.0 * scales["X"].elf_shear / scales["X"].spectrum_shear
    )


def test_drift_scaling_floor_cs() -> None:
    """§12.9.4.2 (7-10): Cs of Eq. 12.8-6 is 0.5 S1 / (R / Ie) = 0.0563.

    The manual prints 0.55 S1 (0.0620, p. 110); with either value 0.85 Cs W is
    below Vt in both directions, so the drifts take only Cd / Ie = 3.33.
    """
    cs = 0.5 * 0.601 / (8.0 / 1.5)
    assert cs == pytest.approx(0.0563, abs=5e-5)
    assert 0.85 * cs * 86_050.0 < min(BOOK_VT.values())
    cd_over_ie = 5.0 / 1.5
    assert cd_over_ie == pytest.approx(3.33, abs=0.005)
