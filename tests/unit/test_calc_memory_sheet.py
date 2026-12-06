"""The member sheet of the calculation memory: labels, lengths with units, one language."""

from __future__ import annotations

import pytest

from opensees_studio.core import Project
from opensees_studio.core.design.calc import CalcStep, LimitStateCheck
from opensees_studio.core.geometry.elements import ElasticBeamColumn
from opensees_studio.core.geometry.node import Node
from opensees_studio.core.units import UnitSystem
from opensees_studio.services.calc_memory import build_member_memory, odt_bytes
from opensees_studio.services.design_i18n import translate_design
from opensees_studio.services.steel_design import DesignReport, MemberResult


def _project() -> Project:
    project = Project()
    project.meta.units = UnitSystem.SI_M_KN
    project.nodes = [Node(id=1, coords=(0.0, 0.0, 0.0)), Node(id=2, coords=(0.0, 0.0, 4.0))]
    project.elements = [ElasticBeamColumn(id=12, nodes=(1, 2), section_id=1)]
    return project


def _report() -> DesignReport:
    member = MemberResult(
        element_id=12,
        shape="W18X50",
        status="OK",
        ratio=0.62,
        check="Major flexure",
        equation="F2-2 inelastic LTB",
        load_set="Combination 1.2D+1.6L",
        station=0.5,
        unbraced=(4.0, 2.0, 2.0),
        length=4.0,
        member_length=8.0,
        k_factors=(1.0, 0.8),
        checks=[
            LimitStateCheck(
                "Major flexure",
                "F2-2 inelastic LTB",
                demand=200.0,
                capacity=320.0,
                ratio=0.625,
                steps=(CalcStep("Critical stress", "kv from G2-5", "", 1.0),),
            )
        ],
        notes=["Tensile rupture (D2-2) needs the net area and is not checked."],
    )
    return DesignReport(members=[member])


def test_the_member_is_named_by_its_label() -> None:
    page = build_member_memory(_project(), _report(), fmt="markdown")
    assert "## Element B12 - W18X50" in page
    assert "| B12 | W18X50 | 0.620 | OK |" in page


def test_a_named_member_is_named_by_its_name() -> None:
    project = _project()
    project.elements[0].name = "C-3"
    page = build_member_memory(project, _report(), fmt="markdown")
    assert "## Element C-3 - W18X50" in page


def test_the_sheet_gives_the_lengths_and_how_the_effective_lengths_follow() -> None:
    page = build_member_memory(_project(), _report(), fmt="markdown")
    assert "### Length and effective lengths" in page
    assert "| Element length | L |  | 4 | m |" in page
    assert "| Physical member length | Lm |  | 8 | m |" in page
    assert "| Effective length, minor axis | Ky Ly | 0.8 × 2 | 1.6 | m |" in page


def test_the_properties_carry_their_units() -> None:
    page = build_member_memory(_project(), _report(), fmt="markdown")
    assert "| Property | Value | Unit |" in page
    assert "| A | " in page and " m² |" in page
    assert " m⁴ |" in page
    # the slenderness uses the shape's radius of gyration, in the same units
    assert "| Slenderness, minor axis | Ky Ly / ry |" in page


def test_the_spanish_sheet_has_no_english_design_words() -> None:
    page = build_member_memory(_project(), _report(), language="es", fmt="markdown")
    assert "## Barra B12 - W18X50" in page
    assert "Flexión eje mayor" in page and "F2-2 PLT inelástico" in page
    assert "Conjunto de carga Combinación 1.2D+1.6L" in page
    assert "Tensión crítica" in page and "kv según G2-5" in page
    assert "La rotura por tracción (D2-2) requiere el área neta" in page
    assert "| Propiedad | Valor | Unidad |" in page
    for english in ("Major flexure", "inelastic LTB", "Property", "Critical stress", "Combination"):
        assert english not in page


@pytest.mark.parametrize("fmt", ["html", "latex"])
def test_every_format_carries_the_lengths(fmt: str) -> None:
    page = build_member_memory(_project(), _report(), language="es", fmt=fmt)  # type: ignore[arg-type]
    assert "Longitud efectiva, eje menor" in page
    assert "B12" in page


def test_the_odt_carries_the_lengths() -> None:
    import io
    import zipfile

    data = odt_bytes(_project(), _report(), language="es")
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        content = package.read("content.xml").decode()
    assert "Longitud efectiva, eje menor" in content and "Barra B12" in content


@pytest.mark.parametrize(
    ("english", "spanish"),
    [
        ("Compression - E3-1 (E3-4 about y)", "Compresión - E3-1 (E3-4 respecto a y)"),
        (
            "AISI S100-16 F2.1 lateral-torsional buckling",
            "AISI S100-16 F2.1 pandeo lateral-torsional",
        ),
        ("Cv2 from G2-9 to G2-11", "Cv2 según G2-9 a G2-11"),
        (
            "Slender element(s): effective area 0.930 Ag.",
            "Elemento(s) esbelto(s): área efectiva 0.930 Ag.",
        ),
        ("Case DEAD", "Caso DEAD"),
        ("not designed", "no diseñado"),
    ],
)
def test_the_design_words_in_spanish(english: str, spanish: str) -> None:
    assert translate_design(english, "es") == spanish
    assert translate_design(english, "en") == english
