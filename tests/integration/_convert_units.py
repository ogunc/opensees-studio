"""A model written in another unit system: the same structure, every number converted.

The application changes the display units, never the model's own, so a check that takes a
length for inches is only found by giving it the same structure in another system. Every
number field has its dimension here; one without a dimension stops the conversion, so a
new field cannot be left behind unnoticed.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from pydantic import BaseModel

from opensees_studio.core import Project, UnitSystem
from opensees_studio.core.units import force_scale, length_scale, mass_scale

#: Exponents of length, force and mass.
Dimension = tuple[int, int, int]
ONE: Dimension = (0, 0, 0)
L, L2, L3, L4 = (1, 0, 0), (2, 0, 0), (3, 0, 0), (4, 0, 0)
F, M, SIGMA = (0, 1, 0), (1, 1, 0), (-2, 1, 0)
F_L, F_L3 = (-1, 1, 0), (-3, 1, 0)
MASS, RHO = (0, 0, 1), (-3, 0, 1)

#: Field name -> dimension, whatever the class; ``Class.field`` wins over it.
DIMENSIONS: dict[str, Dimension] = {
    # shapes, sections and bars
    **dict.fromkeys(
        [
            "b",
            "d",
            "t",
            "bf",
            "tf",
            "tw",
            "od",
            "r",
            "lip",
            "h",
            "length",
            "thickness",
            "height",
            "width",
            "cover",
            "distance",
            "bar_x_diameter",
            "bar_x_spacing",
            "bar_y_diameter",
            "bar_y_spacing",
            "top_bar_diameter",
            "top_bar_spacing",
            "column_x",
            "column_y",
            "depth",
            "length_x",
            "width_y",
            "pedestal_height",
            "soil_cover",
            "bracing",
            "de",
            "haunch",
            "overhang",
            "rebar_bottom",
            "rebar_bottom_depth",
            "rebar_top",
            "rebar_top_depth",
            "slab",
            "spacing",
            "spans",
            "ordinate",
            "elevation",
            "clear_length",
            "diagonal_offset",
            "tie_spacing",
            "horizontal_spacing",
            "web_spacing",
            "stirrup_spacing",
            "y_i",
            "y_j",
            "z_i",
            "z_j",
            "y_start",
            "y_end",
            "z_start",
            "z_end",
            "length_ltb",
            "length_major",
            "length_minor",
            "length_torsion",
            "bracing_offset",
            "coords",
            "b_width",
            "edge_distance",
            "embedment",
            "n_length",
            "rod_diameter",
            "rod_offset",
            "rod_spacing",
            "tp",
            "construction_unbraced",
            "edge_left",
            "edge_right",
            "spacing_left",
            "spacing_right",
            "stud_diameter",
            "stud_height",
            "hr",
            "pitch",
            "tc",
            "wr",
            "group_depth",
            "group_width",
            "collector",
            "deck_span",
            "span",
            "bay",
            "bp",
            "db",
            "g",
            "pb",
            "pfi",
            "pfo",
            "tcp",
            "ts",
            "weld_leg",
            "bolt_diameter",
            "bolt_spacing",
            "bottom_thickness",
            "bottom_width",
            "edge",
            "first_bolt",
            "gage",
            "setback",
            "top_thickness",
            "top_width",
            "web_edge_horizontal",
            "web_edge_vertical",
            "web_spacing",
            "web_thickness",
            "web_weld_leg",
            "beam_spacing",
            "beam_span",
            "floor_length",
            "floor_width",
            "girder_span",
            "seat_height",
            "joist_depth",
            "joist_yc",
            "free_length",
            "lw",
            "beam_length",
            "beam_weld_leg",
            "brace_weld_leg",
            "brace_weld_length",
            "buckling_length",
            "clip",
            "column_length",
            "column_weld_leg",
            "side_edge",
            "eccentricity",
            "plan_long",
            "plan_short",
            "dy",
            "c_x",
            "c_y",
            "bar_bottom",
            "bar_top",
            "cover_bottom",
            "cover_top",
            "bar_clearance",
            "pile_size",
            "piles",
            "side_cover",
            "steel_x",
            "steel_y",
            "diameter",
            "pitch_below",
            "reinforced_length",
            "plate_thickness",
            "plate_height",
            "web_plate_height",
            "web_plate_thickness",
            "web_bolt_diameter",
            "edge_horizontal",
            "edge_vertical",
            "weld_to_bolts",
            "bar_diameter",
            "start",
            "end",
            "width_left",
            "width_right",
            "delta_u",
            "bar_stock_length",
            "settlement_limit",
        ],
        L,
    ),
    **dict.fromkeys(
        ["A", "As2", "As3", "area", "bar_area", "stirrup_area", "asc", "net_area", "joist_area"], L2
    ),
    **dict.fromkeys(["Iy", "Iz", "J", "joist_i_chords"], L4),
    # stresses
    **dict.fromkeys(
        [
            "E",
            "G",
            "Fy",
            "Fu",
            "fc",
            "fy",
            "fyt",
            "fu",
            "E0",
            "fpc",
            "fpcu",
            "plate_fy",
            "plate_fu",
            "ft",
            "Ets",
            "initStress",
            "bearing_allowable",
            "rebar_fy",
            "fysc",
            "fysc_max",
            "stud_fu",
            "fexx",
            "fup",
            "fyp",
            "fys",
            "weld_fexx",
            "web_bolt_fnv",
            "web_weld_fexx",
            "es",
            "allowable_pressure",
            "live",
            "superimposed",
            "construction_live",
        ],
        SIGMA,
    ),
    **dict.fromkeys(
        ["unit_weight", "concrete_weight", "soil_weight", "wc", "stiffness", "groundwater_weight"],
        F_L3,
    ),
    **dict.fromkeys(["wx", "wy", "wz"], F_L),
    **dict.fromkeys(
        [
            "allowable_compression",
            "allowable_tension",
            "allowable_lateral",
            "weight",
            "weight_above",
            "qd",
        ],
        F,
    ),
    "k2": F_L,
    "GJ": (2, 1, 0),
    "rho": RHO,
    # numbers without a dimension: factors, ratios, strains, angles, periods, g
    **dict.fromkeys(
        [
            "lip_angle",
            "factor",
            "epsU",
            "epsc0",
            "lambda_",
            "lam",
            "sustained_ratio",
            "drift_amplification",
            "drift_limit",
            "gamma_m",
            "ratio_limit",
            "ry",
            "local_axis_angle",
            "nu",
            "friction",
            "fs_overturning",
            "fs_sliding",
            "rigid_factor",
            "as2",
            "as3",
            "i22",
            "i33",
            "mass",
            "torsion",
            "modular_ratio",
            "values",
            "stiffness_factor",
            "self_weight",
            "damping_ratio",
            "periods",
            "closely_spaced_ratio",
            "orthogonal_factor",
            "scale_factor",
            "load_factor_increment",
            "pattern_factors",
            "R0",
            "cR1",
            "cR2",
            "k_major",
            "k_minor",
            "shear_lag",
            "a0",
            "reduction",
            "a2_ratio",
            "beta",
            "keff",
            "omega",
            "tested_strain",
            "yield_ratio",
            "cd",
            "ie",
            "min_drift",
            "live_limit",
            "alpha",
            "damper_alpha",
            "shape",
            "beta_i",
            "beta_v1",
            "beta_vr",
            "elf_period",
            "importance",
            "mu_d",
            "mu_m",
            "omega0",
            "period",
            "r_factor",
            "sd1",
            "sds",
            "sm1",
            "sms",
            "tl",
            "edge_per_span",
            "sidelaps_per_span",
            "beam_factor",
            "damping",
            "girder_factor",
            "period_fixed",
            "pt",
            "lambda_k2_max",
            "lambda_k2_min",
            "lambda_qd_max",
            "lambda_qd_min",
            "red",
            "total",
            "notional_ratio",
            "cb",
            "eccentricity_ratio",
            "q",
            "cap_factor",
        ],
        ONE,
    ),
    "ForceBeamColumn.tolerance": M,  # an energy
    "StaticCase.tolerance": L,  # a displacement increment
    # a class whose field of that name means something else
    "Steel02.b": ONE,
    "FrameModifiers.area": ONE,
    "FrameModifiers.weight": ONE,
    "IsolationDesign.r": ONE,
    "DampedStructure.r": ONE,
    "InfluenceLineCase.load": ONE,  # a unit load, in the unit of the model
    "JoistCatalogEntry.depth": ONE,  # the catalogue is in inches, feet and plf
    "JoistCatalogEntry.weight": ONE,
    "JoistCatalogEntry.spans": ONE,
    "FloorLoad.value": SIGMA,
    "SurfaceLoad.value": SIGMA,
    "ResponseSpectrum.accelerations": L,
    "SpswPanel.alpha": ONE,
    "RbsConnection.a": L,
    "RbsConnection.c": L,
}


def converted(project: Project, units: UnitSystem) -> Project:
    """``project`` with every number in ``units``.

    Raises:
        KeyError: a number field without a dimension in :data:`DIMENSIONS`.
    """
    source = project.meta.units
    length, force = length_scale(source, units), force_scale(source, units)
    mass = mass_scale(source, units)

    def scale(d: Dimension) -> float:
        return float(length ** d[0] * force ** d[1] * mass ** d[2])

    def dimension(cls: str, field: str) -> Dimension:
        found = DIMENSIONS.get(f"{cls}.{field}", DIMENSIONS.get(field))
        if found is None:
            raise KeyError(f"{cls}.{field} has no dimension in _convert_units.DIMENSIONS")
        return found

    def number(value: Any, factor: Callable[[], float]) -> Any:
        if isinstance(value, bool) or not isinstance(value, float) or value == 0.0:
            return value
        return value * factor()

    def convert(value: Any, cls: str, field: str) -> Any:
        if isinstance(value, BaseModel):
            return model(value)
        if isinstance(value, list | tuple):
            return type(value)([convert(item, cls, field) for item in value])
        if isinstance(value, dict):
            return {key: convert(item, cls, field) for key, item in value.items()}
        return number(value, lambda: scale(dimension(cls, field)))

    springs = {
        material
        for element in project.elements
        if element.type == "ZeroLength" and max(element.dofs) <= 3
        for material in element.material_ids
    }

    def model(value: BaseModel) -> BaseModel:
        cls = type(value).__name__
        if cls in ("ViewSettings", "ProjectMeta", "TargetSpectrum"):
            return value
        new = {}
        for name in type(value).model_fields:
            old = getattr(value, name)
            if cls == "Node" and name == "mass" and old is not None:
                by = [scale(MASS)] * 3 + [scale((2, 0, 1))] * 3
                new[name] = tuple(m * k for m, k in zip(old, by, strict=False))
            elif cls == "NodalLoad" and name == "forces":
                by = [scale(F)] * 3 + [scale(M)] * 3
                new[name] = tuple(f * k for f, k in zip(old, by, strict=False))
            elif cls == "ElasticUniaxial" and name == "E" and getattr(value, "id", 0) in springs:
                new[name] = old * scale(F_L)  # the stiffness of a zero-length spring
            else:
                new[name] = convert(old, cls, name)
        return type(value).model_construct(**new)

    data = {name: convert(getattr(project, name), "Project", name) for name in Project.model_fields}
    data["meta"] = project.meta.model_copy(update={"units": units})
    return Project.model_validate(Project.model_construct(**data).model_dump())
