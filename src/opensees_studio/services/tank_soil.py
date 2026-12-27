"""The ground under a slab on springs: bearing pressure and uplift per combination.

For every combination with results, over the shells that rest on vertical area
springs (``AreaSpring`` along Z, the soil below, as Define → Create Concrete
Tank puts under its bottom slab):

* the pressure at each joint of such a shell, ``ks (-uz)`` (Winkler: the
  spring's stiffness per area times the settlement), the largest of the
  combination's (for a ± bound, of its downward one);
* the shells that lift off: the mean ``uz`` of their joints upwards (for a ±
  bound, of its upward one), and their area. With linear springs the soil
  holds them down in tension, which it cannot: the results there are not
  real, and the slab needs weight, a toe, or compression-only springs.

A service combination (a plain sum whose factors are all 1) is compared with
the allowable bearing pressure ``qa`` when one is given. Everything in SI:
kPa and m². No Qt.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from opensees_studio.core import Project
from opensees_studio.core.units import UnitSystem, force_scale, length_scale
from opensees_studio.services.combination import MissingCaseResultsError, combine_results


@dataclass(frozen=True)
class SoilRow:
    """One combination: the largest pressure and the slab that lifts off."""

    combination: str
    service: bool
    max_pressure: float
    """kPa, at ``element_id``'s joint."""
    element_id: int
    lifted_area: float
    """m² of the shells whose joints move up on average."""
    slab_area: float
    """m² of every shell on vertical springs."""

    @property
    def lifted_fraction(self) -> float:
        return self.lifted_area / self.slab_area if self.slab_area > 0.0 else 0.0


@dataclass
class SoilReport:
    rows: list[SoilRow] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    allowable: float | None = None
    """qa, kPa."""

    def exceeds(self, row: SoilRow) -> bool:
        """A service combination above ``qa``."""
        return (
            self.allowable is not None
            and row.service
            and row.max_pressure > self.allowable * (1.0 + 1e-9)
        )


def _area(points: list[np.ndarray]) -> float:
    x1, x2, x3, x4 = points
    return 0.5 * float(np.linalg.norm(np.cross(x3 - x1, x4 - x2)))


def soil_pressures(
    project: Project, case_results: Mapping[int, Any], allowable: float | None = None
) -> SoilReport:
    """Bearing pressure and uplift under the slab of every combination with results."""
    report = SoilReport(allowable=allowable if allowable and allowable > 0.0 else None)
    units = project.meta.units
    to_m = length_scale(units, UnitSystem.SI_M_N)
    to_n = force_scale(units, UnitSystem.SI_M_N)
    coords = {n.id: np.asarray(n.coords, dtype=float) * to_m for n in project.nodes}
    elements = {e.id: e for e in project.elements}
    beds: dict[int, float] = {}
    for spring in project.area_springs:
        shell = elements.get(spring.element_id)
        if spring.direction != "Z" or spring.side != "negative" or shell is None:
            continue
        # kN/m³ (the stiffness is force per length per area).
        beds[shell.id] = beds.get(shell.id, 0.0) + spring.stiffness * to_n / to_m**3 / 1000.0
    if not beds:
        return report
    nodes_of = {e: tuple(elements[e].nodes) for e in beds}
    areas = {e: _area([coords[n] for n in nodes]) for e, nodes in nodes_of.items()}
    slab = sum(areas.values())
    for combo in project.combinations:
        if combo.combination_type == "Envelope":
            continue
        try:
            combined = combine_results(project, combo.id, case_results)
        except MissingCaseResultsError:
            continue
        except ValueError as exc:
            report.notes.append(f"Combination '{combo.name}' skipped: {exc}")
            continue
        service = combo.combination_type == "LinearAdd" and all(
            abs(t.factor - 1.0) < 1e-12 for t in combo.terms
        )
        down = combined.min if not combined.single_valued else combined.max
        up = combined.max

        def uz(results: Any, node: int) -> float:
            disp = results.node_disp.get(node)
            return 0.0 if disp is None else float(np.asarray(disp)[-1][2]) * to_m

        best, where = 0.0, next(iter(beds))
        lifted = 0.0
        for e, ks in beds.items():
            for n in nodes_of[e]:
                p = ks * -uz(down, n)
                if p > best:
                    best, where = p, e
            if np.mean([uz(up, n) for n in nodes_of[e]]) > 0.0:
                lifted += areas[e]
        report.rows.append(SoilRow(combo.name, service, best, where, lifted, slab))
    exceeding = [r.combination for r in report.rows if report.exceeds(r)]
    if exceeding:
        report.notes.append(
            "Bearing pressure above qa in service combination(s): " + ", ".join(exceeding) + "."
        )
    lifting = [r.combination for r in report.rows if r.lifted_area > 0.0]
    if lifting:
        report.notes.append(
            "The slab lifts off the ground (springs in tension) in: "
            + ", ".join(lifting)
            + ". Linear springs hold it down there, which soil cannot."
        )
    return report


__all__ = ["SoilReport", "SoilRow", "soil_pressures"]
