"""The units of an IFC file, and the application's unit system they map to.

The file's ``IfcUnitAssignment`` says what its numbers are in. The reader takes
the length, force, mass, time and temperature units from it and picks the
:class:`~opensees_studio.core.units.UnitSystem` whose length **and** force are
the file's: a file in kN and m becomes SI (m, kN), not SI (m, N). Every system
of the application is coherent in seconds (mass = force s^2 / length), so:

* a file that declares a mass unit and no force unit gets the force of its
  mass, length and time (tonne and metre: kN);
* with neither, forces are in newtons, the documented default, and the import
  summary says so;
* a file without a length unit is in metres, said the same way;
* a combination no system has (metres and kip) keeps the system nearest the
  length unit (millimetres to SI mm-N, metres to SI m-N, feet and inches to the
  US kip systems), and every value is converted by its dimension.

The temperature unit is reported; nothing the import reads is a temperature.

This module imports ``ifcopenshell`` (a GUI dependency) when it runs. No Qt.
"""

from __future__ import annotations

import math
from typing import Any

from opensees_studio.core.units import UnitSystem, metres_per_unit, newtons_per_unit

#: (length exponent, force exponent) of each unit type the reader converts.
DIMENSIONS: dict[str, tuple[int, int]] = {
    "LENGTHUNIT": (1, 0),
    "AREAUNIT": (2, 0),
    "FORCEUNIT": (0, 1),
    "LINEARFORCEUNIT": (-1, 1),
    "PLANARFORCEUNIT": (-2, 1),
    "PRESSUREUNIT": (-2, 1),
    "MODULUSOFELASTICITYUNIT": (-2, 1),
    "TORQUEUNIT": (1, 1),
    "MOMENTOFINERTIAUNIT": (4, 0),
    "LINEARSTIFFNESSUNIT": (-1, 1),
    "ROTATIONALSTIFFNESSUNIT": (1, 1),
}

#: How close a file's unit has to be to a system's to be that unit. ifcopenshell
#: writes a pound as 454 g, so an exact comparison would miss it.
MATCH_TOLERANCE = 1e-3

#: Names of the force units of the application's systems, by newtons.
_FORCE_NAMES = {
    1.0: "newton",
    1000.0: "kilonewton",
    9.80665: "kilogram-force",
    9806.65: "tonne-force",
    0.45359237 * 9.80665: "pound-force",
    4448.2216152605: "kip",
}


def _close(a: float, b: float) -> bool:
    return math.isclose(a, b, rel_tol=MATCH_TOLERANCE)


def _nearest_by_length(metres: float) -> UnitSystem:
    """The system a file gets when no system has both its length and force units."""
    if _close(metres, 0.001):
        return UnitSystem.SI_MM_N
    if _close(metres, 0.3048):
        return UnitSystem.US_FT_KIP
    if _close(metres, 0.0254):
        return UnitSystem.US_IN_KIP
    return UnitSystem.SI_M_N


def system_of(metres: float, newtons: float) -> UnitSystem | None:
    """The unit system with this length and force unit, or ``None``."""
    for system in UnitSystem:
        if _close(metres_per_unit(system), metres) and _close(newtons_per_unit(system), newtons):
            return system
    return None


class IfcUnits:
    """Every value the reader takes from the file goes through here."""

    def __init__(self, f: Any, target: UnitSystem | None) -> None:
        import ifcopenshell.util.unit

        self._util = ifcopenshell.util.unit
        self.f = f
        #: What the file does not declare, and what was taken instead.
        self.assumed: list[str] = []

        length = self._declared("LENGTHUNIT")
        if length is None:
            self.assumed.append("lengths in metres (the file declares no length unit)")
        self.length_si = length or 1.0
        self.length_name = self._name("LENGTHUNIT", "metre")

        time = self._declared("TIMEUNIT")
        self.time_si = time or 1.0
        self.time_name = self._name("TIMEUNIT", "second") if time is not None else ""

        grams = self._declared("MASSUNIT")
        self.mass_si = grams / 1000.0 if grams is not None else None
        self.mass_name = self._name("MASSUNIT", "kilogram") if grams is not None else ""

        temperature = self._unit("THERMODYNAMICTEMPERATUREUNIT")
        self.temperature_name = (
            self._name("THERMODYNAMICTEMPERATUREUNIT", "kelvin") if temperature is not None else ""
        )

        force = self._declared("FORCEUNIT")
        if force is not None:
            self.force_si = force
            self.force_name = self._name("FORCEUNIT", "newton")
        elif self.mass_si is not None:
            derived = self.mass_si * self.length_si / self.time_si**2
            # A mass that is a system's (tonne and metre) is that system's force exactly.
            self.force_si = next((n for n in _FORCE_NAMES if _close(n, derived)), derived)
            name = _FORCE_NAMES.get(self.force_si, f"{self.force_si:.6g} N")
            self.force_name = f"{name} (from the mass unit)"
            self.assumed.append(
                f"forces in {name}, the force of the file's {self.mass_name}, "
                f"{self.length_name} and {self.time_name or 'second'} "
                "(the file declares no force unit)"
            )
        else:
            self.force_si = 1.0
            self.force_name = "newton (not declared)"
            self.assumed.append("forces in newtons (the file declares no force unit)")

        self.matched = system_of(self.length_si, self.force_si)
        self.target = target or self.suggest()
        self.m_per_unit = metres_per_unit(self.target)
        self.n_per_unit = newtons_per_unit(self.target)

    def _unit(self, unit_type: str) -> Any:
        try:
            return self._util.get_project_unit(self.f, unit_type)
        except Exception:
            return None

    def _declared(self, unit_type: str) -> float | None:
        unit = self._unit(unit_type)
        if unit is None:
            return None
        try:
            return float(self._util.get_unit_scale(unit))
        except Exception:
            return None

    def _name(self, unit_type: str, default: str) -> str:
        unit = self._unit(unit_type)
        if unit is None:
            return f"{default} (not declared)"
        try:
            return str(self._util.get_full_unit_name(unit)).lower()
        except Exception:
            return str(getattr(unit, "Name", default)).lower()

    def suggest(self) -> UnitSystem:
        """The system with the file's length and force units, else the nearest by length."""
        return self.matched or _nearest_by_length(self.length_si)

    def notes(self) -> list[str]:
        """What the import log says about the units, beyond the summary."""
        notes: list[str] = []
        if self.matched is None:
            notes.append(
                f"No unit system of the application has lengths in {self.length_name} and "
                f"forces in {self.force_name}: every value was converted to {self.target.value}."
            )
        coherent_kg = self.force_si * self.time_si**2 / self.length_si
        if self.mass_si is not None and not _close(self.mass_si, coherent_kg):
            notes.append(
                f"The file's mass unit ({self.mass_name}) is not the mass of its force and "
                f"length units; the force unit ({self.force_name}) decides the unit system."
            )
        if not _close(self.time_si, 1.0):
            notes.append(
                f"The file's time unit is the {self.time_name}; the application works in "
                "seconds, and nothing the import reads depends on time."
            )
        return notes

    def si(self, unit_type: str) -> float:
        """SI value of one file unit of ``unit_type`` (derived when undeclared).

        A modulus of elasticity without its own unit is read in the file's
        pressure unit when it declares one: that is what exporters mean by "MPa".
        """
        declared = self._declared(unit_type)
        if declared is not None:
            return declared
        if unit_type == "MODULUSOFELASTICITYUNIT":
            pressure = self._declared("PRESSUREUNIT")
            if pressure is not None:
                return pressure
        length, force = DIMENSIONS[unit_type]
        return self.length_si**length * self.force_si**force

    def factor(self, unit_type: str) -> float:
        """File value of ``unit_type`` -> project units.

        A factor within rounding of 1 is exactly 1: a file in kip writes the kip
        as 4448.2216153 N, and a kip-to-kip import must not move the eleventh digit.
        """
        length, force = DIMENSIONS[unit_type]
        value = self.si(unit_type) / (self.m_per_unit**length * self.n_per_unit**force)
        return 1.0 if abs(value - 1.0) < 1e-9 else value

    @property
    def length(self) -> float:
        return self.factor("LENGTHUNIT")

    def from_si(self, value: float, length: int, force: int) -> float:
        """An SI value (m, N) -> project units."""
        return value / (self.m_per_unit**length * self.n_per_unit**force)

    def mass_density_si(self) -> float:
        """kg/m^3 in one file unit of mass density.

        Without a declared density unit the value is taken as kg/m^3 whatever the
        length unit: a file in millimetres writes steel as 7850, not 7.85e-6.
        """
        declared = self._declared("MASSDENSITYUNIT")
        return declared if declared is not None else 1.0
