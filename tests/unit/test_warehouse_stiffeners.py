"""Roof stiffeners and the kinds of wall bracing of a generated warehouse."""

from __future__ import annotations

import itertools

import pytest

from opensees_studio.core.warehouse import (
    SECTION_KEYS,
    Warehouse,
    WarehouseError,
    WarehouseSpec,
    build_warehouse,
    roof_pressure_loads,
)
from opensees_studio.core.warehouse_stiffeners import STIFFENER_VERTICAL_RELEASES

SECTIONS = {key: n for n, key in enumerate(SECTION_KEYS, start=1)}


def _spec(**fields):  # type: ignore[no-untyped-def]
    values = {
        "span": 20.0, "eave_height": 6.0, "frame_spacing": 6.0, "n_frames": 4,
        "purlin_spacing": 1.0, **fields,
    }  # fmt: skip
    return WarehouseSpec(**values)


def _build(**fields) -> Warehouse:  # type: ignore[no-untyped-def]
    return build_warehouse(_spec(**fields), SECTIONS, first_node_id=1, first_element_id=1)


@pytest.mark.parametrize(
    "fields",
    [
        {"roof_stiffeners": "cable"},
        {"wall_bracing_type": "k"},
        {"roof_stiffeners": "beam", "stiffener_lines": -1},
        {"roof_stiffeners": "truss"},  # no depth
        {"roof_stiffeners": "truss", "stiffener_depth": 7.0},
        {
            "roof_stiffeners": "truss",
            "stiffener_depth": 0.6,
            "roof_structure": "truss",
            "truss_depth": 1.0,
        },
    ],
)
def test_stiffeners_that_cannot_be_built_are_refused(fields: dict) -> None:  # type: ignore[type-arg]
    with pytest.raises(WarehouseError):
        _spec(**fields)


def test_stiffener_beams_take_the_place_of_the_purlins_on_their_lines() -> None:
    plain = _build()
    warehouse = _build(roof_stiffeners="beam", stiffener_lines=1)
    by_id = {e.id: e for e in warehouse.elements}
    stiffeners = warehouse.members["roof_stiffeners"]
    lines = sorted({warehouse.stations[warehouse.purlin_station[i]].x for i in stiffeners})
    # Mid-span and one line each side, on the nearest purlin lines (10 / 11 m apart).
    assert lines == pytest.approx([50 / 11, 10.0, 160 / 11])
    assert len(stiffeners) == 3 * 3
    assert len(warehouse.members["purlins"]) == len(plain.members["purlins"]) - 9
    assert {by_id[i].section_id for i in stiffeners} == {SECTIONS["stiffener"]}
    assert not any(by_id[i].releases.any for i in stiffeners)  # framed into the rafters
    # They carry the roof as the purlins did.
    assert sum(
        load.wz for load in roof_pressure_loads(warehouse, 1.0, projected=True)
    ) == pytest.approx(sum(load.wz for load in roof_pressure_loads(plain, 1.0, projected=True)))
    assert warehouse.spec.section_keys().count("stiffener") == 1
    assert "stiffener_chord" not in warehouse.spec.section_keys()


def test_the_roof_x_braces_lie_within_the_spaces_between_stiffeners() -> None:
    warehouse = _build(roof_stiffeners="beam", stiffener_lines=1)
    nodes = {n.id: n for n in warehouse.nodes}
    by_id = {e.id: e for e in warehouse.elements}
    cuts = [0.0, 50 / 11, 10.0, 160 / 11, 20.0]
    for element_id in warehouse.members["roof_bracing"]:
        xs = sorted(nodes[n].coords[0] for n in by_id[element_id].nodes)
        # Both ends in one space: no X crosses a stiffener line.
        assert any(a - 1e-9 <= xs[0] and xs[1] <= b + 1e-9 for a, b in itertools.pairwise(cuts))
    two = _build(roof_stiffeners="beam", roof_bracing_panels=2)
    assert len(two.members["roof_bracing"]) == 2 * 2 * 2 * 2  # bays × spaces × panels × diagonals


@pytest.mark.parametrize("model_purlins", [True, False])
def test_a_stiffener_line_braces_the_rafter(model_purlins: bool) -> None:
    """Framed into the rafter, with the roof X ending there: a bracing point for Ly and Lb."""
    from opensees_studio.core.warehouse import member_design_overrides

    plain = _build(model_purlins=model_purlins)
    warehouse = _build(roof_stiffeners="beam", stiffener_lines=1, model_purlins=model_purlins)
    nodes = {n.id: n for n in warehouse.nodes}
    by_id = {e.id: e for e in warehouse.elements}
    slope = (20.0 - 0.0) / 2.0  # eave to ridge in plan; the roof is shallow
    first = plain.rafter_elements[0][0]
    assert plain.unbraced[first] == pytest.approx(
        max(plain.unbraced[i] for i in plain.rafter_elements[0])
    )
    assert plain.unbraced[first] > slope  # no fly brace: eave to ridge on the slope
    cuts = [0.0, 50 / 11, 10.0, 160 / 11, 20.0]
    overrides = {o.element_id: o for o in member_design_overrides(warehouse)}
    for element_id in warehouse.rafter_elements[0]:
        a, b = (nodes[n].coords for n in by_id[element_id].nodes)
        x0, x1 = sorted((a[0], b[0]))
        start, end = next(
            (c0, c1) for c0, c1 in itertools.pairwise(cuts) if c0 - 1e-9 <= x0 and x1 <= c1 + 1e-9
        )
        expected = warehouse.unbraced[element_id]
        assert expected < plain.unbraced[element_id]
        # Between the two cuts, measured on the slope.
        assert expected == pytest.approx((end - start) * plain.unbraced[first] / slope, rel=1e-6)
        assert overrides[element_id].length_minor == pytest.approx(expected)
        assert overrides[element_id].length_ltb == pytest.approx(expected)


def test_a_stiffener_takes_the_bay_as_its_major_axis_length() -> None:
    """It rests on a rafter at every frame: not one member over the whole building."""
    from opensees_studio.core.warehouse import member_design_overrides

    warehouse = _build(roof_stiffeners="beam", stiffener_lines=1)
    overrides = {o.element_id: o for o in member_design_overrides(warehouse)}
    for element_id in warehouse.members["roof_stiffeners"]:
        assert overrides[element_id].length_major == pytest.approx(6.0)
        assert overrides[element_id].length_minor is None  # the rafters hold it sideways


def test_a_stiffening_truss_hangs_under_its_line_with_a_web() -> None:
    warehouse = _build(roof_stiffeners="truss", stiffener_depth=0.8)
    nodes = {n.id: n for n in warehouse.nodes}
    by_id = {e.id: e for e in warehouse.elements}
    chords = warehouse.members["roof_stiffeners"]
    webs = warehouse.members["stiffener_webs"]
    assert len(chords) == 3 + 3  # top chord (the purlin's place) and bottom chord
    assert len(webs) == 4 + 3  # a vertical at every frame, a diagonal per bay
    bottom = [n for i in chords for n in by_id[i].nodes if nodes[n].coords[2] < 7.0 - 0.5]
    assert {round(nodes[n].coords[2], 9) for n in bottom} == {round(7.0 - 0.8, 9)}
    assert {by_id[i].section_id for i in chords} == {SECTIONS["stiffener_chord"]}
    assert {by_id[i].section_id for i in webs} == {SECTIONS["stiffener_web"]}
    verticals = [i for i in webs if len({nodes[n].coords[1] for n in by_id[i].nodes}) == 1]
    assert len(verticals) == 4
    # The verticals are pinned in the plane of the truss only (M3) and framed in
    # across it (they hold the bottom chord across the building); the diagonals
    # are pinned.
    assert all(by_id[i].releases == STIFFENER_VERTICAL_RELEASES for i in verticals)
    assert all(by_id[i].releases.any for i in webs)


def test_the_verticals_of_a_stiffening_truss_hold_its_bottom_chord_sideways() -> None:
    from opensees_studio.core.geometry.local_axes import frame_local_axes

    warehouse = _build(roof_stiffeners="truss", stiffener_depth=0.8)
    nodes = {n.id: n.coords for n in warehouse.nodes}
    by_id = {e.id: e for e in warehouse.elements}
    webs = [by_id[i] for i in warehouse.members["stiffener_webs"]]
    verticals = [e for e in webs if nodes[e.nodes[0]][:2] == nodes[e.nodes[1]][:2]]
    assert len(verticals) == 4
    for element in verticals:
        axes = frame_local_axes(3, nodes[element.nodes[0]], nodes[element.nodes[1]])
        assert axes is not None and abs(axes[2][0]) == pytest.approx(1.0)  # local z = global X
        for end in (element.releases.i, element.releases.j):
            # Pinned in the plane of the truss, framed into the rafter across it:
            # with M2 released too, the bottom chord is a mechanism across the building.
            assert end is not None and end.released == ("M3",)
    diagonals = [e for e in webs if e not in verticals]
    assert all(e.releases.i.released == ("M2", "M3") for e in diagonals)  # type: ignore[union-attr]


def test_a_double_x_has_a_strut_at_mid_height() -> None:
    bare = _build(wall_bracing_type="double_x")
    by_id = {e.id: e for e in bare.elements}
    nodes = {n.id: n for n in bare.nodes}
    struts = bare.members["wall_struts"]
    assert len(struts) == 2 * 2  # two braced bays, two side walls
    assert {nodes[n].coords[2] for i in struts for n in by_id[i].nodes} == {3.0}
    assert len(bare.members["wall_bracing"]) == 2 * 2 * 4
    # With girts the girt line nearest mid-height is the strut, and keeps its wind.
    girts = _build(wall_bracing_type="double_x", girt_spacing=1.5)
    struts = girts.members["wall_struts"]
    assert len(struts) == 4 and all(i in girts.wall_girts for i in struts)
    assert {girts.wall_girts[i][2] for i in struts} == {3.0}
    assert len(girts.members["girts"]) == 3 * 3 * 2 - 4


def test_a_moment_frame_wall_has_a_framed_eave_beam_and_no_x() -> None:
    warehouse = _build(wall_bracing_type="moment_frame")
    by_id = {e.id: e for e in warehouse.elements}
    beams = warehouse.members["wall_beams"]
    assert warehouse.members["wall_bracing"] == []
    assert len(beams) == 2 * 2
    assert not any(by_id[i].releases.any for i in beams)
    assert {warehouse.purlin_station[i] for i in beams} == {0, len(warehouse.stations) - 1}
    assert {by_id[i].section_id for i in beams} == {SECTIONS["wall_beam"]}
