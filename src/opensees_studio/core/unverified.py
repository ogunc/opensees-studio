"""The calculations no independent calculation has confirmed yet, and where they show it.

The design modules taken in from the fork (``docs/roadmap.md``, "Fork intake") carry the
mark "not yet verified" until somebody checks them against a published example or a hand
calculation of our own. A test the author of a module wrote does not take the mark away.

This is the one list of them. Whatever shows a result asks here:

- a window (``views/unverified_mark.py``) by its class name,
- the report by the headings of its chapters (``services/unverified_marks.py``),
- the calculation memory, the drawing sheets and the captions of the results.

When a module is verified, delete its :class:`Module` here and move its ``sources`` to
:data:`VERIFIED`; the mark is gone everywhere. ``tests/unit/test_unverified.py`` fails on a
design module that is in neither list.

``box`` is the slice of the roadmap that will verify it. ``title`` is a key of
``data/i18n/es_unverified.json`` too. No Qt.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from opensees_studio.core.i18n import resource

NOTICE = "Not yet verified against independent calculations:"
"""The mark's first words; the titles of the modules follow."""

SHORT = "not yet verified"
"""The mark where there is room for a few words: a caption, a sheet."""


def _design(name: str) -> Callable[[Any], bool]:
    """Whether the design settings of a project have anything under ``name``."""
    return lambda project: bool(getattr(getattr(project, "design", None), name, None))


def _always(project: Any) -> bool:
    return True


def _steel_code(code: str) -> Callable[[Any], bool]:
    return lambda project: getattr(getattr(project, "design", None), "code", "") == code


def _any_with(collection: str, *fields: str) -> Callable[[Any], bool]:
    """Whether an item of the design's ``collection`` uses one of its new ``fields``."""
    return lambda project: any(
        getattr(item, name, None)
        for item in getattr(getattr(project, "design", None), collection, None) or ()
        for name in fields
    )


def _floor_bays(project: Any) -> bool:
    composite = getattr(getattr(project, "design", None), "composite", None)
    return bool(getattr(composite, "floor_bays", None))


def _aci_25(project: Any) -> bool:
    return getattr(getattr(project, "design", None), "concrete_code", "") == "ACI 318-25"


def _unequal_angles(project: Any) -> bool:
    """A section or a member's override names an angle with unequal legs."""
    from opensees_studio.core.aisc import get_shape

    names = {
        str(getattr(item, "shape", None) or getattr(item, "name", "") or "")
        for item in (
            *getattr(project, "sections", ()),
            *getattr(getattr(project, "design", None), "members", ()),
        )
    }
    for name in names:
        try:
            shape = get_shape("".join(name.upper().split()).replace(".", "_").replace("/", "_"))
        except (KeyError, ValueError):
            continue
        if shape.family == "L" and abs((shape.d or 0.0) - (shape.bf or 0.0)) > 1e-9:
            return True
    return False


@dataclass(frozen=True)
class Module:
    """One calculation without independent verification."""

    key: str
    box: str
    title: str
    sources: tuple[str, ...] = ()
    """Its files under ``opensees_studio``, without ``.py``; one ending in ``/`` is a package."""
    windows: tuple[str, ...] = ()
    """Classes of the windows that show it."""
    chapters: tuple[str, ...] = ()
    """How the headings of its report chapters start."""
    memory: tuple[str, ...] = ()
    """Its tables of the calculation memory (``services.memory_tables.MEMORY_SECTIONS``)."""
    cases: tuple[str, ...] = ()
    """The analysis case types it runs."""
    used: Callable[[Any], bool] = _always
    """Whether a project uses it: an edition or option of a check that is verified without it."""
    place: str = ""
    """Where it shows the mark when it has no window of its own."""


_STEEL = ("Steel frame check",)

MODULES: tuple[Module, ...] = (
    # ── V1 ──
    Module(
        "concrete_frame", "V1",
        "reinforcement, torsion, slender columns and special frames of concrete members (ACI 318)",
        (
            "core/design/aci318_ch18", "core/design/aci318_slenderness",
            "core/design/aci318_torsion", "core/design/rc_design",
            "core/design/rc_detail_model", "core/design/rc_round", "core/design/rc_shapes",
            "services/concrete_reinforcement", "services/concrete_slenderness",
            "services/concrete_special", "services/rc_detail_sections",
            "services/rc_frame_geometry", "services/report_concrete",
        ),
        ("ConcreteDesignDialog", "ConcreteReinforcementDialog"),
        ("Concrete frame members",),
    ),
    Module(
        "bar_schedule", "V1", "bar bending schedule (ACI 318 25.3)",
        ("core/design/bar_shapes", "services/bar_schedule", "services/bar_schedule_tables"),
        ("BarScheduleDialog",), ("Bar bending schedule",),
    ),
    Module(
        "composite_beams", "V1", "composite beams (AISC 360 Chapter I)",
        (
            "core/design/composite_beam", "core/design/composite_model",
            "services/composite_beams",
        ),
        ("CompositeBeamsDialog",), _STEEL, ("aisc360_composite_beams",),
        used=_design("composite"),
    ),
    Module(
        "floor_vibration", "V1", "floor and stair vibration (AISC Design Guide 11)",
        (
            "core/design/floor_vibration", "core/design/footfall",
            "core/design/vibration_model", "services/floor_vibration",
        ),
        ("FloorVibrationDialog",), (), ("dg11_floor_vibration",),
        used=_floor_bays,
    ),
    Module(
        "storey_checks", "V1", "seismic checks of the storeys and accidental torsion of a spectrum",
        (
            "core/accidental_torsion", "core/design/storey_checks_model", "core/storey_checks",
            "services/report_storey_checks", "services/storey_checks",
        ),
        ("StoreyChecksDialog", "StoreyChecksView"), ("Seismic storey checks",),
    ),
    Module(
        "wind_loads", "V1", "wind as storey forces and on roof and cladding (RNC-07, ASCE 7)",
        ("core/cladding_wind", "core/storey_wind", "core/surface_wind"),
        ("SurfaceWindDialog", "WindLoadsDialog"),
    ),
    Module(
        "footing_additions", "V1",
        "pedestals, top bars and tied sliding of footings (ACI 318)",
        windows=("FootingsDialog",), chapters=("Footings",),
        used=_any_with("footings", "depth", "top_bar_diameter", "tied", "support_at_base"),
    ),
    Module(
        "several_diaphragms", "V1", "seismic loads on a floor with several diaphragms",
        windows=("SeismicLoadsDialog",),
    ),
    # ── V2 ──
    Module(
        "brbf", "V2", "buckling-restrained braced frames (AISC 341 F4)",
        ("core/design/brbf", "core/design/brbf_model", "services/brbf_capacity",
         "services/brbf_check"),
        ("BrbBracesDialog",),
        ("Steel frame check", "Capacity design of braced frames"), ("aisc341_brbf_braces",),
        used=_design("brbf"),
    ),
    Module(
        "ebf", "V2", "eccentrically braced frames (AISC 341 F3)",
        ("core/design/ebf", "core/design/ebf_model", "services/ebf_capacity",
         "services/ebf_check"),
        ("EbfLinksDialog",),
        ("Steel frame check", "Capacity design of braced frames"), ("aisc341_ebf_links",),
        used=_design("ebf"),
    ),
    Module(
        "concrete_walls", "V2", "concrete walls and coupling beams (ACI 318 Chapters 11 and 18)",
        (
            "core/design/aci318_25_walls", "core/design/aci318_coupling",
            "core/design/aci318_ordinary_walls", "core/design/aci318_walls",
            "core/design/wall_model", "core/design/wall_shape", "core/wall_segments",
            "services/concrete_walls", "services/coupling_beams", "services/flange_shear",
            "services/ordinary_walls", "services/report_walls", "services/wall_forces",
            "services/wall_members", "services/wall_results",
        ),
        ("ConcreteWallsDialog", "CouplingBeamsTab", "WallLabelsDialog"),
        ("Structural walls",),
    ),
    Module(
        "concrete_piles", "V2", "concrete piles (ACI 318 18.13)",
        ("core/design/aci318_piles", "services/concrete_piles"), ("ConcretePilesDialog",),
    ),
    Module(
        "pile_caps", "V2", "pile caps (ACI 318)",
        ("core/design/pile_cap", "core/design/pile_cap_model", "services/pile_caps",
         "services/report_pile_caps"),
        ("PileCapsDialog",), ("Pile caps",),
    ),
    Module("buckling", "V2", "linear buckling", ("services/buckling",), ("BucklingCaseForm",),
           cases=("Buckling",)),
    Module("energy", "V2", "energy balance of a time history", ("services/energy",),
           place="the line under the energy plot"),
    Module(
        "ida", "V2", "incremental dynamic analysis and record suites (ASCE 7 Chapter 16)",
        ("services/ida", "services/record_suite"), ("GroundMotionsDialog", "IdaCaseForm", "RecordSuiteDialog"),
        cases=("IDA",),
    ),
    Module(
        "isolation", "V2", "isolation systems (ASCE 7 Chapter 17)",
        ("core/design/asce7_isolation", "core/design/isolation_from_model",
         "core/design/isolation_model"),
        ("IsolationSystemDialog",),
    ),
    # ── V3 ──
    Module(
        "asce41", "V3", "target displacement and hinge limits (ASCE 41, AISC 342, ACI 369.1)",
        (
            "core/design/aci369", "core/design/aisc342", "core/design/nsp_model", "core/nsp",
            "services/concrete_hinges", "services/nsp_check", "services/steel_hinges",
        ),
        ("TargetDisplacementDialog",), ("Target displacement",),
    ),
    Module(
        "moment_connections", "V3", "end plate and WUF-W moment connections (AISC 358)",
        ("core/design/end_plate", "core/design/moment_connections", "core/design/wuf_w",
         "services/moment_connection_check"),
        ("MomentConnectionsDialog",), ("Moment connections",),
    ),
    Module(
        "steel_joints", "V3", "flange plates, gussets and HSS joints (AISC 360 Chapters J and K)",
        (
            "core/design/flange_plates", "core/design/gusset_plate", "core/design/hss_joints",
            "core/design/joint_parts", "core/design/steel_joint_model",
            "services/steel_joints_check", "services/steel_joints_defaults",
            "services/steel_joints_text",
        ),
        ("SteelJointsDialog",), ("Flange plates, gussets and HSS joints",), ("steel_joints",),
        used=_design("steel_joints"),
    ),
    Module("area_mesh", "V3", "automatic mesh of shells before a run", ("core/area_mesh",),
           ("AreaMeshDialog",)),
    Module(
        "joists", "V3", "steel joists (SJI 100)",
        ("core/design/joist_model", "core/design/sji_joist", "services/joist_catalog",
         "services/joist_check"),
        ("SteelJoistsDialog",), _STEEL, ("sji_joists",), used=_design("joists"),
    ),
    Module(
        "slabs", "V3", "two-way and ribbed slabs (ACI 318)",
        (
            "core/design/ribbed_strength", "core/design/slab", "core/design/slab_model",
            "core/design/slab_openings", "core/design/two_way_shear", "core/design/wood_armer",
            "core/plan_mesh", "core/ribbed_slab", "core/slab_outline",
            "services/report_slabs", "services/slab_design", "services/slab_layout",
            "services/slab_opening_checks", "services/slab_sections", "services/slab_strips",
        ),
        ("RibbedSlabDialog", "SlabOutlineDialog", "SlabsDialog"), ("Slabs",),
    ),
    Module(
        "mats", "V3", "mat foundations (ACI 318)",
        ("core/design/mat_foundation", "core/design/mat_model", "services/mat_design",
         "services/mat_strips", "services/report_mats"),
        ("MatsDialog",), ("Mat foundations",),
    ),
    Module(
        "spsw", "V3", "steel plate shear walls (AISC 341 F5)",
        ("core/design/spsw", "core/design/spsw_model", "services/spsw_check"),
        ("SpswPanelsDialog",), (), ("aisc341_spsw_panels",), used=_design("spsw"),
    ),
    Module(
        "tms402", "V3", "reinforced masonry walls (TMS 402)",
        ("core/masonry/tms402", "core/masonry/tms402_check", "core/masonry/tms402_model",
         "core/masonry/tms402_report"),
        ("ReinforcedWallsDialog",),
    ),
    Module(
        "deck_diaphragms", "V3", "deck diaphragms (ASCE 7 12.10, AISI S310)",
        ("core/design/deck_diaphragm", "core/design/diaphragm_model",
         "services/diaphragm_check"),
        ("DeckDiaphragmsDialog",), (), ("deck_diaphragms",), used=_design("diaphragms"),
    ),
    Module("solids", "V3", "soil blocks of brick and triangle elements", ("core/soil_block",),
           place="the options of the soil block in File → New Model"),
    Module(
        "live_loads", "V3", "live load reduction and pattern live load",
        (
            "core/design/live_load_model", "core/design/live_load_reduction",
            "core/pattern_live_load", "core/tributary_areas", "services/live_load_reduction",
            "services/report_live_load",
        ),
        ("LiveLoadReductionDialog", "PatternLiveLoadDialog"), ("Live load reduction",),
        ("live_load_reduction",), used=_design("live_load_reduction"),
    ),
    Module("crane_loads", "V3", "crane loads on a runway", ("core/crane_loads",),
           ("CraneLoadsDialog",)),
    Module(
        "eurocode_3", "V3", "steel members after EN 1993-1-1:2022", ("core/design/ec3",),
        ("SteelDesignDialog",), _STEEL, used=_steel_code("EN 1993-1-1:2022"),
    ),
    # ── V4 ──
    Module(
        "etabs_import", "V4", "ETABS text import",
        ("services/etabs_floors", "services/etabs_joints", "services/etabs_labels",
         "services/etabs_pdelta", "services/etabs_text"),
        place="the message after the import",
    ),
    Module(
        "aisc_360_22", "V4", "the AISC 360-22 edition",
        windows=("AutoSelectDialog", "SteelDesignDialog"),
        chapters=_STEEL, used=_steel_code("AISC 360-22"),
    ),
    Module(
        "aci_318_25", "V4", "the ACI 318-25 edition",
        windows=("BasePlatesDialog", "ConcreteDesignDialog", "FootingsDialog"),
        chapters=("Concrete frame members", "Footings", "Structural walls", "Pile caps"),
        used=_aci_25,
    ),
    Module(
        "steel_member_additions", "V4",
        "torsion of hollow sections, constrained-axis buckling and second-order screening of steel members",
        ("core/design/aisc360_torsion", "core/design/second_order"),
        ("SteelDesignDialog",), _STEEL,
    ),
    Module(
        "seismic_frame_additions", "V4",
        "plastic hinge and capacity demands of special moment and braced frames (AISC 341 E3, F2)",
        ("services/scbf_capacity", "services/smf_hinges", "services/smf_joints"),
        ("SteelDesignDialog",),
        ("Strong-column/weak-beam and panel zone", "Capacity design of braced frames"),
        ("aisc341_joints", "scbf_capacity_design"),
        used=lambda project: bool(
            {
                getattr(getattr(project, "design", None), "seismic_system", ""),
                getattr(getattr(project, "design", None), "seismic_system_y", ""),
            }
            & {"SMF", "IMF", "SCBF", "OCBF"}
        ),
    ),
    Module(
        "chapter_j_welds", "V4", "welds at an angle and at the end of an HSS (AISC 360 J2.4)",
        windows=("ChapterJDialog",), chapters=("Connection checks (AISC 360 Chapter J)",),
        memory=("aisc360_chapter_j",),
        used=lambda project: any(
            check.weld_angle or check.weld_hss_end
            for check in getattr(project, "chapter_j_checks", ())
        ),
    ),
    Module(
        "dam_spectrum", "V4", "direct analysis of combinations with a response spectrum",
        ("core/design/direct_spectrum",), ("DirectAnalysisDialog",),
    ),
    Module(
        "dampers", "V4", "structures with dampers (ASCE 7 Chapter 18)",
        ("core/design/asce7_damper_devices", "core/design/asce7_dampers",
         "core/design/damper_model"),
        ("DampedStructureDialog",),
    ),
    # ── V5 to V12 ──
    Module(
        "double_angles", "V5", "double angles (AISC 360 E4, E6, F9)",
        ("core/design/double_angle", "core/design/double_angle_model"),
        ("DoubleAnglesDialog",), _STEEL, used=_design("double_angles"),
    ),
    Module(
        "unequal_angles", "V6", "single angles with unequal legs (AISC 360 E5, F10)",
        ("core/design/unequal_angle",), ("SteelDesignDialog",), _STEEL, used=_unequal_angles,
    ),
    Module(
        "signs", "V6", "signs and wind on open structures (RNC-07, ASCE 7 Chapter 29)",
        ("core/signs/", "core/wind_open", "core/wind_open_asce"), ("SignWizard",),
    ),
    Module("stairs", "V6", "stairs", ("core/stairs/",), ("StairWizard",)),
    Module(
        "towers", "V7", "telecom towers, monopoles and guyed masts (TIA-222)",
        ("core/design/tia222", "core/lattice_tower", "core/towers/__init__",
         "core/towers/check", "core/towers/guyed", "core/towers/monopole", "core/towers/plan",
         "core/towers/seismic_plan", "core/towers/tia_ice", "core/towers/tia_seismic",
         "core/towers/tia_wind", "services/tower_check"),
        ("GuyedWizard", "MonopoleWizard", "TowerCheckDialog", "TowerWizard"),
    ),
    Module(
        "steel_tanks", "V8", "steel water tanks (AWWA D100)",
        ("core/tanks/__init__", "core/tanks/awwa_d100", "core/tanks/check",
         "core/tanks/elevated", "core/tanks/ground", "services/tank_check"),
        ("ElevatedTankWizard", "GroundTankDialog", "TankCheckDialog"),
    ),
    Module(
        "concrete_tanks", "V9", "concrete tanks (ACI 350, ACI 350.3)",
        (
            "core/design/aci350", "core/tanks/aci350_3", "core/tanks/aci350_3_circular",
            "core/tanks/circular", "core/tanks/concrete", "core/tanks/concrete_seismic",
            "services/concrete_tank_design",
        ),
        ("ConcreteTankDesignDialog", "ConcreteTankWizard"),
    ),
    Module(
        "tank_beams_soil", "V10", "soil support, partitions and roof beams of concrete tanks",
        ("core/design/aci350_beam", "core/tanks/partial_partitions", "core/tanks/roof_beams",
         "services/tank_beam_design", "services/tank_soil"),
        ("ConcreteTankDesignDialog", "ConcreteTankWizard", "TankBeamTab"),
    ),
    Module(
        "bridges", "V11", "bridges (AASHTO LRFD)",
        (
            "core/bridges/", "core/design/aashto6", "core/design/aashto_girder",
            "core/design/girder_bridge_model", "services/bridge_check",
            "services/bridge_live_load", "services/girder_bridge_check",
            "services/influence_run",
        ),
        ("BridgeCheckDialog", "BridgeLiveLoadDialog", "FootbridgeWizard",
         "GirderBridgeCheckDialog", "GirderBridgeWizard", "InfluenceLineDialog",
         "TrussBridgeWizard"),
    ),
    Module(
        "transmission", "V11", "transmission towers (ASCE 10) and conductor loads",
        ("core/design/asce10", "core/towers/mop74", "core/towers/transmission"),
        ("ConductorLoadsDialog", "TowerCheckDialog", "TransmissionTowerWizard"),
    ),
    Module("drawings", "V12", "structural drawings", ("core/drawings/", "services/drawings/"),
           ("DrawingsExportDialog",)),
    Module("u_frames", "V12", "U-frames of pedestrian bridges", ("services/u_frames",),
           ("UFramesDialog",)),
    Module("sag_tension", "V12", "sag and tension of wires", ("core/towers/sag_tension",),
           ("SagTensionDialog",)),
)  # fmt: skip

VERIFIED: tuple[str, ...] = (
    "core/design/aci318", "core/design/aisc341", "core/design/aisc360",
    "core/design/aisc360_shapes", "core/design/aisi_buckling", "core/design/aisi_s100",
    "core/design/base_plate", "core/design/bolt_groups", "core/design/brace_connections",
    "core/design/built_up", "core/design/chapter_j", "core/design/combined_footing",
    "core/design/connections", "core/design/direct_analysis", "core/design/footing",
    "core/design/fsm", "core/design/gussets", "core/design/joints", "core/design/members",
    "core/design/rbs_web", "core/design/scbf_joints", "core/design/shear_tab",
    "core/design/stability", "core/design/station_ratios", "core/masonry/codes/",
    "core/masonry/joint_reinforcement", "core/masonry/simplified", "core/masonry/walls",
    "core/seismic_codes/", "services/base_plates", "services/chapter_j_check",
    "services/concrete_design", "services/deflection_check", "services/footings",
    "services/joint_connections", "services/steel_design", "services/steel_drift",
    "core/asce7", "core/auto_select", "core/building", "core/code_combinations",
    "core/combinations", "core/equivalent_lateral", "core/nscm", "core/response_spectrum",
    "core/rnc07", "core/scaling", "core/snow", "core/steel_deck", "core/target_spectrum",
    "core/tbdy_site", "core/warehouse", "core/warehouse_direct", "core/warehouse_seismic",
    "core/wind", "services/influence", "services/steel_demands", "services/steel_stations",
)  # fmt: skip
"""The design modules this repository had, and checked, before the fork's came in."""


def modules_of_window(names: Iterable[str]) -> tuple[Module, ...]:
    """The marked modules a window shows; ``names`` are its class and its bases."""
    classes = set(names)
    return tuple(m for m in MODULES if classes.intersection(m.windows))


def modules_of_chapter(heading: str, project: Any) -> tuple[Module, ...]:
    """The marked modules behind the report chapter ``heading``, as ``project`` uses them."""
    return tuple(
        m for m in MODULES if heading.startswith(m.chapters or ("\0",)) and m.used(project)
    )


def modules_of_case(case_type: str) -> tuple[Module, ...]:
    """The marked modules that run a case of ``case_type``."""
    return tuple(m for m in MODULES if case_type in m.cases)


def modules_of_memory(project: Any) -> tuple[Module, ...]:
    """The marked modules behind the calculation memory of ``project``: the tables it can
    hold and the member sheets, which are the steel frame check's."""
    return tuple(m for m in MODULES if (m.memory or m.chapters[:1] == _STEEL) and m.used(project))


def is_marked(key: str) -> bool:
    """Whether the module ``key`` still carries the mark."""
    return any(m.key == key for m in MODULES)


def title_in(module: Module, language: str = "en") -> str:
    """The module's title in ``language``."""
    if language != "es":
        return module.title
    return str(resource("es_unverified").get(module.title, module.title))


def notice(modules: Iterable[Module], language: str = "en") -> str:
    """The mark in one sentence; empty without modules."""
    titles = [title_in(m, language) for m in modules]
    if not titles:
        return ""
    first = NOTICE if language != "es" else str(resource("es_unverified")[NOTICE])
    return f"{first} {'; '.join(titles)}."


__all__ = [
    "MODULES",
    "NOTICE",
    "SHORT",
    "VERIFIED",
    "Module",
    "is_marked",
    "modules_of_case",
    "modules_of_chapter",
    "modules_of_memory",
    "modules_of_window",
    "notice",
    "title_in",
]
