"""Sheets S-100 (foundation plan), S-5xx (footing details) and S-602 (footing schedule)."""

from __future__ import annotations

import itertools
from pathlib import Path

import pytest

from opensees_studio.core.design.base_plate import BasePlateDesign
from opensees_studio.core.design.combined_footing import CombinedColumn, CombinedFootingDesign
from opensees_studio.core.design.footing import FootingDesign
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.drawings import foundations
from opensees_studio.core.drawings.texts import drawing_language
from opensees_studio.core.units import UnitSystem
from opensees_studio.services import load_project
from opensees_studio.services.drawings import sheets


@pytest.fixture(autouse=True, scope="module")
def _in_spanish():  # type: ignore[no-untyped-def]
    """These read the Spanish sheets; ``test_drawing_language.py`` the English ones."""
    with drawing_language("es"):
        yield


EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
CONCRETE = dict(
    fc=21e6, fy=420e6, cover=0.075, bar_x_diameter=0.016, bar_x_spacing=0.2,
    bar_y_diameter=0.016, bar_y_spacing=0.2, concrete_weight=23.6e3, soil_weight=18e3,
    bearing_allowable=150e3,
)  # fmt: skip


@pytest.fixture
def building():  # type: ignore[no-untyped-def]
    """The office building (SI, m) with 14 isolated footings in three types and one combined."""
    project = load_project(EXAMPLES / "building_office.osmodel")
    if project.design is None:
        project.design = DesignSettings()
    base = sorted((n for n in project.nodes if any(n.restraint)), key=lambda n: n.id)
    common = dict(
        length_x=2.0, width_y=2.0, thickness=0.5, column_x=0.5, column_y=0.5,
        pedestal_height=0.8, soil_cover=0.5, **CONCRETE,
    )  # fmt: skip
    footings = []
    for k, node in enumerate(base[:-2]):
        bigger = {"length_x": 2.4, "width_y": 2.4, "thickness": 0.6} if k % 4 == 0 else {}
        footings.append(FootingDesign(node_id=node.id, **{**common, **bigger}))  # type: ignore[arg-type]
    a, b = base[-2:]
    project.design.footings = footings
    project.design.combined_footings = [
        CombinedFootingDesign(
            name="Esquina",
            columns=[
                CombinedColumn(node_id=a.id, column_x=0.5, column_y=0.5, pedestal_height=0.8),
                CombinedColumn(node_id=b.id, column_x=0.5, column_y=0.5, pedestal_height=0.8),
            ],
            center_x=(a.coords[0] + b.coords[0]) / 2,
            center_y=(a.coords[1] + b.coords[1]) / 2,
            length_x=abs(a.coords[0] - b.coords[0]) + 2.0,
            width_y=abs(a.coords[1] - b.coords[1]) + 2.0,
            thickness=0.6,
            top_bar_diameter=0.012,
            top_bar_spacing=0.25,
            **CONCRETE,  # type: ignore[arg-type]
        )
    ]
    project.design.base_plates = [
        BasePlateDesign(
            node_id=base[1].id, n_length=0.45, b_width=0.45, tp=0.025, fc=21e6,
            rod_diameter=0.019, rod_offset=0.15, rod_spacing=0.3, edge_distance=0.075,
            embedment=0.3,
        )
    ]  # fmt: skip
    return project


def test_equal_footings_share_a_mark(building) -> None:  # type: ignore[no-untyped-def]
    types = foundations.footing_types(building)
    assert [t.mark for t in types] == ["Z-1", "Z-2", "Z-3", "ZC-1"]
    counts = {t.mark: len(t.nodes) for t in types}
    # Z-1: every fourth footing is bigger; Z-2: the one with a base plate (its anchors).
    assert counts == {"Z-1": 4, "Z-2": 1, "Z-3": 9, "ZC-1": 2}
    z1, z2, _z3, zc = types
    assert (z1.length, z1.width, z1.thickness) == pytest.approx((2400.0, 2400.0, 600.0))
    assert z1.top_level == pytest.approx(-0.8) and z1.bottom_level == pytest.approx(-1.4)
    assert z2.anchors is not None and z1.anchors is None
    assert z2.anchors.callout(UnitSystem.SI_M_N) == "4 ANCLAS Ø19 F1554-36 EMB. 300"
    assert zc.callouts(UnitSystem.SI_M_N) == [
        "Ø16 @ 200 EN X INF.",
        "Ø16 @ 200 EN Y INF.",
        "Ø12 @ 250 SUP.",
    ]
    assert [round(p.x) for p in zc.pedestals] == [-3000, 3000]


def test_schedule_rows(building) -> None:  # type: ignore[no-untyped-def]
    rows = foundations.schedule_rows(building)
    assert rows[0] == [
        "Z-1", "4", "2400 x 2400 x 600", "500 x 500 x 800", "Ø16 @ 200 EN X, Ø16 @ 200 EN Y",
        "-", "21 MPa", "420 MPa", "-1.400", "0.15 MPa",
    ]  # fmt: skip
    assert rows[-1][0] == "ZC-1" and rows[-1][5] == "Ø12 @ 250"


def test_bar_names_and_counts() -> None:
    assert foundations.bar_name(15.875, UnitSystem.US_IN_KIP) == "#5"
    assert foundations.bar_name(16.0, UnitSystem.SI_MM_N) == "Ø16"
    # 2000 wide, 75 cover, 200 spacing: 1850 / 200 = 9.25, so 10 bars.
    assert foundations.bar_count(2000.0, 75.0, 200.0) == 10
    assert foundations.bar_count(100.0, 75.0, 200.0) == 0


def test_sheets_are_listed_in_order_and_only_with_footings(building) -> None:  # type: ignore[no-untyped-def]
    listed = [s for s, _ in sheets.available_sheets(building)]
    assert listed == sorted(listed)
    assert {"S-100", "S-501", "S-502", "S-602"} <= set(listed)
    bare = load_project(EXAMPLES / "building_office.osmodel")
    assert not foundations.foundation_sheets(bare)


def test_plan_marks_every_footing(building) -> None:  # type: ignore[no-untyped-def]
    plan = foundations.foundation_plan(building)
    assert len(plan.footings) == 15
    marks = sorted(f.mark for f in plan.footings)
    assert marks.count("Z-3") == 9 and marks.count("ZC-1") == 1
    zc = next(f for f in plan.footings if f.mark == "ZC-1")
    assert len(zc.pedestals) == 2


def _straight_boxes(doc, layout: str):  # type: ignore[no-untyped-def]
    from ezdxf import bbox

    out = []
    for entity in doc.layout(layout).query("TEXT"):
        if round(entity.dxf.rotation) % 90 != 0 or not entity.dxf.text.strip():
            continue
        box = bbox.extents([entity])
        if box.has_data:
            out.append((entity.dxf.text, box))
    return out


@pytest.mark.parametrize("sheet_id", ["S-100", "S-501", "S-502", "S-602"])
def test_sheets_audit_clean_without_overlapping_text(building, sheet_id: str) -> None:  # type: ignore[no-untyped-def]
    sheet = sheets.build_sheet(building, sheet_id, "A3")
    assert not sheet.doc.audit().has_errors
    for layout in ("Model", sheet_id):
        boxes = _straight_boxes(sheet.doc, layout)
        for (ta, a), (tb, b) in itertools.combinations(boxes, 2):
            overlap = (
                min(a.extmax.x, b.extmax.x) - max(a.extmin.x, b.extmin.x) > 1.0
                and min(a.extmax.y, b.extmax.y) - max(a.extmin.y, b.extmin.y) > 1.0
            )
            assert not overlap, (layout, ta, tb)
    if sheet_id == "S-501":
        assert sheet.undefined == ["Proyección de anclas (Z-2)"]
        texts = {e.dxf.text for e in sheet.doc.modelspace().query("TEXT")}
        assert "PROYECCIÓN DE ANCLAS: POR DEFINIR" in texts


def test_tie_beams_between_footings_are_drawn_from_edge_to_edge(building) -> None:  # type: ignore[no-untyped-def]
    footings = {f.node_id: f for f in building.design.footings}
    nodes = {n.id: n for n in building.nodes}
    level = min(nodes[i].coords[2] for i in footings)
    places = {tuple(nodes[i].coords[:2]): i for i in footings}
    # A beam level with the footings, between two of them, 0.3 wide.
    pairs = [
        (a, b)
        for a in footings
        for b in footings
        if a < b
        and nodes[a].coords[1] == nodes[b].coords[1]
        and tuple(nodes[a].coords[:2]) in places
    ]
    a, b = min(pairs, key=lambda ab: abs(nodes[ab[0]].coords[0] - nodes[ab[1]].coords[0]))
    from opensees_studio.core.geometry.elements import ElasticBeamColumn

    tie = ElasticBeamColumn(id=9999, name="VF-1", nodes=(a, b), section_id=1)
    project = building.model_copy(update={"elements": [*building.elements, tie]})
    assert nodes[a].coords[2] == level
    plan = foundations.foundation_plan(project, {9999: 0.3})
    (drawn,) = plan.ties
    assert drawn.name == "VF-1"
    span = abs(nodes[a].coords[0] - nodes[b].coords[0]) * 1000.0
    clear = span - (footings[a].length_x + footings[b].length_x) * 1000.0 / 2.0
    assert drawn.corners[1][0] - drawn.corners[0][0] == pytest.approx(clear)
    assert abs(drawn.corners[0][1] - drawn.corners[3][1]) == pytest.approx(300.0)
    assert foundations.foundation_plan(project).ties == []  # no widths: no tie beams
