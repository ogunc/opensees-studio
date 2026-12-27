"""SJI joists: load table interpolation, deflection, joist girders and the catalog reader.

The table values here are the three control points read from SJI 100-2020
Load Tables (10K1 LRFD 20 ft 298/97, 16K9 LRFD 32 ft 466/147, 24K7 ASD 40 ft
253/148); the neighbouring spans are invented round numbers, not SJI's.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from opensees_studio.core.design.joist_model import (
    JoistCatalogEntry,
    JoistMember,
    JoistSettings,
)
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.design.sji_joist import (
    JoistTableRow,
    check_joist,
    check_joist_girder,
    girder_inertia,
    joist_inertia,
    parse_girder,
    table_loads,
)
from opensees_studio.services.joist_catalog import (
    from_csv,
    merge,
    parse_page,
    parse_pages,
    read_pdf,
    to_csv,
)


def _row(method: str = "LRFD") -> JoistTableRow:
    return JoistTableRow(
        "10K1",
        10.0,
        5.0,
        method,  # type: ignore[arg-type]
        (10.0, 11.0, 20.0, 21.0),
        (900.0, 800.0, 298.0, 270.0),
        (600.0, 540.0, 97.0, None),
    )


def test_table_loads_at_a_tabulated_span() -> None:
    assert table_loads(_row(), 20.0) == (298.0, 97.0)


def test_table_loads_interpolate_linearly() -> None:
    total, red = table_loads(_row(), 15.5) or (0.0, None)
    assert total == pytest.approx(800.0 + (298.0 - 800.0) * 4.5 / 9.0)
    assert red == pytest.approx(540.0 + (97.0 - 540.0) * 4.5 / 9.0)


def test_red_load_missing_past_its_last_span() -> None:
    assert table_loads(_row(), 20.5) == pytest.approx((284.0, None))  # type: ignore[arg-type]


def test_past_the_table_is_none() -> None:
    assert table_loads(_row(), 21.5) is None
    result = check_joist(_row(), 22.0, 100.0, 50.0)
    assert result.checks == []
    assert "past the table" in result.notes[0]


def test_short_span_caps() -> None:
    assert table_loads(_row("LRFD"), 8.0) == (825.0, 550.0)
    assert table_loads(_row("ASD"), 8.0) == (550.0, 550.0)


def test_joist_inertia_matches_vulcraft_example() -> None:
    # 24K7, 40 ft: red 148 plf gives I = 247 in^4 (Vulcraft manual p. 22).
    assert joist_inertia(148.0, 40.0) == pytest.approx(247.0, abs=0.5)


def test_check_joist_lrfd() -> None:
    result = check_joist(_row(), 20.0, 250.0, 80.0, 360.0)
    names = [c.name for c in result.checks]
    assert names == ["Total load (load table)", "Live load deflection"]
    assert result.checks[0].ratio == pytest.approx(250.0 / 298.0)
    assert result.checks[1].ratio == pytest.approx(80.0 / 97.0)
    assert result.ok


def test_deflection_limit_prorates_the_red_load() -> None:
    result = check_joist(_row(), 20.0, 250.0, 80.0, 240.0)
    assert result.checks[1].capacity == pytest.approx(97.0 * 1.5)


def test_asd_prorated_red_load_never_exceeds_the_total() -> None:
    row = JoistTableRow("X", 10, 5, "ASD", (20.0,), (120.0,), (97.0,))
    result = check_joist(row, 20.0, 100.0, 125.0, 240.0)
    assert result.checks[1].capacity == pytest.approx(120.0)
    assert not result.ok


def test_parse_girder() -> None:
    girder = parse_girder("44G8N15.5K")
    assert (girder.depth, girder.spaces, girder.load, girder.factored) == (44.0, 8, 15.5, False)
    assert girder.name == "44G8N15.5K"
    assert parse_girder("36g6n12f").factored
    with pytest.raises(ValueError, match="joist girder"):
        parse_girder("10K1")


def test_girder_inertia_and_check() -> None:
    girder = parse_girder("44G8N15.5K")
    assert girder_inertia(girder, 40.0) == pytest.approx(0.027 * 8 * 15.5 * 40.0 * 44.0)
    factored = parse_girder("44G8N23F")
    assert girder_inertia(factored, 40.0) == pytest.approx(0.018 * 8 * 23 * 40.0 * 44.0)
    result = check_joist_girder(girder, 40.0, 14.0, 1.0, 360.0)
    assert result.checks[0].ratio == pytest.approx(14.0 / 15.5)
    assert result.checks[1].ratio == pytest.approx(1.0 / (40.0 * 12.0 / 360.0))
    assert result.ok


def _pdf(path: Path) -> None:
    """A small LRFD K grid page laid out like the SJI tables (values invented but 10K1 20 ft)."""
    pymupdf = pytest.importorskip("pymupdf")
    doc = pymupdf.open()
    page = doc.new_page(width=792, height=612)

    def text(x: float, y: float, s: str) -> None:
        page.insert_text((x, y), s, fontsize=8)

    text(40, 30, "LRFD")
    text(40, 60, "Joist")
    xs = (150.0, 200.0, 250.0)
    columns = (("10K1", 10, 5.0), ("12K1", 12, 5.0), ("12K3", 12, 5.7))
    for (designation, depth, weight), x in zip(columns, xs, strict=True):
        text(x - 8, 62, designation)
        text(x - 4, 80, str(depth))
        text(x - 5, 92, str(weight))
    text(40, 70, "Designation")
    text(40, 80, "Depth (in.)")
    text(40, 90, "Approx. Wt")
    text(40, 100, "(lbs./ft.)")
    text(40, 110, "Span (ft.)")
    data = {
        10: ((825, 550), (825, 550), None),
        11: ((825, 542), (825, 550), (825, 550)),
        20: ((298, 97), (347, 142), (422, 177)),
        24: (None, (241, 82), (292, 102)),
    }
    y = 125.0
    for span, values in data.items():
        text(60, y, str(span))
        for value, x in zip(values, xs, strict=True):
            if value:
                text(x - 6, y, str(value[0]))
        y += 10
        for value, x in zip(values, xs, strict=True):
            if value:
                text(x - 6, y, str(value[1]))
        y += 10
    text(390, y + 50, "62")
    doc.save(str(path))


def _entries(tmp_path: Path) -> list[JoistCatalogEntry]:
    _pdf(tmp_path / "k.pdf")
    result = read_pdf(tmp_path / "k.pdf")
    assert result.skipped == []
    return result.entries


def test_read_pdf_reads_columns_and_spans(tmp_path: Path) -> None:
    entries = {e.designation: e for e in _entries(tmp_path)}
    assert set(entries) == {"10K1", "12K1", "12K3"}
    k1 = entries["10K1"]
    assert (k1.method, k1.depth, k1.weight) == ("LRFD", 10.0, 5.0)
    assert k1.spans == [10.0, 11.0, 20.0]
    assert k1.total == [825.0, 825.0, 298.0]
    assert k1.red == [550.0, 542.0, 97.0]
    assert entries["12K3"].spans == [11.0, 20.0, 24.0]


def test_parse_page_ignores_other_pages() -> None:
    assert parse_page([(0, 0, 40, 8, "Notes"), (0, 20, 40, 28, "text")]) == []


def test_csv_round_trip_and_merge(tmp_path: Path) -> None:
    entries = _entries(tmp_path)
    again = from_csv(to_csv(entries))
    assert [e.model_dump() for e in again] == [e.model_dump() for e in entries]
    replaced = entries[0].model_copy(update={"total": [1.0, 2.0]})
    merged = merge(entries, [replaced])
    assert len(merged) == len(entries)
    assert next(e for e in merged if e.designation == "10K1").total == [1.0, 2.0]


def test_from_csv_needs_its_columns() -> None:
    with pytest.raises(ValueError, match="lacks"):
        from_csv("designation,method\n10K1,LRFD\n")


def test_parse_pages() -> None:
    assert parse_pages("2-5, 11") == [2, 3, 4, 5, 11]


def test_settings_omit_defaults() -> None:
    assert "joists" not in DesignSettings().model_dump()
    settings = JoistSettings(
        catalog=[
            JoistCatalogEntry(
                designation="10K1", method="LRFD", spans=[20.0], total=[298.0], red=[97.0]
            )
        ],
        members=[JoistMember(element_id=3, designation="10K1")],
    )
    dumped = settings.model_dump()
    assert "live_limit" not in dumped and "live_cases" not in dumped
    assert settings.entry("10k1", "LRFD") is not None
    assert settings.entry("10K1", "ASD") is None
    assert settings.member(3) is not None
