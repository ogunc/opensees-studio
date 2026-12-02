"""The strengths a member check keeps between demands, and the check without its records."""

from __future__ import annotations

import pytest

from opensees_studio.core.aisc import get_shape
from opensees_studio.core.design import aisi_s100
from opensees_studio.core.design.aisc360 import (
    Demand,
    IShape,
    MemberCheck,
    Steel,
    StrengthMemo,
    check_member,
)
from opensees_studio.core.sections.cold_formed import ColdFormedShape

A992 = Steel(Fy=50.0, E=29000.0, G=11200.0, Fu=65.0)
COLD = Steel(Fy=55.0, E=29500.0, G=11346.0, Fu=70.0)
FT = 12.0

DEMANDS = [
    Demand(axial=-400.0, moment_major=250 * FT, moment_minor=80 * FT, shear_major=20.0,
           shear_minor=5.0, cb=1.0),
    Demand(axial=120.0, moment_major=-90 * FT, moment_minor=10 * FT, shear_major=-8.0,
           shear_minor=1.0, cb=1.0),
    Demand(axial=-50.0, moment_major=30 * FT, moment_minor=0.0, shear_major=2.0,
           shear_minor=0.0, cb=1.6),
    Demand(axial=-400.0, moment_major=250 * FT, moment_minor=80 * FT, shear_major=20.0,
           shear_minor=5.0, cb=1.0),
]  # fmt: skip


def _w14() -> IShape:
    s = get_shape("W14X99")
    return IShape(
        "W14X99", s.area, s.d, s.bf, s.tw, s.tf, s.ix, s.iy, s.zx, s.zy, s.sx, s.sy, s.rx,
        s.ry, s.j, s.cw,
    )  # type: ignore[arg-type]  # fmt: skip


def _same(a: MemberCheck, b: MemberCheck) -> None:
    assert a.ratios == b.ratios
    assert a.equations == b.equations
    assert a.notes == b.notes
    assert a.checks == b.checks


@pytest.mark.parametrize("p_delta", [False, True])
def test_a_memo_changes_nothing_in_an_aisc_check(p_delta: bool) -> None:
    shape = _w14()
    lengths = {"length_x": 14 * FT, "length_y": 14 * FT, "length_ltb": 7 * FT}
    memo: StrengthMemo = {}
    for demand in DEMANDS:
        plain = check_member(shape, A992, "LRFD", demand, p_delta=p_delta, **lengths)
        kept = check_member(shape, A992, "LRFD", demand, p_delta=p_delta, memo=memo, **lengths)
        _same(plain, kept)


def test_a_memo_forgets_when_anything_but_the_demand_changes() -> None:
    shape = _w14()
    memo: StrengthMemo = {}
    demand = DEMANDS[0]
    short = check_member(
        shape, A992, "LRFD", demand, length_x=10 * FT, length_y=10 * FT, length_ltb=10 * FT,
        memo=memo,
    )  # fmt: skip
    long = check_member(
        shape, A992, "LRFD", demand, length_x=30 * FT, length_y=30 * FT, length_ltb=30 * FT,
        memo=memo,
    )  # fmt: skip
    assert long.ratios["Compression"] > short.ratios["Compression"]
    fresh = check_member(
        shape, A992, "LRFD", demand, length_x=30 * FT, length_y=30 * FT, length_ltb=30 * FT
    )
    _same(long, fresh)


def test_without_records_an_aisc_check_keeps_the_same_ratios() -> None:
    shape = _w14()
    lengths = {"length_x": 14 * FT, "length_y": 14 * FT, "length_ltb": 7 * FT}
    for demand in DEMANDS:
        full = check_member(shape, A992, "ASD", demand, p_delta=True, **lengths)
        bare = check_member(shape, A992, "ASD", demand, p_delta=True, records=False, **lengths)
        assert bare.ratios == full.ratios
        assert bare.equations == full.equations
        assert bare.governing == full.governing
        assert not bare.checks and not bare.notes


@pytest.mark.parametrize("sheeted", [None, True, False])
def test_a_memo_and_no_records_in_an_aisi_check(sheeted: bool | None) -> None:
    member = aisi_s100.cold_formed_member(
        ColdFormedShape(profile="CS", d=9.0, bf=2.5, t=0.059, r=0.1875, lip=0.773), COLD.E
    )
    lengths = {"length_x": 96.0, "length_y": 48.0, "length_ltb": 48.0}
    memo: StrengthMemo = {}
    small = [
        Demand(
            axial=d.axial / 100.0,
            moment_major=d.moment_major / 100.0,
            moment_minor=d.moment_minor / 100.0,
            shear_major=d.shear_major / 10.0,
            shear_minor=d.shear_minor / 10.0,
            cb=d.cb,
        )
        for d in DEMANDS
    ]
    for demand in small:
        plain = aisi_s100.check_member(
            member, COLD, "LRFD", demand, p_delta=True, sheeted=sheeted, **lengths
        )
        kept = aisi_s100.check_member(
            member, COLD, "LRFD", demand, p_delta=True, sheeted=sheeted, memo=memo, **lengths
        )
        _same(plain, kept)
        bare = aisi_s100.check_member(
            member,
            COLD,
            "LRFD",
            demand,
            p_delta=True,
            sheeted=sheeted,
            memo=memo,
            records=False,
            **lengths,
        )
        assert bare.ratios == plain.ratios
        assert bare.equations == plain.equations
        assert not bare.checks and not bare.notes


def test_the_finite_strips_run_once_whatever_the_name() -> None:
    shape = ColdFormedShape(profile="CS", d=8.0, bf=2.5, t=0.06, r=0.1875, lip=0.75)
    named = aisi_s100.cold_formed_member(shape, COLD.E, name="Purlin")
    unnamed = aisi_s100.cold_formed_member(shape, COLD.E)
    assert named.name == "Purlin"
    assert unnamed.name == shape.dimension_name
    assert named.axial is unnamed.axial
    assert named.bending_x is unnamed.bending_x
