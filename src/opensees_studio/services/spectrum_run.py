"""One response spectrum case: modes, spectra, accidental torsion and directions.

The runner owns the model and the solver; this module owns the sequence of a
response spectrum case. One eigen solve (never a second one, see the eigen
determinism rule) serves every direction of the case. For each direction the
modal responses are combined with the case's rule, then the absolute static
response to the floors' accidental torques is added, and last the peaks of the
directions are joined. So a case in two directions is exactly the directional
combination of the two cases in one direction.

This module calls OpenSees through the runner: it runs in the analysis child,
never in the GUI.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

import numpy as np

from opensees_studio.core.accidental_torsion import (
    OFF_FLOOR_SHARE,
    accidental_torques,
    mass_off_floors,
    spectrum_floors,
)
from opensees_studio.core.analysis import ResponseSpectrumCase, SpectrumDirection
from opensees_studio.core.loads import ResponseSpectrum
from opensees_studio.core.modal import align_degenerate_modes, normalize_mode_sign
from opensees_studio.core.modal_combination import (
    DEFAULT_MODAL_DAMPING,
    closely_spaced_pairs,
    combine_directions,
)
from opensees_studio.core.plane import dof_indices
from opensees_studio.core.preloads import modal_case_of, preload_history
from opensees_studio.services.results import (
    ModalResults,
    ResponseSpectrumResults,
    SpectrumDirectionResult,
)
from opensees_studio.services.spectrum import (
    combine_modal_field,
    combine_modal_response,
    mass_participation,
    modal_equivalent_loads,
)
from opensees_studio.services.spectrum_preload import preloaded_modal_responses
from opensees_studio.services.wall_forces import modal_wall_forces

if TYPE_CHECKING:
    from opensees_studio.services.opensees_runner import OpenSeesRunner

Field = dict[int, np.ndarray]
Solve = Callable[[dict[int, Field]], dict[str, dict[int, Field]]]

FORCE_FIELDS = ("node_reaction", "element_forces", "element_stresses", "wall_forces")
TORSION_KEY = 0
"""The accidental torques' load among the modes' (numbered from 1) in a static solve."""


@dataclass
class _Direction:
    """One direction's peaks (positive) before the directions are joined."""

    result: SpectrumDirectionResult
    disp: Field
    fields: dict[str, Field]


def _spectrum_of(runner: OpenSeesRunner, item: SpectrumDirection) -> ResponseSpectrum:
    spectrum = next((s for s in runner.project.spectra if s.id == item.spectrum_id), None)
    if spectrum is None:
        raise ValueError(
            f"ResponseSpectrum case references spectrum_id="
            f"{item.spectrum_id}, but no such ResponseSpectrum exists.",
        )
    if item.scale_factor != 1.0:
        spectrum = spectrum.model_copy(
            update={"accelerations": [a * item.scale_factor for a in spectrum.accelerations]}
        )
    return spectrum


def _cqc_damping(
    case: ResponseSpectrumCase, spectrum: ResponseSpectrum, warnings: list[str]
) -> float | None:
    """The damping of the CQC correlation; ``None`` for SRSS."""
    if case.combination != "CQC":
        return None
    damping = case.damping_ratio if case.damping_ratio is not None else spectrum.damping_ratio
    if damping <= 0.0:
        warnings.append(
            f"CQC needs a positive modal damping ratio; the case leaves it to the "
            f"spectrum and spectrum '{spectrum.name}' has {spectrum.damping_ratio:g}. "
            f"Using {DEFAULT_MODAL_DAMPING:g}."
        )
        damping = DEFAULT_MODAL_DAMPING
    return damping


def _add_absolute(peaks: Field, static: Field) -> Field:
    out = dict(peaks)
    for key, value in static.items():
        extra = np.abs(np.asarray(value, dtype=float))
        out[key] = peaks[key] + extra[: peaks[key].size] if key in peaks else extra
    return out


def _run_direction(
    runner: OpenSeesRunner,
    case: ResponseSpectrumCase,
    item: SpectrumDirection,
    modal: ModalResults,
    solve: Solve,
    warnings: list[str],
) -> _Direction:
    project = runner.project
    spectrum = _spectrum_of(runner, item)
    # A repeated eigenvalue has no unique basis; turn each such group so one
    # mode carries its participation in this direction, which makes SRSS,
    # CQC and the per-mode table independent of the basis LAPACK returned.
    modal = replace(
        modal,
        mode_shapes={
            mode: normalize_mode_sign(shape)
            for mode, shape in align_degenerate_modes(
                modal.eigenvalues,
                modal.mode_shapes,
                runner._node_mass_by_dof(),
                item.direction,
            ).items()
        },
    )
    damping = _cqc_damping(case, spectrum, warnings)
    modes = mass_participation(project, modal, item.direction)
    disp, modes = combine_modal_response(
        modes, spectrum, modal, item.direction, method=case.combination, damping=damping
    )
    # Reactions and element forces: the static response to each mode's
    # equivalent load, combined across modes with the rule of the case.
    loads = modal_equivalent_loads(project, modal, modes)
    rule_damping = damping if damping is not None else spectrum.damping_ratio

    def combine(by_mode: dict[int, Field]) -> Field:
        return combine_modal_field(modes, by_mode, method=case.combination, damping=rule_damping)

    per_mode = solve(loads)
    fields = {name: combine(per_mode[name]) for name in FORCE_FIELDS}
    result = SpectrumDirectionResult(item.direction, modes, damping_ratio=damping)

    if case.accidental_eccentricity > 0.0:
        floors = spectrum_floors(project, item.direction)
        if not floors:
            warnings.append(
                f"No accidental torsion along DOF {item.direction}: it needs a 3D model, a "
                "horizontal direction and floors with mass."
            )
        else:
            off = mass_off_floors(project, item.direction, floors)
            if off > OFF_FLOOR_SHARE:
                warnings.append(
                    f"{off:.0%} of the mass along DOF {item.direction} is off the storey levels "
                    "and has no accidental torsion: check Define → Storeys."
                )
            axis = item.direction - 1
            floor_forces = combine(
                {
                    mode: {
                        k: np.array([sum(float(load[n][axis]) for n in floor.nodes if n in load)])
                        for k, floor in enumerate(floors)
                    }
                    for mode, load in loads.items()
                }
            )
            torque_loads, result.torques = accidental_torques(
                project,
                item.direction,
                floors,
                [
                    float(floor_forces[k][0]) if k in floor_forces else 0.0
                    for k in range(len(floors))
                ],
                case.accidental_eccentricity,
            )
            if torque_loads:
                slots = list(dof_indices(project.ndm, project.ndf))
                static = solve({TORSION_KEY: {n: v[slots] for n, v in torque_loads.items()}})
                fields = {
                    name: _add_absolute(fields[name], static[name].get(TORSION_KEY, {}))
                    for name in FORCE_FIELDS
                }
                result.torsion_disp = {
                    nid: np.asarray(u, dtype=float)[:3].copy()
                    for nid, u in static["node_disp"][TORSION_KEY].items()
                }
                disp = _add_absolute(disp, result.torsion_disp)
    return _Direction(result, disp, fields)


def _join(case: ResponseSpectrumCase, fields: list[Field]) -> Field:
    if len(fields) == 1:
        return fields[0]
    return {
        key: combine_directions(
            [f[key] for f in fields if key in f],
            case.directional_combination,
            case.orthogonal_factor,
        )
        for key in sorted({k for f in fields for k in f})
    }


def run_response_spectrum(
    runner: OpenSeesRunner, case: ResponseSpectrumCase, handler: object
) -> ResponseSpectrumResults:
    """Run ``case`` on the model ``runner`` has built.

    ``handler`` is the constraint handler of the static solves.
    """
    project = runner.project
    modal_case = modal_case_of(project.analyses, case)
    if modal_case is None:
        raise ValueError(
            f"ResponseSpectrum case references modal_case_id="
            f"{case.modal_case_id}, but no such ModalCase exists.",
        )
    items = case.all_directions()
    for item in items:
        _spectrum_of(runner, item)  # a missing spectrum is said before the eigen solve

    # The modal case's preloads stay on the structure, as in the modal case
    # itself: the modes, and the static response to each mode's load, are
    # those of the structure under them (its P-Delta stiffness).
    preloaded = bool(preload_history(project.analyses, modal_case))
    runner._run_preload_sequence(modal_case)
    modal = runner._run_modal(modal_case)

    def solve(loads: dict[int, Field]) -> dict[str, dict[int, Field]]:
        if preloaded:
            solved = preloaded_modal_responses(runner, loads, handler)
        else:
            solved = runner._modal_static_responses(loads)
        solved["wall_forces"] = modal_wall_forces(project, solved["element_forces"])
        return solved

    warnings: list[str] = []
    negative = [k for k, lam in enumerate(modal.eigenvalues, start=1) if lam < 0.0]
    if negative:
        warnings.append(
            f"Mode(s) {', '.join(map(str, negative))} have a negative eigenvalue: the model "
            "is unstable or buckled there, and their periods and spectral response are not "
            "physical. Run Analyze → Check Model Stability."
        )
    done = [_run_direction(runner, case, item, modal, solve, warnings) for item in items]
    first = done[0].result

    if case.combination == "SRSS":
        modes = first.modes
        pairs = closely_spaced_pairs(
            [m.angular_frequency for m in modes], ratio=case.closely_spaced_ratio
        )
        if pairs:
            listed = ", ".join(
                f"modes {modes[i].mode_number} and {modes[j].mode_number} (ratio {r:.3f})"
                for i, j, r in pairs
            )
            warnings.append(
                f"SRSS with closely spaced modes (frequency ratio at or above "
                f"{case.closely_spaced_ratio:g}): {listed}. SRSS ignores their correlation; "
                f"use CQC."
            )

    peak = {name: _join(case, [d.fields[name] for d in done]) for name in FORCE_FIELDS}
    plain = len(done) == 1 and not first.torques
    return ResponseSpectrumResults(
        case_id=case.id,
        case_name=case.name,
        direction=case.direction,
        combination=case.combination,
        combined_disp=_join(case, [d.disp for d in done]),
        node_reaction=peak["node_reaction"],
        element_forces=peak["element_forces"],
        element_stresses=peak["element_stresses"],
        wall_forces=peak["wall_forces"],
        modes=first.modes,
        solver=modal.solver,
        damping_ratio=first.damping_ratio,
        warnings=list(dict.fromkeys(warnings)),
        directions=[] if plain else [d.result for d in done],
        directional_combination=case.directional_combination,
        orthogonal_factor=case.orthogonal_factor,
    )
