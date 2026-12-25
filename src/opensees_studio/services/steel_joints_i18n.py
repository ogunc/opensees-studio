"""The words of the flange plate, gusset and HSS joint checks in Spanish.

The checks name their limit states in English as ``part: limit state (kind)``;
:func:`joint_phrase` rewrites one in Spanish piece by piece, so a new part or limit state is
one line of a table here. No Qt.
"""

from __future__ import annotations

import re

TITLE = "Flange plates, gussets and HSS joints — AISC 360-22"

SPANISH_STEEL_JOINTS: dict[str, str] = {
    TITLE: "Placas de ala, gussets y nudos HSS — AISC 360-22",
    "Joint": "Nudo",
    "Members": "Barras",
    "Governing": "Gobierna",
    "Load set": "Combinación",
    "Type": "Tipo",
    "Check": "Verificación",
    "Demand": "Demanda",
    "Capacity": "Capacidad",
    "Clause": "Cláusula",
    "Ratio": "Relación",
    "Status": "Estado",
    "Flange plates": "Placas de ala",
    "Gusset plate": "Placa de nudo (gusset)",
    "HSS joint": "Nudo HSS",
    "Not checked": "No verificada",
    # notes
    "No load set with static results: run the cases first.": (
        "Ninguna combinación tiene resultados estáticos: ejecute primero los casos."
    ),
    "A member of the joint is no longer in the model.": (
        "Una barra del nudo ya no está en el modelo."
    ),
    "A member of the joint has no length.": "Una barra del nudo no tiene longitud.",
    "The beam and the column do not share a joint.": "La viga y la columna no comparten un nudo.",
    "The beam and the column must both be I-shapes.": (
        "La viga y la columna deben ser perfiles I."
    ),
    "The beam is not square to the column: flange plates are not checked.": (
        "La viga no es perpendicular a la columna: no se verifican las placas de ala."
    ),
    "The beam frames into the column web: only connections to the flange are checked.": (
        "La viga llega al alma de la columna: solo se verifican conexiones al ala."
    ),
    "The column ends at the joint: its flange and web are checked at the end of a member.": (
        "La columna termina en el nudo: su ala y su alma se verifican como extremo de barra."
    ),
    "The column needs continuity plates at the flange plates (J10.8).": (
        "La columna necesita placas de continuidad a la altura de las placas de ala (J10.8)."
    ),
    "The brace has no AISC shape.": "La diagonal no tiene un perfil AISC.",
    "The brace must be a HSS, an angle, a double angle, a tee or a channel.": (
        "La diagonal debe ser un HSS, un angular, un angular doble, una te o un canal."
    ),
    "A HSS brace is slotted and welded to the gusset, not bolted.": (
        "Una diagonal HSS se ranura y se suelda al gusset, no se atornilla."
    ),
    "A support of the gusset has no AISC shape.": "Un apoyo del gusset no tiene un perfil AISC.",
    "A support that is not an I-shape is not checked under the gusset.": (
        "Un apoyo que no es un perfil I no se verifica bajo el gusset."
    ),
    "The members of the gusset do not meet at the brace's joint.": (
        "Las barras del gusset no se encuentran en el nudo de la diagonal."
    ),
    "The beam and the column are not square: the gusset is not checked.": (
        "La viga y la columna no son perpendiculares: no se verifica el gusset."
    ),
    "The brace is not in the plane of the beam and the column.": (
        "La diagonal no está en el plano de la viga y la columna."
    ),
    "The brace is in line with the beam or the column.": (
        "La diagonal está alineada con la viga o la columna."
    ),
    "The brace is in line with its support.": "La diagonal está alineada con su apoyo.",
    "The brace leaves the joint where the column has no length.": (
        "La diagonal sale del nudo hacia donde la columna no continúa."
    ),
    "The two braces are not on the same side and plane of the support.": (
        "Las dos diagonales no están del mismo lado y en el mismo plano del apoyo."
    ),
    "The gusset is welded to the column web (ec = 0): the bending of the web is not checked.": (
        "El gusset se suelda al alma de la columna (ec = 0): no se verifica la flexión del alma."
    ),
    "The beam to column connection must also carry the beam's shear with the gusset forces "
    "Hc and Vb (uniform force method).": (
        "La conexión de la viga a la columna debe resistir también el corte de la viga con las "
        "fuerzas Hc y Vb del gusset (método de la fuerza uniforme)."
    ),
    "Special concentrically braced frame: use Design → Steel Connections → Gussets for "
    "SCBF for the capacity design of AISC 341.": (
        "Pórtico especial con arriostramiento concéntrico: use Diseño → Conexiones de acero → "
        "Gussets de SCBF para el diseño por capacidad de AISC 341."
    ),
    "The chord does not reach the joint.": "El cordón no llega al nudo.",
    "The chord must be a round, square or rectangular HSS.": (
        "El cordón debe ser un HSS redondo, cuadrado o rectangular."
    ),
    "No branch reaches the chord at the joint.": "Ninguna diagonal llega al cordón en el nudo.",
    "No HSS branch of the chord's kind (round or rectangular) at the joint.": (
        "No hay diagonales HSS del tipo del cordón (redondo o rectangular) en el nudo."
    ),
    "The chord ends at the joint without a cap plate: K1.4 halves its strength.": (
        "El cordón termina en el nudo sin tapa: K1.4 reduce su resistencia a la mitad."
    ),
    "Welds: taken as able to develop the walls of the branches (K5).": (
        "Soldaduras: se suponen capaces de desarrollar las paredes de las diagonales (K5)."
    ),
    "No beam or column meets the brace at this end.": (
        "Ninguna viga ni columna se une a la diagonal en este extremo."
    ),
    "Fewer than two HSS members meet at the joint.": (
        "Se unen menos de dos barras HSS en el nudo."
    ),
}

_PARTS = {
    "Beam": "Viga",
    "Column": "Columna",
    "Column flange": "Ala de la columna",
    "Support": "Apoyo",
    "Top plate": "Placa superior",
    "Bottom plate": "Placa inferior",
    "Web plate": "Placa de alma",
    "Continuity plates": "Placas de continuidad",
    "chord": "cordón",
    "Brace": "Riostra",
    "Branch": "Diagonal",
    "Post": "Montante",
    "Through": "Diagonal continua",
    "Overlapping": "Diagonal superpuesta",
}

_LIMITS = {
    "flange rupture at the bolt holes": "rotura del ala en los agujeros",
    "bolts, bearing and tearout": "pernos, aplastamiento y desgarro",
    "tension yielding": "fluencia en tracción",
    "tension rupture": "rotura en tracción",
    "block shear": "bloque de corte",
    "block shear of the beam flange": "bloque de corte del ala de la viga",
    "block shear of the brace": "bloque de corte de la diagonal",
    "block shear of the gusset": "bloque de corte del gusset",
    "compression": "compresión",
    "weld to the column": "soldadura a la columna",
    "weld to the beam": "soldadura a la viga",
    "weld to the gusset": "soldadura al gusset",
    "weld": "soldadura",
    "weld, effective length": "soldadura, longitud efectiva",
    "minimum fillet": "filete mínimo",
    "base metal at the weld": "metal base en la soldadura",
    "base metal of the brace": "metal base de la diagonal",
    "shear yielding": "fluencia por corte",
    "shear rupture": "rotura por corte",
    "shear rupture at the web plate weld": "rotura por corte en la soldadura de la placa de alma",
    "fits between the beam flanges": "cabe entre las alas de la viga",
    "thickness": "espesor",
    "flange local bending": "flexión local del ala",
    "web local yielding": "fluencia local del alma",
    "web local crippling": "aplastamiento local del alma",
    "web compression buckling": "pandeo del alma en compresión",
    "panel zone shear": "corte en la zona de panel",
    "gusset rupture, Whitmore section": "rotura del gusset, sección de Whitmore",
    "gusset yielding, Whitmore section": "fluencia del gusset, sección de Whitmore",
    "gusset buckling": "pandeo del gusset",
    "net section of the brace": "sección neta de la diagonal",
    "gusset shear yielding at the weld": "fluencia por corte del gusset en la soldadura",
    "gusset shear rupture at the weld": "rotura por corte del gusset en la soldadura",
    "gusset shear yielding": "fluencia por corte del gusset",
    "gusset normal yielding": "fluencia normal del gusset",
    "gusset rupture at the weld": "rotura del gusset en la soldadura",
    "M, N, V interaction": "interacción M, N, V",
    "chord plastification": "plastificación del cordón",
    "chord wall plastification": "plastificación de la pared del cordón",
    "chord punching": "punzonamiento del cordón",
    "chord side walls, yielding": "fluencia de las paredes laterales del cordón",
    "chord side walls, buckling": "pandeo de las paredes laterales del cordón",
    "chord side walls, crippling": "aplastamiento de las paredes laterales del cordón",
    "chord side walls in the gap, shear": "corte de las paredes laterales del cordón en la luz",
    "branch, uneven load": "diagonal, carga desigual",
    "angle ≥ 30°": "ángulo ≥ 30°",
    "gap ≥ tb + tb": "separación ≥ tb + tb",
    "gap ratio g/B": "separación relativa g/B",
    "branch sizes": "tamaños de las diagonales",
    "overlap ≥ 25 %": "traslape ≥ 25 %",
    "overlapping wall": "pared de la diagonal que traslapa",
    "branch widths": "anchos de las diagonales",
    "K + X, sum of ratios": "K + X, suma de relaciones",
    "K + Y, sum of ratios": "K + Y, suma de relaciones",
    "X + Y, sum of ratios": "X + Y, suma de relaciones",
    "K + X + Y, sum of ratios": "K + X + Y, suma de relaciones",
}
_KINDS = {
    "K": "K",
    "K, overlapped": "K, con traslape",
    "T, Y": "T, Y",
    "cross": "en cruz",
}
_NAME = re.compile(
    r"^(?P<part>[^:]+): (?P<limit>.+?)(?: \((?P<kind>K|K, overlapped|T, Y|cross)\))?$"
)
_PATTERNS = (
    (
        re.compile(r"^Left out \(not a HSS as the chord, or out of its plane\): (.+)\.$"),
        r"No se incluyen (no son HSS como el cordón, o están fuera de su plano): \1.",
    ),
    (
        re.compile(r"^Not in the envelope \(no static results or signed demands\): (.+)\.$"),
        r"Fuera de la envolvente (sin resultados estáticos o con demandas sin signo): \1.",
    ),
    (re.compile(r"^Unknown steel grade (.+)\.$"), r"Grado de acero desconocido: \1."),
)


def joint_phrase(text: str) -> str | None:
    """``text`` in Spanish, or None when it is not one of these checks' strings."""
    if text in SPANISH_STEEL_JOINTS:
        return SPANISH_STEEL_JOINTS[text]
    if text == "eccentricity e/H":
        return "excentricidad e/H"
    for pattern, replacement in _PATTERNS:
        if pattern.match(text):
            return pattern.sub(replacement, text)
    found = _NAME.match(text)
    if found is None:
        return None
    part, limit, kind = found["part"], found["limit"], found["kind"]
    symbols = part in ("chord", "Continuity plates")  # "chord: H/t ≤ 35" keeps its symbols
    if limit not in _LIMITS and not symbols:
        return None
    out = f"{_PARTS.get(part, part)}: {_LIMITS.get(limit, limit)}"
    return f"{out} ({_KINDS[kind]})" if kind else out


__all__ = ["SPANISH_STEEL_JOINTS", "TITLE", "joint_phrase"]
