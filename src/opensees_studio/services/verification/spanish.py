"""The verification cases in Spanish: section, case and quantity names.

The names are written in English beside each case; the certificate and the
window (Help → Verify Calculations) show them in the interface's language.
:func:`spanish` puts a name together from these tables: a whole name, or its
parts around a colon or a last pair of brackets. A name made of symbols only
stays as it is. ``tests/integration/test_verification_record.py`` fails on a
name with English words left.
"""

from __future__ import annotations

from opensees_studio.services.steel_joints_i18n import joint_phrase

SECTIONS = {
    "Analysis": "Análisis",
    "Design": "Diseño",
    "Reports": "Reportes",
    "Linear static": "Estático lineal",
    "Nonlinear static": "Estático no lineal",
    "Linear dynamic": "Dinámico lineal",
    "Nonlinear dynamic": "Dinámico no lineal",
    "Structural steel": "Acero estructural",
    "Reinforced concrete": "Concreto reforzado",
    "Cold-formed steel": "Acero conformado en frío",
    "Masonry": "Mampostería",
    "Composite steel and concrete": "Compuesto de acero y concreto",
    "Foundations and base plates": "Cimentaciones y placas base",
    "Model and results report": "Reporte del modelo y los resultados",
    "Calculation memory": "Memoria de cálculo",
    "Results workbook": "Libro de resultados",
}

TITLES = {
    "Cantilever with a tip load": "Voladizo con carga en la punta",
    "Cantilever with a uniform load": "Voladizo con carga uniforme",
    "Simply supported beam, uniform load": "Viga simplemente apoyada, carga uniforme",
    "Fixed-fixed beam, uniform load": "Viga biempotrada, carga uniforme",
    "Timoshenko cantilever": "Voladizo de Timoshenko",
    "3D cantilever: biaxial bending and torsion": "Voladizo 3D: flexión biaxial y torsión",
    "Two-bar truss": "Cercha de dos barras",
    "Support settlement": "Asentamiento de apoyo",
    "Temperature: uniform change and gradient": "Temperatura: cambio uniforme y gradiente",
    "Influence lines of a two-span continuous beam": (
        "Líneas de influencia de una viga continua de dos tramos"
    ),
    "Simply supported square plate, uniform pressure": (
        "Placa cuadrada simplemente apoyada, presión uniforme"
    ),
    "Simply supported plate with DKGQ and DKGT shells": (
        "Placa simplemente apoyada con láminas DKGQ y DKGT"
    ),
    "Scordelis-Lo roof": "Cubierta de Scordelis-Lo",
    "Column built storey by storey": "Columna construida piso por piso",
    "Three static cases in a chain": "Tres casos estáticos encadenados",
    "Factored combination and reduced stiffness": "Combinación mayorada y rigidez reducida",
    "P-Δ: cantilever column under axial load": "P-Δ: columna en voladizo con carga axial",
    "Large rotation: cantilever bent into a quarter circle": (
        "Gran rotación: voladizo curvado en un cuarto de círculo"
    ),
    "Plastic moment of a rectangle": "Momento plástico de un rectángulo",
    "Creep and shrinkage of a concrete column": (
        "Fluencia lenta y retracción de una columna de concreto"
    ),
    "Euler columns": "Columnas de Euler",
    "Three-bar truss to collapse": "Cercha de tres barras hasta el colapso",
    "Plastic collapse of a portal frame": "Colapso plástico de un pórtico",
    "Snap-through of a shallow truss": "Salto de equilibrio de una cercha rebajada",
    "Frame with tension-only X bracing": "Pórtico con arriostramiento en X solo a tracción",
    "SDOF period": "Período de un sistema de un grado de libertad",
    "Cantilever natural frequencies": "Frecuencias naturales de un voladizo",
    "SDOF under a step load": "Un grado de libertad con carga súbita",
    "Response spectrum of an SDOF": "Espectro de respuesta de un grado de libertad",
    "Damped free vibration": "Vibración libre amortiguada",
    "Harmonic load and resonance": "Carga armónica y resonancia",
    "Two-storey shear building: modes, SRSS and CQC": (
        "Edificio de corte de dos pisos: modos, SRSS y CQC"
    ),
    "Rigid floor: accidental torsion and two directions": (
        "Losa rígida: torsión accidental y dos direcciones"
    ),
    "Elastic oscillator under a ground motion": "Oscilador elástico con un sismo",
    "Elastoplastic oscillator under a sudden load": "Oscilador elastoplástico con carga súbita",
    "Free vibration with Coulomb friction": "Vibración libre con fricción de Coulomb",
    "Pendulum released from the horizontal": "Péndulo soltado desde la horizontal",
    "Elastoplastic oscillator under a ground motion": "Oscilador elastoplástico con un sismo",
    "AISC: column available strength": "AISC: resistencia disponible de una columna",
    "AISC: beam flexural strength and LTB": (
        "AISC: resistencia a flexión y pandeo lateral de una viga"
    ),
    "AISC: web shear strength": "AISC: resistencia al corte del alma",
    "AISC: combined axial force and biaxial flexure": ("AISC: fuerza axial con flexión biaxial"),
    "Steel frame check of a beam, end to end": (
        "Verificación de una viga de acero, de principio a fin"
    ),
    "AISC 341: expected SCBF brace strength": (
        "AISC 341: resistencia esperada de una riostra SCBF"
    ),
    "AISC 341: SCBF brace connection demands": (
        "AISC 341: demandas en la conexión de una riostra SCBF"
    ),
    "AISC 341: SCBF beam-to-column connection moment": (
        "AISC 341: momento de la conexión viga-columna SCBF"
    ),
    "AISC 341: SCBF column splice demand": ("AISC 341: demanda en el empalme de una columna SCBF"),
    "AISC 341: OCBF brace slenderness": "AISC 341: esbeltez de una riostra OCBF",
    "AISC 360 Chapter J: weld, bolts and block shear": (
        "AISC 360 Capítulo J: soldadura, pernos y bloque de corte"
    ),
    "AISC 360 Chapter J: concentrated forces": "AISC 360 Capítulo J: fuerzas concentradas",
    "AISC 360 Chapter J: fillers, splices and bearing": (
        "AISC 360 Capítulo J: rellenos, empalmes y aplastamiento"
    ),
    "AISC 360-22: what changed from 360-16": "AISC 360-22: lo que cambió desde 360-16",
    "Four-bolt extended end plate": "Placa de extremo extendida de cuatro pernos",
    "Eight-bolt stiffened end plate": "Placa de extremo rigidizada de ocho pernos",
    "AISC 360: bolted flange-plated moment connection": (
        "AISC 360: conexión a momento con placas de ala empernadas"
    ),
    "AISC 360: welded flange-plated moment connection": (
        "AISC 360: conexión a momento con placas de ala soldadas"
    ),
    "AISC 360: gusset of a brace at a beam and a column": (
        "AISC 360: gusset de una riostra en la esquina de viga y columna"
    ),
    "AISC 360: slotted HSS brace on a gusset": "AISC 360: riostra HSS ranurada sobre un gusset",
    "AISC 360 Chapter K: joints of HSS trusses": ("AISC 360 Capítulo K: nudos de cerchas de HSS"),
    "Special plate shear wall: tension field and beam forces": (
        "Muro especial de placa de acero: campo de tracción y fuerzas en la viga"
    ),
    "ACI 318: reinforced concrete beam and column": "ACI 318: viga y columna de concreto reforzado",
    "Special structural wall": "Muro estructural especial",
    "Special wall of shells, by its pier label": (
        "Muro especial de cáscaras, por su etiqueta de pier"
    ),
    "Ordinary wall of shells": "Muro ordinario de cáscaras",
    "T wall of shells": "Muro T de cáscaras",
    "Shear of special walls to ACI 318-25": "Corte de muros especiales según ACI 318-25",
    "Coupling beams with diagonal bars": "Vigas de acople con barras diagonales",
    "Two-way flat plate: direct design and punching": (
        "Losa plana en dos direcciones: diseño directo y punzonamiento"
    ),
    "Beams of the ACI handbook: flanges and torsion": "Vigas del manual del ACI: alas y torsión",
    "Hinges of concrete columns: plastic rotations": "Rótulas de columnas de concreto: rotaciones plásticas",
    "Column, hook and footing to ACI 318-25": "Columna, gancho y zapata según ACI 318-25",
    "φ halfway from 0.1 f'c Ag to the balanced point": "φ a mitad entre 0.1 f'c Ag y el punto balanceado",
    "Hook of a #10 bar": "Gancho de una varilla #10",
    "One-way shear of a rigid footing, Vu / φVc": "Corte en una dirección de una zapata rígida, Vu / φVc",
    "Columns of the ACI handbook, special moment frame": "Columnas del manual del ACI, pórtico especial",
    "Slender column in a sway frame": "Columna esbelta en un pórtico con desplazamiento lateral",
    "Beam with equilibrium torsion": "Viga con torsión de equilibrio",
    "Joist slab and column beside an opening": "Losa de viguetas y columna junto a un hueco",
    "Gross properties of a cee and a zee": "Propiedades brutas de un perfil C y uno Z",
    "Direct Strength Method: buckling loads and a braced beam": (
        "Método de Resistencia Directa: cargas de pandeo y una viga arriostrada"
    ),
    "Steel deck diaphragm: strength and stiffness": (
        "Diafragma de chapa de acero: resistencia y rigidez"
    ),
    "Reinforced masonry shear wall: flexure with axial load": (
        "Muro de corte de mampostería reforzada: flexión con carga axial"
    ),
    "Reinforced masonry shear wall: shear": "Muro de corte de mampostería reforzada: corte",
    "Reinforced masonry shear wall: maximum flexural steel": (
        "Muro de corte de mampostería reforzada: acero máximo a flexión"
    ),
    "Masonry house by the simplified method": (
        "Vivienda de mampostería por el método simplificado"
    ),
    "Composite beam with the deck across it": ("Viga compuesta con la chapa perpendicular"),
    "Composite girder with the deck along it": ("Viga principal compuesta con la chapa paralela"),
    "Walking vibration of an office bay with hot-rolled beams": (
        "Vibración por caminar de un paño de oficina con vigas laminadas"
    ),
    "Walking vibration of an office bay with open web joists": (
        "Vibración por caminar de un paño de oficina con viguetas de alma abierta"
    ),
    "Moment of inertia of a K-series joist": "Momento de inercia de una vigueta serie K",
    "Base plate under axial load, with and without confinement": (
        "Placa base con carga axial, con y sin confinamiento"
    ),
    "Base plate with a small and a large moment": (
        "Placa base con momento pequeño y con momento grande"
    ),
    "Isolated footing: shear, flexure and punching": (
        "Zapata aislada: corte, flexión y punzonamiento"
    ),
    "Cast-in-place concrete pile": "Pilote de concreto colado en sitio",
    "Pile cap on five piles, with strut-and-tie": (
        "Cabezal sobre cinco pilotes, con puntal y tensor"
    ),
    "Pile cap on eight piles": "Cabezal sobre ocho pilotes",
    "Mat foundation on soil springs, with a moment": (
        "Losa de fundación sobre resortes de suelo, con momento"
    ),
    "Static results in the report": "Resultados estáticos en el reporte",
    "The same report in every unit system": "El mismo reporte en cada sistema de unidades",
    "Modal and response spectrum results in the report": (
        "Resultados modales y de espectro en el reporte"
    ),
    "Storey response in the report": "Respuesta de los pisos en el reporte",
    "Design ratios in the report": "Relaciones de diseño en el reporte",
    "The report in Word and in Spanish": "El reporte en Word y en español",
    "Calculation memory of the D-05 beam": "Memoria de cálculo de la viga D-05",
    "Numbers of the calculation memory, by hand": "Números de la memoria de cálculo, a mano",
    "Calculation memory in four formats and two languages": (
        "Memoria de cálculo en cuatro formatos y dos idiomas"
    ),
    "Results workbook of a combination, by hand": (
        "Libro de resultados de una combinación, a mano"
    ),
    "Results workbook against the stored results": (
        "Libro de resultados contra los resultados guardados"
    ),
}

QUANTITIES = {
    "Force in the flange plate": "Fuerza en la placa de ala",
    "Width of the Whitmore section": "Ancho de la sección de Whitmore",
    "Vertical force on the column, Vc": "Fuerza vertical en la columna, Vc",
    "Horizontal force on the column, Hc": "Fuerza horizontal en la columna, Hc",
    "Vertical force on the beam, Vb": "Fuerza vertical en la viga, Vb",
    "Horizontal force on the beam, Hb": "Fuerza horizontal en la viga, Hb",
    "Fillet leg needed on the beam": "Cateto de filete necesario en la viga",
    "Tip deflection": "Flecha en la punta",
    "Tip rotation": "Giro en la punta",
    "Base shear": "Corte en la base",
    "Base moment": "Momento en la base",
    "Midspan deflection": "Flecha en el centro",
    "Midspan displacement": "Desplazamiento en el centro",
    "Midspan moment": "Momento en el centro",
    "Support reaction": "Reacción de apoyo",
    "End rotation": "Giro en el extremo",
    "End moment": "Momento en el extremo",
    "End shear": "Corte en el extremo",
    "bending + shear": "flexión + corte",
    "Deflection along Y": "Flecha según Y",
    "Deflection along Z": "Flecha según Z",
    "Twist": "Giro de torsión",
    "Apex deflection": "Flecha del vértice",
    "Vertical reaction": "Reacción vertical",
    "Horizontal reaction": "Reacción horizontal",
    "bar force × cos θ": "fuerza de la barra × cos θ",
    "Settled end displacement": "Desplazamiento del extremo asentado",
    "Free end": "Extremo libre",
    "elongation α ΔT L": "alargamiento α ΔT L",
    "deflection α g L²/2": "flecha α g L²/2",
    "Held": "Impedido",
    "axial compression EA α ΔT": "compresión axial EA α ΔT",
    "moment EI α g": "momento EI α g",
    "Middle reaction, load at mid first span": (
        "Reacción central, carga en el medio del primer tramo"
    ),
    "End reaction, load on that support": "Reacción extrema, carga sobre ese apoyo",
    "End reaction under two 100 kN axles 2 m apart": (
        "Reacción extrema con dos ejes de 100 kN a 2 m"
    ),
    "Centre deflection": "Flecha en el centro",
    "Centre deflection (0.00406 q a⁴ / D) — ShellDKGQ": (
        "Flecha en el centro (0.00406 q a⁴ / D), ShellDKGQ"
    ),
    "Centre deflection (0.00406 q a⁴ / D) — ShellDKGT": (
        "Flecha en el centro (0.00406 q a⁴ / D), ShellDKGT"
    ),
    "Free-edge midspan deflection — ShellDKGQ": ("Flecha en el centro del borde libre, ShellDKGQ"),
    "Free-edge midspan deflection — ShellMITC4": (
        "Flecha en el centro del borde libre, ShellMITC4"
    ),
    "Shortening of level 1 since it was built": ("Acortamiento del nivel 1 desde que se construyó"),
    "Shortening of level 2 since it was built": ("Acortamiento del nivel 2 desde que se construyó"),
    "Shortening of level 4 since it was built": ("Acortamiento del nivel 4 desde que se construyó"),
    "Base shear of the third case": "Corte en la base del tercer caso",
    "Tip deflection of the third case": "Flecha en la punta del tercer caso",
    "base moment": "momento en la base",
    "tip deflection": "flecha en la punta",
    "0.8 E, one case": "0.8 E, un solo caso",
    "Tip drift with P = 0.3 Pcr": "Desplazamiento de la punta con P = 0.3 Pcr",
    "Amplification over first order": "Amplificación sobre el primer orden",
    "Tip shortening L - L sin(θ)/θ": "Acortamiento de la punta L - L sen(θ)/θ",
    "Tip rise L (1 - cos θ)/θ": "Elevación de la punta L (1 - cos θ)/θ",
    "Tip rotation θ = M L / EI": "Giro en la punta θ = M L / EI",
    "Base moment at 8 yield drifts": "Momento en la base a 8 derivas de fluencia",
    "Strain at 10 000 days, creep only": ("Deformación a los 10 000 días, solo fluencia lenta"),
    "Strain at 10 000 days, creep and shrinkage": (
        "Deformación a los 10 000 días, fluencia lenta y retracción"
    ),
    "Pcr, pinned-pinned, K = 1": "Pcr, biarticulada, K = 1",
    "Pcr, fixed-free, K = 2": "Pcr, empotrada y libre, K = 2",
    "Pcr, fixed-pinned, K = 0.699": "Pcr, empotrada y articulada, K = 0.699",
    "Pcr, fixed-fixed, K = 0.5": "Pcr, biempotrada, K = 0.5",
    "Load at first yield, fy A (1 + 2 cos³θ)": ("Carga en la primera fluencia, fy A (1 + 2 cos³θ)"),
    "Load at 1.5 δy, one bar yielded": "Carga a 1.5 δy, una barra en fluencia",
    "Collapse load, fy A (1 + 2 cos θ)": "Carga de colapso, fy A (1 + 2 cos θ)",
    "Elastic sway stiffness (24 EI/h³)(1 + 6k)/(4 + 6k)": (
        "Rigidez lateral elástica (24 EI/h³)(1 + 6k)/(4 + 6k)"
    ),
    "Collapse load of the sway mechanism, 4 Mp / h": (
        "Carga de colapso del mecanismo lateral, 4 Mp / h"
    ),
    "Limit load of one bar, EA (1 - cos^⅔ α)^1.5": (
        "Carga límite de una barra, EA (1 - cos^⅔ α)^1.5"
    ),
    "Load at half the rise": "Carga a media flecha inicial",
    "Lowest load, after the snap": "Carga mínima, después del salto",
    "Load past the mirrored shape": "Carga pasada la forma invertida",
    "w = 2.2 rise": "w = 2.2 veces la flecha inicial",
    "Tension of the working diagonal, H / cos θ": (
        "Tracción de la diagonal que trabaja, H / cos θ"
    ),
    "Slack diagonal over the working one": "Diagonal floja sobre la que trabaja",
    "Uplift of the column, H h / L": "Levantamiento de la columna, H h / L",
    "Sway of the loaded joint": "Desplazamiento lateral del nudo cargado",
    "virtual work": "trabajo virtual",
    "Period": "Período",
    "Frequency, mode 1": "Frecuencia, modo 1",
    "Frequency, mode 2": "Frecuencia, modo 2",
    "Peak displacement": "Desplazamiento máximo",
    "Static offset": "Desplazamiento estático",
    "mean of one cycle": "media de un ciclo",
    "Peak after one cycle, u0 e^(-δ)": "Pico tras un ciclo, u0 e^(-δ)",
    "Logarithmic decrement over cycles 1 to 5": ("Decremento logarítmico entre los ciclos 1 y 5"),
    "Steady amplitude at half the natural frequency": (
        "Amplitud estacionaria a la mitad de la frecuencia natural"
    ),
    "Steady amplitude at resonance": "Amplitud estacionaria en resonancia",
    "Steady amplitude at twice": "Amplitud estacionaria al doble",
    "Period, mode 1": "Período, modo 1",
    "Period, mode 2": "Período, modo 2",
    "Base shear, SRSS": "Corte en la base, SRSS",
    "Base shear, CQC": "Corte en la base, CQC",
    "Accidental torque, spectrum in X": "Momento torsor accidental, espectro en X",
    "Corner column shear, X": "Corte en la columna de esquina, X",
    "Corner column shear, X and Y by SRSS": "Corte en la columna de esquina, X e Y por SRSS",
    "Corner column shear, 100 % + 30 %": "Corte en la columna de esquina, 100 % + 30 %",
    "Peak relative displacement": "Desplazamiento relativo máximo",
    "Peak relative velocity": "Velocidad relativa máxima",
    "Displacement at the end of the record": "Desplazamiento al final del registro",
    "Ductility, 1 / (2 (1 - F/Fy))": "Ductilidad, 1 / (2 (1 - F/Fy))",
    "Lowest point of the later swing": "Punto más bajo de la oscilación posterior",
    "Peak of cycle 1, u0 - 4 Ff / k": "Pico del ciclo 1, u0 - 4 Ff / k",
    "Peak of cycle 2, u0 - 8 Ff / k": "Pico del ciclo 2, u0 - 8 Ff / k",
    "Peak of cycle 3, u0 - 12 Ff / k": "Pico del ciclo 3, u0 - 12 Ff / k",
    "Period, 4 √(L/g) K(sin 45°)": "Período, 4 √(L/g) K(sen 45°)",
    "Speed at the lowest point, √(2 g L)": "Velocidad en el punto más bajo, √(2 g L)",
    "Lowest point": "Punto más bajo",
    "Ductility demand": "Demanda de ductilidad",
    "Hysteretic and strain energy": "Energía histerética y de deformación",
    "Energy balance": "Balance de energía",
    "largest error over the input energy": "mayor error sobre la energía de entrada",
    "φb Mn, continuously braced": "φb Mn, arriostrada en toda la longitud",
    "H1-1a ratio, Pr = 400, Mrx = 250, Mry = 80": ("Relación H1-1a, Pr = 400, Mrx = 250, Mry = 80"),
    "Major flexure ratio (wL²/8) / φb Mn, Cb from the diagram": (
        "Relación de flexión mayor (wL²/8) / φb Mn, Cb del diagrama"
    ),
    "Major shear ratio (wL/2) / φv Vn": "Relación de corte mayor (wL/2) / φv Vn",
    "Expected tension Ry Fy Ag": "Tracción esperada Ry Fy Ag",
    "Expected compression (1/0.877) Fe Ag": "Compresión esperada (1/0.877) Fe Ag",
    "Post-buckling 0.3 C": "Pospandeo 0.3 C",
    "Required tension Ry Fy Ag / alpha_s": "Tracción requerida Ry Fy Ag / alpha_s",
    "Required compression P_expected / alpha_s": ("Compresión requerida P_esperada / alpha_s"),
    "Required flexure 1.1 Ry Fy Z / alpha_s": "Flexión requerida 1.1 Ry Fy Z / alpha_s",
    "Required weld leg, tp = 0.5 in, E70, both sides": (
        "Cateto de soldadura requerido, tp = 0.5 in, E70, ambos lados"
    ),
    "Beam expected moment 1.1 Ry Fy Zb / alpha_s": (
        "Momento esperado de la viga 1.1 Ry Fy Zb / alpha_s"
    ),
    "Column expected moment 1.1 Ry Fy Zc / alpha_s": (
        "Momento esperado de la columna 1.1 Ry Fy Zc / alpha_s"
    ),
    "Required moment min(beam, column)": "Momento requerido mín(viga, columna)",
    "Required splice moment 0.5 Mp / alpha_s": ("Momento requerido del empalme 0.5 Mp / alpha_s"),
    "Required splice shear (Mp_top + Mp_bottom) / (alpha_s Hc)": (
        "Corte requerido del empalme (Mp_sup + Mp_inf) / (alpha_s Hc)"
    ),
    "OCBF slenderness limit 4 sqrt(E/Fy)": "Límite de esbeltez OCBF 4 √(E/Fy)",
    "Brace Lc/r": "Lc/r de la riostra",
    "Brace Lc/r over the limit": "Lc/r de la riostra sobre el límite",
    "Fillet weld nominal J2-4": "Soldadura de filete, nominal J2-4",
    "Bolt shear nominal J3-1": "Corte del perno, nominal J3-1",
    "Bolt bearing/tearout nominal J3-6": "Aplastamiento o desgarro del perno, nominal J3-6",
    "Block shear nominal J4-5": "Bloque de corte, nominal J4-5",
    "Flange local bending nominal J10-1": "Flexión local del ala, nominal J10-1",
    "Web local yielding nominal J10-2": "Fluencia local del alma, nominal J10-2",
    "Web local yielding nominal J10-3": "Fluencia local del alma, nominal J10-3",
    "Web local crippling nominal J10-4": "Pandeo localizado del alma, nominal J10-4",
    "Web local crippling nominal J10-5b": "Pandeo localizado del alma, nominal J10-5b",
    "Web sidesway nominal J10-6": "Pandeo lateral del alma, nominal J10-6",
    "Web sidesway nominal J10-7": "Pandeo lateral del alma, nominal J10-7",
    "Web compression nominal J10-8": "Compresión del alma, nominal J10-8",
    "Filler bolt factor J5.2": "Factor de pernos con relleno J5.2",
    "Filler weld leg J5.1a": "Cateto de soldadura con relleno J5.1a",
    "Groove-welded splice nominal J6": "Empalme con soldadura a tope, nominal J6",
    "Bearing nominal J7-1": "Aplastamiento, nominal J7-1",
    "Concrete bearing nominal J8-2": "Aplastamiento del concreto, nominal J8-2",
    "Mn of the HSS, F7-2": "Mn del HSS, F7-2",
    "φRn of the weld at 60°, J2-4": "φRn de la soldadura a 60°, J2-4",
    "Pn of the column, E4-10": "Pn de la columna, E4-10",
    "Mn of the plate girder, F6-4": "Mn de la viga armada, F6-4",
    "Outer bolts h0": "Pernos exteriores h0",
    "Inner bolts h1": "Pernos interiores h1",
    "Plate yield line Yp": "Línea de fluencia de la placa Yp",
    "Column flange yield line Yc": "Línea de fluencia del ala de la columna Yc",
    "Moment at the column face": "Momento en la cara de la columna",
    "Flange force Ffu": "Fuerza del ala Ffu",
    "Column web local yielding φRn": "Fluencia local del alma de la columna φRn",
    "Column web crippling φRn": "Pandeo localizado del alma de la columna φRn",
    "Bolt row h1": "Fila de pernos h1",
    "Bolt row h2": "Fila de pernos h2",
    "Bolt row h3": "Fila de pernos h3",
    "Bolt row h4": "Fila de pernos h4",
    "Column flange Yc, unstiffened": "Ala de la columna Yc, sin rigidizar",
    "Column flange Yc, stiffened": "Ala de la columna Yc, rigidizada",
    "Bolt pitch to the stiffener pso": "Distancia de los pernos al rigidizador pso",
    "Tension field angle, tw = 0.0673 in": "Ángulo del campo de tracción, tw = 0.0673 in",
    "Tension field angle, tw = 0.1046 in": "Ángulo del campo de tracción, tw = 0.1046 in",
    "Tension field angle, tw = 0.25 in": "Ángulo del campo de tracción, tw = 0.25 in",
    "Load on the beam wu": "Carga sobre la viga wu",
    "Axial force from the columns": "Fuerza axial de las columnas",
    "Axial force from the webs": "Fuerza axial de las almas",
    "Largest axial force": "Fuerza axial máxima",
    "Smallest axial force": "Fuerza axial mínima",
    "Hinge moment with 329 kip": "Momento de rótula con 329 kip",
    "Hinge moment with 137 kip": "Momento de rótula con 137 kip",
    "Beam flexure ratio Mu / φMn": "Relación de flexión de la viga Mu / φMn",
    "φMn, T of 120 in., As = 2.49 in2": "φMn, T de 120 in, As = 2.49 in2",
    "φMn, T of 120 in., As = 2.17 in2": "φMn, T de 120 in, As = 2.17 in2",
    "φMn, L of 52 in., As = 1.81 in2": "φMn, L de 52 in, As = 1.81 in2",
    "φMn, L of 52 in., As = 1.57 in2": "φMn, L de 52 in, As = 1.57 in2",
    "Mn, 8 #8, Pn = 2530 kip": "Mn, 8 #8, Pn = 2530 kip",
    "Mn, 8 #8, Pn = 848 kip": "Mn, 8 #8, Pn = 848 kip",
    "Mn, 12 #7, Pn = 872 kip": "Mn, 12 #7, Pn = 872 kip",
    "Mpr, 12 #7, Pn = 872 kip": "Mpr, 12 #7, Pn = 872 kip",
    "lo": "lo",
    "so": "so",
    "Ash / (s bc)": "Ash / (s bc)",
    "1.2 ΣMnb / ΣMnc": "1.2 ΣMnb / ΣMnc",
    "Capacity shear 2 Mpr / ln": "Cortante por capacidad 2 Mpr / ln",
    "Vc, T beam": "Vc, viga T",
    "Vc, L beam": "Vc, viga L",
    "φTth, T girder": "φTth, viga T",
    "φTth, L beam": "φTth, viga L",
    "Tu, reduced to φTcr": "Tu, reducido a φTcr",
    "Al with the reduced Tu": "Al con el Tu reducido",
    "Stability index Q": "Índice de estabilidad Q",
    "Pc, sway, βds = 0": "Pc, con desplazamiento lateral, βds = 0",
    "Pc, nonsway, βdns = 0.805": "Pc, sin desplazamiento lateral, βdns = 0.805",
    "Pc, nonsway, βdns = 0.899": "Pc, sin desplazamiento lateral, βdns = 0.899",
    "At/s, one leg": "At/s, una rama",
    "Shear and torsion stress over its limit": "Esfuerzo de cortante y torsión sobre su límite",
    "Maximum stirrup spacing ph/8": "Separación máxima de estribos ph/8",
    "Beam shear ratio Vu / φVn": "Relación de corte de la viga Vu / φVn",
    "Column P0": "P0 de la columna",
    "Column balanced Pb": "Pb balanceada de la columna",
    "Neutral axis c": "Eje neutro c",
    "Pu at the base, 0.686 PD": "Pu en la base, 0.686 PD",
    "Pu at the base": "Pu en la base",
    "Mu at the base": "Mu en la base",
    "Vu at the base": "Vu en la base",
    "φMn at the base": "φMn en la base",
    "ωv, eight storeys": "ωv, ocho pisos",
    "Tall wall: Ωv": "Muro alto: Ωv",
    "Tall wall: ωv": "Muro alto: ωv",
    "Tall wall: Ve": "Muro alto: Ve",
    "T wall: Ωv": "Muro T: Ωv",
    "T wall: Vu": "Muro T: Vu",
    "T wall: Ve": "Muro T: Ve",
    "T wall: φVn at its limit": "Muro T: φVn en su límite",
    "Web steel ratio ρl": "Cuantía del alma ρl",
    "Area of the T": "Área de la T",
    "Mu along the web, about the centroid": "Mu a lo largo del alma, respecto al centroide",
    "Mu across the web": "Mu transversal al alma",
    "φMn, flange in compression": "φMn, ala en compresión",
    "φMn, flange in tension": "φMn, ala en tracción",
    "ρt the shear needs": "ρt que pide el corte",
    "Pu / φPn, out of plane": "Pu / φPn, fuera del plano",
    "Horizontal bar spacing / its limit": "Separación de barras horizontales / su límite",
    "Mn with Pn = 1180 kip": "Mn con Pn = 1180 kip",
    "Steel across the joint Avf": "Acero que cruza la junta Avf",
    "Shear friction Vn": "Corte por fricción Vn",
    "Ash, each group, short side": "Ash, cada grupo, lado corto",
    "Ash, each group, long side": "Ash, cada grupo, lado largo",
    "Ash, whole section, short side": "Ash, sección completa, lado corto",
    "Ash, whole section, long side": "Ash, sección completa, lado largo",
    "Static moment Mo": "Momento estático Mo",
    "Exterior negative, column strip": "Negativo exterior, franja de columna",
    "Positive, column strip": "Positivo, franja de columna",
    "Positive, middle strip": "Positivo, franja central",
    "Interior negative, column strip": "Negativo interior, franja de columna",
    "Interior negative, middle strip": "Negativo interior, franja central",
    "Steel for 49.25 kip·ft": "Acero para 49.25 kip·ft",
    "Interior column": "Columna interior",
    "Rib": "Nervio",
    "Slab": "Losa",
    "Column with an opening": "Columna con un hueco",
    "Ig of the T section": "Ig de la sección T",
    "EI along the ribs": "EI a lo largo de los nervios",
    "EI across the ribs": "EI transversal a los nervios",
    "shift": "desplazamiento",
    "Edge column": "Columna de borde",
    "Corner column": "Columna de esquina",
    "Cw, square corners": "Cw, esquinas rectas",
    "Mnl, local buckling": "Mnl, pandeo local",
    "Mnd, distortional": "Mnd, distorsional",
    "Arc spot weld Pnf": "Punto de soldadura de arco Pnf",
    "Side-lap screw Pns": "Tornillo de solape lateral Pns",
    "Edge screw into the HSS": "Tornillo de borde al HSS",
    "Sni, interior panel": "Sni, panel interior",
    "Snc, corner fasteners": "Snc, fijaciones de esquina",
    "Sne, edge panel": "Sne, panel de borde",
    "φSn, wind": "φSn, viento",
    "Sn/Ω, wind": "Sn/Ω, viento",
    "Stiffness G'": "Rigidez G'",
    "Neutral axis c, no axial load": "Eje neutro c, sin carga axial",
    "Neutral axis c, 465 kip": "Eje neutro c, 465 kip",
    "Mn, no axial load": "Mn, sin carga axial",
    "Clay wall, Vnm": "Muro de arcilla, Vnm",
    "Clay wall, Vns (#5 at 24 in.)": "Muro de arcilla, Vns (#5 cada 24 in.)",
    "Clay wall, Vn at its limit": "Muro de arcilla, Vn en su límite",
    "Block wall, Vnm": "Muro de bloque, Vnm",
    "1 + N / (f'm b d) at ρmax, α = 4": "1 + N / (f'm b d) con ρmax, α = 4",
    "1 + N / (f'm b d) at ρmax, α = 3": "1 + N / (f'm b d) con ρmax, α = 3",
    "Coefficient c, solid pieces": "Coeficiente c, piezas macizas",
    "Coefficient c, hollow pieces": "Coeficiente c, piezas huecas",
    "Force on the roof": "Fuerza en el techo",
    "Force on the first level": "Fuerza en el primer nivel",
    "Stud strength Qn": "Resistencia del conector Qn",
    "Stud strength Qn, one per rib": "Resistencia del conector Qn, uno por nervio",
    "Stud strength Qn, two per rib": "Resistencia del conector Qn, dos por nervio",
    "Compression block a": "Bloque de compresión a",
    "φMn with ΣQn = 386 kip": "φMn con ΣQn = 386 kip",
    "Lower bound inertia ILB": "Inercia de límite inferior ILB",
    "Mn at 50 % composite action": "Mn con 50 % de acción compuesta",
    "Transformed inertia Itr": "Inercia transformada Itr",
    "Equivalent inertia": "Inercia equivalente",
    "Beam inertia Ij": "Inercia de la viga Ij",
    "Beam deflection": "Flecha de la viga",
    "Beam frequency": "Frecuencia de la viga",
    "Beam panel width": "Ancho del panel de la viga",
    "Beam panel weight": "Peso del panel de la viga",
    "Girder inertia Ig": "Inercia de la viga principal Ig",
    "Girder deflection": "Flecha de la viga principal",
    "Girder frequency": "Frecuencia de la viga principal",
    "Girder panel width": "Ancho del panel de la viga principal",
    "Girder panel weight": "Peso del panel de la viga principal",
    "Floor frequency fn": "Frecuencia del piso fn",
    "Equivalent weight W": "Peso equivalente W",
    "Peak acceleration ap/g": "Aceleración máxima ap/g",
    "Joist inertia IJ": "Inercia de la vigueta IJ",
    "20 x 18 in. confined": "20 x 18 in. confinada",
    "plate thickness": "espesor de la placa",
    "Small moment": "Momento pequeño",
    "Large moment": "Momento grande",
    "eccentricity e": "excentricidad e",
    "bearing length Y": "longitud de apoyo Y",
    "rod tension Tu": "tracción del perno de anclaje Tu",
    "Axial load": "Carga axial",
    "With moment": "Con momento",
    "factored pile force": "fuerza mayorada del pilote",
    "largest pile force": "mayor fuerza de pilote",
    "smallest pile force": "menor fuerza de pilote",
    "Mu at the face of the column": "Mu en la cara de la columna",
    "φvc of the punching section": "φvc de la sección de punzonamiento",
    "Largest soil pressure": "Mayor presión del suelo",
    "Smallest soil pressure": "Menor presión del suelo",
    "One-way shear at d": "Corte en una dirección a d",
    "Two-way shear force": "Fuerza de punzonamiento",
    "Two-way shear stress": "Esfuerzo de punzonamiento",
    "Strut angle": "Ángulo del puntal",
    "Strut force": "Fuerza del puntal",
    "Strut strength at the pile, φFns": "Resistencia del puntal en el pilote, φFns",
    "Tie force, two piles": "Fuerza del tensor, dos pilotes",
    "Factored pile force": "Fuerza mayorada del pilote",
    "One-way shear, long direction": "Corte en una dirección, lado largo",
    "One-way shear, short direction": "Corte en una dirección, lado corto",
    "Mu, long direction": "Mu, lado largo",
    "Mu, short direction": "Mu, lado corto",
    "One-way shear ratio": "Relación de corte en una dirección",
    "Flexure ratio": "Relación de flexión",
    "Shear ratio": "Relación de corte",
    "Punching ratio": "Relación de punzonamiento",
    "φVn without axial load": "φVn sin carga axial",
    "Volumetric ratio of the spiral": "Cuantía volumétrica de la espiral",
    "Required volumetric ratio": "Cuantía volumétrica requerida",
    "Peak displacement, D": "Desplazamiento máximo, D",
    "Reaction at the pin, D": "Reacción en la articulación, D",
    "Reaction at the spring, D": "Reacción en el resorte, D",
    "Reaction at the spring": "Reacción en el resorte",
    "Sum of the reactions, D": "Suma de las reacciones, D",
    "Total My about the origin, D": "Total My respecto al origen, D",
    "Total Fz, envelope of D and -L, Max": "Total Fz, envolvente de D y -L, máx.",
    "Total Fz, envelope of D and -L, Min": "Total Fz, envolvente de D y -L, mín.",
    "Displacement": "Desplazamiento",
    "Period T1": "Período T1",
    "Period T2": "Período T2",
    "Frequency f1": "Frecuencia f1",
    "Frequency f2": "Frecuencia f2",
    "Mass ratio, mode 1": "Relación de masa, modo 1",
    "Mass ratio, mode 2": "Relación de masa, modo 2",
    "Level 1": "Nivel 1",
    "Level 2": "Nivel 2",
    "displacement": "desplazamiento",
    "drift ratio": "deriva relativa",
    "shear": "corte",
    "Steel beam": "Viga de acero",
    "Concrete beam": "Viga de concreto",
    "governing ratio": "relación que gobierna",
    "English, HTML": "Inglés, HTML",
    "English, Word": "Inglés, Word",
    "English, Markdown": "Inglés, Markdown",
    "English, LaTeX": "Inglés, LaTeX",
    "English, OpenDocument": "Inglés, OpenDocument",
    "Spanish, HTML": "Español, HTML",
    "Spanish, Word": "Español, Word",
    "Spanish, Markdown": "Español, Markdown",
    "Spanish, LaTeX": "Español, LaTeX",
    "Spanish, OpenDocument": "Español, OpenDocument",
    "cells that agree": "celdas que coinciden",
    "Limit states printed in the member sheet": ("Estados límite impresos en la hoja de la barra"),
    "Calculation steps printed": "Pasos de cálculo impresos",
    "Governing ratio printed": "Relación que gobierna, impresa",
    "Slenderness Ky Ly / ry": "Esbeltez Ky Ly / ry",
    "Moment demand": "Momento solicitante",
    "Shear demand": "Corte solicitante",
    "Values printed as computed": "Valores impresos igual que calculados",
    "Steel mass": "Masa de acero",
    "a, ties": "a, estribos",
    "b, ties": "b, estribos",
    "a, spiral": "a, espiral",
    "b, spiral": "b, espiral",
    "values equal to the results": "valores iguales a los resultados",
    "Cells that agree, .xlsx and .ods": "Celdas que coinciden, .xlsx y .ods",
}

_ALL = {**SECTIONS, **TITLES, **QUANTITIES}


def spanish(text: str) -> str:
    """``text`` in Spanish: known as a whole, or part by part."""
    if text in _ALL:
        return _ALL[text]
    example, comma, joint = text.partition(", ")
    if comma and example.startswith("8.") and joint_phrase(joint):  # Design Guide 24
        return f"{example}, {joint_phrase(joint)}"
    if joint := joint_phrase(text) or "":
        return joint
    if text.endswith(")") and " (" in text:
        name, _, inside = text[:-1].partition(" (")
        return f"{spanish(name)} ({spanish(inside)})"
    if ": " in text:
        name, _, rest = text.partition(": ")
        return f"{spanish(name)}: {spanish(rest)}"
    return text


def named(text: str, language: str) -> str:
    """``text`` in ``language`` (``"en"`` or ``"es"``)."""
    return spanish(text) if language == "es" else text
