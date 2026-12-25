"""The ``plano_base.py`` template of the ``planos-estructurales-cad`` skill, as a service.

Kept as the skill has it (its names are Spanish, so a change to the skill can be
compared line by line), tested with ezdxf 1.4.5 and PyMuPDF. The model is at
full size in millimetres; an annotation's height is its paper height times the
view's scale; the sheet is in paper space. Changes from the skill: type hints,
``FONT`` as a constant, the title block's revision row takes a list (one line
per revision, the latest last) and a field wider than its cell wraps (cut
with "..." where the cell has no room for another line).

Hierarchy of the rules it follows: AISC, AWS A2.4, ACI, U.S. National CAD
Standard V7 (sheet numbers, layers, title block on the right), ISO 5457 / 3098 /
5455 / 128. PyMuPDF is only needed by :func:`a_pdf` and is imported there.
No Qt.
"""

from __future__ import annotations

import math
from typing import Any

from ezdxf import bbox, units
from ezdxf.enums import TextEntityAlignment as TA  # noqa: N814 - the skill's name
from ezdxf.filemanagement import new as _nuevo_dxf
from ezdxf.fonts import fonts

from opensees_studio.core.drawings.texts import TEXT as _TEXT
from opensees_studio.core.unverified import is_marked

FONT = "arial.ttf"

FORMATOS = {
    "A0": (1189, 841),
    "A1": (841, 594),
    "A2": (594, 420),
    "A3": (420, 297),
}  # ISO 5457, horizontal
TIPOS_LINEA: dict[str, list[float]] = {  # trazo(+)/hueco(-) en mm de papel
    "CENTER": [12.5, -2.5, 2.5, -2.5],
    "HIDDEN": [3, -1.5],
    "DASHED": [6, -3],
    "PHANTOM": [12.5, -2.5, 2.5, -2.5, 2.5, -2.5],
}
CAPAS = [  # nombre NCS/AIA, color en pantalla, tipo de linea, pluma en 1/100 mm
    ("S-GRID", 8, "CENTER", 18),
    ("S-GRID-IDEN", 8, "CONTINUOUS", 25),
    ("S-COLS", 4, "CONTINUOUS", 50),
    ("S-BEAM", 4, "CONTINUOUS", 50),
    ("S-BRAC", 6, "CONTINUOUS", 50),
    ("S-JOIS", 3, "CONTINUOUS", 35),
    ("S-DECK", 9, "CONTINUOUS", 25),
    ("S-METL", 2, "CONTINUOUS", 35),
    ("S-METL-BOLT", 2, "CONTINUOUS", 25),
    ("S-ABLT", 1, "CONTINUOUS", 35),
    ("S-FNDN", 5, "CONTINUOUS", 50),
    ("S-FNDN-RBAR", 1, "CONTINUOUS", 70),
    ("S-BEAM-RBAR", 1, "CONTINUOUS", 35),
    ("S-COLS-RBAR", 1, "CONTINUOUS", 35),
    ("S-SLAB", 5, "CONTINUOUS", 35),
    ("S-SLAB-RBAR", 1, "CONTINUOUS", 70),
    ("S-WALL", 5, "CONTINUOUS", 50),
    ("S-DETL-MCUT", 4, "CONTINUOUS", 50),
    ("S-DETL-MBND", 2, "CONTINUOUS", 35),
    ("S-DETL-HIDD", 9, "HIDDEN", 25),
    ("S-DETL-PATT", 9, "CONTINUOUS", 18),
    ("S-ANNO-DIMS", 3, "CONTINUOUS", 25),
    ("S-ANNO-TEXT", 7, "CONTINUOUS", 25),
    ("S-ANNO-NOTE", 7, "CONTINUOUS", 25),
    ("S-ANNO-SYMB", 7, "CONTINUOUS", 25),
    ("S-ANNO-TITL", 7, "CONTINUOUS", 35),
    ("S-ANNO-SCHD", 7, "CONTINUOUS", 25),
    ("S-ANNO-REVS", 1, "CONTINUOUS", 25),
    ("S-ANNO-TTLB", 7, "CONTINUOUS", 50),
    ("S-ANNO-NPLT", 8, "CONTINUOUS", 18),
]


def nuevo_plano() -> Any:
    doc = _nuevo_dxf("R2013")
    doc.units = units.MM
    doc.header["$MEASUREMENT"] = 1
    doc.header["$LTSCALE"] = 1  # los patrones ya estan en mm de papel
    doc.header["$PSLTSCALE"] = 1  # mismo aspecto en todas las ventanas, sea cual sea su escala
    for nombre, patron in TIPOS_LINEA.items():
        doc.linetypes.add(nombre, pattern=[sum(abs(v) for v in patron), *patron])
    doc.styles.add("EST", font=FONT)
    for nombre, color, tl, pluma in CAPAS:
        doc.layers.add(nombre, color=color, linetype=tl, lineweight=pluma)
    doc.layers.get("S-ANNO-NPLT").dxf.plot = 0
    return doc


def texto(
    esp: Any,
    s: Any,
    pos: Any,
    h: float = 2.5,
    esc: float = 1,
    capa: str = "S-ANNO-TEXT",
    alin: TA = TA.LEFT,
    rot: float = 0,
    mayus: bool = True,
) -> Any:
    """h = altura en mm de papel. mayus=False para designaciones como W10x49."""
    t = esp.add_text(
        str(s).upper() if mayus else str(s),
        height=h * esc,
        rotation=rot,
        dxfattribs={"layer": capa, "style": "EST"},
    )
    t.set_placement(pos, align=alin)
    return t


def estilo_cota(doc: Any, esc: float) -> str:
    nombre = f"EST-{esc:g}"
    if nombre not in doc.dimstyles:
        doc.dimstyles.add(
            nombre,
            dxfattribs=dict(
                dimtxsty="EST",
                dimscale=esc,
                dimtxt=2.5,
                dimasz=2.5,
                dimexe=1.5,
                dimexo=1.5,
                dimgap=1.0,
                dimtad=1,
                dimtih=0,
                dimtoh=0,
                dimlunit=2,
                dimdec=0,
                dimzin=8,
                dimlwd=25,
                dimlwe=25,
            ),
        )
    return nombre


def cota(msp: Any, doc: Any, p1: Any, p2: Any, dist: float, esc: float, angulo: float = 0) -> Any:
    """Cota lineal; dist = separacion de la linea de cota respecto a p1, en mm de papel."""
    dx, dy = (0, dist * esc) if angulo == 0 else (dist * esc, 0)
    d = msp.add_linear_dim(
        base=(p1[0] + dx, p1[1] + dy),
        p1=p1,
        p2=p2,
        angle=angulo,
        dimstyle=estilo_cota(doc, esc),
        dxfattribs={"layer": "S-ANNO-DIMS"},
    )
    d.render()
    return d


def eje(msp: Any, p1: Any, p2: Any, nombre: str, esc: float) -> None:
    """Eje de columna con burbuja de 10 mm (en papel) en el extremo p2."""
    msp.add_line(p1, p2, dxfattribs={"layer": "S-GRID"})
    ang = math.atan2(p2[1] - p1[1], p2[0] - p1[0])
    c = (p2[0] + 5 * esc * math.cos(ang), p2[1] + 5 * esc * math.sin(ang))
    msp.add_circle(c, 5 * esc, dxfattribs={"layer": "S-GRID-IDEN"})
    texto(msp, nombre, c, h=3.5, esc=esc, capa="S-GRID-IDEN", alin=TA.MIDDLE_CENTER)


def _partir(s: str, ancho: float, h: float) -> list[str]:
    """``s`` in lines no wider than ``ancho`` mm at text height ``h``."""
    fuente = fonts.make_font(FONT, h)
    lineas: list[str] = []
    actual = ""
    for palabra in s.split():
        prueba = f"{actual} {palabra}".strip()
        if actual and fuente.text_width(prueba) > ancho:
            lineas.append(actual)
            actual = palabra
        else:
            actual = prueba
    return [*lineas, actual] if actual else lineas or [""]


def lamina(
    doc: Any,
    id_lamina: str,
    formato: str = "A3",
    datos: dict[str, Any] | None = None,
    primera: bool = True,
) -> tuple[Any, tuple[float, float, float, float]]:
    """Crea la lamina en espacio papel con marco y cajetin vertical a la derecha (NCS).
    Devuelve (psp, area) con area = (x0, y0, x1, y1) libre para vistas."""
    datos = datos or {}
    W, H = FORMATOS[formato]
    if primera:
        doc.layouts.rename("Layout1", id_lamina)
    else:
        doc.layouts.new(id_lamina)
    psp = doc.layout(id_lamina)
    psp.page_setup(size=(W, H), margins=(0, 0, 0, 0), units="mm")
    x0, y0, x1, y1 = 20, 10, W - 10, H - 10  # margenes ISO 5457
    B = {"A0": 110, "A1": 100, "A2": 80, "A3": 65}[formato]
    xt = x1 - B
    L = {"layer": "S-ANNO-TTLB"}
    psp.add_lwpolyline(
        [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True, dxfattribs={**L, "lineweight": 70}
    )
    psp.add_line((xt, y0), (xt, y1), dxfattribs=L)
    filas = [  # de abajo hacia arriba: (alto, etiqueta, clave, altura de texto)
        (24, _TEXT["sheet"], "id", 7),
        (26, _TEXT["content"], "titulo", 3.5),
        (11, _TEXT["scale"], "escala", 2.5),
        (11, _TEXT["date"], "fecha", 2.5),
        (11, _TEXT["checked_by"], "reviso", 2.5),
        (11, _TEXT["drawn_by"], "dibujo", 2.5),
        (11, _TEXT["designed_by"], "diseno", 2.5),
        (30, _TEXT["revisions"], "revisiones", 2.5),
        (14, _TEXT["location"], "ubicacion", 2.5),
        (14, _TEXT["client"], "cliente", 2.5),
        (22, _TEXT["project"], "proyecto", 3.5),
    ]
    datos = {**datos, "id": id_lamina}
    y = y0
    for alto, etiqueta, clave, h in filas:
        psp.add_line((xt, y + alto), (x1, y + alto), dxfattribs={**L, "lineweight": 25})
        texto(psp, etiqueta, (xt + 2, y + alto - 2), capa="S-ANNO-TTLB", alin=TA.TOP_LEFT)
        valor = datos.get(clave, "-")
        if isinstance(valor, list | tuple):  # one line per revision, the latest last
            for k, linea in enumerate(valor):
                texto(
                    psp, linea, (xt + 2, y + 2 + 4 * (len(valor) - 1 - k)), h=h, capa="S-ANNO-TTLB"
                )
        else:
            # A value wider than the cell wraps on words, centred (an addition to the skill).
            lineas = _partir(str(valor).upper(), B - 4, h)
            paso = 1.4 * h
            # Only the lines that fit under the label; the last one cut with "...".
            caben = max(1, int((alto - 6.5 - h) / paso) + 1)
            if len(lineas) > caben:
                lineas = lineas[:caben]
                fuente = fonts.make_font(FONT, h)
                ultima = lineas[-1]
                while ultima and fuente.text_width(ultima + "...") > B - 4:
                    ultima = ultima[:-1]
                lineas[-1] = ultima.rstrip() + "..."
            medio = y + (alto - 5) / 2 + 0.5
            for k, linea in enumerate(lineas):
                texto(
                    psp,
                    linea,
                    ((xt + x1) / 2, medio + paso * ((len(lineas) - 1) / 2 - k)),
                    h=h,
                    capa="S-ANNO-TTLB",
                    alin=TA.MIDDLE_CENTER,
                )
        y += alto
    texto(
        psp,
        datos.get("empresa", "-"),
        ((xt + x1) / 2, (y + y1) / 2),
        h=5,
        capa="S-ANNO-TTLB",
        alin=TA.MIDDLE_CENTER,
    )
    if is_marked("drawings"):  # the top of the title block (not in the skill)
        for k, linea in enumerate(_partir(_TEXT["not_verified"], B - 4, 2.5)):
            texto(
                psp,
                linea,
                ((xt + x1) / 2, y1 - 3 - 4 * k),
                h=2.5,
                capa="S-ANNO-TTLB",
                alin=TA.TOP_CENTER,
            )
    return psp, (x0, y0, xt, y1)


def vista(
    psp: Any, centro_papel: Any, entidades: Any, esc: float, holgura: float = 4
) -> tuple[float, float]:
    """Ventana a escala 1:esc ajustada a las entidades de una vista (holgura en mm de papel).
    Devuelve (ancho, alto) en papel para comprobar que cabe y ubicar el titulo."""
    caja = bbox.extents(entidades)
    ancho, alto = caja.size.x / esc + 2 * holgura, caja.size.y / esc + 2 * holgura
    psp.add_viewport(
        center=centro_papel,
        size=(ancho, alto),
        view_center_point=caja.center.vec2,
        view_height=alto * esc,
        dxfattribs={"layer": "S-ANNO-NPLT"},
    )
    return ancho, alto


def titulo_vista(psp: Any, pos: Any, numero: str, titulo: str, esc: float) -> None:
    """Titulo de dibujo NCS: burbuja con numero, titulo subrayado y escala debajo."""
    x, y = pos
    psp.add_circle((x, y), 6, dxfattribs={"layer": "S-ANNO-TITL"})
    texto(psp, numero, (x, y), h=3.5, capa="S-ANNO-TITL", alin=TA.MIDDLE_CENTER)
    t = str(titulo).upper()
    texto(psp, t, (x + 9, y + 1.5), h=5, capa="S-ANNO-TITL")
    ancho = fonts.make_font(FONT, 5).text_width(t)
    psp.add_line((x + 6, y), (x + 11 + ancho, y), dxfattribs={"layer": "S-ANNO-TITL"})
    texto(psp, _TEXT["view_scale"].format(esc), (x + 9, y - 4.5), h=2.5, capa="S-ANNO-TITL")


def soldadura_filete(
    msp: Any,
    punta: Any,
    quiebre: Any,
    esc: float,
    tam: str = "",
    lado: str = "flecha",
    long_paso: str = "",
    campo: bool = False,
    contorno: bool = False,
    cola: str = "",
) -> None:
    """Simbolo de soldadura de filete AWS A2.4. punta = junta; quiebre = inicio de la linea de
    referencia (siempre horizontal). lado: 'flecha' (abajo), 'otro' (arriba) o 'ambos'."""
    A = {"layer": "S-ANNO-SYMB"}
    s = esc
    px, py = punta
    qx, qy = quiebre
    sentido = 1 if qx >= px else -1
    largo = (20 + 2.2 * len(long_paso)) * s
    fin = (qx + sentido * largo, qy)
    msp.add_line(punta, quiebre, dxfattribs=A)
    msp.add_line(quiebre, fin, dxfattribs=A)
    # punta de flecha rellena
    ang = math.atan2(qy - py, qx - px)
    a, w = 2.5 * s, 0.42 * s
    bx, by = px + a * math.cos(ang), py + a * math.sin(ang)
    nx, ny = -math.sin(ang) * w, math.cos(ang) * w
    msp.add_solid([punta, (bx + nx, by + ny), (bx - nx, by - ny)], dxfattribs=A)
    # triangulo de filete: cateto vertical SIEMPRE a la izquierda
    xi = min(qx, fin[0]) + 7 * s
    for signo in [-1] if lado == "flecha" else [1] if lado == "otro" else [-1, 1]:
        msp.add_lwpolyline([(xi, qy), (xi, qy + signo * 3 * s), (xi + 3 * s, qy)], dxfattribs=A)
        ym = qy + signo * 1.9 * s
        if tam:
            texto(msp, tam, (xi - 0.8 * s, ym), esc=esc, capa="S-ANNO-SYMB", alin=TA.MIDDLE_RIGHT)
        if long_paso:
            texto(
                msp, long_paso, (xi + 3.8 * s, ym), esc=esc, capa="S-ANNO-SYMB", alin=TA.MIDDLE_LEFT
            )
    if contorno:  # soldar todo alrededor
        msp.add_circle(quiebre, 1.2 * s, dxfattribs=A)
    if campo:  # soldadura de campo: bandera en el quiebre, apuntando hacia la cola
        msp.add_line(quiebre, (qx, qy + 6 * s), dxfattribs=A)
        msp.add_solid(
            [(qx, qy + 6 * s), (qx, qy + 4 * s), (qx + sentido * 3 * s, qy + 5 * s)], dxfattribs=A
        )
    if cola:  # cola solo cuando hay referencia (proceso, WPS, CJP, TIP.)
        cx = fin[0]
        msp.add_line(fin, (cx + sentido * 2.5 * s, qy + 2.5 * s), dxfattribs=A)
        msp.add_line(fin, (cx + sentido * 2.5 * s, qy - 2.5 * s), dxfattribs=A)
        texto(
            msp,
            cola,
            (cx + sentido * 3.5 * s, qy),
            esc=esc,
            capa="S-ANNO-SYMB",
            alin=TA.MIDDLE_LEFT if sentido == 1 else TA.MIDDLE_RIGHT,
        )


def a_pdf(doc: Any, id_lamina: str, formato: str, ruta: Any) -> None:
    """Exporta la lamina a PDF 1:1, monocromo y con grosores de pluma."""
    from ezdxf.addons.drawing import config, layout, pymupdf
    from ezdxf.addons.drawing.frontend import UniversalFrontend
    from ezdxf.addons.drawing.pipeline import RenderPipeline2d
    from ezdxf.addons.drawing.properties import RenderContext

    class Papel(RenderPipeline2d):  # trazos en mm de papel en toda ventana (= PSLTSCALE 1)
        def get_vp_ltype_scale(self) -> float:
            return 1.0

    W, H = FORMATOS[formato]
    backend = pymupdf.PyMuPdfBackend()
    cfg = config.Configuration(
        background_policy=config.BackgroundPolicy.WHITE, color_policy=config.ColorPolicy.BLACK
    )
    UniversalFrontend(RenderContext(doc), Papel(backend), config=cfg).draw_layout(
        doc.layout(id_lamina)
    )
    pagina = layout.Page(
        W, H, layout.Units.mm, margins=layout.Margins(top=10, right=10, bottom=10, left=20)
    )
    with open(ruta, "wb") as f:
        f.write(backend.get_pdf_bytes(pagina, settings=layout.Settings(fit_page=False, scale=1)))


def a_dwg(doc: Any, ruta: Any) -> bool:
    """DWG solo si hay ODA File Converter instalado; si no, devuelve False y se entrega el DXF."""
    from ezdxf.addons import odafc as _odafc

    odafc: Any = _odafc
    if not odafc.is_installed():
        return False
    odafc.export_dwg(doc, ruta, version="R2013", replace=True)
    return True


__all__ = [
    "CAPAS",
    "FONT",
    "FORMATOS",
    "TA",
    "TIPOS_LINEA",
    "a_dwg",
    "a_pdf",
    "cota",
    "eje",
    "estilo_cota",
    "lamina",
    "nuevo_plano",
    "soldadura_filete",
    "texto",
    "titulo_vista",
    "vista",
]
