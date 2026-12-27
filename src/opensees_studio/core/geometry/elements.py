"""Structural elements.

Each element references its connecting nodes by id and (depending on
type) a material or a section by id. ID-resolution and existence checks
are performed by the ``Project`` validator, not by the element itself —
this keeps element instances cheap and freely constructible.

Conventions follow OpenSeesPy ``element ...`` commands.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal, get_args

from pydantic import Field, PositiveFloat, PositiveInt, model_validator

from opensees_studio.core._base import Entity, omit_when_default
from opensees_studio.core.geometry.bearings import (
    ElastomericBearingBoucWenElement,
    ElastomericBearingPlasticityElement,
    FlatSliderBearingElement,
    SingleFPBearingElement,
)
from opensees_studio.core.geometry.frame_options import (
    FRAME_OPTION_FIELDS,
    FrameEndOffsets,
    FrameInsertion,
    FrameModifiers,
    FrameReleases,
)
from opensees_studio.core.geometry.links import TripleFrictionPendulumElement, TwoNodeLinkElement
from opensees_studio.core.geometry.walls import MVLEMElement

GeomTransfType = Literal["Linear", "PDelta", "Corotational"]
"""``geomTransf`` of a frame element. All three take effect in OpenSeesPy 3.8.0, in 2D and
in 3D (the runner picks ``vecxz`` from the element axis and its local-axis angle)."""

GEOM_TRANSF_TYPES: tuple[str, ...] = get_args(GeomTransfType)

BeamIntegrationRule = Literal["Lobatto", "Legendre", "NewtonCotes", "Radau", "Trapezoidal"]
"""``beamIntegration`` rule of a force or displacement beam-column. Each gives its own
section locations and weights in OpenSeesPy 3.8.0 for 2 to 10 points. Beyond 10 points the
build silently returns zero weights; CompositeSimpson is left out because the build gets its
weights wrong for every count but 3."""

BEAM_INTEGRATION_RULES: tuple[str, ...] = get_args(BeamIntegrationRule)

AUTO_MESH_DESCRIPTION = (
    "Run divides this member where another member ends on it or crosses it "
    "(core.mesh.pre_run_auto_mesh). Off: it is never divided automatically."
)

TENSION_ONLY_DESCRIPTION = (
    "An axial bar that takes tension only, like a rod or a slender brace: it runs as a "
    "truss whose stiffness in compression is next to nothing, and a static case solves it "
    "by Newton iteration (services.frame_members). Elastic frames only; its bending, end "
    "releases and offsets are ignored."
)


CONSISTENT_MASS_DESCRIPTION = (
    "Consistent mass matrix (OpenSees -cMass 1) instead of the lumped default: the mass "
    "per length rho couples the two ends as in a linear bar (one third at each end, one "
    "sixth across). It changes the periods and the dynamic response, not the weight."
)


class TrussElement(Entity):
    """Two-node truss with axial stiffness only — ``element truss``."""

    type: Literal["Truss"] = "Truss"
    nodes: tuple[PositiveInt, PositiveInt]
    area: PositiveFloat
    material_id: PositiveInt
    rho: float = Field(default=0.0, ge=0.0, description="Mass per unit length.")
    consistent_mass: bool = Field(default=False, description=CONSISTENT_MASS_DESCRIPTION)
    unit_weight: float = Field(
        default=0.0,
        ge=0.0,
        description=(
            "Weight per unit volume (force / length³). Only the self weight of a "
            "load pattern reads it (gamma * area per length, half to each node)."
        ),
    )
    auto_mesh: bool = Field(default=True, description=AUTO_MESH_DESCRIPTION)

    serialize_without_defaults = omit_when_default("unit_weight", "auto_mesh", "consistent_mass")


class CorotTrussElement(Entity):
    """Co-rotational truss for large displacements — ``element corotTruss``."""

    type: Literal["CorotTruss"] = "CorotTruss"
    nodes: tuple[PositiveInt, PositiveInt]
    area: PositiveFloat
    material_id: PositiveInt
    rho: float = Field(default=0.0, ge=0.0, description="Mass per unit length.")
    consistent_mass: bool = Field(default=False, description=CONSISTENT_MASS_DESCRIPTION)
    unit_weight: float = Field(
        default=0.0,
        ge=0.0,
        description=(
            "Weight per unit volume (force / length³). Only the self weight of a "
            "load pattern reads it (gamma * area per length, half to each node)."
        ),
    )
    auto_mesh: bool = Field(default=True, description=AUTO_MESH_DESCRIPTION)

    serialize_without_defaults = omit_when_default("unit_weight", "auto_mesh", "consistent_mass")


class FrameMember(Entity):
    """Base of the beam-column elements: the SAP2000 frame assignments they all take.

    See :mod:`opensees_studio.core.geometry.frame_options`. Each option is left
    out of the saved file while it holds its default.
    """

    releases: FrameReleases = Field(default_factory=FrameReleases)
    end_offsets: FrameEndOffsets = Field(default_factory=FrameEndOffsets)
    insertion: FrameInsertion = Field(default_factory=FrameInsertion)
    modifiers: FrameModifiers = Field(default_factory=FrameModifiers)
    local_axis_angle: float = Field(
        default=0.0,
        ge=-180.0,
        le=180.0,
        description=(
            "Rotation of the member's local y/z axes about its longitudinal axis, "
            "in degrees, right-hand rule about local x (i to j); 0 is the default "
            "orientation from the member geometry. 3D only."
        ),
    )
    auto_mesh: bool = Field(default=True, description=AUTO_MESH_DESCRIPTION)
    tension_only: bool = Field(default=False, description=TENSION_ONLY_DESCRIPTION)

    serialize_without_defaults = omit_when_default(*FRAME_OPTION_FIELDS)


class ElasticBeamColumn(FrameMember):
    """Linear-elastic frame element — ``element elasticBeamColumn``.

    Pure-section style: provide section_id; OpenSees pulls EA, EI from
    the section. (The alternate signature with raw E, A, I is omitted
    here in favour of one consistent parameterisation.)
    """

    type: Literal["ElasticBeamColumn"] = "ElasticBeamColumn"
    nodes: tuple[PositiveInt, PositiveInt]
    section_id: PositiveInt
    geom_transf: GeomTransfType = "Linear"
    rho: float = Field(default=0.0, ge=0.0, description="Mass per unit length.")
    consistent_mass: bool = Field(
        default=False,
        description=(
            "Emit the ``-cMass`` flag (consistent element mass matrix) instead of "
            "the default lumped mass. Matches benchmark models that rely on the "
            "consistent mass distribution for their modal periods."
        ),
    )


class ForceBeamColumn(FrameMember):
    """Force-based fibre frame element — ``element forceBeamColumn``."""

    type: Literal["ForceBeamColumn"] = "ForceBeamColumn"
    nodes: tuple[PositiveInt, PositiveInt]
    section_id: PositiveInt
    integration_points: int = Field(default=5, ge=2, le=10)
    integration: BeamIntegrationRule = "Lobatto"
    geom_transf: GeomTransfType = "Linear"
    max_iter: int = Field(default=10, ge=1)
    tolerance: float = Field(default=1e-12, gt=0.0)

    serialize_without_defaults = omit_when_default("integration", *FRAME_OPTION_FIELDS)


class DispBeamColumn(FrameMember):
    """Displacement-based fibre frame element — ``element dispBeamColumn``."""

    type: Literal["DispBeamColumn"] = "DispBeamColumn"
    nodes: tuple[PositiveInt, PositiveInt]
    section_id: PositiveInt
    integration_points: int = Field(default=5, ge=2, le=10)
    integration: BeamIntegrationRule = "Lobatto"
    geom_transf: GeomTransfType = "Linear"

    serialize_without_defaults = omit_when_default("integration", *FRAME_OPTION_FIELDS)


class ZeroLengthElement(Entity):
    """Two coincident nodes connected by uniaxial materials per DOF.

    Foundation building block for plastic hinges and isolators.
    """

    type: Literal["ZeroLength"] = "ZeroLength"
    nodes: tuple[PositiveInt, PositiveInt]
    material_ids: tuple[PositiveInt, ...] = Field(..., min_length=1)
    dofs: tuple[int, ...] = Field(
        ..., min_length=1, description="DOF directions, 1-indexed (1..6)."
    )
    do_rayleigh: bool = Field(
        default=False,
        description=(
            "Emit the ``-doRayleigh 1`` flag so this element's stiffness contributes "
            "to the stiffness-proportional Rayleigh damping term. OpenSees defaults "
            "zeroLength elements to OFF; an isolator whose initial stiffness anchors a "
            "Kinit-proportional damping target must set this, else the damping omits "
            "the isolators. Default False preserves the original emission."
        ),
    )


class ZeroLengthSectionElement(Entity):
    """Two coincident nodes connected by a full :class:`Section` —
    OpenSees ``element zeroLengthSection``.

    This is the element the Moment-Curvature example uses: node 1 is
    fully restrained, node 2 has axial + rotation free, the section's
    force-deformation response IS the moment-curvature relation that
    the analysis traces via a DisplacementControl integrator on the
    rotational DOF.

    Unlike :class:`ZeroLengthElement` (one uniaxial material per DOF),
    this element carries a section tag that contributes to every
    relevant DOF (P, Mz, My, T, Vy, Vz in 3D).
    """

    type: Literal["ZeroLengthSection"] = "ZeroLengthSection"
    nodes: tuple[PositiveInt, PositiveInt]
    section_id: PositiveInt = Field(
        ..., description="Section attached to the two coincident nodes."
    )


class BeamWithHingesElement(FrameMember):
    """Force-based beam with lumped plasticity at both ends —
    ``element beamWithHinges``.

    The element has:
    - Plastic-hinge region at end i with ``section_i_id`` + length ``lp_i``
    - Plastic-hinge region at end j with ``section_j_id`` + length ``lp_j``
    - Elastic middle region characterised by E, A, Iz (+Iy, G, J for 3D)

    The hinge sections are typically ``FiberSection`` or aggregated
    moment-rotation sections (via a Hysteretic uniaxialMaterial). The
    elastic interior uses E·A / E·I properties directly, not a section
    tag — this is the OpenSees signature.
    """

    type: Literal["BeamWithHinges"] = "BeamWithHinges"
    nodes: tuple[PositiveInt, PositiveInt]
    section_i_id: PositiveInt = Field(..., description="Section for plastic hinge at end i.")
    section_j_id: PositiveInt = Field(..., description="Section for plastic hinge at end j.")
    lp_i: PositiveFloat = Field(..., description="Plastic-hinge length at end i.")
    lp_j: PositiveFloat = Field(..., description="Plastic-hinge length at end j.")
    # Elastic interior properties.
    E: PositiveFloat
    A: PositiveFloat
    Iz: PositiveFloat
    # 3D-only (optional for 2D models).
    Iy: float | None = None
    G: float | None = None
    J: float | None = None
    geom_transf: GeomTransfType = "Linear"
    unit_weight: float = Field(
        default=0.0,
        ge=0.0,
        description=(
            "Weight per unit volume (force / length³) of the member, with the "
            "elastic area A. Only the self weight of a load pattern reads it."
        ),
    )

    serialize_without_defaults = omit_when_default("unit_weight", *FRAME_OPTION_FIELDS)


class QuadElement(Entity):
    """Four-node 2D quadrilateral (plane-stress / plane-strain) —
    ``element quad`` / ``bbarQuad`` / ``enhancedQuad``.

    Requires ``ndm=2, ndf=2``. The four nodes must be listed in
    counter-clockwise order (OpenSees convention). The element pairs a
    thickness with an ``nDMaterial`` (typically ElasticIsotropic for
    linear-elastic analyses). The pressure/behaviour flag picks
    plane-stress vs plane-strain; ``pressure`` is the constant body
    force per unit area (set to 0 for no body force).
    """

    type: Literal["Quad"] = "Quad"
    variant: Literal["quad", "bbarQuad", "enhancedQuad"] = "quad"
    nodes: tuple[PositiveInt, PositiveInt, PositiveInt, PositiveInt]
    thickness: PositiveFloat = Field(..., description="Out-of-plane thickness.")
    material_id: PositiveInt
    behaviour: Literal["PlaneStress2D", "PlaneStrain2D"] = "PlaneStress2D"
    pressure: float = Field(
        default=0.0,
        description="Surface pressure applied over the element (force / area).",
    )
    rho: float = Field(
        default=0.0,
        ge=0.0,
        description="Mass density override (kip·s²/in⁴). Leave 0 to use material rho.",
    )
    b1: float = Field(
        default=0.0,
        description="Body force per unit volume in global X.",
    )
    b2: float = Field(
        default=0.0,
        description="Body force per unit volume in global Y.",
    )


class Tri31Element(Entity):
    """Three-node 2D triangle (plane stress or plane strain) — ``element tri31``.

    The constant-strain triangle of OpenSees, for meshes of soil or of a 2D
    continuum that quadrilaterals do not fit. Requires ``ndm=2, ndf=2``; the
    nodes go counter-clockwise. ``rho`` overrides the material's density and
    ``b1``, ``b2`` are body forces per unit volume (global X and Z, the
    model's plane).
    """

    type: Literal["Tri31"] = "Tri31"
    nodes: tuple[PositiveInt, PositiveInt, PositiveInt]
    thickness: PositiveFloat = Field(..., description="Out-of-plane thickness.")
    material_id: PositiveInt
    behaviour: Literal["PlaneStress2D", "PlaneStrain2D"] = "PlaneStrain2D"
    pressure: float = Field(default=0.0, description="Surface pressure on the element.")
    rho: float = Field(default=0.0, ge=0.0, description="Mass density override (0: material).")
    b1: float = Field(default=0.0, description="Body force per unit volume in global X.")
    b2: float = Field(default=0.0, description="Body force per unit volume in global Z.")

    serialize_without_defaults = omit_when_default("behaviour", "pressure", "rho", "b1", "b2")


class BrickElement(Entity):
    """Eight-node 3D solid — ``element stdBrick``, ``bbarBrick`` or ``SSPbrick``.

    A hexahedron of an ``nDMaterial`` (ElasticIsotropic, J2Plasticity, the
    multi-yield soils): ``stdBrick`` is the trilinear isoparametric brick,
    ``bbarBrick`` its B-bar form for nearly incompressible materials, and
    ``SSPbrick`` the stabilized single-point brick (one integration point,
    cheap and free of locking). Requires ``ndm=3, ndf=3``. Nodes 1 to 4 are one
    face counter-clockwise seen from the inside, 5 to 8 the opposite face in
    the same order. ``b1`` to ``b3`` are body forces per unit volume (global
    X, Y, Z); the self weight of a soil is ``b3 = -ρ g``.
    """

    type: Literal["Brick"] = "Brick"
    variant: Literal["stdBrick", "bbarBrick", "SSPbrick"] = "stdBrick"
    nodes: tuple[
        PositiveInt,
        PositiveInt,
        PositiveInt,
        PositiveInt,
        PositiveInt,
        PositiveInt,
        PositiveInt,
        PositiveInt,
    ]
    material_id: PositiveInt
    b1: float = Field(default=0.0, description="Body force per unit volume in global X.")
    b2: float = Field(default=0.0, description="Body force per unit volume in global Y.")
    b3: float = Field(default=0.0, description="Body force per unit volume in global Z.")

    serialize_without_defaults = omit_when_default("variant", "b1", "b2", "b3")


#: The faces of a brick, as indices into its nodes, each seen from outside.
BRICK_FACES: tuple[tuple[int, int, int, int], ...] = (
    (0, 3, 2, 1),
    (4, 5, 6, 7),
    (0, 1, 5, 4),
    (1, 2, 6, 5),
    (2, 3, 7, 6),
    (3, 0, 4, 7),
)


class ShellMITC4Element(Entity):
    """Four-node shell — ``element ShellMITC4``.

    A flat, arbitrarily oriented quadrilateral shell with membrane, bending and
    transverse-shear behaviour, for plates and walls that carry load in their
    own plane and out of it. Requires ``ndm=3``.

    The four nodes must be listed counter-clockwise around the element's
    positive normal (OpenSees convention). Unlike a :class:`QuadElement`, which
    pairs a thickness with an ``nDMaterial``, a shell takes a *section* — see
    :class:`~opensees_studio.core.sections.ElasticMembranePlateSection`.
    """

    serialize_without_defaults = omit_when_default("mesh_size", "pier", "spandrel")

    type: Literal["ShellMITC4"] = "ShellMITC4"
    nodes: tuple[PositiveInt, PositiveInt, PositiveInt, PositiveInt]
    section_id: PositiveInt
    mesh_size: PositiveFloat | None = Field(
        default=None,
        description="An area object: Run meshes it into shells no larger than this (core.area_mesh).",
    )
    pier: str | None = Field(
        default=None,
        max_length=64,
        description="Pier label: the shells of one storey with it are one wall pier.",
    )
    spandrel: str | None = Field(
        default=None,
        max_length=64,
        description="Spandrel label: the connected shells with it are one spandrel.",
    )

    @model_validator(mode="after")
    def _distinct_nodes(self) -> ShellMITC4Element:
        if len(set(self.nodes)) != 4:
            raise ValueError(f"{self.type} {self.id}: the four nodes must be distinct.")
        return self


class ShellDKGQElement(ShellMITC4Element):
    """Four-node shell — ``element ShellDKGQ`` (Discrete Kirchhoff, drilling DOF).

    The same nodes, section and results as :class:`ShellMITC4Element`, so every
    load, view and table that takes a ``ShellMITC4`` takes it; only the OpenSees
    formulation differs. DKGQ (Lu, Xie, Zhang) pairs a generalised-conforming
    membrane with an in-plane rotation (drilling) stiffness and a Discrete
    Kirchhoff plate: no transverse-shear locking in thin plates and slabs, and a
    real drilling stiffness where a frame meets a wall in its plane.
    """

    type: Literal["ShellDKGQ"] = "ShellDKGQ"  # type: ignore[assignment]


class ShellNLDKGQElement(ShellMITC4Element):
    """Four-node shell — ``element ShellNLDKGQ``: DKGQ with geometric nonlinearity.

    The updated-Lagrangian version of :class:`ShellDKGQElement`, for large
    displacements of walls and slabs (buckling, catenary action). In a linear
    static case it behaves as DKGQ.
    """

    type: Literal["ShellNLDKGQ"] = "ShellNLDKGQ"  # type: ignore[assignment]


class ShellDKGTElement(Entity):
    """Three-node shell — ``element ShellDKGT`` (Discrete Kirchhoff triangle, drilling DOF).

    The triangular member of the DKGQ family, for the parts of a slab or wall a
    quadrilateral mesh cannot reach (a triangular panel, an irregular opening).
    Takes the same plate sections as :class:`ShellMITC4Element` and reports the
    same eight stress resultants. Nodes counter-clockwise around the normal.
    Requires ``ndm=3``.
    """

    serialize_without_defaults = omit_when_default("pier", "spandrel")

    type: Literal["ShellDKGT"] = "ShellDKGT"
    nodes: tuple[PositiveInt, PositiveInt, PositiveInt]
    section_id: PositiveInt
    pier: str | None = Field(
        default=None,
        max_length=64,
        description="Pier label: the shells of one storey with it are one wall pier.",
    )
    spandrel: str | None = Field(
        default=None,
        max_length=64,
        description="Spandrel label: the connected shells with it are one spandrel.",
    )

    @model_validator(mode="after")
    def _distinct_nodes(self) -> ShellDKGTElement:
        if len(set(self.nodes)) != 3:
            raise ValueError(f"{self.type} {self.id}: the three nodes must be distinct.")
        return self


class ShellNLDKGTElement(ShellDKGTElement):
    """Three-node shell — ``element ShellNLDKGT``: DKGT with geometric nonlinearity."""

    type: Literal["ShellNLDKGT"] = "ShellNLDKGT"  # type: ignore[assignment]


#: Every shell element class: four-node and three-node.
SHELL_ELEMENT_CLASSES = (ShellMITC4Element, ShellDKGTElement)

#: The triangular shell formulations.
TRI_SHELL_CLASSES: dict[str, type[ShellDKGTElement]] = {
    "ShellDKGT": ShellDKGTElement,
    "ShellNLDKGT": ShellNLDKGTElement,
}

#: The quadrilateral shell formulations a :class:`ShellMITC4Element` can take.
QUAD_SHELL_CLASSES: dict[str, type[ShellMITC4Element]] = {
    "ShellMITC4": ShellMITC4Element,
    "ShellDKGQ": ShellDKGQElement,
    "ShellNLDKGQ": ShellNLDKGQElement,
}


Element = Annotated[
    TrussElement
    | CorotTrussElement
    | ElasticBeamColumn
    | ForceBeamColumn
    | DispBeamColumn
    | ZeroLengthElement
    | ZeroLengthSectionElement
    | BeamWithHingesElement
    | QuadElement
    | Tri31Element
    | BrickElement
    | ShellMITC4Element
    | ShellDKGQElement
    | ShellNLDKGQElement
    | ShellDKGTElement
    | ShellNLDKGTElement
    | ElastomericBearingPlasticityElement
    | ElastomericBearingBoucWenElement
    | FlatSliderBearingElement
    | SingleFPBearingElement
    | TwoNodeLinkElement
    | TripleFrictionPendulumElement
    | MVLEMElement,
    Field(discriminator="type"),
]

#: Beam-column elements: the ones that take an element load along their span
#: (``eleLoad -beamUniform`` / ``-beamPoint``). Trusses, zero-length elements,
#: bearings and faces do not.
FRAME_ELEMENT_CLASSES = (ElasticBeamColumn, ForceBeamColumn, DispBeamColumn, BeamWithHingesElement)


def with_shell_formulation(element: Any, formulation: str) -> Any:
    """``element`` (a shell) as the shell class of ``formulation``, same id, nodes and section.

    Raises:
        ValueError: ``element`` is not a shell, or the formulation does not take
            its number of nodes (quadrilateral or triangle).
    """
    if not isinstance(element, SHELL_ELEMENT_CLASSES):
        raise ValueError(f"Element {element.id} is not a shell.")
    classes: dict[str, Any] = QUAD_SHELL_CLASSES if len(element.nodes) == 4 else TRI_SHELL_CLASSES
    if formulation not in classes:
        shape = "quadrilateral" if len(element.nodes) == 4 else "triangular"
        raise ValueError(
            f"Shell {element.id} is {shape}: {formulation} does not apply "
            f"(choose {', '.join(classes)})."
        )
    fields = element.model_dump(exclude={"type"})
    return classes[formulation].model_validate(fields)
