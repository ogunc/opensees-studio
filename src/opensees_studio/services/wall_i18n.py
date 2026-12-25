"""The wall checks' own words in Spanish, for the report and the Concrete Walls dialog.

A check of :mod:`services.concrete_walls`, :mod:`services.ordinary_walls` or
:mod:`services.coupling_beams` is named ``"Shear, Story1"``: the part before the
comma is looked up, the member's label stays. No Qt.
"""

from __future__ import annotations

import re

SPANISH_WALLS: dict[str, str] = {
    # headings of the report's chapter
    "Structural walls — ACI 318-19": "Muros estructurales — ACI 318-19",
    "Structural walls — ACI 318-25": "Muros estructurales — ACI 318-25",
    "Reinforcement of the walls": "Armadura de los muros",
    "Flexure, axial force and shear of the walls": "Flexión, carga axial y corte de los muros",
    "Largest ratio of each check": "Mayor relación de cada verificación",
    "Coupling beams": "Vigas de acople",
    "Wall": "Muro",
    "Wall type": "Tipo de muro",
    "Coupling beam": "Viga de acople",
    "Special": "Especial",
    "Ordinary": "Ordinario",
    "Member or storey": "Elemento o entrepiso",
    "End bars": "Barras de los extremos",
    "Web vertical bars": "Barras verticales del alma",
    "Horizontal bars": "Barras horizontales",
    "Effective flanges": "Alas efectivas",
    "End ties": "Estribos de los extremos",
    "ρt required": "ρt requerida",
    "Boundary": "Borde",
    "Flexure": "Flexión",
    "Governs": "Gobierna",
    # what the boundary needs
    "special boundary element": "elemento especial de borde",
    "ties (18.10.6.5(b))": "estribos (18.10.6.5(b))",
    "ties (11.7.4.1)": "estribos (11.7.4.1)",
    "none required": "no requiere",
    # checks
    "Flexure with axial force": "Flexión con carga axial",
    "Shear": "Corte",
    "Axial force, out of plane": "Carga axial, fuera del plano",
    "Thickness": "Espesor",
    "Vertical steel ρl": "Acero vertical ρl",
    "Horizontal steel ρt": "Acero horizontal ρt",
    "Vertical bar spacing": "Separación de barras verticales",
    "Horizontal bar spacing": "Separación de barras horizontales",
    "Shear of the flanges": "Corte de las alas",
    "M2 and M3 together over the strength in their direction, at Pu": (
        "M2 y M3 juntos sobre la resistencia en su dirección, con Pu"
    ),
    "Where a flange is in compression the special boundary element also takes the effective "
    "flange and 300 mm of the web (18.10.6.4(d)); the hoops of the flange are not checked.": (
        "Donde un ala está en compresión el elemento especial de borde toma también el ala "
        "efectiva y 300 mm del alma (18.10.6.4(d)); no se verifican los estribos del ala."
    ),
    "Two curtains": "Dos capas de armadura",
    "Bar spacing ≤ 450 mm": "Separación de barras ≤ 450 mm",
    "End bars within 0.15lw at the base": "Barras de extremo dentro de 0.15lw en la base",
    "Boundary width or drift capacity": "Ancho del borde o capacidad de deriva",
    "Boundary width ≥ 300 mm": "Ancho del borde ≥ 300 mm",
    "End ties spacing": "Separación de estribos de los extremos",
    "Special boundary hoops": "Estribos del elemento especial de borde",
    "Ash along the length": "Ash a lo largo del muro",
    "Ash across the thickness": "Ash a través del espesor",
    "Hoop spacing": "Separación de estribos cerrados",
    "Sliding at the base": "Deslizamiento en la base",
    "Special boundary element": "Elemento especial de borde",
    "c limit": "c límite",
    # coupling beams
    "Shear, diagonal bars": "Corte, barras diagonales",
    "Shear, stirrups": "Corte, estribos",
    "Flexure, longitudinal bars": "Flexión, barras longitudinales",
    "Least flexural steel": "Acero mínimo a flexión",
    "Distributed steel": "Acero distribuido",
    "Stirrup spacing": "Separación de estribos",
    "Least stirrups": "Estribos mínimos",
    "Bars per diagonal group": "Barras por grupo diagonal",
    "Diagonal reinforcement": "Armadura diagonal",
    "Confinement of the diagonals": "Confinamiento de las diagonales",
    "Confinement Ash, across the width": "Ash de confinamiento, a través del ancho",
    "Confinement Ash, over the depth": "Ash de confinamiento, en la altura",
    "Diagonal group width": "Ancho del grupo diagonal",
    "Diagonal group depth": "Altura del grupo diagonal",
    "Spacing of legs": "Separación de ramas",
    # details and notes
    "Mu / φMn at Pu": "Mu / φMn con Pu",
    "one curtain given": "se dio una sola capa",
    "no ties given": "no se dieron estribos",
    "no stirrups given": "no se dieron estribos",
    "ln/h < 2 and Vu ≥ 0.33λ√f'c Acw need two groups of diagonal bars": (
        "ln/h < 2 y Vu ≥ 0.33λ√f'c Acw requieren dos grupos de barras diagonales"
    ),
    "a special boundary element is required and no hoops are given": (
        "se requiere un elemento especial de borde y no se dieron estribos"
    ),
    "ρ at the end > 2.8/fy and no ties given": ("ρ en el extremo > 2.8/fy y no se dieron estribos"),
    "No member to check.": "Ningún elemento para verificar.",
    "No load set with results.": "Ningún conjunto de cargas con resultados.",
    "No frame member of the beam is in the model.": ("Ninguna barra de la viga está en el modelo."),
    "No diagonal bars and no stirrups: shear not checked.": (
        "Sin barras diagonales ni estribos: corte sin verificar."
    ),
    "Give the longitudinal bars to check the flexure of the beam.": (
        "Indique las barras longitudinales para verificar la flexión de la viga."
    ),
    "Confinement of each group: give the group's outside dimensions.": (
        "Confinamiento de cada grupo: indique las dimensiones exteriores del grupo."
    ),
    "Boundary elements checked by the stress of 18.10.6.3 (no δu).": (
        "Elementos de borde verificados con el esfuerzo de 18.10.6.3 (sin δu)."
    ),
    "No earthquake displacement of the top of the wall: give δu to check the boundary "
    "elements by 18.10.6.2.": (
        "Sin desplazamiento sísmico del extremo superior del muro: indique δu para verificar "
        "los elementos de borde con 18.10.6.2."
    ),
    "lw/tw ≤ 6: check whether the segment is a wall pier or a column (Table R18.10.1, "
    "18.10.8); its hoops are not checked here.": (
        "lw/tw ≤ 6: revise si el segmento es un machón o una columna (Tabla R18.10.1, "
        "18.10.8); sus estribos no se verifican aquí."
    ),
    "ln/h ≥ 4: design the beam as a beam of a special moment frame (18.10.7.1, 18.6).": (
        "ln/h ≥ 4: diseñe la viga como viga de pórtico especial a momento (18.10.7.1, 18.6)."
    ),
    "No α nor diagonal offset: α taken with the groups 0.1h from the faces.": (
        "Sin α ni distancia de las diagonales: α tomado con los grupos a 0.1h de las caras."
    ),
    "Longitudinal and transverse bars of at least 0.002 bw s around the perimeter "
    "(18.10.7.4(c)) are not checked.": (
        "Las barras longitudinales y transversales de al menos 0.002 bw s en el perímetro "
        "(18.10.7.4(c)) no se verifican."
    ),
    "Ve is not less than 2 Mpr / ln of the longitudinal bars (18.6.5.1); the gravity shear "
    "of the beam is not added to it.": (
        "Ve no es menor que 2 Mpr / ln de las barras longitudinales (18.6.5.1); no se le suma "
        "el corte gravitacional de la viga."
    ),
    "ln/h < 4: a deep beam (9.9). Its nonlinear strain distribution is not modelled; the "
    "distributed steel of 9.9.3.1 is checked.": (
        "ln/h < 4: viga de gran altura (9.9). No se modela su distribución no lineal de "
        "deformaciones; se verifica el acero distribuido de 9.9.3.1."
    ),
}

_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(r"^(.+): no forces in some case, run it again\.$"),
        r"\1: sin fuerzas en algún caso, ejecútelo de nuevo.",
    ),
    (
        re.compile(
            r"^(.+): in some load set the out-of-plane eccentricity is above h/6; the bending "
            r"out of the plane is not checked there \(11\.5\.2, 11\.8\)\.$"
        ),
        r"\1: en algún conjunto de cargas la excentricidad fuera del plano pasa de h/6; ahí "
        r"no se verifica la flexión fuera del plano (11.5.2, 11.8).",
    ),
    (
        re.compile(
            r"^(.+): the steel ratio of the ends is above 0\.01; bars needed in compression "
            r"must be tied \(11\.7\.4\.1\) and no ties are given\.$"
        ),
        r"\1: la cuantía de los extremos pasa de 0.01; las barras necesarias en compresión "
        r"llevan estribos (11.7.4.1) y no se dieron.",
    ),
    (
        re.compile(r"^No shell with forces has the pier label (.+)\.$"),
        r"Ninguna cáscara con fuerzas tiene la etiqueta de pier \1.",
    ),
    (
        re.compile(r"^No shell has the spandrel label (.+)\.$"),
        r"Ninguna cáscara tiene la etiqueta de spandrel \1.",
    ),
    (
        re.compile(r"^(\d+) member\(s\) of the wall are not frame members of the model\.$"),
        r"\1 elemento(s) del muro no son barras del modelo.",
    ),
    (re.compile(r"^(ρ[lt] ≥ [\d.]+), (.+)$"), r"\1, \2"),
]


def wall_phrase(text: str) -> str | None:
    """``text`` in Spanish, or None when it is not one of the wall checks' own."""
    if text in SPANISH_WALLS:
        return SPANISH_WALLS[text]
    for pattern, spanish in _PATTERNS:
        if pattern.match(text):
            return pattern.sub(spanish, text)
    head, comma, label = text.rpartition(", ")
    if comma and head in SPANISH_WALLS:
        return f"{SPANISH_WALLS[head]}, {label}"
    head, bracket, unit = text.rpartition(" [")
    if bracket and head in SPANISH_WALLS:
        return f"{SPANISH_WALLS[head]} [{unit}"
    return None


__all__ = ["SPANISH_WALLS", "wall_phrase"]
