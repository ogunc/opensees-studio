"""Masonry → Simplified Check: the NTC-M 2023 simplified method (12.3.2.4)."""

from __future__ import annotations

import pytest

from opensees_studio.core.masonry import MasonryWall
from opensees_studio.core.masonry.simplified import (
    SimplifiedCheckError,
    SimplifiedCheckSettings,
    fae,
    simplified_check,
)
from opensees_studio.core.masonry.simplified_report import simplified_report
from opensees_studio.core.units import UnitSystem

KN = 1000.0  # newtons


def _box(width: float = 8.0, depth: float = 6.0, height: float = 2.5) -> list[MasonryWall]:
    """Four 15 cm walls around a ``width`` × ``depth`` m plan (SI m, N)."""
    corners = [(0.0, 0.0), (width, 0.0), (width, depth), (0.0, depth)]
    return [
        MasonryWall(
            id=i + 1,
            start=corners[i],
            end=corners[(i + 1) % 4],
            height=height,
            thickness=0.15,
        )
        for i in range(4)
    ]


def test_fae_follows_the_aspect_of_the_wall() -> None:
    assert fae(3.0, 2.5) == 1.0
    assert fae(1.0, 2.5) == pytest.approx((1.33 / 2.5) ** 2)
    assert fae(1.0, 0.0) == 1.0


def test_a_box_by_hand() -> None:
    settings = SimplifiedCheckSettings(coefficient=0.3)
    result = simplified_check(_box(), settings)
    (storey,) = result.storeys
    # W: roof slab 4.0 + 0.4 kPa × 48 m², plus half of 28 m × 0.15 m × 2.5 m × 18 kN/m³.
    walls = 18.0 * 0.15 * 28.0 * 2.5
    weight = (4.4 * 48.0 + 0.5 * walls) * KN
    assert result.total_weight == pytest.approx(weight)
    assert result.base_shear == pytest.approx(0.3 * weight)
    shear = 0.3 * weight  # load factor 1.0 (RNC-07 Art. 15, C4u)
    assert storey.shear == pytest.approx(shear)
    x = storey.in_direction(0)
    assert sorted(w.wall_id for w in x) == [1, 3]
    wall = x[0]
    at = 0.15 * 8.0
    assert (wall.at, wall.fae, wall.ae) == pytest.approx((at, 1.0, at))
    # Mid-height load: the whole floor weight shared by length.
    p = weight * 8.0 / 28.0
    assert wall.p == pytest.approx(p)
    vmr = min(0.7 * (0.5 * 0.2e6 * at + 0.3 * p), 1.5 * 0.7 * 0.2e6 * at)
    assert wall.capacity == pytest.approx(vmr)
    assert wall.demand == pytest.approx(shear / 2)
    assert storey.ratio(0) == pytest.approx(shear / (2 * vmr))
    assert result.passes and result.method_applies


def test_the_units_of_the_project_do_not_change_the_ratios() -> None:
    settings = SimplifiedCheckSettings(coefficient=0.3)
    si = simplified_check(_box(), settings)
    mm = [
        w.model_copy(
            update={
                "start": (w.start[0] * 1000, w.start[1] * 1000),
                "end": (w.end[0] * 1000, w.end[1] * 1000),
                "height": w.height * 1000,
                "thickness": w.thickness * 1000,
            }
        )
        for w in _box()
    ]
    other = simplified_check(mm, settings, UnitSystem.SI_MM_N)
    assert other.storeys[0].ratio(0) == pytest.approx(si.storeys[0].ratio(0))
    assert other.total_weight == pytest.approx(si.total_weight)


def test_the_seismic_code_gives_the_coefficient() -> None:
    result = simplified_check(_box(), SimplifiedCheckSettings(reduced_coefficient=False))
    assert result.coefficient == pytest.approx(0.45)  # RNC-07 Ec. 3 minimum S a0
    assert result.base_shear == pytest.approx(sum(s.force for s in result.storeys))


def _rnc07_example() -> list[MasonryWall]:
    """RNC-07 Anexo D, Ejemplo I: 9 × 7 m, two storeys of 2.5 m, load-bearing walls 1 to 4."""
    plan = [((x, 0.0), (x, 2.5)) for x in (0.0, 9.0)]
    plan += [((x, 4.5), (x, 7.0)) for x in (0.0, 9.0)]
    plan += [(a, b) for y in (0.0, 7.0) for a, b in (((0, y), (1.5, y)), ((7.5, y), (9, y)))]
    plan += [((3.0, y), (6.0, y)) for y in (0.0, 7.0)]
    plan += [((x, 0.0), (x, 1.5)) for x in (3.0, 6.0)]
    plan += [((x, 5.5), (x, 7.0)) for x in (3.0, 6.0)]
    return [
        MasonryWall(id=i + 1, start=a, end=b, height=2.5, thickness=0.15, base=z)
        for i, (z, (a, b)) in enumerate((z, ab) for z in (0.0, 2.5) for ab in plan)
    ]


@pytest.mark.parametrize(("hollow", "c"), [(False, 0.31), (True, 0.42)])
def test_the_rnc07_example_takes_the_reduced_coefficient(hollow: bool, c: float) -> None:
    # Managua: zone C (a0 0.3), soil II, Group B, 5 m tall (RNC-07 Anexo D p. 131-132).
    settings = SimplifiedCheckSettings(hollow_pieces=hollow, floor_areas_m2=[63.0, 63.0])
    result = simplified_check(_rnc07_example(), settings)
    assert result.coefficient == pytest.approx(c)
    assert "Table 3" in result.code_note
    assert result.base_shear == pytest.approx(c * result.total_weight)
    roof, first = result.storeys[1], result.storeys[0]
    # Ec. 11: Fi proportional to Wi hi.
    assert roof.force / first.force == pytest.approx(roof.weight * 5.0 / (first.weight * 2.5))
    assert first.shear == pytest.approx(result.base_shear)
    assert result.method_applies


def test_the_reduced_coefficients_of_tabla_3() -> None:
    from opensees_studio.core.rnc07 import Rnc07Error, reduced_coefficient

    assert reduced_coefficient("C", "II", 3.0, hollow=False)[0] == 0.30
    assert reduced_coefficient("C", "II", 4.0, hollow=False)[0] == 0.31
    assert reduced_coefficient("B", "III", 7.0, hollow=True)[0] == 0.48
    assert reduced_coefficient("A", "I", 5.0, hollow=True, group="A")[0] == pytest.approx(0.12)
    assert reduced_coefficient("C", "II", 2.8, hollow=False, rigid=False)[0] == 0.47
    flexible = reduced_coefficient("C", "II", 5.0, hollow=False, rigid=False, a0=0.3)
    assert flexible[0] == pytest.approx(0.45)  # Ec. 8, a0 S
    with pytest.raises(Rnc07Error, match="12 m"):
        reduced_coefficient("C", "II", 12.5, hollow=False)


def test_conditions_of_the_method() -> None:
    result = simplified_check(_box(30.0, 10.0), SimplifiedCheckSettings(coefficient=0.3))
    status = {c.key: c.status for c in result.conditions}
    assert status["area"] == "fails"  # 300 m² > 250 m²
    assert status["plan_ratio"] == "fails"  # 3 > 2
    assert status["rooms"] == "confirm"
    assert not result.method_applies
    flexible = simplified_check(
        _box(), SimplifiedCheckSettings(coefficient=0.3, rigid_floors=False)
    )
    assert "flexible" in {c.key for c in flexible.conditions}
    assert not flexible.method_applies


def test_a_wall_along_one_direction_only_fails() -> None:
    walls = [w for w in _box() if w.id in (1, 3)]
    result = simplified_check(walls, SimplifiedCheckSettings(coefficient=0.3))
    assert any(c.key == "walls" and c.status == "fails" for c in result.conditions)


def test_no_walls_is_an_error() -> None:
    with pytest.raises(SimplifiedCheckError):
        simplified_check([], SimplifiedCheckSettings())


def test_settings_save_nothing_when_default() -> None:
    assert SimplifiedCheckSettings().model_dump() == {}
    assert SimplifiedCheckSettings(vm_mpa=0.3).model_dump() == {"vm_mpa": 0.3}


@pytest.mark.parametrize(("language", "title"), [("en", "Quick check"), ("es", "Revisión rápida")])
def test_the_report_in_both_languages(language: str, title: str) -> None:
    settings = SimplifiedCheckSettings()
    text = simplified_report(simplified_check(_box(), settings), settings, language=language)
    assert text.startswith(f"# {title}")
    assert "12.4.3.2.1" in text
    assert "Wall 1" in text
    if language == "es":
        assert "Cumple" in text and "Met" not in text
        assert "zona C, suelo II, menos de 4 m, piezas macizas" in text


def test_the_full_memory_has_the_project_the_plans_and_the_summary() -> None:
    from opensees_studio.core.masonry.simplified_report import build_simplified_report
    from opensees_studio.core.project import ProjectMeta

    walls = _rnc07_example()
    settings = SimplifiedCheckSettings(floor_areas_m2=[63.0, 63.0])
    result = simplified_check(walls, settings)
    meta = ProjectMeta(name="Ejemplo I", author="Marcel")
    report = build_simplified_report(result, settings, language="es", walls=walls, meta=meta)
    assert [f.name for f in report.figures] == ["plan-1.svg", "plan-2.svg"]
    assert report.figures[0].svg.startswith("<svg")
    assert "#d62728" in report.figures[0].svg  # a wall over its strength, in red
    md = report.markdown("casa-")
    assert "| Nombre | Ejemplo I |" in md and "| Autor | Marcel |" in md
    assert "![Planta del entrepiso 1 (base 0 m)](casa-plan-1.svg)" in md
    assert "## Resumen por entrepiso y dirección" in md
    assert "kN" in md and "e+0" not in md  # forces in kN, not 2.676e+05 N
    page = report.html()
    assert page.count("data:image/svg+xml;base64,") == 2
    assert "class='fails'" in page and "<h2>Conclusión</h2>" in page


def test_a_tiny_eccentricity_reads_zero() -> None:
    result = simplified_check(_box(), SimplifiedCheckSettings(coefficient=0.3))
    texts = [c.message for c in result.conditions if c.key == "eccentricity"]
    assert texts and all("e-1" not in t for t in texts)
