"""TIA-222-H strengths of lattice tower members, ported from openXtorre.

``tests/data/tia222_openxtorre.json`` holds the values openXtorre's own Rust
functions (``src/calc.rs``) give for a grid of angles, tubes and bars, in kip,
inch and ksi; the port must give the same to the last digits.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from opensees_studio.core.design import tia222

E = 29000.0
GOLDEN = json.loads(
    (Path(__file__).parents[1] / "data" / "tia222_openxtorre.json").read_text(encoding="utf-8")
)
KINDS = {"angle": "angle", "tube": "tube", "round": "solid_round"}


def _geometry(member: dict) -> tuple[tia222.MemberKind, float, float]:
    kind = KINDS[member["kind"]]
    d, t = member["d"], member["t"]
    if kind == "angle":
        area = tia222.equal_angle_properties(d, t)[0]
        r_min = 0.197 * d  # openXtorre's least radius of an equal angle
    elif kind == "tube":
        di = d - 2.0 * t
        area = math.pi * (d * d - di * di) / 4.0
        r_min = math.hypot(d, di) / 4.0
    else:
        area = math.pi * d * d / 4.0
        r_min = d / 4.0
    return kind, area, r_min


def _ids(member: dict) -> str:
    return f"{member['kind']}-{member['d']}x{member['t']}-Fy{member['fy']:g}"


@pytest.mark.parametrize("member", GOLDEN["members"], ids=_ids)
def test_member_strengths_match_openxtorre(member: dict) -> None:
    kind, area, r_min = _geometry(member)
    assert area == pytest.approx(member["area"], rel=1e-12)
    assert r_min == pytest.approx(member["r_min"], rel=1e-12)
    ratio = tia222.local_ratio(kind, member["d"], member["t"])
    assert ratio == pytest.approx(member["local"], rel=1e-12, abs=1e-12)
    fy = member["fy"]
    assert tia222.effective_yield(kind, ratio, fy, E) == pytest.approx(member["fy_eff"], rel=1e-12)
    for klr, expected in member["compression"]:
        got = tia222.compression_strength(kind, area, fy, klr, E, ratio=ratio)
        assert got == pytest.approx(expected, rel=1e-12), klr
    for lr, in_x, multi_bolt, expected in member["klr"]:
        got = tia222.bracing_klr(kind, lr, in_x=in_x, multi_bolt=multi_bolt)
        assert got == pytest.approx(expected, rel=1e-9), (lr, in_x, multi_bolt)
    assert tia222.tension_strength(area, fy) == pytest.approx(member["phi_tn"], rel=1e-12)
    assert tia222.flexural_strength(kind, member["d"], member["t"], fy, E) == pytest.approx(
        member["phi_mn"], rel=1e-12
    )


def test_panel_bracing_matches_openxtorre() -> None:
    for klr, faces, angle, slope, pr, ps in GOLDEN["panel"]:
        got = tia222.panel_bracing_force(klr, 100.0, faces, angle_legs=angle, slope=slope)
        assert got == pytest.approx((pr, ps), rel=1e-12), (klr, faces, angle, slope)


def test_openxtorre_unit_expectations() -> None:
    # src/calc.rs, diseno_de_miembros_h
    assert tia222.bracing_klr("angle", 100.0, in_x=False, multi_bolt=False) == pytest.approx(110.0)
    assert tia222.bracing_klr("angle", 100.0, in_x=True, multi_bolt=False) == pytest.approx(105.0)
    assert tia222.bracing_klr("angle", 150.0, in_x=False, multi_bolt=True) == pytest.approx(
        46.2 + 0.615 * 150.0
    )
    assert tia222.bracing_klr("angle", 150.0, in_x=False, multi_bolt=False) == 150.0
    assert tia222.bracing_klr("solid_round", 100.0, in_x=False, multi_bolt=False) == pytest.approx(
        85.0
    )
    area = tia222.equal_angle_properties(2.0, 0.25)[0]
    ratio = tia222.local_ratio("angle", 2.0, 0.25)
    assert tia222.effective_yield("angle", ratio, 36.0, E) == 36.0
    squat = tia222.compression_strength("angle", area, 36.0, 1.0, E, ratio=ratio)
    assert squat / (36.0 * area) == pytest.approx(1.0, abs=1e-3)
    pr, ps = tia222.panel_bracing_force(100.0, 100.0, 4, angle_legs=True)
    assert pr == pytest.approx(0.707 * ps)


def test_limits_and_bad_input() -> None:
    assert tia222.slenderness_limit("leg", tension=False) == 150.0
    assert tia222.slenderness_limit("brace", tension=False) == 200.0
    assert tia222.slenderness_limit("redundant", tension=False) == 250.0
    assert tia222.slenderness_limit("leg", tension=True) == 300.0
    with pytest.raises(ValueError):
        tia222.equal_angle_properties(2.0, 1.0)
    with pytest.raises(ValueError):
        tia222.compression_strength("tube", 0.0, 36.0, 50.0, E)
    with pytest.raises(ValueError):
        tia222.panel_bracing_force(60.0, 10.0, 5, angle_legs=True)
    with pytest.raises(ValueError):
        tia222.bracing_klr("angle", float("nan"), in_x=False, multi_bolt=False)


def test_units_do_not_matter() -> None:
    """The same angle in N and mm gives the same strength as in kip and inch."""
    inch, ksi = 25.4, 6.894757293168361
    area = tia222.equal_angle_properties(3.0, 0.25)[0]
    ratio = tia222.local_ratio("angle", 3.0, 0.25)
    kip = tia222.compression_strength("angle", area, 50.0, 90.0, E, ratio=ratio)
    area_mm = tia222.equal_angle_properties(3.0 * inch, 0.25 * inch)[0]
    newton = tia222.compression_strength("angle", area_mm, 50.0 * ksi, 90.0, E * ksi, ratio=ratio)
    assert newton == pytest.approx(kip * ksi * inch**2, rel=1e-12)
