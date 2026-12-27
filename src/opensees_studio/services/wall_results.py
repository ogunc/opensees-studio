"""What the wall checks answer: one wall and each of its members. No Qt, no OpenSees."""

from __future__ import annotations

from dataclasses import dataclass, field

from opensees_studio.core.design.aci318 import Check
from opensees_studio.core.design.wall_model import WallSection


@dataclass
class WallMemberResult:
    """The governing demand and strength of one member of a wall."""

    element_id: int
    """Element id of a frame member, key of the segment of a wall of shells."""
    label: str
    spec: WallSection
    """Its concrete and bars, with the length and thickness that were checked."""
    bottom: float
    top: float
    flanges: tuple[tuple[float, float], ...] = ()
    """Width and thickness of each effective overhang of a flange, from the web's face."""
    flexure: float = 0.0
    """Largest Mu / φMn at Pu over its ends and the load sets."""
    shear: float = 0.0
    """Largest Ve / φVn."""
    pu: float = 0.0
    mu: float = 0.0
    phi_mn: float = 0.0
    vu: float = 0.0
    ve: float = 0.0
    phi_vn: float = 0.0
    load_set: str = ""
    rho_l: float = 0.0
    rho_t: float = 0.0
    rho_t_required: float = 0.0
    """What the governing shear needs beyond the concrete's share."""
    boundary: str = ""
    """What the boundary of this member needs (special element, ties or nothing)."""


@dataclass
class WallResult:
    """One wall: its members, the checks of the whole wall, and its governing ratio."""

    name: str
    category: str = "special"
    element_ids: tuple[int, ...] = ()
    status: str = "not designed"
    ratio: float = 0.0
    governing: str = ""
    members: list[WallMemberResult] = field(default_factory=list)
    checks: list[Check] = field(default_factory=list)
    hw: float = 0.0
    lw: float = 0.0
    omega_v: float = 1.0
    omega_dyn: float = 1.0
    delta_u: float = 0.0
    c: float = 0.0
    c_limit: float = 0.0
    special_boundary: bool = False
    boundary_length: float = 0.0
    boundary_height: float = 0.0
    notes: list[str] = field(default_factory=list)


__all__ = ["WallMemberResult", "WallResult"]
