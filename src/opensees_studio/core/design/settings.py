"""What a project saves about its design checks (Design → Steel Frame Check).

``Project.design`` is ``None`` until the user opens the check, so a project that
never used it saves byte-identical. Every field below is left out of the file
while it holds its default.

Member overrides are keyed by element id. An override whose element is gone is
ignored by the check rather than refused: deleting a member must not make the
project invalid.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, PositiveFloat, PositiveInt

from opensees_studio.core._base import omit_when_default
from opensees_studio.core.design.base_plate import BasePlateDesign
from opensees_studio.core.design.brbf_model import BrbfSettings
from opensees_studio.core.design.built_up_model import BuiltUpShape
from opensees_studio.core.design.combined_footing import CombinedFootingDesign
from opensees_studio.core.design.composite_model import CompositeSettings
from opensees_studio.core.design.damper_model import DampedStructure
from opensees_studio.core.design.diaphragm_model import DiaphragmSettings
from opensees_studio.core.design.double_angle_model import DoubleAngle
from opensees_studio.core.design.ebf_model import EbfSettings
from opensees_studio.core.design.footing import FootingDesign
from opensees_studio.core.design.girder_bridge_model import GirderBridgeDesign
from opensees_studio.core.design.isolation_model import IsolationDesign
from opensees_studio.core.design.joist_model import JoistSettings
from opensees_studio.core.design.live_load_model import LiveLoadReduction, PatternLiveLoad
from opensees_studio.core.design.mat_model import MatDesign
from opensees_studio.core.design.nsp_model import NspSettings
from opensees_studio.core.design.pile_cap_model import PileCapDesign
from opensees_studio.core.design.rc_detail_model import (
    RcBeamDetail,
    RcColumnDetail,
    RcMemberDetail,
)
from opensees_studio.core.design.settings_base import DesignLoadSet as DesignLoadSet
from opensees_studio.core.design.shear_tab_model import ShearTabDesign
from opensees_studio.core.design.slab_model import RibbedSlab, SlabDesign
from opensees_studio.core.design.spsw_model import SpswSettings
from opensees_studio.core.design.steel_joint_model import SteelJoint
from opensees_studio.core.design.storey_checks_model import StoreyCheckSettings
from opensees_studio.core.design.wall_model import CouplingBeam, PileDesign, WallPier

#: ASCE 7-22 Table 12.12-1 and other common allowable storey drift ratios.
DRIFT_PRESETS: dict[str, tuple[float, float]] = {
    "ASCE 7-22, Risk Category I/II (0.020 h, Δ = Cd δe / Ie)": (0.020, 1.0),
    "ASCE 7-22, Risk Category III (0.015 h)": (0.015, 1.0),
    "ASCE 7-22, Risk Category IV (0.010 h)": (0.010, 1.0),
    "NCh433, centre of mass (0.002 h)": (0.002, 1.0),
    "Eurocode 8, brittle non-structural (0.005 h / ν)": (0.005, 1.0),
    # RNC-07 Art. 34: the analysis gives reduced displacements (divided by Q'Ω).
    "RNC-07 service, fragile partitions (0.002 h, × Q'Ω/2.5 with Q' = 2)": (0.002, 1.6),
    "RNC-07 service, no fragile partitions (0.004 h, × Q'Ω/2.5 with Q' = 2)": (0.004, 1.6),
    "RNC-07 collapse, ductile frames Q = 4 (0.030 h, × QΩ)": (0.030, 8.0),
    "RNC-07 collapse, ductile frames Q = 3 (0.030 h, × QΩ)": (0.030, 6.0),
    "RNC-07 collapse, limited-ductility frames Q = 2 (0.015 h, × QΩ)": (0.015, 4.0),
    # NSCM 10.4 and Tabla 5.5.1, risk category I/II (I = 1, δ = Cd δe / I). Category
    # III takes 75 % of the limit and IV 50 %, with I = 1.3 and 1.65.
    "NSCM, special RC moment frame (0.020 h, Cd = 5.5)": (0.020, 5.5),
    "NSCM, intermediate RC moment frame (0.015 h, Cd = 4.5)": (0.015, 4.5),
    "NSCM, ordinary RC moment frame (0.010 h, Cd = 2.5)": (0.010, 2.5),
    "NSCM, special steel moment frame (0.025 h, Cd = 5.5)": (0.025, 5.5),
    "NSCM, intermediate steel moment frame (0.020 h, Cd = 4)": (0.020, 4.0),
    "NSCM, ordinary steel moment frame (0.015 h, Cd = 3)": (0.015, 3.0),
    "NSCM, steel eccentrically braced frame (0.025 h, Cd = 4)": (0.025, 4.0),
    "NSCM, special steel concentric braces (0.020 h, Cd = 5)": (0.020, 5.0),
}
"""Label → (allowable drift ratio, default amplification). The amplification
multiplies the computed (elastic) drift: Cd / Ie for ASCE 7, 1 for a spectrum
that already gives design displacements."""

SeismicSystem = Literal["none", "R3", "OMF", "IMF", "SMF", "OCBF", "SCBF", "EBF", "BRBF"]
"""Lateral system of a direction: ``none`` (wind or gravity only), ``R3`` (a
steel system not specifically detailed for seismic resistance, ASCE 7 Table
12.2-1 H) or an AISC 341-22 system."""

SEISMIC_SYSTEM_LABELS: dict[str, str] = {
    "none": "None (no seismic design)",
    "R3": "Steel system not detailed for seismic (R = 3)",
    "OMF": "Ordinary moment frame (OMF)",
    "IMF": "Intermediate moment frame (IMF)",
    "SMF": "Special moment frame (SMF)",
    "OCBF": "Ordinary concentrically braced frame (OCBF)",
    "SCBF": "Special concentrically braced frame (SCBF)",
    "EBF": "Eccentrically braced frame (EBF)",
    "BRBF": "Buckling-restrained braced frame (BRBF)",
}

SYSTEM_COEFFICIENTS: dict[str, tuple[float, float, float]] = {
    "R3": (3.0, 3.0, 3.0),
    "OMF": (3.5, 3.0, 3.0),
    "IMF": (4.5, 3.0, 4.0),
    "SMF": (8.0, 3.0, 5.5),
    "OCBF": (3.25, 2.0, 3.25),
    "SCBF": (6.0, 2.0, 5.0),
    "EBF": (8.0, 2.0, 4.0),
    "BRBF": (8.0, 2.5, 5.0),
}
"""ASCE 7-22 Table 12.2-1, steel systems: ``(R, Omega0, Cd)``. EBF and BRBF are
the versions with moment-resisting beam-column connections."""

CHECKED_SEISMIC_SYSTEMS = frozenset({"none", "SMF", "IMF", "SCBF", "OCBF"})
"""Systems whose AISC 341 provisions the member check applies; the others are
checked against AISC 360 only, with a note."""

StabilityMethod = Literal["unset", "direct", "effective_length", "first_order"]
"""AISC 360 design for stability: Chapter C direct analysis method, Appendix 7
effective length or first-order method. ``unset`` keeps the check as it was
before the method was chosen (the K factors and the B1 switch as given)."""

STABILITY_METHOD_LABELS: dict[str, str] = {
    "unset": "Not chosen (K factors and B1 as entered)",
    "direct": "Direct Analysis Method (Chapter C)",
    "effective_length": "Effective Length Method (Appendix 7.2)",
    "first_order": "First-Order Analysis Method (Appendix 7.3)",
}


class SteelMemberDesign(BaseModel):
    """Design overrides of one frame element; every field defaults to "as modelled"."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)
    serialize_without_defaults = omit_when_default(
        "shape",
        "k_major",
        "k_minor",
        "length_major",
        "length_minor",
        "length_ltb",
        "length_torsion",
        "bracing_offset",
        "cb",
        "net_area",
        "shear_lag",
        "grade",
        "role",
        "sheeted_flange",
        "auto_select",
    )

    element_id: PositiveInt
    role: Literal["column", "beam", "brace"] | None = Field(
        default=None,
        description="Member role for the design checks; None = from the member's direction.",
    )
    shape: str | None = Field(
        default=None,
        description="AISC shape name to design with; None takes the section's name.",
    )
    grade: str | None = Field(
        default=None,
        description="Steel grade key (core.design.steel_grades); None = the family's grade.",
    )
    k_major: PositiveFloat = Field(default=1.0, description="Effective length factor, major axis.")
    k_minor: PositiveFloat = Field(default=1.0, description="Effective length factor, minor axis.")
    length_major: PositiveFloat | None = Field(
        default=None,
        description=(
            "Unbraced length for major-axis buckling; None = between the bracing points "
            "of the physical member (core.design.members)."
        ),
    )
    length_minor: PositiveFloat | None = Field(
        default=None,
        description="Unbraced length for minor-axis buckling; None = between the bracing points.",
    )
    length_ltb: PositiveFloat | None = Field(
        default=None,
        description=(
            "Unbraced length of the compression flange (LTB); None = between the lateral "
            "bracing points."
        ),
    )
    length_torsion: PositiveFloat | None = Field(
        default=None,
        description=(
            "I-shapes: length Lcz between the points braced against twist (AISC 360 E4); "
            "None = the minor-axis length, or the whole member with a bracing offset."
        ),
    )
    bracing_offset: PositiveFloat | None = Field(
        default=None,
        description=(
            "I-shapes, AISC 360-22 E4(d): distance ya along the web from the shear centre "
            "to minor-axis braces that do not hold the twist (girts or purlins on one "
            "flange); None = braces that hold the section at its centre."
        ),
    )
    cb: PositiveFloat | None = Field(
        default=None, description="Moment gradient factor; None = from the moment diagram (F1-1)."
    )
    net_area: PositiveFloat | None = Field(
        default=None,
        description="Net area for D2-2 tension rupture; None leaves rupture unchecked.",
    )
    shear_lag: float = Field(
        default=1.0,
        gt=0.0,
        le=1.0,
        description="Shear-lag factor U for D2-2 (1.0 for a fully effective connection).",
    )
    sheeted_flange: Literal["+", "-"] | None = Field(
        default=None,
        description=(
            "Cold-formed members (AISI S100): the flange with a sheeting screwed to it, on "
            "the positive or the negative side of the local axis the member bends along "
            "about its major axis (z in a 3D model). The sheeting braces that flange when "
            "it is in compression; None = no sheeting."
        ),
    )
    auto_select: str | None = Field(
        default=None,
        description=(
            "Name of the auto select list (DesignSettings.auto_select_lists) the member's "
            "section is chosen from when the design proposes sections; None = keep it."
        ),
    )


class AutoSelectList(BaseModel):
    """A named list of AISC shapes a member's section may be chosen from (Design → Auto Select)."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)

    name: str = Field(min_length=1)
    shapes: list[str] = Field(
        default_factory=list,
        description="AISC v16 shape names; the design tries them from the lightest up.",
    )


#: Deflection limits by code: label → ``((condition, divisor, extra metres), ...)``. The
#: allowable deflection is ``span / divisor + extra``; a cantilever doubles it (RNC-07 Arto. 7).
DEFLECTION_PRESETS: dict[str, tuple[tuple[str, float, float], ...]] = {
    "RNC-07 Arto. 7 (L/240 + 0.5 cm)": (("Service loads", 240.0, 0.005),),
    "RNC-07 Arto. 7, fragile non-structural elements (L/480 + 0.3 cm)": (
        ("Loads after placing them", 480.0, 0.003),
    ),
    # NSCM gives no beam deflection limit; Marcel's choice for it (2026-12-02).
    "NSCM (L/240)": (("Service loads", 240.0, 0.0),),
    "IBC Table 1604.3, floor members": (("Live (L)", 360.0, 0.0), ("Dead + live", 240.0, 0.0)),
    "IBC Table 1604.3, roof supporting a plaster ceiling": (
        ("Live, snow or wind", 360.0, 0.0),
        ("Dead + live", 240.0, 0.0),
    ),
    "IBC Table 1604.3, roof supporting a non-plaster ceiling": (
        ("Live, snow or wind", 240.0, 0.0),
        ("Dead + live", 180.0, 0.0),
    ),
    "IBC Table 1604.3, roof not supporting a ceiling": (
        ("Live, snow or wind", 180.0, 0.0),
        ("Dead + live", 120.0, 0.0),
    ),
    "IBC Table 1604.3, exterior wall with brittle finishes": (("Wind (W)", 240.0, 0.0),),
    "IBC Table 1604.3, exterior wall with flexible finishes": (("Wind (W)", 120.0, 0.0),),
}


class DeflectionLimit(BaseModel):
    """One serviceability limit: a member under ``load set`` deflects at most span / divisor + extra."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)
    serialize_without_defaults = omit_when_default("label", "extra")

    label: str = ""
    source: Literal["case", "combination"]
    ref_id: PositiveInt
    divisor: PositiveFloat = 240.0
    extra: float = Field(
        default=0.0, ge=0.0, description="Length added to span / divisor, in metres."
    )


NEW_CONCRETE_CODE: Literal["ACI 318-25"] = "ACI 318-25"
"""The edition of ACI 318 of a new project."""

LEGACY_CONCRETE_CODE = "ACI 318-19"
"""The edition of a saved design that does not name one: it was written before the choice
existed, or while 318-19 was the default and was left out of the file."""

_CONCRETE_USERS = ("footings", "combined_footings", "pile_caps", "base_plates")
"""The designs outside :class:`ConcreteDesign` that follow its edition."""


def name_concrete_edition(design: Any, code: str) -> None:
    """Write ``code`` in a design payload whose concrete does not name its edition.

    A save names the edition in use, so a file without one is known to be older.
    """
    if not isinstance(design, dict):
        return
    concrete = design.get("concrete")
    if isinstance(concrete, dict):
        concrete.setdefault("code", code)
    elif any(design.get(name) for name in _CONCRETE_USERS):
        design["concrete"] = {"code": code}


class ConcreteDesign(BaseModel):
    """ACI 318 settings of Design → Concrete Frame Check (project units)."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    code: Literal["ACI 318-19", "ACI 318-25"] = Field(
        default=NEW_CONCRETE_CODE,
        description=(
            "Edition of ACI 318 for the beams, columns, walls, coupling beams, piles, pile "
            "caps, footings and anchor rods."
        ),
    )

    stirrup_area: PositiveFloat | None = Field(
        default=None, description="Av of one stirrup set; None = two 10 mm legs (157 mm²)."
    )
    stirrup_spacing: PositiveFloat | None = Field(
        default=None, description="Stirrup spacing s; None = 150 mm."
    )
    fyt: PositiveFloat | None = Field(
        default=None, description="Yield stress of the stirrups; None = 420 MPa."
    )
    lam: float = Field(default=1.0, gt=0.0, le=1.0, description="Lightweight factor λ.")
    transverse: Literal["tied", "spiral"] = "tied"
    members: list[RcMemberDetail] = Field(
        default_factory=list,
        description="Reinforcement designed per member (Design → Concrete Reinforcement); "
        "the check reads it instead of the section's bars.",
    )
    frame_system: Literal["ordinary", "special"] = Field(
        default="ordinary",
        description="'special': the special moment frame rules of ACI 318-19 Chapter 18 "
        "are designed and checked too.",
    )
    torsion: Literal["equilibrium", "compatibility"] = Field(
        default="equilibrium",
        description="'compatibility': the members can shed torsion to the rest of the "
        "structure, so Tu drops to φTcr after cracking (ACI 318-19 22.7.3.2).",
    )
    slenderness: Literal["magnified", "neglected"] = Field(
        default="magnified",
        description="'magnified': second-order moments of the columns by moment "
        "magnification (ACI 318-19 6.6.4); 'neglected': the moments of the analysis as they are.",
    )
    sustained_ratio: float = Field(
        default=0.6,
        ge=0.0,
        le=1.0,
        description="βdns: sustained over total factored axial force (6.6.4.4.4; 0.6 by R6.6.4.4.4).",
    )
    walls: list[WallPier] = Field(
        default_factory=list,
        description="Structural walls, special (ACI 318-19 18.10) or ordinary (Chapter 11).",
    )
    coupling_beams: list[CouplingBeam] = Field(
        default_factory=list,
        description="Coupling beams of the walls (ACI 318-19 18.10.7, or 9.9 and 22.5).",
    )
    piles: list[PileDesign] = Field(
        default_factory=list,
        description="Cast-in-place concrete piles (ACI 318-19 18.13.5.7).",
    )
    serialize_without_defaults = omit_when_default(
        "members",
        "frame_system",
        "torsion",
        "slenderness",
        "sustained_ratio",
        "walls",
        "coupling_beams",
        "piles",
    )

    @property
    def latest_edition(self) -> bool:
        """Whether the checks follow ACI 318-25."""
        return self.code == "ACI 318-25"

    def detail_of(self, element_id: int) -> RcBeamDetail | RcColumnDetail | None:
        return next((m for m in self.members if m.element_id == element_id), None)


class DesignSettings(BaseModel):
    """Steel frame check and storey drift check settings of a project."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)
    serialize_without_defaults = omit_when_default(
        "method",
        "fy",
        "fu",
        "ratio_limit",
        "p_delta",
        "seismic_system",
        "ry",
        "load_sets",
        "members",
        "drift_limit",
        "drift_amplification",
        "concrete",
        "stability_method",
        "seismic_system_y",
        "sds",
        "steel_grades",
        "base_plates",
        "shear_tabs",
        "built_up",
        "double_angles",
        "footings",
        "combined_footings",
        "pile_caps",
        "mats",
        "footing_service_sets",
        "footing_strength_sets",
        "auto_select_lists",
        "deflection_preset",
        "deflection_limits",
        "girder_bridge",
        "storey_checks",
        "composite",
        "joists",
        "brbf",
        "ebf",
        "isolation",
        "nsp",
        "damped",
        "slabs",
        "ribbed_slabs",
        "spsw",
        "diaphragms",
        "gamma_m",
        "live_load_reduction",
        "pattern_live_load",
        "steel_joints",
        "bar_stock_length",
    )

    @property
    def concrete_code(self) -> str:
        """The edition of ACI 318 of every concrete check of the project."""
        return (self.concrete or ConcreteDesign()).code

    code: Literal["AISC 360-16", "AISC 360-22", "EN 1993-1-1:2022"] = Field(
        default="AISC 360-22",
        description=(
            "Code of the steel frame check. AISC 360-22 is the edition of new projects; "
            "360-16 keeps the equations of a project checked with it; EN 1993-1-1:2022 (Eurocode 3) checks I shapes and "
            "hollow sections with the partial factors below (core.design.ec3)."
        ),
    )
    gamma_m: tuple[PositiveFloat, PositiveFloat, PositiveFloat] = Field(
        default=(1.0, 1.0, 1.25),
        description="EN 1993-1-1 partial factors gamma_M0, gamma_M1, gamma_M2 (8.1).",
    )
    stability_method: StabilityMethod = Field(
        default="unset",
        description=(
            "AISC 360 design for stability. 'direct' checks every member with K = 1 "
            "and B1 for P-delta, over the direct analysis cases when they exist."
        ),
    )
    steel_grades: dict[str, str] = Field(
        default_factory=dict,
        description=(
            "Shape family → steel grade key (core.design.steel_grades). A family "
            "without one takes fy / fu below."
        ),
    )
    concrete: ConcreteDesign | None = Field(
        default=None, description="ACI 318-19 settings of the concrete frame check."
    )
    bar_stock_length: PositiveFloat | None = Field(
        default=None,
        description=(
            "Length of the commercial reinforcing bars the bar bending schedule cuts and "
            "laps to, project units; None = 12 m (40 ft in a US project)."
        ),
    )
    method: Literal["LRFD", "ASD"] = "LRFD"
    fy: PositiveFloat | None = Field(
        default=None,
        description="Yield stress in project units; None = 50 ksi (345 MPa) in those units.",
    )
    fu: PositiveFloat | None = Field(
        default=None,
        description="Ultimate stress in project units; None = 65 ksi (450 MPa) in those units.",
    )
    ratio_limit: PositiveFloat = Field(
        default=1.0, description="Demand/capacity ratio above which a member fails."
    )
    p_delta: bool = Field(
        default=False,
        description=(
            "Amplify the moments of members in compression by B1 (AISC 360 "
            "Appendix 8, A-8-3) when the analysis captures P-Delta but not member curvature."
        ),
    )
    seismic_system: SeismicSystem = Field(
        default="none",
        description=(
            "Lateral system along X (and Y while seismic_system_y is None). An AISC "
            "341-22 system the check covers adds its Table D1.1 width-to-thickness "
            "and capacity design checks; none leaves the AISC 360 check alone."
        ),
    )
    seismic_system_y: SeismicSystem | None = Field(
        default=None, description="Lateral system along Y; None = the same as X."
    )
    sds: PositiveFloat | None = Field(
        default=None,
        description=(
            "Design short-period spectral acceleration SDS (g) of the overstrength "
            "combinations; None = 1.0."
        ),
    )
    ry: PositiveFloat = Field(
        default=1.1,
        description="Ratio of expected to specified yield stress Ry (AISC 341).",
    )
    load_sets: list[DesignLoadSet] = Field(
        default_factory=list,
        description="Cases and combinations to envelope; empty = every combination, "
        "or every static case when there is none.",
    )
    members: list[SteelMemberDesign] = Field(default_factory=list)
    base_plates: list[BasePlateDesign] = Field(
        default_factory=list,
        description="Base plate and anchor rods of each column base (Design → Steel Connections → Base Plates).",
    )
    shear_tabs: list[ShearTabDesign] = Field(
        default_factory=list,
        description="Shear tab of each simple beam end (Design → Steel Connections → Connections by Joint).",
    )
    steel_joints: list[SteelJoint] = Field(
        default_factory=list,
        description=(
            "Flange plates, gussets and HSS joints (Design → Steel Connections → Flange "
            "Plates, Gussets and HSS Joints)."
        ),
    )
    built_up: list[BuiltUpShape] = Field(
        default_factory=list,
        description=(
            "Welded I-shapes defined from their plates (Design → Built-Up Shapes); a "
            "section or member override naming one is checked with its properties."
        ),
    )
    double_angles: list[DoubleAngle] = Field(
        default_factory=list,
        description=(
            "Pairs of angles back to back (Design → Double Angles); a section or member "
            "override naming one is checked as a double angle (E4, E6, F9)."
        ),
    )

    footings: list[FootingDesign] = Field(
        default_factory=list,
        description="Isolated footing under each support (Design → Footings).",
    )
    combined_footings: list[CombinedFootingDesign] = Field(
        default_factory=list,
        description="Combined footings, each under two or more supports (Design → Footings).",
    )
    mats: list[MatDesign] = Field(
        default_factory=list, description="Mat foundations of shells on area springs (ACI 318)."
    )
    pile_caps: list[PileCapDesign] = Field(
        default_factory=list,
        description="Pile caps, one per support that stands on piles (Design → Pile Caps).",
    )
    footing_service_sets: list[DesignLoadSet] = Field(
        default_factory=list,
        description=(
            "Service (ASD) cases and combinations the soil is checked with; empty = the "
            "combinations named ASD, service or SLS."
        ),
    )
    footing_strength_sets: list[DesignLoadSet] = Field(
        default_factory=list,
        description=(
            "Strength (LRFD) cases and combinations the footing concrete is checked with; "
            "empty = the steel check's load sets without the service ones."
        ),
    )

    auto_select_lists: list[AutoSelectList] = Field(
        default_factory=list,
        description=(
            "Lists of candidate shapes (Design → Auto Select Lists); a member names one in "
            "SteelMemberDesign.auto_select."
        ),
    )

    storey_checks: StoreyCheckSettings | None = Field(
        default=None,
        description=(
            "Per-storey seismic checks (Design → Storey Seismic Checks): spectrum scaling, "
            "irregularities, θ, Ax, ρ; None = the defaults, cases found by name."
        ),
    )

    deflection_preset: str = Field(
        default="", description="Label of the DEFLECTION_PRESETS entry the limits came from."
    )
    deflection_limits: list[DeflectionLimit] = Field(
        default_factory=list,
        description=(
            "Serviceability limits a shape must also meet when the design proposes "
            "sections (Design → Auto Select Sections)."
        ),
    )

    def auto_select_list(self, name: str) -> AutoSelectList | None:
        """The list called ``name`` (case-blind), None when there is none."""
        wanted = name.strip().upper()
        for found in self.auto_select_lists:
            if found.name.strip().upper() == wanted:
                return found
        return None

    def built_up_by_name(self) -> dict[str, BuiltUpShape]:
        """Built-up shapes by upper-case name (names are matched case-blind)."""
        return {shape.name.strip().upper(): shape for shape in self.built_up}

    def double_angles_by_name(self) -> dict[str, DoubleAngle]:
        """Double angles by upper-case name (names are matched case-blind)."""
        return {pair.name.strip().upper(): pair for pair in self.double_angles}

    composite: CompositeSettings | None = Field(
        default=None,
        description="Slabs and composite beams of Design → Composite Beams (AISC 360-22 I).",
    )
    joists: JoistSettings | None = Field(
        default=None,
        description="SJI joist catalog and members of Design → Steel Joists (SJI 100-2020).",
    )

    brbf: BrbfSettings | None = Field(
        default=None,
        description="Buckling-restrained braces of Design → BRB Braces (AISC 341-22 F4).",
    )
    ebf: EbfSettings | None = Field(
        default=None,
        description="Links of eccentrically braced frames of Design → EBF Links (AISC 341-22 F3).",
    )
    nsp: NspSettings | None = Field(
        default=None,
        description="Design → Target Displacement: ASCE 41-23 7.4.3 on a pushover case.",
    )
    slabs: list[SlabDesign] = Field(
        default_factory=list,
        description="Design → Slabs: strips, columns and materials of two-way slabs (ACI 318-19).",
    )
    ribbed_slabs: list[RibbedSlab] = Field(
        default_factory=list,
        description="The ribs of the shell sections made by Define → Ribbed Slab Wizard.",
    )

    isolation: IsolationDesign | None = Field(
        default=None,
        description="Isolation system of Design → Isolation System (ASCE 7-16 17.5).",
    )

    damped: DampedStructure | None = Field(
        default=None,
        description="Structure with dampers of Design → Damped Structure (ASCE 7-16 18.7.2).",
    )
    spsw: SpswSettings | None = Field(
        default=None,
        description="Web plates of special plate shear walls of Design → SPSW Panels (AISC 341-22 F5).",
    )
    diaphragms: DiaphragmSettings | None = Field(
        default=None,
        description="Steel deck floor diaphragms of Design → Deck Diaphragms (ASCE 7 12.10, SDI).",
    )

    live_load_reduction: LiveLoadReduction | None = Field(
        default=None,
        description="Live load reduction of the members' design (Design → Live Load Reduction).",
    )
    pattern_live_load: PatternLiveLoad | None = Field(
        default=None,
        description="The live load arrangements made by Define → Pattern Live Load.",
    )

    girder_bridge: GirderBridgeDesign | None = Field(
        default=None,
        description="The girder bridge Define → Create Girder Bridge made (AASHTO LRFD check).",
    )

    drift_limit: PositiveFloat = Field(
        default=0.020, description="Allowable storey drift ratio (drift / storey height)."
    )
    drift_amplification: PositiveFloat = Field(
        default=1.0,
        description="Factor on the computed drift before the limit, e.g. Cd / Ie (ASCE 7).",
    )

    def omega0(self) -> float | None:
        """Overstrength factor of the seismic systems (the larger of X and Y), None without one."""
        systems = {self.seismic_system, self.seismic_system_y or self.seismic_system}
        values = [SYSTEM_COEFFICIENTS[s][1] for s in systems if s in SYSTEM_COEFFICIENTS]
        return max(values) if values else None

    def member(self, element_id: int) -> SteelMemberDesign:
        """The overrides of ``element_id``, all defaults when it has none."""
        for member in self.members:
            if member.element_id == element_id:
                return member
        return SteelMemberDesign(element_id=element_id)
