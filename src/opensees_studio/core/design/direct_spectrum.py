"""The Direct Analysis Method for a combination with a response spectrum.

A spectrum is a peak of linear modes, so it cannot be one second-order analysis
under the whole factored load as the other combinations are. It is linearised
about the combination's gravity load instead, as a program with a P-Delta
preset does:

* the gravity part (every term but the spectrum, with its notional loads) is a
  second-order static case, P-Delta and stiffness x0.8, as any other;
* a modal case starts from it (``preload_case_ids``) with the same stiffness
  factor, so its modes are those of the reduced structure under that load;
* each spectrum of the combination runs again on that modal case: its forces are
  the earthquake's on the tangent stiffness under the gravity load;
* a combination adds the gravity case and the spectra with their factors.

Combinations that share their gravity part (``1.2D + L ± Ex`` and ``± Ey``)
share its cases. The member check takes the combination as its load set. No Qt,
no OpenSees.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from opensees_studio.core.analysis import (
    DirectAnalysisTag,
    ModalCase,
    ResponseSpectrumCase,
    StaticCase,
)
from opensees_studio.core.combinations import CombinationTerm, LoadCombination


@dataclass
class SpectrumCases:
    """The cases and combinations of the spectrum combinations, and their ids."""

    next_case_id: int
    next_combination_id: int
    cases: list[Any] = field(default_factory=list)
    combinations: list[LoadCombination] = field(default_factory=list)
    _gravity: dict[tuple[Any, ...], tuple[int, int]] = field(default_factory=dict)
    _spectra: dict[tuple[int, int], int] = field(default_factory=dict)

    def _case_id(self) -> int:
        self.next_case_id += 1
        return self.next_case_id - 1

    def add(
        self,
        name: str,
        gravity: dict[str, Any],
        spectra: list[tuple[ResponseSpectrumCase, float]],
        modal_of: dict[int, ModalCase],
        tag: DirectAnalysisTag,
    ) -> LoadCombination:
        """The combination ``name``: ``gravity`` (StaticCase fields) plus ``spectra``."""
        part = tag.model_copy(update={"spectrum": True})
        key = (
            tuple(gravity["pattern_ids"]),
            tuple(gravity["pattern_factors"]),
            gravity["notional_ratio"],
            gravity["notional_direction"],
        )
        if key not in self._gravity:
            static_id = self._case_id()
            self.cases.append(
                StaticCase(
                    id=static_id, name=f"DAM {name} gravity", direct_analysis=part, **gravity
                )
            )
            first = modal_of[spectra[0][0].modal_case_id]
            modal_id = self._case_id()
            self.cases.append(
                ModalCase(
                    id=modal_id,
                    name=f"DAM {name} modal",
                    n_modes=first.n_modes,
                    solver=first.solver,
                    stiffness_factor=gravity["stiffness_factor"],
                    preload_case_ids=[static_id],
                    direct_analysis=part,
                )
            )
            self._gravity[key] = (static_id, modal_id)
        static_id, modal_id = self._gravity[key]
        terms = [CombinationTerm(ref_id=static_id, factor=1.0)]
        for spectrum, factor in spectra:
            if (modal_id, spectrum.id) not in self._spectra:
                spectrum_id = self._case_id()
                self.cases.append(
                    spectrum.model_copy(
                        update={
                            "id": spectrum_id,
                            "name": f"DAM {spectrum.name or spectrum.id} on {name}",
                            "modal_case_id": modal_id,
                            "direct_analysis": part,
                        }
                    )
                )
                self._spectra[(modal_id, spectrum.id)] = spectrum_id
            terms.append(
                CombinationTerm(ref_id=self._spectra[(modal_id, spectrum.id)], factor=factor)
            )
        combination = LoadCombination(
            id=self.next_combination_id, name=f"DAM {name}", terms=terms, direct_analysis=tag
        )
        self.next_combination_id += 1
        self.combinations.append(combination)
        return combination


def spectrum_direction(spectrum: ResponseSpectrumCase) -> str:
    """The notional loads' direction for a spectrum: along it, ``+X`` when vertical."""
    return "+Y" if spectrum.direction == 2 else "+X"
