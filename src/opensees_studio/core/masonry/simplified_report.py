"""The calculation memory of the masonry simplified check, in English or Spanish.

:func:`build_simplified_report` lays out the result of
:func:`core.masonry.simplified.simplified_check` once, as blocks: the project's
data, the method and its clauses, the data of the check, the earthquake, the
plan of every storey with each wall coloured by its ratio
(:mod:`core.masonry.plan_svg`), the summary per storey and direction, every
wall, and the conditions of the method. :meth:`SimplifiedReport.markdown` and
:meth:`SimplifiedReport.html` render the same blocks; the PDF is the HTML laid
out by ``views.report_pdf``. Masonry → Simplified Check saves it (Save
Report…), in the interface language. No Qt.
"""

from __future__ import annotations

import base64
import contextlib
import html as _html
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from opensees_studio import __version__
from opensees_studio.core.masonry.joint_reinforcement import vsr_stress_mpa
from opensees_studio.core.masonry.plan_svg import storey_plan_svg
from opensees_studio.core.masonry.simplified import (
    SimplifiedCheck,
    SimplifiedCheckSettings,
)
from opensees_studio.core.masonry.walls import MasonryWall
from opensees_studio.core.number_format import format_number
from opensees_studio.core.units import UnitSystem, labels_for

_ES = {
    "title": "Revisión rápida de muros de mampostería: método simplificado (NTC-M 2023)",
    "method": (
        "Método simplificado de la NTC-Mampostería 2023 (CDMX), 12.3.2.4, para "
        "estructuras Tipo II (1.6.1). El cortante de cada entrepiso se reparte entre "
        "los muros en proporción a su área efectiva AE = FAE·AT, con "
        "FAE = (1.33 L/H)² ≤ 1 (12.3.2.4.2.a), y cada muro se revisa con "
        "VmR = FR (0.5 v'm AT + 0.3 P) ≤ 1.5 FR v'm AT (12.4.3.2.1), P la carga "
        "vertical sin factorizar a media altura. No se cuenta el refuerzo horizontal (VsR)."
    ),
    "method_vsr": (
        "Método simplificado de la NTC-Mampostería 2023 (CDMX), 12.3.2.4, para "
        "estructuras Tipo II (1.6.1). El cortante de cada entrepiso se reparte entre "
        "los muros en proporción a su área efectiva AE = FAE·AT, con "
        "FAE = (1.33 L/H)² ≤ 1 (12.3.2.4.2.a), y cada muro se revisa con "
        "VR = VmR + VsR: VmR = FR (0.5 v'm AT + 0.3 P) ≤ 1.5 FR v'm AT (12.4.3.2.1), P la "
        "carga vertical sin factorizar a media altura, y VsR el refuerzo horizontal en "
        "juntas que se propone en los muros donde la mampostería sola no alcanza."
    ),
    "reinforcement": "Refuerzo horizontal propuesto",
    "reinforcement_text": (
        "La MP-001 no le asigna resistencia al refuerzo horizontal de un muro confinado "
        "(8.1, 8.5), así que se sigue la NTC-M 2023, como el resto de la revisión. En "
        "cada muro donde VmR no alcanza se colocan barras o alambres corrugados en las "
        "juntas, continuos a lo largo del muro y anclados con dobleces a 90° dentro de "
        "los castillos (4.2.6.2); no se aceptan escalerillas electrosoldadas (6.5.3.1.2). "
        "Se propone la cuantía mínima, ph fyh ≥ 0.3 MPa (6.5.3.3.1), con separación de "
        "seis hiladas y 450 mm a lo sumo (6.5.3.2.1) y a lo sumo el 5 % del área de la "
        "junta (6.5.3.3.2). Su aporte es VsR = {k} FR AT (12.4.3.3.2.{eq}, piezas {pieces}): "
        "con la f'm baja de la Tabla 12.2.3.1.2 una cuantía mayor que la mínima no suma "
        "resistencia (comentario de 12.4.3.3)."
    ),
    "solid": "macizas",
    "hollow": "huecas",
    "fyh": "fyh de las barras de junta",
    "bar": "Diámetro de las barras de junta",
    "course": "Altura de hilada",
    "joint": "Espesor de junta hj",
    "every": "cada",
    "courses": "hilada(s)",
    "bars": "Barras en junta",
    "ratio_before": "Relación sin refuerzo",
    "ratio_after": "Relación con refuerzo",
    "reinforced_none": "Ningún muro necesita refuerzo horizontal.",
    "insufficient": "Muros donde el refuerzo horizontal no alcanza (hay que aumentar el "
    "espesor, la longitud o la calidad de la mampostería): {walls}.",
    "reinforcement_error": "No se pudo proponer refuerzo horizontal: {error}",
    "data": "Datos",
    "seismic": "Sismo",
    "storeys": "Entrepisos",
    "walls": "Muros",
    "conditions": "Condiciones del método",
    "storey": "Entrepiso",
    "floor": "Nivel del piso",
    "area": "Área de piso",
    "weight": "Peso W",
    "force": "Fuerza F",
    "shear": "Cortante Vu",
    "ratio_x": "Relación X",
    "ratio_y": "Relación Y",
    "direction": "Dirección",
    "wall": "Muro",
    "ratio": "Relación",
    "status": "Estado",
    "clause": "Inciso",
    "condition": "Condición",
    "ok": "Cumple",
    "fails": "No cumple",
    "confirm": "Confirmar",
    "passes": "Todos los muros resisten el cortante de su entrepiso.",
    "not_passes": "Hay muros cuya relación demanda/resistencia pasa de 1.",
    "not_applies": "La estructura no cumple las condiciones del método simplificado: "
    "analizar con el método general (12.3.2.4.1).",
    "vm": "v'm",
    "fr": "FR",
    "unit_weight": "Peso volumétrico de la mampostería",
    "dead": "Carga muerta de piso",
    "live": "Carga viva de piso con sismo",
    "roof_live": "Carga viva de azotea con sismo",
    "load_factor": "Factor de carga del sismo",
    "c": "Coeficiente sísmico c",
    "total_weight": "Peso total W",
    "base_shear": "Cortante basal c·W",
    "project": "Proyecto",
    "project_name": "Nombre",
    "description": "Descripción",
    "author": "Autor",
    "company": "Empresa",
    "date": "Fecha",
    "program": "Programa",
    "units": "Unidades del modelo",
    "n_walls": "Muros de mampostería",
    "n_storeys": "Entrepisos de muros",
    "none": "—",
    "plans": "Plantas",
    "plan_of": "Planta del entrepiso {i} (base {z} {u})",
    "plan_note": "Cada muro con su nombre y su relación demanda/resistencia mayor: verde hasta 1, "
    "rojo si pasa de 1, gris si no es de carga.",
    "summary": "Resumen por entrepiso y dirección",
    "n": "Muros",
    "sum_l": "ΣL",
    "sum_ae": "ΣAE",
    "sum_vr": "ΣVmR",
    "conclusion": "Conclusión",
    "templates": {
        "area": "Área construida {area} m² (a lo sumo 250 m²).",
        "storeys": "{n} entrepiso(s) de muros (a lo sumo 2).",
        "height": "Altura {h} m (a lo sumo 5.5 m).",
        "plan_ratio": "Planta de {a} × {b} m: relación {r} (a lo sumo 2).",
        "slenderness": "Altura entre el lado menor de la planta {r} (a lo sumo 1.5).",
        "walls": "Entrepiso {i}: no hay muros de carga en {d}.",
        "perimeter": "Entrepiso {i}, {d}: los muros perimetrales del lado {side} miden {l}; "
        "la mitad del lado de la planta es {half}.",
        "eccentricity": "Entrepiso {i}, {d}: excentricidad de las áreas efectivas {e}, "
        "0.1 B = {limit}.",
        "floors": "Pisos y techo son losas que ligan los muros y son rígidas al corte.",
        "flexible": "Techo o piso liviano (flexible): el método simplificado no se aplica.",
        "continuity": "Al menos 75 % de la carga vertical en muros continuos desde la cimentación.",
        "rooms": "Áreas internas aproximadamente rectangulares, lado corto de 4 m a lo sumo.",
        "appendix": "Cubo de escaleras o cuarto de azotea de 15 % del área de la planta alta a lo sumo.",
    },
}

#: The templates of ``joint_reinforcement.TEMPLATES`` in Spanish.
_ERRORS_ES = {
    "fyh": "fyh = {fyh} MPa: la NTC-M admite a lo sumo 600 MPa (6.5.3.1.3).",
    "diameter": "Barra de {d} mm: el diámetro debe estar entre 3.5 mm y {largest} mm, tres "
    "cuartas partes de una junta de {joint} mm (4.2.2.2).",
    "minimum": "Ninguna combinación de barras de {d} mm en las juntas de un muro de {t} mm "
    "llega a ph fyh = 0.3 MPa sin pasar el 5 % de la junta y los 450 mm (6.5.3.2, 6.5.3.3).",
}

_EN = {
    "title": "Quick check of masonry walls: simplified method (NTC-M 2023)",
    "method": (
        "Simplified method of the NTC-Mampostería 2023 (Mexico City), 12.3.2.4, for "
        "Type II structures (1.6.1). The shear of each storey is shared among the "
        "walls in proportion to their effective area AE = FAE·AT, with "
        "FAE = (1.33 L/H)² ≤ 1 (12.3.2.4.2.a), and each wall is checked with "
        "VmR = FR (0.5 v'm AT + 0.3 P) ≤ 1.5 FR v'm AT (12.4.3.2.1), P the unfactored "
        "vertical load at mid-height. Horizontal reinforcement (VsR) is not counted."
    ),
    "method_vsr": (
        "Simplified method of the NTC-Mampostería 2023 (Mexico City), 12.3.2.4, for "
        "Type II structures (1.6.1). The shear of each storey is shared among the "
        "walls in proportion to their effective area AE = FAE·AT, with "
        "FAE = (1.33 L/H)² ≤ 1 (12.3.2.4.2.a), and each wall is checked with "
        "VR = VmR + VsR: VmR = FR (0.5 v'm AT + 0.3 P) ≤ 1.5 FR v'm AT (12.4.3.2.1), P the "
        "unfactored vertical load at mid-height, and VsR the joint reinforcement proposed "
        "for the walls whose masonry alone falls short."
    ),
    "reinforcement": "Proposed horizontal reinforcement",
    "reinforcement_text": (
        "MP-001 gives the horizontal reinforcement of a confined wall no strength (8.1, "
        "8.5), so the NTC-M 2023 is followed, as in the rest of the check. Every wall "
        "whose VmR falls short gets corrugated bars or wires in its joints, continuous "
        "along the wall and anchored with 90° hooks inside the castillos (4.2.6.2); welded "
        "ladders are not accepted (6.5.3.1.2). The minimum is proposed, ph fyh ≥ 0.3 MPa "
        "(6.5.3.3.1), at most six courses and 450 mm apart (6.5.3.2.1) and at most 5 % of "
        "the joint (6.5.3.3.2). It adds VsR = {k} FR AT (12.4.3.3.2.{eq}, {pieces} pieces): "
        "with the low f'm of Tabla 12.2.3.1.2 more than the minimum adds no strength "
        "(commentary to 12.4.3.3)."
    ),
    "solid": "solid",
    "hollow": "hollow",
    "fyh": "fyh of the joint bars",
    "bar": "Diameter of the joint bars",
    "course": "Course height",
    "joint": "Joint thickness hj",
    "every": "every",
    "courses": "course(s)",
    "bars": "Joint bars",
    "ratio_before": "Ratio without",
    "ratio_after": "Ratio with",
    "reinforced_none": "No wall needs horizontal reinforcement.",
    "insufficient": "Walls where the horizontal reinforcement is not enough (make the wall "
    "thicker or longer, or the masonry better): {walls}.",
    "reinforcement_error": "No horizontal reinforcement could be proposed: {error}",
    "data": "Data",
    "seismic": "Earthquake",
    "storeys": "Storeys",
    "walls": "Walls",
    "conditions": "Conditions of the method",
    "storey": "Storey",
    "floor": "Floor level",
    "area": "Floor area",
    "weight": "Weight W",
    "force": "Force F",
    "shear": "Shear Vu",
    "ratio_x": "Ratio X",
    "ratio_y": "Ratio Y",
    "direction": "Direction",
    "wall": "Wall",
    "ratio": "Ratio",
    "status": "Status",
    "clause": "Clause",
    "condition": "Condition",
    "ok": "Met",
    "fails": "Not met",
    "confirm": "Confirm",
    "passes": "Every wall resists the shear of its storey.",
    "not_passes": "Some walls have a demand over strength ratio above 1.",
    "not_applies": "The structure does not meet the conditions of the simplified method: "
    "use the general method (12.3.2.4.1).",
    "vm": "v'm",
    "fr": "FR",
    "unit_weight": "Unit weight of the masonry",
    "dead": "Floor dead load",
    "live": "Floor live load with earthquake",
    "roof_live": "Roof live load with earthquake",
    "load_factor": "Load factor of the earthquake",
    "c": "Seismic coefficient c",
    "total_weight": "Total weight W",
    "base_shear": "Base shear c·W",
    "project": "Project",
    "project_name": "Name",
    "description": "Description",
    "author": "Author",
    "company": "Company",
    "date": "Date",
    "program": "Program",
    "units": "Units of the model",
    "n_walls": "Masonry walls",
    "n_storeys": "Storeys of walls",
    "none": "—",
    "plans": "Plans",
    "plan_of": "Plan of storey {i} (base {z} {u})",
    "plan_note": "Every wall with its name and its larger demand over strength ratio: green up "
    "to 1, red above 1, grey when it carries no load.",
    "summary": "Summary per storey and direction",
    "n": "Walls",
    "sum_l": "ΣL",
    "sum_ae": "ΣAE",
    "sum_vr": "ΣVmR",
    "conclusion": "Conclusion",
    "templates": {},
}


#: The words of a coefficient's note (``core.rnc07.reduced_coefficient``) in Spanish.
_NOTE_ES = (
    ("given by hand", "dado a mano"),
    ("without a rigid diaphragm", "sin diafragma rígido"),
    ("no rigid diaphragm", "sin diafragma rígido"),
    ("less than 4 m", "menos de 4 m"),
    ("4 to 7 m", "entre 4 y 7 m"),
    ("7 to 13 m", "entre 7 y 13 m"),
    ("solid pieces", "piezas macizas"),
    ("hollow pieces", "piezas huecas"),
    ("Group A x 1.5", "Grupo A × 1.5"),
    ("zone", "zona"),
    ("soil", "suelo"),
)


def _note(note: str, language: str) -> str:
    if language == "es":
        for en, es in _NOTE_ES:
            note = note.replace(en, es)
    return note


def _f(value: float) -> str:
    return f"{format_number(value)}"


@dataclass(frozen=True)
class Figure:
    """A drawing of the memory: its file name (Markdown), caption and SVG."""

    name: str
    caption: str
    svg: str


@dataclass(frozen=True)
class Text:
    """A heading (``"h1"``, ``"h2"``) or a paragraph (``"p"``)."""

    kind: str
    text: str


@dataclass(frozen=True)
class Table:
    """A table; ``ratios`` are the columns that hold a demand over strength ratio."""

    header: list[str]
    rows: list[list[str]]
    ratios: tuple[int, ...] = ()


@dataclass
class SimplifiedReport:
    """The memory as blocks: :class:`Text`, :class:`Table` or :class:`Figure`."""

    title: str
    blocks: list[Text | Table | Figure] = field(default_factory=list)

    @property
    def figures(self) -> list[Figure]:
        return [b for b in self.blocks if isinstance(b, Figure)]

    def markdown(self, image_prefix: str = "") -> str:
        """Markdown; each figure is an image ``image_prefix + figure.name`` saved beside it."""
        out: list[str] = []
        for block in self.blocks:
            if isinstance(block, Figure):
                out += [f"![{block.caption}]({image_prefix}{block.name})", "", f"*{block.caption}*"]
            elif isinstance(block, Table):
                header = block.header
                out += ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
                out += ["| " + " | ".join(row) + " |" for row in block.rows]
            else:
                prefix = {"h1": "# ", "h2": "## "}.get(block.kind, "")
                out.append(prefix + block.text)
            out.append("")
        return "\n".join(out).rstrip("\n") + "\n"

    def html(self) -> str:
        """One HTML page, the drawings inline (``data:image/svg+xml``), for the browser and PDF."""
        e = _html.escape
        out = [
            "<!DOCTYPE html><html><head><meta charset='utf-8'>",
            f"<title>{e(self.title)}</title>",
            "<style>body{font-family:sans-serif;font-size:10pt;max-width:60em;margin:auto}"
            "table{border-collapse:collapse;margin:0.5em 0}"
            "th,td{border:1px solid #888;padding:2px 6px;text-align:right}"
            "th{background:#eee}td:first-child,th:first-child{text-align:left}"
            ".fails{color:#d62728;font-weight:bold}.ok{color:#2ca02c}"
            "</style></head><body>",
        ]
        for block in self.blocks:
            if isinstance(block, Figure):
                data = base64.b64encode(block.svg.encode("utf-8")).decode("ascii")
                # The caption is the drawing's own title; no <figure>: Qt's rich text
                # (the PDF) lays an image out only inside a paragraph.
                out.append(
                    f"<p align='center'><img src='data:image/svg+xml;base64,{data}' "
                    f"width='560' alt='{e(block.caption)}'></p>"
                )
            elif isinstance(block, Table):
                out.append("<table><thead><tr>")
                out += [f"<th>{e(h)}</th>" for h in block.header]
                out.append("</tr></thead><tbody>")
                for row in block.rows:
                    cells = (_cell(c, i in block.ratios) for i, c in enumerate(row))
                    out.append("<tr>" + "".join(cells) + "</tr>")
                out.append("</tbody></table>")
            else:
                tag = {"h1": "h1", "h2": "h2"}.get(block.kind, "p")
                out.append(f"<{tag}>{e(block.text)}</{tag}>")
        out.append("</body></html>")
        return "\n".join(out) + "\n"


def _cell(text: str, ratio: bool) -> str:
    """A cell; a ratio above 1 in red."""
    css = ""
    if ratio:
        with contextlib.suppress(ValueError):
            css = " class='fails'" if float(text) > 1.0 + 1e-9 else " class='ok'"
    return f"<td{css}>{_html.escape(text)}</td>"


def build_simplified_report(
    result: SimplifiedCheck,
    settings: SimplifiedCheckSettings,
    units: UnitSystem = UnitSystem.SI_M_N,
    language: str = "en",
    *,
    walls: Sequence[MasonryWall] = (),
    meta: object | None = None,
) -> SimplifiedReport:
    """The memory of ``result`` in ``language`` (``"en"`` or ``"es"``).

    ``walls`` draws the plans (none without them); ``meta`` is the project's
    ``ProjectMeta`` for the project's data.
    """
    t = _ES if language == "es" else _EN
    templates: dict[str, str] = t["templates"]  # type: ignore[assignment]
    labels = labels_for(units)
    length, force = labels.length, labels.force
    # Newtons read badly in a memory (2.676e+05): show kN, kgf as tf.
    k = 1.0
    if force in ("N", "kgf"):
        k, force = 1e-3, {"N": "kN", "kgf": "tf"}[force]

    def fv(value: float) -> str:
        return _f(value * k)

    report = SimplifiedReport(str(t["title"]))
    add = report.blocks.append

    def table(header: list[str], rows: list[list[str]], ratios: tuple[int, ...] = ()) -> None:
        add(Table(header, rows, ratios))

    add(Text("h1", str(t["title"])))
    none = str(t["none"])
    rows = []
    if meta is not None:
        rows += [
            [str(t["project_name"]), str(getattr(meta, "name", "")) or none],
            [str(t["description"]), str(getattr(meta, "description", "")) or none],
            [str(t["author"]), str(getattr(meta, "author", "")) or none],
            [str(t["company"]), str(getattr(meta, "company", "")) or none],
            [str(t["date"]), str(getattr(meta, "date", "")) or none],
        ]
    rows += [
        [str(t["program"]), f"OpenSees Studio {__version__}"],
        [str(t["units"]), f"{length}, {force}"],
        [str(t["n_storeys"]), str(len(result.storeys))],
    ]
    if walls:
        rows.append([str(t["n_walls"]), str(len(walls))])
    add(Text("h2", str(t["project"])))
    table(["", ""], rows)
    add(Text("p", str(t["method_vsr" if settings.horizontal_reinforcement else "method"])))
    add(Text("h2", str(t["data"])))
    table(
        ["", ""],
        [
            [str(t["vm"]), f"{settings.vm_mpa:g} MPa"],
            [str(t["fr"]), f"{settings.fr:g}"],
            [str(t["unit_weight"]), f"{settings.unit_weight_kn_m3:g} kN/m³"],
            [str(t["dead"]), f"{settings.floor_dead_kpa:g} kPa"],
            [str(t["live"]), f"{settings.floor_live_kpa:g} kPa"],
            [str(t["roof_live"]), f"{settings.roof_live_kpa:g} kPa"],
            [str(t["load_factor"]), f"{settings.load_factor:g}"],
        ]
        + (
            [
                [str(t["fyh"]), f"{settings.fyh_mpa:g} MPa"],
                [str(t["bar"]), f"{settings.bar_diameter_mm:g} mm"],
                [str(t["course"]), f"{settings.course_mm:g} mm"],
                [str(t["joint"]), f"{settings.joint_mm:g} mm"],
            ]
            if settings.horizontal_reinforcement
            else []
        ),
    )
    add(Text("h2", str(t["seismic"])))
    table(
        ["", ""],
        [
            [str(t["c"]), f"{_f(result.coefficient)} ({_note(result.code_note, language)})"],
            [str(t["total_weight"]), f"{fv(result.total_weight)} {force}"],
            [str(t["base_shear"]), f"{fv(result.base_shear)} {force}"],
        ],
    )
    add(Text("h2", str(t["storeys"])))
    table(
        [
            str(t["storey"]),
            f"{t['floor']} ({length})",
            f"{t['area']} ({length}²)",
            f"{t['weight']} ({force})",
            f"{t['force']} ({force})",
            f"{t['shear']} ({force})",
            str(t["ratio_x"]),
            str(t["ratio_y"]),
        ],
        [
            [
                str(s.index),
                _f(s.floor),
                _f(s.floor_area),
                fv(s.weight),
                fv(s.force),
                fv(s.shear),
                f"{s.ratio(0):.3f}",
                f"{s.ratio(1):.3f}",
            ]
            for s in result.storeys
        ],
        (6, 7),
    )
    if walls:
        add(Text("h2", str(t["plans"])))
        add(Text("p", str(t["plan_note"])))
        by_id = {w.id: w for w in walls}
        for s in result.storeys:
            ratios: dict[int, float] = {}
            for w in s.walls:
                ratios[w.wall_id] = max(ratios.get(w.wall_id, 0.0), w.ratio)
            tol = 1e-6 * max(1.0, abs(s.base))
            storey_walls = [w for w in walls if abs(w.base - s.base) <= max(tol, 0.005)]
            storey_walls = storey_walls or [by_id[i] for i in ratios if i in by_id]
            caption = str(t["plan_of"]).format(i=s.index, z=_f(s.base), u=length)
            svg = storey_plan_svg(storey_walls, ratios, title=caption, length_unit=length)
            add(Figure(f"plan-{s.index}.svg", caption, svg))
    add(Text("h2", str(t["summary"])))
    summary = []
    for s in result.storeys:
        for d in (0, 1):
            in_d = s.in_direction(d)
            if not in_d:
                continue
            ratio = s.ratio(d)
            summary.append(
                [
                    str(s.index),
                    "XY"[d],
                    str(len(in_d)),
                    _f(sum(w.length * w.share for w in in_d)),
                    _f(sum(w.ae for w in in_d)),
                    fv(s.shear),
                    fv(sum(w.capacity for w in in_d)),
                    f"{ratio:.3f}",
                    str(t["ok"] if ratio <= 1.0 + 1e-9 else t["fails"]),
                ]
            )
    table(
        [
            str(t["storey"]),
            str(t["direction"]),
            str(t["n"]),
            f"{t['sum_l']} ({length})",
            f"{t['sum_ae']} ({length}²)",
            f"Vu ({force})",
            f"{'ΣVR' if settings.horizontal_reinforcement else t['sum_vr']} ({force})",
            str(t["ratio"]),
            str(t["status"]),
        ],
        summary,
        (7,),
    )
    add(Text("h2", str(t["walls"])))
    vsr = settings.horizontal_reinforcement
    table(
        [
            str(t["storey"]),
            str(t["direction"]),
            str(t["wall"]),
            f"L ({length})",
            f"H ({length})",
            f"AT ({length}²)",
            "FAE",
            f"AE ({length}²)",
            f"P ({force})",
            f"Vu ({force})",
            f"VmR ({force})",
            *([f"VsR ({force})"] if vsr else []),
            str(t["ratio"]),
        ],
        [
            [
                str(s.index),
                "XY"[w.direction],
                w.name,
                _f(w.length),
                _f(w.height),
                _f(w.at),
                f"{w.fae:.3f}",
                _f(w.ae),
                fv(w.p),
                fv(w.demand),
                fv(w.vmr),
                *([fv(w.vsr)] if vsr else []),
                f"{w.ratio:.3f}",
            ]
            for s in result.storeys
            for w in s.walls
        ],
        (12 if vsr else 11,),
    )
    if settings.horizontal_reinforcement:
        _reinforcement(result, settings, t, add, fv, force)
    add(Text("h2", str(t["conditions"])))
    table(
        [str(t["status"]), str(t["clause"]), str(t["condition"])],
        [
            [
                str(t[c.status]),
                c.clause,
                templates.get(c.key, c.template).format(**dict(c.values)),
            ]
            for c in result.conditions
        ],
    )
    add(Text("h2", str(t["conclusion"])))
    add(Text("p", str(t["passes"] if result.passes else t["not_passes"])))
    if not result.method_applies:
        add(Text("p", str(t["not_applies"])))
    return report


def _reinforcement(
    result: SimplifiedCheck,
    settings: SimplifiedCheckSettings,
    t: Mapping[str, object],
    add: Callable[[Text | Table | Figure], None],
    fv: Callable[[float], str],
    force: str,
) -> None:
    """The section of the proposed horizontal reinforcement."""
    add(Text("h2", str(t["reinforcement"])))
    hollow = settings.hollow_pieces
    add(
        Text(
            "p",
            str(t["reinforcement_text"]).format(
                k=f"{vsr_stress_mpa(hollow):g}",
                eq="a" if hollow else "b",
                pieces=t["hollow" if hollow else "solid"],
            ),
        )
    )
    error = result.reinforcement_error
    if error is not None:
        es = t is _ES
        reason = _ERRORS_ES[error.key].format(**error.values) if es else str(error)
        add(Text("p", str(t["reinforcement_error"]).format(error=reason)))
        return
    rows = []
    for s, w in result.reinforced:
        layout = w.reinforcement
        assert layout is not None
        rows.append(
            [
                str(s.index),
                "XY"[w.direction],
                w.name,
                f"{layout.thickness_mm:g}",
                layout.describe(str(t["every"]), str(t["courses"])),
                f"{layout.ph_fyh_mpa:.3f}",
                fv(w.vmr),
                fv(w.vsr),
                fv(w.demand),
                f"{w.masonry_ratio:.3f}",
                f"{w.ratio:.3f}",
            ]
        )
    if not rows:
        add(Text("p", str(t["reinforced_none"])))
        return
    add(
        Table(
            [
                str(t["storey"]),
                str(t["direction"]),
                str(t["wall"]),
                "t (mm)",
                str(t["bars"]),
                "ph fyh (MPa)",
                f"VmR ({force})",
                f"VsR ({force})",
                f"Vu ({force})",
                str(t["ratio_before"]),
                str(t["ratio_after"]),
            ],
            rows,
            (9, 10),
        )
    )
    short = sorted({w.name for _, w in result.insufficient})
    if short:
        add(Text("p", str(t["insufficient"]).format(walls=", ".join(short))))


def simplified_report(
    result: SimplifiedCheck,
    settings: SimplifiedCheckSettings,
    units: UnitSystem = UnitSystem.SI_M_N,
    language: str = "en",
) -> str:
    """The memory of ``result`` as Markdown without plans (see :func:`build_simplified_report`)."""
    return build_simplified_report(result, settings, units, language).markdown()


__all__ = [
    "Figure",
    "SimplifiedReport",
    "Table",
    "Text",
    "build_simplified_report",
    "simplified_report",
]
