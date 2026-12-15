"""The calculation memory of Masonry → Reinforced Walls, in English or Spanish.

The same blocks as the simplified check's memory
(:class:`core.masonry.simplified_report.SimplifiedReport`): the method, the
data, the bars of each wall and every check per wall, storey and direction.
No Qt.
"""

from __future__ import annotations

from opensees_studio import __version__
from opensees_studio.core.masonry.simplified_report import SimplifiedReport, Table, Text
from opensees_studio.core.masonry.tms402_check import Tms402Check
from opensees_studio.core.number_format import format_number
from opensees_studio.core.units import UnitSystem, labels_for

_EN: dict[str, str] = {
    "title": "Reinforced masonry shear walls: strength design (TMS 402-16)",
    "method": (
        "Strength design of TMS 402-16 chapter 9 (the equations of the 2008 MSJC "
        "Code 3.3). Flexure and axial load by strain compatibility (εmu at the "
        "compression end, 0.80 f'm over a = 0.80 c, bars elastic-plastic), "
        "φ = 0.9; shear Vn = (Vnm + Vns) γg with Vnm = [4.0 - 1.75 Mu/(Vu dv)] An "
        "√f'm + 0.25 Pu and Vns = 0.5 (Av/s) fy dv, at most 6 to 4 An √f'm γg, "
        "φ = 0.8; maximum flexural reinforcement of 9.3.3.2 with D + 0.75 L. A "
        "special wall carries the shear of 1.25 Mn, at most 2.5 Vu (7.3.2.6.1.1), "
        "and the minimum ratios and spacing of 7.3.2.6. The storey shear and "
        "overturning moment come from the simplified check and are shared among "
        "the walls in proportion to their effective area; Pu is 0.9 D and "
        "1.2 D + {f1} L. Each wall is its full length; openings are not deducted."
    ),
    "project": "Project",
    "program": "Program",
    "units": "Units",
    "data": "Data",
    "unit": "Masonry units",
    "concrete": "concrete",
    "clay": "clay",
    "fm": "f'm",
    "fy": "fy",
    "class": "Shear wall class",
    "ordinary": "ordinary",
    "intermediate": "intermediate",
    "special": "special",
    "grouting": "Grouting",
    "full": "grouted solid (γg = 1.0)",
    "partial": "partially grouted (γg = 0.75)",
    "compression_steel": "Bars in compression counted",
    "yes": "yes",
    "no": "no",
    "coefficient": "Seismic coefficient",
    "bars": "Reinforcement",
    "checks": "Checks",
    "wall": "Wall",
    "storey": "Storey",
    "dir": "Dir.",
    "length": "L",
    "thickness": "t",
    "vertical": "Vertical bars",
    "horizontal": "Horizontal",
    "status": "Status",
    "ok": "OK",
    "fails": "Fails",
    "skipped": "Partitions not checked: {walls}.",
    "notes": "Notes",
    "none": "none",
    "beyond": "axial load beyond the section",
    "ratios": "reinforcement ratios below 7.3.2.6 (c)",
    "rho_fails": "over the maximum reinforcement of 9.3.3.2",
    "spacing_fails": "bar spacing over the limit",
    "every": "@",
}

_ES: dict[str, str] = {
    "title": "Muros de cortante de mampostería reforzada: diseño por resistencia (TMS 402-16)",
    "method": (
        "Diseño por resistencia del capítulo 9 de la TMS 402-16 (las ecuaciones del "
        "MSJC 2008, 3.3). Flexocompresión por compatibilidad de deformaciones (εmu en "
        "el borde comprimido, 0.80 f'm sobre a = 0.80 c, barras elastoplásticas), "
        "φ = 0.9; cortante Vn = (Vnm + Vns) γg con Vnm = [4.0 - 1.75 Mu/(Vu dv)] An "
        "√f'm + 0.25 Pu y Vns = 0.5 (Av/s) fy dv, a lo sumo de 6 a 4 An √f'm γg, "
        "φ = 0.8; refuerzo máximo a flexión de 9.3.3.2 con D + 0.75 L. Un muro especial "
        "resiste el cortante de 1.25 Mn, a lo sumo 2.5 Vu (7.3.2.6.1.1), y cumple las "
        "cuantías mínimas y separaciones de 7.3.2.6. El cortante y el momento de vuelco "
        "de cada entrepiso salen de la revisión simplificada y se reparten entre los "
        "muros en proporción a su área efectiva; Pu es 0.9 D y 1.2 D + {f1} L. Cada muro "
        "se toma con su longitud completa, sin descontar aberturas."
    ),
    "project": "Proyecto",
    "program": "Programa",
    "units": "Unidades",
    "data": "Datos",
    "unit": "Piezas",
    "concrete": "bloque de concreto",
    "clay": "arcilla",
    "fm": "f'm",
    "fy": "fy",
    "class": "Clase de muro de cortante",
    "ordinary": "ordinario",
    "intermediate": "intermedio",
    "special": "especial",
    "grouting": "Relleno",
    "full": "relleno total (γg = 1.0)",
    "partial": "relleno parcial (γg = 0.75)",
    "compression_steel": "Se cuentan las barras en compresión",
    "yes": "sí",
    "no": "no",
    "coefficient": "Coeficiente sísmico",
    "bars": "Refuerzo",
    "checks": "Revisiones",
    "wall": "Muro",
    "storey": "Entrepiso",
    "dir": "Dir.",
    "length": "L",
    "thickness": "t",
    "vertical": "Barras verticales",
    "horizontal": "Horizontal",
    "status": "Estado",
    "ok": "Cumple",
    "fails": "No cumple",
    "skipped": "Muros divisorios sin revisar: {walls}.",
    "notes": "Notas",
    "none": "ninguna",
    "beyond": "carga axial mayor que la de la sección",
    "ratios": "cuantías menores que las de 7.3.2.6 (c)",
    "rho_fails": "excede el refuerzo máximo de 9.3.3.2",
    "spacing_fails": "separación de barras mayor que el límite",
    "every": "@",
}

_NOTE_KEYS = {
    "axial load beyond the section": "beyond",
    "reinforcement ratios below 7.3.2.6 (c)": "ratios",
}


def _f(value: float) -> str:
    return format_number(value)


def build_tms402_report(
    result: Tms402Check,
    units: UnitSystem = UnitSystem.SI_M_N,
    language: str = "en",
    *,
    project_name: str = "",
) -> SimplifiedReport:
    """The memory of ``result`` in ``language`` (``"en"`` or ``"es"``)."""
    t = _ES if language == "es" else _EN
    labels = labels_for(units)
    length, force = labels.length, labels.force
    k = 1.0
    if force in ("N", "kgf"):
        k, force = 1e-3, {"N": "kN", "kgf": "tf"}[force]
    moment = f"{force}·{length}"
    s = result.settings
    report = SimplifiedReport(t["title"])
    add = report.blocks.append
    add(Text("h1", t["title"]))
    add(Text("h2", t["project"]))
    rows = [[t["program"], f"OpenSees Studio {__version__}"], [t["units"], f"{length}, {force}"]]
    if project_name:
        rows.insert(0, [t["project"], project_name])
    add(Table(["", ""], rows))
    add(Text("p", t["method"].format(f1=_f(s.live_factor))))
    add(Text("h2", t["data"]))
    add(
        Table(
            ["", ""],
            [
                [t["unit"], t[s.unit]],
                [t["fm"], f"{_f(s.fm_mpa)} MPa"],
                [t["fy"], f"{_f(s.fy_mpa)} MPa"],
                [t["class"], t[s.wall_class]],
                [t["grouting"], t.get(s.grouting, s.grouting)],
                [t["compression_steel"], t["yes" if s.compression_steel else "no"]],
                [t["coefficient"], _f(result.simplified.coefficient)],
            ],
        )
    )
    add(Text("h2", t["bars"]))
    seen: set[int] = set()
    bar_rows = []
    for w in result.walls:
        if w.wall_id in seen:
            continue
        seen.add(w.wall_id)
        spec = s.reinforcement(w.wall_id)
        vertical = f"{w.bars} × {_f(spec.vertical_area_mm2)} mm² {t['every']} {_f(w.spacing_v)} mm"
        if spec.end_area_mm2 > 0.0:
            vertical += (
                f" ({_f(spec.end_area_mm2)} mm² en extremos)"
                if language == "es"
                else (f" ({_f(spec.end_area_mm2)} mm² at the ends)")
            )
        bar_rows.append(
            [
                w.name,
                _f(w.length),
                _f(w.thickness),
                vertical,
                f"{_f(spec.horizontal_area_mm2)} mm² {t['every']} {_f(w.spacing_h)} mm",
                _f(w.rho_v),
                _f(w.rho_h),
            ]
        )
    add(
        Table(
            [
                t["wall"],
                f"{t['length']} [{length}]",
                f"{t['thickness']} [{length}]",
                t["vertical"],
                t["horizontal"],
                "ρv",
                "ρh",
            ],
            bar_rows,
        )
    )
    add(Text("h2", t["checks"]))
    rows = []
    for w in result.walls:
        notes = [t[_NOTE_KEYS[n]] if n in _NOTE_KEYS else n for n in w.notes]
        if not w.rho_max_ok:
            notes.append(t["rho_fails"])
        if not w.spacing_ok:
            notes.append(t["spacing_fails"])
        rows.append(
            [
                w.name,
                str(w.storey),
                "XY"[w.direction],
                _f(w.pu_min * k),
                _f(w.pu_max * k),
                _f(w.mu * k),
                _f(w.phi_mn * k),
                _f(w.ratio_flexure),
                _f(w.ratio_axial),
                _f(w.vu * k),
                _f(w.vu_design * k),
                _f(w.phi_vn * k),
                _f(w.ratio_shear),
                "; ".join(notes) or t["none"],
                t["ok" if w.passes else "fails"],
            ]
        )
    add(
        Table(
            [
                t["wall"],
                t["storey"],
                t["dir"],
                f"0.9D [{force}]",
                f"Pu max [{force}]",
                f"Mu [{moment}]",
                f"φMn [{moment}]",
                "Mu/φMn",
                "Pu/φPn",
                f"Vu [{force}]",
                f"Vu,d [{force}]",
                f"φVn [{force}]",
                "Vu,d/φVn",
                t["notes"],
                t["status"],
            ],
            rows,
            ratios=(7, 8, 12),
        )
    )
    if result.skipped:
        add(Text("p", t["skipped"].format(walls=", ".join(result.skipped))))
    return report


__all__ = ["build_tms402_report"]
