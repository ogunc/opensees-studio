"""Export a project as a plain OpenSeesPy script.

The GUI never writes Tcl or Python by hand: :class:`OpenSeesRunner` translates
the model into ``ops.*`` calls and executes them. This module reuses that
translator with a recorder standing in for OpenSeesPy, so the exported script
is **the same command sequence the solver would be given** — not a second
implementation that can drift from it.

What the script contains:

- the model, exactly what :meth:`OpenSeesRunner.build` emits;
- when a case is selected, the case's patterns, its analysis setup
  (system, numberer, constraints, test, algorithm, integrator, and Rayleigh
  damping) and its step protocol, recorded by dry-running the case.

Everything that only *reads* results (``nodeDisp``, ``eleForce``, …) is left
out: the script builds and runs the model, it does not harvest diagrams. The
exceptions are the check the runner makes after each static step
(``run_checks.refuse_unbounded``): a mechanism's static case gives
displacements of 1e12 without a word from OpenSees, and the script stops on
them with the application's message, written into it as source; and the end
forces of a member under a temperature load, which the runner reads and adds the
member's fixed-end forces to (``_thermal_end_forces``): the script does the same
after each step and keeps them in ``heated_end_forces``.

Three parts cannot be dry-run and are written as source instead, in the
runner's order: a transient's step loop (its run writes recorder files and reads
them back) and the eigen call its mode-1 Rayleigh damping takes its stiffness
coefficient from; and the fallback of a pushover or transient step that does not
converge (``OpenSeesRunner._step_with_fallback``), which a dry run, where every
step converges, never reaches. A response spectrum case exports its eigen call;
the spectrum, the modal combination and the static solve under each mode's load
are computed by the application from the modes. ``tests/integration/
test_exported_scripts.py`` runs every example's script for every case and
compares it with the results the analysis CLI stored.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from opensees_studio.core import CorotTrussElement, Project
from opensees_studio.core.analysis import (
    ModalCase,
    PushoverCase,
    ResponseSpectrumCase,
    StagedCase,
    StaticCase,
    TransientCase,
    pushover_steps,
    test_args,
)
from opensees_studio.core.modal import SOLVER_AUTO, free_dof_count, resolve_modal_solver
from opensees_studio.services import run_checks
from opensees_studio.services.opensees_runner import (
    FALLBACK_ALGORITHMS,
    PUSHOVER_FALLBACK_ITER,
    TRANSIENT_FALLBACK_ITER,
    OpenSeesRunner,
    _transient_eigen_modes,
)
from opensees_studio.services.run_checks import UNBOUNDED_MESSAGE, refuse_case, unbounded_limit
from opensees_studio.services.staged_run import RECORDS_INITIAL_DISPLACEMENT

#: Calls that read results. They are part of a run, not of a model script, and
#: the recorder answers them with benign values so the runner's extraction code
#: can finish.
READ_ONLY_CALLS = frozenset(
    {
        "nodeDisp",
        "nodeReaction",
        "nodeVel",
        "nodeAccel",
        "nodeEigenvector",
        "nodeDOFs",
        "eleForce",
        "eleResponse",
        "eleNodes",
        "getTime",
        "getNodeTags",
        "getEleTags",
        "version",
    }
)

_HEADER = '''"""OpenSees model exported by OpenSees Studio {version}.

{provenance}

This is plain OpenSeesPy: ``python {filename}`` builds the model{and_runs}.
It is the same command sequence the application gives the solver, with the
result extraction removed.
"""

import math

import openseespy.opensees as ops

'''


def _literal(value: Any) -> str:
    """A Python literal for ``value``, including NumPy scalars and arrays."""
    if isinstance(value, np.ndarray):
        return "[" + ", ".join(_literal(v) for v in value.tolist()) + "]"
    if isinstance(value, np.generic):
        return _literal(value.item())
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_literal(v) for v in value) + "]"
    return repr(value)


class _CallRecorder:
    """Stands in for ``openseespy.opensees`` and records calls as source lines.

    Anything in :data:`READ_ONLY_CALLS` is answered instead of recorded:
    ``analyze`` reports success so the runner's step loop runs to the end, an
    ``eigen`` call returns the right number of eigenvalues, and the result
    readers return zeros.
    """

    def __init__(self) -> None:
        self.lines: list[str] = []

    def __getattr__(self, name: str) -> Any:
        def _call(*args: Any, **kwargs: Any) -> Any:
            if name not in READ_ONLY_CALLS:
                rendered = ", ".join(
                    [
                        *(_literal(a) for a in args),
                        *(f"{k}={_literal(v)}" for k, v in kwargs.items()),
                    ]
                )
                if name == "analyze":
                    # A step that does not converge stops the script, as it
                    # stops the run, instead of going on from a wrong state.
                    self.lines += [
                        f"if ops.analyze({rendered}) != 0:",
                        '    raise RuntimeError("the analysis step did not converge")',
                    ]
                else:
                    self.lines.append(f"ops.{name}({rendered})")
            return _return_value(name, args)

        return _call


def _return_value(name: str, args: tuple[Any, ...]) -> Any:
    """What a read-only or control call has to return for the runner to go on."""
    if name == "analyze":
        return 0  # "converged": the step loop has to run to the end
    if name == "eigen":
        modes = next((a for a in reversed(args) if isinstance(a, int)), 1)
        return [1.0] * modes
    if name == "eleResponse" and "axialForce" in args:
        return [0.0]  # a corotational truss answers its force as one number
    if name in ("eleForce", "eleResponse"):
        return []
    if name in READ_ONLY_CALLS:
        return 0.0
    return None


def fallback_source(
    case: Any, analyze_args: str, fallback_iter: int, indent: str = "    "
) -> list[str]:
    """The source of one step with the runner's fallback (``_step_with_fallback``).

    The analyze call is made with ``analyze_args`` (source text); on failure the
    test gets ``fallback_iter`` iterations and each of
    :data:`~services.opensees_runner.FALLBACK_ALGORITHMS` is tried in turn, then
    the case's own test and algorithm are restored, exactly as the runner does.
    """
    loosened = test_args(case.test, case.tolerance, fallback_iter, case.test_norm)
    restored = test_args(case.test, case.tolerance, case.max_iter, case.test_norm)
    i2 = indent * 2
    lines = [
        f"{indent}_status = ops.analyze({analyze_args})",
        f"{indent}if _status != 0:",
        f"{i2}ops.test({_args(case.test, *loosened)})",
    ]
    for k, algorithm in enumerate(FALLBACK_ALGORITHMS):
        body = [f"ops.algorithm({_args(*algorithm)})", f"_status = ops.analyze({analyze_args})"]
        if k == 0:
            lines += [f"{i2}{line}" for line in body]
        else:
            lines += [f"{i2}if _status != 0:", *(f"{i2}{indent}{line}" for line in body)]
    lines += [
        f"{i2}ops.test({_args(case.test, *restored)})",
        f"{i2}ops.algorithm({_args(case.algorithm, *case.algorithm_args)})",
        f"{indent}if _status != 0:",
        f"{i2}break",
    ]
    return lines


def _args(*values: Any) -> str:
    return ", ".join(_literal(v) for v in values)


def _transient_block(runner: OpenSeesRunner, recorder: _CallRecorder, case: TransientCase) -> None:
    """A transient case as ``_run_transient_staged`` runs it, recorders and reads left out.

    Its run cannot be dry-run (see the module docstring), and the damping that
    needs eigenvalues cannot be either: the dry run has no eigenvalue to put in
    ``rayleigh``. So the preload, the patterns and the setup are recorded, and
    the eigen call, the mode-1 stiffness coefficient and the step loop (with the
    runner's fallback) are written as source in the runner's order.
    """
    project = runner.project
    lines = recorder.lines
    runner._run_preload_sequence(case)
    n_eigen = _transient_eigen_modes(case, project)
    if n_eigen is not None:
        solver, _reason = resolve_modal_solver(SOLVER_AUTO, free_dof_count(project), n_eigen)
        lines.append(f"_eigenvalues = ops.eigen({_args(f'-{solver}', n_eigen)})")
        if case.rayleigh_mode1_damping is not None:
            lines.append(
                f"_beta_k = 2.0 * {_literal(float(case.rayleigh_mode1_damping))}"
                " / math.sqrt(float(_eigenvalues[0]))"
            )
        if case.modal_damping is not None:
            recorder.modalDamping(float(case.modal_damping))
    for pid in case.remove_patterns or []:
        recorder.remove("loadPattern", pid)
    runner._emit_patterns_for_case(case.pattern_ids)
    runner._setup_analysis(case)
    if n_eigen is not None and case.rayleigh_mode1_damping is not None:
        # On the committed stiffness, as the runner re-issues it.
        lines.append(f"ops.rayleigh({_literal(float(case.rayleigh_alpha_m))}, 0.0, 0.0, _beta_k)")
    # ``analyze(1)`` alone is ambiguous for a transient analysis: OpenSees rejects
    # it with "insufficient args: analyze numIncr deltaT", so the step carries dt.
    lines += [
        f"for _step in range({case.n_steps}):",
        *fallback_source(case, f"1, {_literal(case.dt)}", TRANSIENT_FALLBACK_ITER),
    ]


#: What ``staged_run.emit_on_design_chord`` does, as source: a dry run reads every
#: displacement as zero, so the script reads them when it runs.
DESIGN_CHORD_SOURCE = [
    "def _to_design_chord(nodes):",
    '    """Each joint that has moved stands at its coordinates minus its displacement."""',
    "    moved = {}",
    "    for n in nodes:",
    "        x = ops.nodeCoord(n)",
    "        u = [ops.nodeDisp(n, d + 1) for d in range(len(x))]",
    "        if any(u):",
    "            moved[n] = x",
    "            for d in range(len(x)):",
    "                ops.setNodeCoord(n, d + 1, x[d] - u[d])",
    "    return moved",
    "",
    "",
    "def _back_from_design_chord(moved):",
    "    for n, x in moved.items():",
    "        for d in range(len(x)):",
    "            ops.setNodeCoord(n, d + 1, x[d])",
    "",
    "",
]


#: What ``staged_run.emit_unstrained_corot_truss`` does, as source: the strain of the
#: joints' displacement is read when the script runs and taken off the material.
UNSTRAINED_SOURCE = [
    "def _unstrained(nodes, material, tag):",
    '    """A corotational truss on joints that have moved starts at zero force."""',
    "    xi, xj = (ops.nodeCoord(n) for n in nodes)",
    "    ui, uj = ([ops.nodeDisp(n, d + 1) for d in range(len(xi))] for n in nodes)",
    "    length = math.dist(xi, xj)",
    "    moved = math.dist([a + b for a, b in zip(xi, ui)], [a + b for a, b in zip(xj, uj)])",
    "    ops.uniaxialMaterial('InitStrainMaterial', tag, material, -(moved - length) / length)",
    "",
    "",
]


def _staged_element_source(runner: OpenSeesRunner, recorder: _CallRecorder) -> Any:
    """``_emit_staged_element`` for a dry run: the element between the source of
    :data:`DESIGN_CHORD_SOURCE` (written before the first one), or a corotational
    truss on the material :data:`UNSTRAINED_SOURCE` makes."""

    def emit(element: Any) -> None:
        if isinstance(element, CorotTrussElement):
            if UNSTRAINED_SOURCE[0] not in recorder.lines:
                recorder.lines += UNSTRAINED_SOURCE
            tag = runner._frame_plan.material_tags.take()
            nodes = (element.nodes[0], element.nodes[1])
            recorder.lines.append(f"_unstrained({nodes!r}, {element.material_id}, {tag})")
            runner._emit_element(element.model_copy(update={"material_id": tag}))
            return
        if not isinstance(element, RECORDS_INITIAL_DISPLACEMENT):
            runner._emit_element(element)
            return
        if DESIGN_CHORD_SOURCE[0] not in recorder.lines:
            recorder.lines += DESIGN_CHORD_SOURCE
        nodes = tuple(dict.fromkeys(getattr(element, "nodes", ())))
        recorder.lines.append(f"_moved = _to_design_chord({nodes!r})")
        runner._emit_element(element)
        recorder.lines.append("_back_from_design_chord(_moved)")

    return emit


def _unbounded_source(project: Project, case: Any) -> list[str]:
    """What ``run_checks.refuse_unbounded`` does after each static step, as source.

    OpenSees solves a mechanism's static case and returns displacements of 1e12
    without a word; the application refuses them, and the script stops with the
    same message instead of carrying on with them.
    """
    translations = min(project.ndm, project.ndf)
    nodes = [n.id for n in project.nodes]
    return [
        "def _refuse_unbounded(step):",
        '    """Stop as the application does when a step moves a joint without bound."""',
        "    worst, at = 0.0, None",
        f"    for node in {nodes!r}:",
        f"        moved = [abs(ops.nodeDisp(node, d + 1)) for d in range({translations})]",
        "        if not all(math.isfinite(v) for v in moved):",
        "            worst, at = math.inf, node",
        "            break",
        "        if max(moved) > worst:",
        "            worst, at = max(moved), node",
        f"    if worst > {_literal(unbounded_limit(project))}:",
        "        raise SystemExit(",
        f"            {UNBOUNDED_MESSAGE!r}.format(",
        f"                case={run_checks.case_label(case)!r}, step=step, at=at, worst=worst",
        "            )",
        "        )",
        "",
        "",
    ]


#: What the runner adds to a heated member's end forces (``_thermal_end_forces``), as
#: source: OpenSees reports the forces of the equivalent joint loads only.
HEATED_SOURCE = [
    "def _heated_end_forces(fixed_end):",
    '    """Each heated member\'s end forces as the application reports them.',
    "",
    "    What OpenSees reports for the member plus its fixed-end forces at this step",
    "    (N = EA (eps - alpha dT), M = EI (kappa - alpha g)).",
    '    """',
    "    out = {}",
    "    for element, extra in fixed_end.items():",
    "        try:",
    "            forces = ops.eleResponse(element, 'localForce')",
    "        except Exception:",
    "            forces = []",
    "        forces = list(forces or ops.eleForce(element))",
    "        out[element] = [a + b for a, b in zip(forces, extra)]",
    "    return out",
    "",
    "",
    "#: One {member: end forces} per step of the case, as the application reports them.",
    "heated_end_forces = []",
]


def _heated_steps(runner: OpenSeesRunner, case: StaticCase) -> list[list[str]] | None:
    """Per step, the line that keeps the heated members' end forces; None without any."""
    thermal = runner._thermal_end_forces(case)
    if not thermal:
        return None
    lines: list[list[str]] = []
    for step in range(case.n_steps):
        fixed: dict[int, list[str]] = {}
        for element, parts in sorted(thermal.items()):
            total = np.zeros_like(parts[0][1], dtype=float)
            for factor, fixed_end in parts:
                total = total + factor(step) * fixed_end
            fixed[element] = [_literal(float(v)) for v in total]
        text = ", ".join(f"{e}: [{', '.join(v)}]" for e, v in fixed.items())
        lines.append([f"heated_end_forces.append(_heated_end_forces({{{text}}}))"])
    return lines


def _after_static_steps(block: list[str], step_lines: list[list[str]]) -> list[str]:
    """``block`` with ``step_lines[k]`` after the ``ops.reactions()`` that ends step k + 1.

    The runner calls ``reactions`` once per step of a static case, after the
    step's analysis (a preload calls it never), so the k-th call ends step k + 1.
    """
    out: list[str] = []
    step = 0
    for line in block:
        out.append(line)
        if line == "ops.reactions()" and step < len(step_lines):
            out += step_lines[step]
            step += 1
    if step != len(step_lines):
        raise RuntimeError("the static case's dry run does not end each step in reactions")
    return out


def _recorded(project: Project, case: Any | None) -> tuple[list[str], list[str]]:
    """The model commands and the analysis commands of ``case``, from one dry run.

    The model is what ``build()`` emits *in the run*: a static case with P-Delta
    or a stiffness factor builds the analysis model (``OpenSeesRunner._run``
    swaps it in), so the split is made where ``build`` returns, not by building
    the project a second time.
    """
    recorder = _CallRecorder()
    runner = OpenSeesRunner(project, ops_module=recorder)
    heated: list[list[str]] | None = None
    if case is None:
        runner.build(None)
        return recorder.lines, []
    marks: list[int] = []
    build = runner.build

    def _build(built_case: Any | None = None) -> None:
        build(built_case)
        marks.append(len(recorder.lines))

    runner.build = _build  # type: ignore[method-assign, assignment]
    if isinstance(case, TransientCase):
        # What the run refuses before and right after building, the script refuses too.
        project.validate_case_references(case)
        refuse_case(project, case)
        runner.build(case)
        runner._check_dof_coverage()
        _transient_block(runner, recorder, case)
    elif isinstance(case, ResponseSpectrumCase):
        # The eigen call is the analysis; the spectrum, the combination and the
        # static solve under each mode's load are computed by the application
        # from its modes. A dry run has no modes, so those solves would carry no
        # load: they are left out instead of written wrong.
        runner.build(case)
        modal = next(c for c in project.analyses if c.id == case.modal_case_id)
        assert isinstance(modal, ModalCase)  # validate_case_references refuses another kind
        runner._run_modal(modal)
        recorder.lines += [
            "# The spectrum, the modal combination and the static solve under each",
            "# mode's equivalent load are computed by the application from these modes.",
        ]
    else:
        if isinstance(case, StagedCase):
            runner._emit_staged_element = _staged_element_source(runner, recorder)  # type: ignore[method-assign]
        runner.run(case)
        if isinstance(case, StaticCase):
            heated = _heated_steps(runner, case)
    model, block = recorder.lines[: marks[0]], recorder.lines[marks[0] :]
    if isinstance(case, StaticCase):
        step_lines = [[f"_refuse_unbounded({k + 1})"] for k in range(case.n_steps)]
        if heated is not None:
            # A temperature load is applied as its equivalent joint loads; the
            # script adds the heated members' fixed-end forces as the application does.
            step_lines = [check + kept for check, kept in zip(step_lines, heated, strict=True)]
        block = [
            *_unbounded_source(project, case),
            *([*HEATED_SOURCE, ""] if heated is not None else []),
            *_after_static_steps(block, step_lines),
        ]
        if heated is not None:
            block += [
                "for _member, _forces in heated_end_forces[-1].items():",
                "    print(f'Member {_member} end forces:', _forces)",
            ]
    if isinstance(case, PushoverCase):
        # The dry run unrolls the steps as if each converged; the runner falls
        # back on a failed step and stops where the fallback fails too. Each
        # step is followed by the ``reactions()`` its snapshot asks for.
        step = ["ops.analyze(1)", "ops.reactions()"]
        steps = pushover_steps(case.target_disp, case.step_size)
        first = len(block) - len(step) * steps
        if block[first:] != step * steps:
            raise RuntimeError("the pushover's dry run does not end in its step loop")
        block = [
            *block[:first],
            f"for _step in range({steps}):",
            *fallback_source(case, "1", PUSHOVER_FALLBACK_ITER),
            "    ops.reactions()",
        ]
    return model, block


def case_label(case: Any) -> str:
    """``#3 Transient 'Sine-Gust-2s'`` — how a case is named in the UI."""
    return f"#{case.id} {case.type} {case.name!r}"


def export_script(
    project: Project,
    case: Any | None = None,
    *,
    version: str = "",
    filename: str = "model.py",
) -> str:
    """Return ``project`` as a runnable OpenSeesPy script.

    Args:
        project: The model to export.
        case: An analysis case to append, or None for the model alone.
        version: Application version for the provenance header.
        filename: Name to suggest in the header's run instructions.

    Returns:
        The script source, ending in a newline.
    """
    lines, block = _recorded(project, case)

    if case is not None:
        lines += [
            "",
            # ASCII only: the script is downloaded, opened in whatever editor
            # the user has and written by tools whose default encoding on
            # Windows is cp1252 — a box-drawing rule here made `write_text`
            # raise UnicodeEncodeError there (CI, Windows, 2026-10-10).
            f"# --- Analysis: case {case_label(case)} ---",
            "# Setup and step protocol as the application runs them.",
            *block,
        ]

    meta = project.meta
    units = getattr(getattr(meta, "units", None), "value", None) or "as modelled"
    provenance = "\n".join(
        [
            f"Project: {meta.name or '(unnamed)'}",
            f"Units:   {units}",
            f"Model:   {len(project.nodes)} nodes, {len(project.elements)} elements, "
            f"ndm={project.ndm}, ndf={project.ndf}",
            f"Case:    {case_label(case) if case is not None else 'model only'}",
        ]
    )
    header = _HEADER.format(
        version=version or "(unknown version)",
        provenance=provenance,
        filename=filename,
        and_runs=" and runs the case above" if case is not None else "",
    )
    return header + "\n".join(lines) + "\n"
