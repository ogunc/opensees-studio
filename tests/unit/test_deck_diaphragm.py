"""Steel deck diaphragms against SDI DDM4 Example 17 and Table 11-5 (numbers only)."""

from __future__ import annotations

import pytest

from opensees_studio.core.design import deck_diaphragm as dd

# Example 17 (DDM4 pp. 10-81 to 10-92): WR 20 ga roof deck, 3 spans of 6 ft.
T, FU, W, H = 0.0358, 45.0, 36.0, 1.5


def test_fastener_strengths_of_example_17() -> None:
    assert dd.arc_spot_weld(0.625, T, FU) == pytest.approx(2.088, abs=0.001)
    assert dd.screw_bearing(0.190, T, FU, T, FU) == pytest.approx(0.558, abs=0.001)
    # #12 into an HSS: the thick member makes it bearing on the deck only.
    assert dd.screw_bearing(0.216, T, FU, 0.174, 58.0) == pytest.approx(0.9395, abs=0.001)


def test_connection_strength_of_example_17() -> None:
    found = dd.connection_strength(
        length=18.0,
        lv=6.0,
        h=H,
        t=T,
        end=dd.PATTERNS["36/7"],
        interior=dd.PATTERNS["36/4"],
        n_interior=2,
        n_sidelap=12,
        n_edge=9,
        pnf=2.088,
        pns=0.558,
        pnfs=0.940,
    )
    assert found.lam == pytest.approx(0.8018, abs=1e-4)
    assert found.b == pytest.approx(8.54, abs=0.01)
    assert found.interior == pytest.approx(0.9447, abs=0.001)
    assert found.corner == pytest.approx(0.964, abs=0.001)
    assert found.edge == pytest.approx(1.243, abs=0.001)
    assert found.governing == "interior"
    omega, phi = dd.FACTORS[("wind", "weld")]
    assert dd.available(found.nominal, omega, phi) == pytest.approx(0.662, abs=0.001)
    assert dd.available(found.nominal, omega, phi, "ASD") == pytest.approx(0.402, abs=0.001)


def test_buckling_uses_the_cube_of_the_inertia() -> None:
    # The example prints 11.03 kip/ft, with I instead of I³; Eq. 2.3-2 gives 4.82.
    assert dd.buckling_strength(6.0, 0.191, T, 6.0, 8.19) == pytest.approx(4.821, abs=0.005)
    # Table 11-5 (WR 20 ga, I = 0.210 in⁴/ft, Lv = 6 ft): 5184 plf.
    assert dd.buckling_strength(6.0, 0.210, T, 6.0, 8.19) == pytest.approx(5.184, rel=0.002)


def test_stiffness_of_example_17() -> None:
    sf, ss = dd.flexibility("weld", T), dd.flexibility("sidelap_screw", T)
    assert sf == pytest.approx(0.00608, abs=1e-5)
    assert ss == pytest.approx(0.0159, abs=1e-4)
    g, c, dn = dd.stiffness(
        t=T,
        d=6.0,
        s=8.19,
        pitch_width=W,
        length=18.0,
        end=dd.PATTERNS["36/7"],
        interior=dd.PATTERNS["36/4"],
        n_interior=2,
        n_sidelap=12,
        sf=sf,
        ss=ss,
        warping=925.0,
        spans=3,
    )
    assert dn == pytest.approx(4.282, abs=0.001)
    assert c == pytest.approx(4.86, abs=0.01)
    assert g == pytest.approx(86.1, abs=0.1)


@pytest.mark.parametrize(
    ("pattern", "sidelaps", "lv", "table"),
    [
        ("36/7", 2, 4.0, 1935.0),
        ("36/7", 2, 8.0, 990.0),
        ("36/7", 6, 6.0, 2195.0),
        ("36/4", 2, 6.0, 1040.0),
        ("36/9", 4, 6.0, 2285.0),
        ("30/4", 3, 6.0, 1375.0),
    ],
)
def test_table_11_5_control_values(pattern: str, sidelaps: int, lv: float, table: float) -> None:
    """WR 20 ga, 3 spans, 3/4 in support welds, 5/8 in sidelap welds (plf)."""
    p = dd.PATTERNS[pattern]
    pnf = dd.arc_spot_weld(0.75, T, FU)
    pns = dd.sidelap_weld(0.625, T, FU)
    found = dd.connection_strength(
        length=3.0 * lv,
        lv=lv,
        h=H,
        t=T,
        end=p,
        interior=p,
        n_interior=2,
        n_sidelap=3 * sidelaps,
        n_edge=3 * sidelaps,
        pnf=pnf,
        pns=pns,
        pnfs=pns,
    )
    # The table rounds to 5 plf (down, in all but one row).
    assert 1000.0 * found.nominal == pytest.approx(table, abs=6.0)


def test_fpx_bounds() -> None:
    # Three levels, SDS 1.0, Ie 1.0: the roof is limited by 0.4 SDS Ie wpx.
    rows = dd.fpx([10.0, 20.0, 60.0], [100.0, 100.0, 100.0], 1.0, 1.0)
    assert rows[0][1] == pytest.approx(30.0)  # 90/300 x 100
    assert rows[0][0] == pytest.approx(30.0)
    assert rows[1][0] == pytest.approx(40.0)  # 80/200 x 100 = 40 = upper bound
    assert rows[2][1] == pytest.approx(60.0) and rows[2][0] == pytest.approx(40.0)
    low = dd.fpx([1.0], [100.0], 1.0, 1.25)[0]
    assert low[0] == pytest.approx(25.0)  # 0.2 x 1.25 x 100


# SEAOC 2012 IBC SSDM Vol. 4 Example 7A (pp. 217-224): levels 2nd to roof.
FX_7A = [36.0, 72.0, 116.0, 159.0, 210.0, 130.0]  # Table 7A-1
W_7A = [1315.0] * 5 + [656.0]


def test_fpx_of_seaoc_example_7a_table_7a_2() -> None:
    rows = dd.fpx(FX_7A, W_7A, 1.0, 1.0)
    formula = [132.0, 153.0, 176.0, 200.0, 227.0, 130.0]
    design = [263.0] * 5 + [131.0]
    for (fpx, value, low, high), f, d, w in zip(rows, formula, design, W_7A, strict=True):
        assert value == pytest.approx(f, abs=1.0)
        assert fpx == pytest.approx(d, abs=0.5)
        assert (low, high) == pytest.approx((0.2 * w, 0.4 * w))


def test_collector_forces_of_seaoc_example_7a_table_7a_4() -> None:
    # Ω0 = 2.5: max(Ω0 Fx, Ω0 Fpx, Fpx,min) capped at Fpx,max = 0.4 SDS Ie wpx.
    rows = dd.fpx(FX_7A, W_7A, 1.0, 1.0)
    forces = [
        dd.collector_force(fx, r[1], r[2], r[3], 2.5) for fx, r in zip(FX_7A, rows, strict=True)
    ]
    assert forces == pytest.approx([330.0, 383.0, 440.0, 500.0, 526.0, 262.4], abs=1.5)
