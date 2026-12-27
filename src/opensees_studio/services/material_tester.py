"""
Material Tester service -- headless uniaxial constitutive law probe.

Applies a monotonic or cyclic strain protocol to a minimal single-element
OpenSeesPy model (two co-located nodes, one zero-length element, one fixed
DOF, displacement-controlled loading) and returns the complete stress-strain
history.  Every call is self-contained: ``wipe()`` is called unconditionally in
a ``finally`` block, so OpenSees state never leaks into subsequent calls or
into the ``OpenSeesRunner``.

Protocol semantics
------------------
``LoadProtocol.kind == "monotonic"``
    Strain swept from 0 -> *max_compressive* (then -> *max_tensile* if > 0),
    using *n_steps_per_branch* uniform displacement increments per branch.

``LoadProtocol.kind == "cyclic"``
    Each :class:`CyclicSegment` entry drives *n_cycles* complete
    excursions: 0 -> *compressive_peak* -> *tensile_peak* -> 0.
    Segments are executed in order; the material state is NOT reset between
    segments (consistent with a continuous experimental loading history).

Sign convention
---------------
* Compressive strain and stress are **negative** (OpenSeesPy / OpenSees
  convention).
* The returned stress is the material response stress: negative for
  compression, positive for tension.

Attribution
-----------
The single-element material-test workflow mirrors the approach used in
**gidopensees** by G. Ntinolazos, AUTh Laboratory of R/C and Masonry
Structures (GPL-3.0).  This Python re-implementation forms the headless
service layer for a future Material Tester dialog in OpenSees Studio.
OpenSees Studio as a whole is licensed under AGPL-3.0.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Literal

from pydantic import BaseModel, Field, PositiveInt, model_validator

from opensees_studio.core import CatalogMaterial
from opensees_studio.core.catalog_conversion import studio_material
from opensees_studio.core.materials import (
    Concrete01,
    Concrete02,
    Concrete04,
    ElasticIsotropic,
    ElasticPP,
    ElasticUniaxial,
    Hardening,
    HystereticMaterial,
    HystereticSM,
    Steel01,
    Steel02,
)
from opensees_studio.core.materials.library import (
    SignatureMaterial,
    is_uniaxial,
    materials_in_emission_order,
)
from opensees_studio.services.catalog_emitters import ND_CATALOG_NAMES, emit_catalog_material
from opensees_studio.services.material_emitters import emit_material

#: Material types :func:`test_uniaxial_material` can drive. Anything else raises
#: :exc:`TypeError`. The emitters are shared with the analysis runner, so this
#: list no longer has to be kept in sync with a second copy of the commands.
SUPPORTED_MATERIALS: tuple[type, ...] = (
    CatalogMaterial,
    ElasticUniaxial,
    Steel01,
    Steel02,
    Concrete01,
    Concrete02,
    Concrete04,
    ElasticPP,
    Hardening,
    HystereticMaterial,
    HystereticSM,
    SignatureMaterial,
)

# ---- protocol models -------------------------------------------------------


class CyclicSegment(BaseModel):
    """One symmetric or asymmetric excursion group in a cyclic protocol.

    Each group is applied *n_cycles* times, each time going:
    current -> *compressive_peak* -> *tensile_peak* -> 0.
    """

    compressive_peak: float = Field(
        ..., lt=0.0, description="Target compressive strain (negative)."
    )
    tensile_peak: float = Field(..., gt=0.0, description="Target tensile strain (positive).")
    n_cycles: PositiveInt = Field(1, description="Number of complete excursions to run.")


class LoadProtocol(BaseModel):
    """Strain-driven loading history for a material test.

    Attributes
    ----------
    kind:
        ``"monotonic"`` -- single ramp; ``"cyclic"`` -- uses *cycles*.
    max_compressive:
        Peak compressive strain (negative) for monotonic protocols.
    max_tensile:
        Peak tensile strain (positive) for monotonic protocols; ``0``
        for compression-only tests.
    n_steps_per_branch:
        Displacement increments per straight-line branch between two
        consecutive waypoints.  More steps = smoother curve at the cost
        of run time.
    cycles:
        Required for ``kind="cyclic"``; list of :class:`CyclicSegment`.
    """

    kind: Literal["monotonic", "cyclic"]
    max_compressive: float = Field(..., lt=0.0)
    max_tensile: float = Field(0.0, ge=0.0)
    n_steps_per_branch: int = Field(50, ge=2)
    cycles: list[CyclicSegment] | None = None

    @model_validator(mode="after")
    def _cyclic_needs_segments(self) -> LoadProtocol:
        if self.kind == "cyclic" and not self.cycles:
            raise ValueError("'cycles' must be provided when kind='cyclic'.")
        return self


class MaterialTestResult(BaseModel):
    """Stress-strain history from a completed material test run."""

    strain: list[float]
    stress: list[float]
    material_name: str
    protocol: LoadProtocol


# ---- internal helpers ------------------------------------------------------


def _waypoints(protocol: LoadProtocol) -> list[float]:
    """Return the ordered strain waypoints implied by *protocol*.

    The first entry is always 0.0 (initial unstressed state).  Consecutive
    pairs define the branches that DisplacementControl will traverse.
    """
    pts: list[float] = [0.0]
    if protocol.kind == "monotonic":
        pts.append(protocol.max_compressive)
        if protocol.max_tensile > 0.0:
            pts.append(protocol.max_tensile)
    else:  # cyclic
        for seg in protocol.cycles or []:
            for _ in range(seg.n_cycles):
                pts.append(seg.compressive_peak)
                pts.append(seg.tensile_peak)
                pts.append(0.0)
    return pts


def _wrapped(material: Any, support: Sequence[Any]) -> list[Any]:
    """Every material ``material`` wraps, directly or through another wrapper."""
    by_id = {m.id: m for m in support}
    found: dict[int, Any] = {}
    stack = [material]
    while stack:
        current = stack.pop()
        refs = current.referenced_material_ids() if isinstance(current, SignatureMaterial) else []
        for ref in refs:
            if ref in by_id and ref not in found and ref != material.id:
                found[ref] = by_id[ref]
                stack.append(by_id[ref])
    return list(found.values())


def _emit_uniaxial(ops: Any, mat: Any) -> None:
    """Emit the ``uniaxialMaterial`` command for *mat* on *ops*.

    Delegates to the same emitters the analysis runner uses
    (``services/material_emitters.py``), so a material cannot behave one way in
    the tester and another way in an analysis. :class:`ElasticIsotropic` is an
    nD material with no uniaxial form and raises :exc:`TypeError`.
    """
    if isinstance(mat, ElasticIsotropic):
        raise TypeError("ElasticIsotropic is an nD material, not a uniaxial one.")
    if not is_uniaxial(mat) or getattr(mat, "gid_name", "") in ND_CATALOG_NAMES:
        raise TypeError(f"{getattr(mat, 'name', mat)} is an nD material, not a uniaxial one.")
    if isinstance(mat, CatalogMaterial):
        # An unwired catalog name raises NotImplementedError naming what is
        # wired; that message is more useful to the user than a TypeError.
        emit_catalog_material(mat, ops)
        return
    try:
        emit_material(mat, ops)
    except NotImplementedError as exc:
        raise TypeError(f"Unsupported material type: {type(mat).__name__}") from exc


# ---- public API ------------------------------------------------------------


def test_uniaxial_material(
    material: Any,
    protocol: LoadProtocol,
    *,
    ops_module: Any | None = None,
    support: Sequence[Any] = (),
) -> MaterialTestResult:
    """Run *material* through *protocol* and return the stress-strain history.

    The function is **safe to call repeatedly and interleaved** with normal
    ``OpenSeesRunner`` analyses: it unconditionally calls ``wipe()`` on entry
    (to clear any prior state) and again in a ``finally`` block on exit (to
    leave a clean slate for the next caller).

    Parameters
    ----------
    material:
        Any uniaxial material from ``opensees_studio.core``.
        :class:`~opensees_studio.core.materials.ElasticIsotropic` raises
        :exc:`TypeError` because it is a 3-D nD material.
    protocol:
        Strain-driven loading history.
    ops_module:
        Injectable ``openseespy.opensees`` module.  Defaults to the real
        module; override with a mock for unit testing.

    Returns
    -------
    MaterialTestResult
        ``strain`` and ``stress`` lists have the same length
        (``n_steps_per_branch x number_of_branches``).

    Raises
    ------
    TypeError
        If *material* is :class:`~opensees_studio.core.materials.ElasticIsotropic`.
    RuntimeError
        If OpenSeesPy fails to converge at any analysis step.
    """
    if ops_module is None:
        import openseespy.opensees as _ops_default

        from opensees_studio.services.ops_guard import GuardedOps

        ops_module = GuardedOps(_ops_default)

    ops = ops_module
    if isinstance(material, CatalogMaterial):
        # Tested as the Studio material it is, so the tester and a run agree.
        material = studio_material(material, support) or material
    mat_name = getattr(material, "name", None) or str(
        getattr(material, "type", type(material).__name__)
    )

    try:
        # Clear any leftover OpenSees state from a prior call or runner.
        ops.wipe()
        ops.model("basic", "-ndm", 1, "-ndf", 1)

        # Two co-located nodes; node 1 is fully fixed, node 2 is free.
        ops.node(1, 0.0)
        ops.node(2, 0.0)
        ops.fix(1, 1)

        # Register the material (after the ones a wrapper wraps, taken from
        # ``support``) and attach it to a zero-length spring element.
        for wrapped in materials_in_emission_order([*_wrapped(material, support), material]):
            _emit_uniaxial(ops, wrapped)
        ops.element("zeroLength", 1, 1, 2, "-mat", material.id, "-dir", 1)

        # Unit load at the free node drives the displacement-control integrator.
        ops.timeSeries("Linear", 1)
        ops.pattern("Plain", 1, 1)
        ops.load(2, 1.0)

        ops.system("BandGeneral")
        ops.constraints("Plain")
        ops.numberer("RCM")
        ops.test("NormDispIncr", 1e-12, 200)
        ops.algorithm("Newton")

        waypoints = _waypoints(protocol)
        strains: list[float] = []
        stresses: list[float] = []
        current = 0.0

        for target in waypoints[1:]:
            if target == current:
                continue
            delta = (target - current) / protocol.n_steps_per_branch
            ops.integrator("DisplacementControl", 2, 1, delta)
            if not strains:  # after the first integrator, or OpenSees warns of its default
                ops.analysis("Static")
            for _ in range(protocol.n_steps_per_branch):
                ok = ops.analyze(1)
                if ok != 0:
                    raise RuntimeError(
                        f"Material tester failed to converge near "
                        f"strain={ops.nodeDisp(2, 1):.4g} "
                        f"(branch target={target:.4g})."
                    )
                strains.append(ops.nodeDisp(2, 1))
                # Reaction at fixed node 1 = -stress (equilibrium analysis).
                # Negate to obtain the material stress with correct sign.
                ops.reactions()
                stresses.append(-ops.nodeReaction(1, 1))
            current = target

        return MaterialTestResult(
            strain=strains,
            stress=stresses,
            material_name=mat_name,
            protocol=protocol,
        )

    finally:
        # Always restore clean OpenSees state so subsequent runner calls
        # or further material tests start from a blank domain.
        ops.wipe()


# Prevent pytest from treating this service function as a test case.
test_uniaxial_material.__test__ = False  # type: ignore[attr-defined]


DEFAULT_CHILD_TIMEOUT_S = 120.0
"""Time limit for one material test in a child process."""

_CHILD_STDERR_TAIL_LINES = 20
_CREATE_NO_WINDOW = 0x08000000
_CHILD_ERROR_TYPES: dict[str, type[Exception]] = {
    e.__name__: e for e in (TypeError, ValueError, RuntimeError, NotImplementedError)
}
"""Exceptions of the child re-raised as themselves; any other becomes a RuntimeError."""


def test_uniaxial_material_in_child(
    material: Any,
    protocol: LoadProtocol,
    *,
    support: Sequence[Any] = (),
    timeout_s: float = DEFAULT_CHILD_TIMEOUT_S,
) -> MaterialTestResult:
    """:func:`test_uniaxial_material` in a child analysis CLI (``--material-test``).

    OpenSees ends its process on some inputs instead of raising, so the GUI
    never calls it in its own process. *material* and *support* go to the child
    in a temporary project file; the child prints one ``material_test`` line.

    Raises
    ------
    RuntimeError
        With the child's own message when it reported an error, or the exit
        code and the last solver output when the child died or timed out.
    """
    import json
    import os
    import subprocess
    import tempfile
    from pathlib import Path

    from opensees_studio.child_cli import analysis_cli_command, is_frozen
    from opensees_studio.core import Project
    from opensees_studio.services import engines
    from opensees_studio.services.persistence import save_project

    materials = {m.id: m for m in support}
    materials[material.id] = material
    with tempfile.TemporaryDirectory(prefix="material-test-") as tmp:
        path = Path(tmp) / "material-test.osmodel"
        save_project(Project(materials=list(materials.values())), path)
        cmd = [
            *analysis_cli_command(),
            "--project",
            str(path),
            "--material-test",
            str(material.id),
            "--material-protocol",
            protocol.model_dump_json(),
        ]
        env = {**os.environ, "PYTHONUNBUFFERED": "1", **engines.child_environment()}
        flags = _CREATE_NO_WINDOW if is_frozen() and os.name == "nt" else 0
        try:
            child = subprocess.run(  # the exit code is read below
                cmd,
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
                timeout=timeout_s,
                creationflags=flags,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(
                f"The material test exceeded its time limit of {timeout_s:g} s."
            ) from exc

    result: MaterialTestResult | None = None
    error: Exception | None = None
    for line in child.stdout.splitlines():
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        if message.get("type") == "material_test":
            result = MaterialTestResult.model_validate(message["result"])
        elif message.get("type") == "error":
            kind = _CHILD_ERROR_TYPES.get(str(message.get("error_type", "")), RuntimeError)
            error = kind(str(message.get("message", "")))
    if result is not None and child.returncode == 0:
        return result
    if error is not None:
        raise error
    tail = "\n".join(child.stderr.strip().splitlines()[-_CHILD_STDERR_TAIL_LINES:])
    text = f"OpenSees ended the process while testing the material (exit code {child.returncode})."
    if tail:
        text += f"\n\nLast solver output:\n{tail}"
    raise RuntimeError(text)


test_uniaxial_material_in_child.__test__ = False  # type: ignore[attr-defined]
