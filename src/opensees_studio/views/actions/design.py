"""Design menu commands: every one needs a project and nothing else."""

from __future__ import annotations

from opensees_studio.views.actions.spec import ActionSpec, Needs


def _design(name: str, text: str, method: str | None = None) -> ActionSpec:
    return ActionSpec(f"design.{name}", text, f"design.{method or name}", needs=Needs.PROJECT)


DESIGN_ACTIONS: tuple[ActionSpec, ...] = (
    # Basis and stability.
    _design("design_basis", "Design &Basis (AISC)…"),
    _design("direct_analysis", "Direct &Analysis Method…"),
    _design("notional_loads", "Generate &Notional Loads (DAM)…"),
    _design("live_load_reduction", "Live Load Reduct&ion…"),
    # Members.
    _design("member_classification", "&Member Classification…"),
    _design("built_up", "B&uilt-Up Shapes…"),
    _design("double_angles", "D&ouble Angles…"),
    _design("composite_beams", "Co&mposite Beams (AISC 360-22 I)…"),
    _design("floor_vibration", "Floor &Vibration (AISC DG11)…"),
    _design("steel_joists", "Steel &Joists (SJI)…"),
    _design("brb_braces", "B&RB Braces (AISC 341-22 F4)…"),
    _design("ebf_links", "&EBF Links (AISC 341-22 F3)…"),
    _design("spsw_panels", "S&PSW Panels (AISC 341-22 F5)…"),
    _design("deck_diaphragms", "Deck &Diaphragms (ASCE 7 12.10, SDI)…"),
    # Steel frame.
    _design("steel_check", "&Steel Frame Check (AISC 360)…"),
    _design("steel_ratios", "Display Steel &Ratios on Model"),
    _design("auto_select", "Auto Select Sec&tions…"),
    _design("drift_check", "Storey &Drift Check…"),
    _design("storey_checks", "Storey &Seismic Checks…"),
    _design("record_suite", "Record S&uite (ASCE 7-16 Ch. 16)…"),
    _design("isolation_system", "&Isolation System (ASCE 7-16 Ch. 17)…"),
    _design("target_displacement", "Target Displacement (ASCE &41-23)…"),
    _design("damped_structure", "Dam&ped Structure (ASCE 7-16 Ch. 18)…"),
    _design("tower_check", "&Tower Members…"),
    _design("tank_check", "Tan&k Members (AWWA D100-21)…"),
    _design("ground_tank", "&Ground Tank (AWWA D100-21)…"),
    _design("bridge_live_load", "Bridge &Live Load (AASHTO LRFD)…"),
    _design("bridge_check", "Brid&ge Members (AASHTO LRFD)…"),
    _design("girder_check", "G&irder Bridge (AASHTO LRFD)…"),
    _design("u_frames", "&U-Frames (Pedestrian Bridges)…"),
    # Connections.
    _design("joint_connections", "Connections by &Joint…"),
    _design("base_plates", "Base &Plates (Column Bases)…"),
    _design("connections", "&Connections (AISC 358-22)…"),
    _design("moment_connections", "&Moment Connections (End Plate, WUF-W)…"),
    _design("steel_joints", "&Flange Plates, Gussets and HSS Joints (AISC 360)…"),
    _design("gussets", "&Gussets (AISC 341-22)…"),
    _design("column_splices", "&Column Splices (AISC 341-22)…"),
    _design("chapter_j", "Connection Checks (AISC 360 &J)…"),
    # Calculators.
    _design("base_plate", "&Base Plate && Anchors (DG1, ACI 318)…"),
    _design("bolted", "Bolted Connection (&Prying, Bolt Group)…", "bolted_connection"),
    # Concrete and foundations.
    _design("concrete_check", "Co&ncrete Frame Check (ACI 318)…"),
    _design("concrete_design", "Concrete &Reinforcement Design (ACI 318)…"),
    _design("bar_schedule", "Bar Ben&ding Schedule…"),
    _design("concrete_walls", "Concrete &Walls (ACI 318)…"),
    _design("concrete_piles", "Concrete &Piles (ACI 318 18.13.5)…"),
    _design("slabs", "S&labs (ACI 318-19)…"),
    _design("concrete_tank", "Concrete &Tank Reinforcement (ACI 350-20)…"),
    _design("footings", "&Footings (ACI 318, Soil)…"),
    _design("pile_caps", "Pile &Caps (ACI 318)…"),
    _design("mats", "&Mat Foundations (ACI 318)…"),
    _design("footing_pressures", "Footing &Pressure Plan…"),
)

#: The steel member and structure checks, in the order of the Design menu.
STEEL_MENU = tuple(
    f"design.{name}"
    for name in (
        "steel_check",
        "steel_ratios",
        "auto_select",
        "drift_check",
        "storey_checks",
        "record_suite",
        "isolation_system",
        "target_displacement",
        "damped_structure",
        "composite_beams",
        "floor_vibration",
        "steel_joists",
        "brb_braces",
        "ebf_links",
        "spsw_panels",
        "deck_diaphragms",
        "tower_check",
        "tank_check",
        "ground_tank",
        "bridge_live_load",
        "bridge_check",
        "girder_check",
        "u_frames",
    )
)

#: The concrete and foundation commands, in the order of the Design menu.
CONCRETE_MENU = tuple(
    f"design.{name}"
    for name in (
        "concrete_check",
        "concrete_design",
        "bar_schedule",
        "concrete_walls",
        "concrete_piles",
        "slabs",
        "concrete_tank",
        "footings",
        "pile_caps",
        "mats",
        "footing_pressures",
    )
)
