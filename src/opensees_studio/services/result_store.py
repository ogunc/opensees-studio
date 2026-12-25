"""On-disk transport for analysis results.

The analysis CLI (``python -m opensees_studio.run``) runs in a child
process and cannot hand result objects back to the GUI directly, so every
result kind is written to the output directory and rebuilt from it:

- ``StaticResults``, ``PushoverResults``, ``ModalResults`` and
  ``ResponseSpectrumResults`` go to ``case_<id>.results.h5`` (float64
  datasets, so the round trip is exact) plus scalar metadata in the
  manifest entry.
- ``TransientResults`` already keeps its history in ``case_<id>.h5``
  written by the runner; the manifest entry only records the scalars.

``manifest.json`` lists one entry per case with the result type, the
files, the completed steps, the early-stop flag and warnings.

Qt-free: safe to import from the CLI and from tests without a display.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np

from opensees_studio.core.accidental_torsion import FloorTorque
from opensees_studio.services.results import (
    BucklingResults,
    IdaResults,
    InfluenceLineResults,
    ModalResults,
    PushoverResults,
    ResponseSpectrumResults,
    SpectrumDirectionResult,
    StaticResults,
    TransientResults,
)
from opensees_studio.services.spectrum import ModeContribution

MANIFEST_NAME = "manifest.json"
MANIFEST_SCHEMA = 1
#: The warning a transient that stopped early gets in its manifest entry.
EARLY_STOP = "Transient run stopped early: "

AnyResults = (
    StaticResults
    | PushoverResults
    | ModalResults
    | ResponseSpectrumResults
    | TransientResults
    | InfluenceLineResults
    | BucklingResults
    | IdaResults
)


def results_file_name(case_id: int) -> str:
    """Name of the array file of a non-transient case."""
    return f"case_{case_id}.results.h5"


# ─────────────────────── helpers ───────────────────────
def _write_int_dict(group: Any, name: str, data: dict[int, np.ndarray]) -> None:
    sub = group.create_group(name)
    for key, arr in data.items():
        sub.create_dataset(str(key), data=np.asarray(arr, dtype=float))


def _read_int_dict(group: Any, name: str) -> dict[int, np.ndarray]:
    if name not in group:
        return {}
    sub = group[name]
    return {int(k): sub[k][()] for k in sorted(sub.keys(), key=int)}


def _read_modes(scalars: list[dict[str, Any]], group: Any) -> list[ModeContribution]:
    return [
        ModeContribution(**values, modal_peak_disp=_read_int_dict(group, str(i)))
        for i, values in enumerate(scalars)
    ]


def _mode_scalars(mode: ModeContribution) -> dict[str, Any]:
    scalars = asdict(mode)
    scalars.pop("modal_peak_disp", None)
    return {k: (float(v) if isinstance(v, float | np.floating) else v) for k, v in scalars.items()}


# ─────────────────────── write ───────────────────────
def write_results(results: AnyResults, out_dir: str | Path) -> dict[str, Any]:
    """Write ``results`` under ``out_dir`` and return its manifest entry.

    The entry carries everything ``load_results`` needs; file paths are
    relative to ``out_dir``.
    """
    import h5py

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    entry: dict[str, Any] = {
        "case_id": results.case_id,
        "case_name": results.case_name,
        "result_type": type(results).__name__,
        "files": [],
        "completed_steps": None,
        "early_stop": False,
        "warnings": [],
    }

    if isinstance(results, TransientResults):
        h5 = Path(results.h5_path)
        try:
            rel = h5.relative_to(out)
        except ValueError:
            rel = h5.resolve()
        entry["files"] = [rel.as_posix()]
        entry["completed_steps"] = results.n_steps
        entry["early_stop"] = results.early_stop
        entry["dt"] = results.dt
        entry["n_steps_requested"] = results.n_steps_requested
        entry["warnings"] = list(results.warnings)
        if results.early_stop:
            entry["warnings"].append(f"{EARLY_STOP}{results.steps_summary()}.")
        return entry

    name = results_file_name(results.case_id)
    entry["files"] = [name]
    with h5py.File(out / name, "w") as f:
        if isinstance(results, StaticResults):
            entry["completed_steps"] = results.n_steps
            entry["warnings"] = list(getattr(results, "warnings", []))
            _write_int_dict(f, "node_disp", results.node_disp)
            _write_int_dict(f, "node_reaction", results.node_reaction)
            _write_int_dict(f, "element_forces", results.element_forces)
            # Shell section resultants; absent in a file written before the
            # field existed, which `_read_int_dict` reads back as empty.
            _write_int_dict(f, "element_stresses", results.element_stresses)
            if results.storey_shear:
                _write_int_dict(f, "storey_shear", results.storey_shear)
            if results.section_cut_forces:
                _write_int_dict(f, "section_cut_forces", results.section_cut_forces)
        elif isinstance(results, InfluenceLineResults):
            entry["completed_steps"] = results.n_steps
            entry["load"] = results.load
            entry["direction"] = results.direction
            f.create_dataset("distances", data=np.asarray(results.distances, dtype=float))
            f.create_dataset("element_ids", data=np.asarray(results.element_ids, dtype=np.int64))
            f.create_dataset("fractions", data=np.asarray(results.fractions, dtype=float))
            _write_int_dict(f, "node_disp", results.node_disp)
            _write_int_dict(f, "node_reaction", results.node_reaction)
            _write_int_dict(f, "element_forces", results.element_forces)
        elif isinstance(results, PushoverResults):
            entry["completed_steps"] = results.n_steps
            entry["warnings"] = list(results.warnings)
            entry["control_node"] = results.control_node
            entry["control_dof"] = results.control_dof
            f.create_dataset("control_disp", data=np.asarray(results.control_disp, dtype=float))
            f.create_dataset("base_shear", data=np.asarray(results.base_shear, dtype=float))
            if results.load_factor is not None:
                f.create_dataset("load_factor", data=np.asarray(results.load_factor, dtype=float))
            _write_int_dict(f, "node_disp", results.node_disp)
            _write_int_dict(f, "element_forces", results.element_forces)
            _write_int_dict(f, "element_stresses", results.element_stresses)
        elif isinstance(results, ModalResults):
            entry["completed_steps"] = len(results.eigenvalues)
            entry["solver"] = results.solver
            entry["n_free_dof"] = int(results.n_free_dof)
            f.create_dataset("eigenvalues", data=np.asarray(results.eigenvalues, dtype=float))
            shapes = f.create_group("mode_shapes")
            for mode, vectors in results.mode_shapes.items():
                _write_int_dict(shapes, str(mode), vectors)
        elif isinstance(results, BucklingResults):
            entry["completed_steps"] = len(results.load_factors)
            entry["solver"] = results.solver
            entry["n_equations"] = int(results.n_equations)
            entry["warnings"] = list(results.warnings)
            f.create_dataset("load_factors", data=np.asarray(results.load_factors, dtype=float))
            ids = sorted(results.axial_forces)
            f.create_dataset("axial_element_ids", data=np.asarray(ids, dtype=np.int64))
            f.create_dataset(
                "axial_forces", data=np.asarray([results.axial_forces[i] for i in ids], dtype=float)
            )
            shapes = f.create_group("mode_shapes")
            for mode, vectors in results.mode_shapes.items():
                _write_int_dict(shapes, str(mode), vectors)
        elif isinstance(results, IdaResults):
            entry["completed_steps"] = len(results.im)
            entry["transient_case_id"] = int(results.transient_case_id)
            entry["im_label"] = results.im_label
            entry["collapse_drift"] = float(results.collapse_drift)
            entry["warnings"] = list(results.warnings)
            for name in ("scale_factors", "im", "edp"):
                f.create_dataset(name, data=np.asarray(getattr(results, name), dtype=float))
            f.create_dataset("collapsed", data=np.asarray(results.collapsed, dtype=np.int8))
        elif isinstance(results, ResponseSpectrumResults):
            entry["completed_steps"] = len(results.modes)
            entry["direction"] = results.direction
            entry["combination"] = results.combination
            entry["solver"] = results.solver
            entry["damping_ratio"] = results.damping_ratio
            entry["warnings"] = list(results.warnings)
            entry["modes"] = [_mode_scalars(m) for m in results.modes]
            _write_int_dict(f, "combined_disp", results.combined_disp)
            _write_int_dict(f, "node_reaction", results.node_reaction)
            _write_int_dict(f, "element_forces", results.element_forces)
            _write_int_dict(f, "element_stresses", results.element_stresses)
            if results.wall_forces:
                _write_int_dict(f, "wall_forces", results.wall_forces)
            modes = f.create_group("modes")
            for i, mode in enumerate(results.modes):
                _write_int_dict(modes, str(i), mode.modal_peak_disp)
            if results.directions:
                entry["directional_combination"] = results.directional_combination
                entry["orthogonal_factor"] = results.orthogonal_factor
                entry["directions"] = [
                    {
                        "direction": part.direction,
                        "damping_ratio": part.damping_ratio,
                        "modes": [_mode_scalars(m) for m in part.modes] if k else [],
                        "torques": [asdict(t) for t in part.torques],
                    }
                    for k, part in enumerate(results.directions)
                ]
                groups = f.create_group("directions")
                for k, part in enumerate(results.directions):
                    group = groups.create_group(str(k))
                    _write_int_dict(group, "torsion_disp", part.torsion_disp)
                    for i, mode in enumerate(part.modes if k else []):
                        _write_int_dict(group, str(i), mode.modal_peak_disp)
        else:  # pragma: no cover - guarded by the AnyResults union
            raise TypeError(f"Unsupported result type: {type(results).__name__}")
    return entry


def write_manifest(out_dir: str | Path, entries: list[dict[str, Any]], project: str) -> Path:
    """Write ``manifest.json`` under ``out_dir``."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    manifest = {"schema": MANIFEST_SCHEMA, "project": project, "cases": entries}
    target = out / MANIFEST_NAME
    target.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return target


# ─────────────────────── read ───────────────────────
def load_manifest(out_dir: str | Path) -> dict[str, Any]:
    """Read ``manifest.json`` from ``out_dir``."""
    return json.loads((Path(out_dir) / MANIFEST_NAME).read_text(encoding="utf-8"))


def _fallback_warnings(entry: dict[str, Any]) -> list[str]:
    """A transient's own warnings: the early stop is added from its step counts."""
    return [str(w) for w in entry.get("warnings", []) if not str(w).startswith(EARLY_STOP)]


def load_results(entry: dict[str, Any], out_dir: str | Path) -> AnyResults:
    """Rebuild the result object described by a manifest ``entry``."""
    import h5py

    out = Path(out_dir)
    kind = entry["result_type"]
    case_id = int(entry["case_id"])
    case_name = str(entry["case_name"])
    path = out / entry["files"][0]

    if kind == "TransientResults":
        return TransientResults(
            case_id=case_id,
            case_name=case_name,
            h5_path=path,
            n_steps=int(entry["completed_steps"]),
            dt=float(entry["dt"]),
            n_steps_requested=int(entry["n_steps_requested"]),
            warnings=_fallback_warnings(entry),
        )

    with h5py.File(path, "r") as f:
        if kind == "StaticResults":
            return StaticResults(
                case_id=case_id,
                case_name=case_name,
                n_steps=int(entry["completed_steps"]),
                node_disp=_read_int_dict(f, "node_disp"),
                node_reaction=_read_int_dict(f, "node_reaction"),
                element_forces=_read_int_dict(f, "element_forces"),
                element_stresses=_read_int_dict(f, "element_stresses"),
                storey_shear=_read_int_dict(f, "storey_shear"),
                section_cut_forces=_read_int_dict(f, "section_cut_forces"),
                warnings=[str(w) for w in entry.get("warnings", [])],
            )
        if kind == "InfluenceLineResults":
            return InfluenceLineResults(
                case_id=case_id,
                case_name=case_name,
                distances=np.asarray(f["distances"][:], dtype=float),
                element_ids=np.asarray(f["element_ids"][:], dtype=int),
                fractions=np.asarray(f["fractions"][:], dtype=float),
                load=float(entry.get("load", -1.0)),
                direction=str(entry.get("direction", "Z")),
                node_disp=_read_int_dict(f, "node_disp"),
                node_reaction=_read_int_dict(f, "node_reaction"),
                element_forces=_read_int_dict(f, "element_forces"),
            )
        if kind == "PushoverResults":
            return PushoverResults(
                case_id=case_id,
                case_name=case_name,
                n_steps=int(entry["completed_steps"]),
                control_node=int(entry["control_node"]),
                control_dof=int(entry["control_dof"]),
                control_disp=f["control_disp"][()],
                base_shear=f["base_shear"][()],
                node_disp=_read_int_dict(f, "node_disp"),
                element_forces=_read_int_dict(f, "element_forces"),
                element_stresses=_read_int_dict(f, "element_stresses"),
                # Written since 0.0.84; an older file opens without it.
                load_factor=f["load_factor"][()] if "load_factor" in f else None,
                warnings=[str(w) for w in entry.get("warnings", [])],
            )
        if kind == "ModalResults":
            shapes = f["mode_shapes"]
            return ModalResults(
                case_id=case_id,
                case_name=case_name,
                eigenvalues=f["eigenvalues"][()],
                mode_shapes={
                    int(m): _read_int_dict(shapes, m) for m in sorted(shapes.keys(), key=int)
                },
                solver=str(entry.get("solver", "")),
                n_free_dof=int(entry.get("n_free_dof", 0)),
            )
        if kind == "BucklingResults":
            shapes = f["mode_shapes"]
            ids = np.asarray(f["axial_element_ids"][()], dtype=int)
            forces = np.asarray(f["axial_forces"][()], dtype=float)
            return BucklingResults(
                case_id=case_id,
                case_name=case_name,
                load_factors=np.asarray(f["load_factors"][()], dtype=float),
                mode_shapes={
                    int(m): _read_int_dict(shapes, m) for m in sorted(shapes.keys(), key=int)
                },
                axial_forces={int(i): float(v) for i, v in zip(ids, forces, strict=True)},
                solver=str(entry.get("solver", "")),
                n_equations=int(entry.get("n_equations", 0)),
                warnings=[str(w) for w in entry.get("warnings", [])],
            )
        if kind == "IdaResults":
            return IdaResults(
                case_id=case_id,
                case_name=case_name,
                transient_case_id=int(entry.get("transient_case_id", 0)),
                im_label=str(entry.get("im_label", "")),
                scale_factors=np.asarray(f["scale_factors"][()], dtype=float),
                im=np.asarray(f["im"][()], dtype=float),
                edp=np.asarray(f["edp"][()], dtype=float),
                collapsed=np.asarray(f["collapsed"][()], dtype=bool),
                collapse_drift=float(entry.get("collapse_drift", 0.0)),
                warnings=[str(w) for w in entry.get("warnings", [])],
            )
        if kind == "ResponseSpectrumResults":
            modes = _read_modes(entry["modes"], f["modes"])
            directions = [
                SpectrumDirectionResult(
                    direction=int(part["direction"]),
                    # The first direction's modes are the result's own.
                    modes=modes if k == 0 else _read_modes(part["modes"], f["directions"][str(k)]),
                    torsion_disp=_read_int_dict(f["directions"][str(k)], "torsion_disp"),
                    torques=[FloorTorque(**t) for t in part["torques"]],
                    damping_ratio=part["damping_ratio"],
                )
                for k, part in enumerate(entry.get("directions", []))
            ]
            return ResponseSpectrumResults(
                case_id=case_id,
                case_name=case_name,
                direction=int(entry["direction"]),
                combination=str(entry["combination"]),
                combined_disp=_read_int_dict(f, "combined_disp"),
                node_reaction=_read_int_dict(f, "node_reaction"),
                element_forces=_read_int_dict(f, "element_forces"),
                element_stresses=_read_int_dict(f, "element_stresses"),
                wall_forces=_read_int_dict(f, "wall_forces"),
                modes=modes,
                solver=str(entry.get("solver", "")),
                damping_ratio=(
                    None if entry.get("damping_ratio") is None else float(entry["damping_ratio"])
                ),
                warnings=[str(w) for w in entry.get("warnings", [])],
                directions=directions,
                directional_combination=str(entry.get("directional_combination", "SRSS")),
                orthogonal_factor=float(entry.get("orthogonal_factor", 0.3)),
            )
    raise ValueError(f"Unknown result type in manifest: {kind}")
