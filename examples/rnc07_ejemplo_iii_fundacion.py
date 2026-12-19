"""The building of RNC-07 Anexo D Example III on its foundation: footings on soil springs and tie beams.

Run from the repository root:

    python examples/rnc07_ejemplo_iii_fundacion.py

Produces ``examples/rnc07_ejemplo_iii_fundacion.osmodel``. ``rnc07_ejemplo_iii``
reproduces the code's example, fixed at the base, as the code analyses it. Fixed
at the base, the columns hand the soil a seismic moment the footings can only
take by growing (3.45 to 4.25 m with qa = 2 kg/cm²) and the corner footings
lift under 0.9 CM - Fs. This model is the same building (same frame, loads,
cases and combinations) standing on what would be built:

- **Tie beams** ``VF-1 30x60`` (vigas de fundación) join the column bases
  along every axis at the base level (z = 0): ``VF-{X}{Y}{Y}`` along Y and
  ``VF-{Y}{X}{X}`` along X, with their own weight in ``DEAD`` (0.3 x 0.6 x 2.4
  t/m³).
- **Pedestals** ``P-{axis}``: the column section from the column base (z = 0,
  where the tie beams join it) down to the underside of the footing, Df = 1.5 m
  below, node ``{axis}-F``.
- **Footings on soil springs**: each ``{axis}-F`` is joined to a fixed ground
  node ``{axis}-G`` by a zero-length element ``Z-{axis}`` with the springs of
  its footing on a Winkler soil: vertical ``ks A``, horizontal and torsion
  stiff, and no rocking spring. The modulus of subgrade reaction is the assumed
  ks = 40 FS qa (Bowles, FS = 3): 2.4 kg/cm³ with qa = 2 kg/cm². The footings
  are the ones Design → Footings sizes on this model (``FOOTING_SIZES``, the
  corner ones with top bars), so the springs and the footings agree; they are
  *Joined by tie beams* (they slide together) and their support is at the
  underside (the pedestal is in the model).

How the moment goes down: at a column base the moment splits between the tie
beams (4 EI / L each) and the rocking of the footing (ks I), by stiffness. With
rocking springs the footing would take about 40 % of it, but only while the
whole footing presses on the soil: a soil that only pushes loses that
stiffness as soon as an edge lifts, and the moment goes to the tie beams. So
the footing holds no moment here and the tie beams take all of it, the
column's and the pedestal's (its shear times Df), turning it into a couple of
vertical shears on the neighbouring footings. The vertical springs are
linear, which is the compression-only soil while no footing lifts: the soil
is already pressed by the footing's weight, so it stays in compression while
the column's pull is less than that weight. ``tests/integration/
test_rnc07_fundacion.py`` checks that under every service (``ASD:``)
combination each footing presses on the soil, that under the strength ones
the corner columns' pull (0.9 CM - Fs) stays below 0.9 x the weight of their
footing and fill, and that the top bars of those footings take the slab
hanging from the column.

The footings are the ground nodes (restrained, with the column found through
the zero-length element and the pedestal), so Design → Footings, the memoria
and the foundation sheets work as on a fixed base.
"""

from __future__ import annotations

import math
from pathlib import Path

from opensees_studio.console import use_utf8_streams
from opensees_studio.core import Node, Project, UnitSystem
from opensees_studio.core.design.footing import FootingDesign
from opensees_studio.core.geometry.elements import ElasticBeamColumn, ZeroLengthElement
from opensees_studio.core.loads import UniformElementLoad
from opensees_studio.core.materials import ElasticUniaxial
from opensees_studio.core.sections.concrete import ConcreteSectionSpec, build_concrete_section
from opensees_studio.core.warehouse import portable
from opensees_studio.services import load_project, save_project

if __package__:
    from .rnc07_ejemplo_iii import (
        AXIS_X,
        AXIS_Y,
        BEARING,
        COLUMN,
        FC,
        FOOTING_DEPTH,
        FY,
        TF,
        X_LINES,
        Y_LINES,
        build_example,
        footing_design,
    )
else:
    from rnc07_ejemplo_iii import (
        AXIS_X,
        AXIS_Y,
        BEARING,
        COLUMN,
        FC,
        FOOTING_DEPTH,
        FY,
        TF,
        X_LINES,
        Y_LINES,
        build_example,
        footing_design,
    )

#: Tie beam (fibre section 7, elastic twin 8): 30 x 60, 4 + 4 φ20, φ10 at 150 mm.
TIE_BEAM = 8
TIE = (7, "VF-1 30x60", 0.30, 0.60, 4, 4, 1, "φ20", "φ10", 0.15)
TIE_WEIGHT = portable(0.30 * 0.60 * 2.4)  # tf/m

#: Modulus of subgrade reaction, N/m³: ks = 40 FS qa (Bowles), FS = 3.
SUBGRADE = portable(40.0 * 3.0 * BEARING)
#: Horizontal and torsional stiffness of a footing (N/m, N·m/rad): stiff.
STIFF = 1.0e12

#: Footing per column line as Design → Footings sizes it on this model: side of
#: the square plan and thickness (m), the bottom bars and the top bars both ways
#: (diameter and spacing, m; top 0 = none). The springs use the same plan.
FOOTING_SIZES: dict[str, tuple[float, float, float, float, float, float]] = {
    "A1": (3.05, 0.7, 0.012, 0.075, 0.012, 0.45),
    "B1": (2.25, 0.75, 0.012, 0.075, 0.0, 0.2),
    "C1": (3.05, 0.7, 0.012, 0.075, 0.012, 0.45),
    "A2": (1.9, 0.75, 0.012, 0.075, 0.0, 0.2),
    "B2": (2.65, 0.75, 0.012, 0.075, 0.0, 0.2),
    "C2": (1.9, 0.75, 0.012, 0.075, 0.0, 0.2),
    "A3": (3.05, 0.7, 0.012, 0.075, 0.012, 0.45),
    "B3": (2.25, 0.75, 0.012, 0.075, 0.0, 0.2),
    "C3": (3.05, 0.7, 0.012, 0.075, 0.012, 0.45),
}
#: The springs act along Ux, Uy, Uz and about Z; the footing does not hold the
#: column's rotation (no rocking spring): the tie beams take the whole moment.
SPRING_DOFS = (1, 2, 3, 6)


def tie_section(first_material: int) -> tuple[list[object], list[object]]:
    sid, name, b, h, top, bottom, side, bar, tie, spacing = TIE
    built = build_concrete_section(
        ConcreteSectionSpec(
            shape="rect",
            h=h,
            b=b,
            clear_cover=0.04,
            bar=bar,
            tie=tie,
            tie_spacing=spacing,
            n_top=top,
            n_bottom=bottom,
            n_side=side,
            fc=FC,
            fy=FY,
            fyh=FY,
            confined=False,
            role="beam",
            units=UnitSystem.SI_M_N,
            name=name,
        ),
        material_id=first_material,
        section_id=sid,
        elastic=True,
        cracked_factor=1.0,
    )
    return list(built.materials), [built.fiber, built.elastic]


def springs(side: float, first_material: int) -> list[ElasticUniaxial]:
    """Ux, Uy, Uz and Rz of a square footing of ``side`` on the soil (no rocking spring)."""
    values = (("Ux", STIFF), ("Uy", STIFF), ("Uz", SUBGRADE * side * side), ("Rz", STIFF))
    return [
        ElasticUniaxial(id=first_material + k, name=f"Soil {name}", E=portable(v))
        for k, (name, v) in enumerate(values)
    ]


def add_foundation(project: Project) -> Project:
    """Free the column bases, put each on its footing's springs and join them with tie beams."""
    bases = {n.id: n for n in project.nodes if all(n.restraint)}
    nodes = [
        n.model_copy(update={"restraint": (False,) * 6}) if n.id in bases else n
        for n in project.nodes
    ]
    materials = list(project.materials)
    tie_materials, tie_sections = tie_section(max(m.id for m in materials) + 1)
    materials.extend(tie_materials)  # type: ignore[arg-type]
    elements = list(project.elements)
    nid = max(n.id for n in nodes) + 1
    eid = max(e.id for e in elements) + 1
    mid = max(m.id for m in materials) + 1
    joint: dict[tuple[int, int], int] = {}
    for base in bases.values():
        x, y, _z = base.coords
        i, j = X_LINES.index(x), Y_LINES.index(y)
        axis = f"{AXIS_X[i]}{AXIS_Y[j]}"
        joint[(i, j)] = base.id
        underside = (x, y, -FOOTING_DEPTH)
        footing, ground = nid, nid + 1
        nodes.append(Node(id=footing, name=f"{axis}-F", coords=underside))
        nodes.append(Node(id=ground, name=f"{axis}-G", coords=underside, restraint=(True,) * 6))
        # The pedestal, from the column base (and the tie beams) down to the footing.
        elements.append(
            ElasticBeamColumn(id=eid, name=f"P-{axis}", nodes=(footing, base.id), section_id=COLUMN)
        )
        soil = springs(FOOTING_SIZES[axis][0], mid)
        materials.extend(soil)  # type: ignore[arg-type]
        elements.append(
            ZeroLengthElement(
                id=eid + 1,
                name=f"Z-{axis}",
                nodes=(ground, footing),
                material_ids=tuple(m.id for m in soil),
                dofs=SPRING_DOFS,
            )
        )
        nid, eid, mid = nid + 2, eid + 2, mid + len(soil)

    ties: list[int] = []

    def tie(ni: int, nj: int, name: str) -> None:
        nonlocal eid
        elements.append(
            ElasticBeamColumn(
                id=eid, name=name, nodes=(ni, nj), section_id=TIE_BEAM, local_axis_angle=90.0
            )
        )
        ties.append(eid)
        eid += 1

    for j in range(len(Y_LINES)):
        for i in range(len(X_LINES) - 1):
            tie(joint[(i, j)], joint[(i + 1, j)], f"VF-{AXIS_Y[j]}{AXIS_X[i]}{AXIS_X[i + 1]}")
    for i in range(len(X_LINES)):
        for j in range(len(Y_LINES) - 1):
            tie(joint[(i, j)], joint[(i, j + 1)], f"VF-{AXIS_X[i]}{AXIS_Y[j]}{AXIS_Y[j + 1]}")

    # Their own weight in DEAD: local y is vertical (turned 90°), gravity is -y.
    weight = portable(TIE_WEIGHT * TF)
    patterns = [
        p.model_copy(
            update={
                "element_loads": list(p.element_loads)
                + [UniformElementLoad(element_id=e, wy=-weight) for e in ties]
            }
        )
        if p.name == "DEAD"
        else p
        for p in project.load_patterns
    ]
    updated = project.model_copy(
        update={
            "meta": project.meta.model_copy(
                update={
                    "name": "RNC-07 Anexo D, Ejemplo III, con fundación",
                    "description": (
                        "Edificio de concreto de 4 niveles, Managua (RNC-07 Anexo D, "
                        "Ejemplo III), sobre zapatas con resortes de suelo y vigas de fundación."
                    ),
                }
            ),
            "nodes": nodes,
            "materials": materials,
            "sections": list(project.sections) + tie_sections,
            "elements": elements,
            "load_patterns": patterns,
        }
    )
    design = footing_design(updated, updated.design, list(updated.combinations))
    sized = [_sized(f, updated) for f in design.footings]
    return updated.model_copy(update={"design": design.model_copy(update={"footings": sized})})


def _sized(footing: FootingDesign, project: Project) -> FootingDesign:
    node = next(n for n in project.nodes if n.id == footing.node_id)
    side, thickness, bar, spacing, top, top_spacing = FOOTING_SIZES[node.name.removesuffix("-G")]
    return footing.model_copy(
        update={
            "length_x": side,
            "width_y": side,
            "thickness": thickness,
            "bar_x_diameter": bar,
            "bar_x_spacing": spacing,
            "bar_y_diameter": bar,
            "bar_y_spacing": spacing,
            "top_bar_diameter": top,
            "top_bar_spacing": top_spacing,
            "tied": True,
            "support_at_base": True,
            "pedestal_height": portable(footing.depth - thickness),
            "soil_cover": portable(footing.depth - thickness),
        }
    )


def build_foundation_example() -> Project:
    return add_foundation(build_example())


def main() -> None:
    project = build_foundation_example()
    project = Project.model_validate(project.model_dump(by_alias=True))
    project.validate_references()
    assert math.isfinite(SUBGRADE)
    print(
        f"Built '{project.meta.name}' — {len(project.nodes)} nodes, "
        f"{len(project.elements)} elements, {len(project.analyses)} cases."
    )
    out_path = Path(__file__).with_suffix(".osmodel")
    save_project(project, out_path)
    print(f"Saved -> {out_path}")
    restored = load_project(out_path)
    restored.validate_references()
    assert restored.model_dump(by_alias=True) == project.model_dump(by_alias=True)
    print("Round-trip OK.")


if __name__ == "__main__":
    use_utf8_streams()
    main()
