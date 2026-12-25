"""Analysis CLI: ``python -m opensees_studio.run --project P --cases IDS --out DIR``.

``--record-db DB`` also appends every finished case to the results database
``DB`` (:mod:`~opensees_studio.services.results_db`); the batch runner
(:mod:`opensees_studio.services.batch`) uses it so its children fill the
database themselves.

``--project P --check-stability`` instead builds the model and prints one
``stability`` line whose ``report`` is a
:class:`~opensees_studio.services.stability.StabilityReport` dict (Analyze →
Check Model Stability).

``--project P --material-test ID --material-protocol JSON`` runs the uniaxial
material ``ID`` of ``P`` through the strain protocol (a
:class:`~opensees_studio.services.material_tester.LoadProtocol` as JSON) and
prints one ``material_test`` line whose ``result`` is a
:class:`~opensees_studio.services.material_tester.MaterialTestResult` dict
(Define → Material Tester).

``--verify [KEY ...]`` solves the cases of the Verification Manual (all of them
without keys) and needs no project: one ``verification_started`` line with
``total``, ``version``, ``solver`` and ``system``, then one ``verification_case``
line per case whose ``record`` is a
:class:`~opensees_studio.services.verification.record.CaseRecord` dict (Help →
Verify Calculations). A case out of its tolerance is a result: exit 0.

The GUI runs every analysis through this entry point in a child process
(``QProcess``), so a hard exit inside OpenSees cannot take the
application down. The script loads the project (normally the pre-run
snapshot), runs the requested cases with the runner of the engine the parent
chose (``OPENSEES_STUDIO_ENGINE``, see ``services.engines``; OpenSeesPy's is
:class:`~opensees_studio.services.opensees_runner.OpenSeesRunner`), writes
each case's results to ``DIR`` through
:mod:`~opensees_studio.services.result_store` and finishes with
``DIR/manifest.json``.

Progress protocol (stdout, one JSON object per line, flushed per line):

- ``{"type": "log", "message": str}``
- ``{"type": "case_started", "case_id": int, "case_type": str, "case_name": str}``
- ``{"type": "progress", "case_id": int, "step": int, "total": int}``
- ``{"type": "case_finished", "case_id": int, "result_type": str, "files": [...],
  "completed_steps": int | null, "early_stop": bool, "warnings": [...]}``
- ``{"type": "error", "message": str, "traceback": str}``

Everything OpenSees itself prints goes to stderr: file descriptor 1 is
redirected to 2 right at start and the protocol writes to a private copy
of the original stdout, so native output can never corrupt a line.

Exit codes:

- 0: every case ran (an early stop is a result, not an error);
- 2: a Python-side analysis error, reported in an ``error`` line (also when
  the chosen engine is not installed, or does not run one of the cases: the
  line says what to do);
- 3: the project is invalid or a reference does not resolve;
- anything else: the process died (a hard exit inside OpenSees, a signal).

Eigen determinism: ARPACK keeps its start vector across ``eigen`` calls,
so only the first eigen call of a process is reproducible. Once an eigen
call has happened in this process, every later case whose routed solver
is ARPACK (see ``core.modal.resolve_modal_solver``) runs in a fresh child
``python -m opensees_studio.run`` with the same project, output directory
and override file; its protocol lines are relayed and its manifest entry
merged, so the caller sees one run. Dense (``fullGenLapack``) cases are
direct solves and run in place.

Custom Python blocks (Define → Custom OpenSees Commands) run on this computer,
so a project with enabled blocks is refused (exit 3, with an ``error`` line)
unless ``--allow-custom-commands`` is given. The GUI gives it: a block is
enabled there only after the user trusted the file it came from.

``OPENSEES_STUDIO_CLI_HARD_EXIT_AFTER=N`` (tests only) makes the process
leave with ``os._exit(255)`` after the N-th progress line, imitating a
solver hard exit.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import traceback
from pathlib import Path
from typing import Any

from opensees_studio.child_cli import ALLOW_CUSTOM_COMMANDS_FLAG, analysis_cli_command
from opensees_studio.console import use_utf8_streams

EXIT_OK = 0
EXIT_ANALYSIS_ERROR = 2
EXIT_INVALID_PROJECT = 3
HARD_EXIT_ENV = "OPENSEES_STUDIO_CLI_HARD_EXIT_AFTER"


class _Protocol:
    """Writes protocol lines to the original stdout, one JSON object per line."""

    def __init__(self, stream: Any) -> None:
        self._stream = stream
        self.progress_lines = 0
        limit = os.environ.get(HARD_EXIT_ENV)
        self._hard_exit_after = int(limit) if limit else None

    def emit(self, **payload: Any) -> None:
        self._stream.write(json.dumps(payload) + "\n")
        self._stream.flush()
        if payload.get("type") == "progress":
            self.progress_lines += 1
            if self._hard_exit_after is not None and self.progress_lines >= self._hard_exit_after:
                self._stream.flush()
                sys.stderr.flush()
                os._exit(255)

    def log(self, message: str) -> None:
        self.emit(type="log", message=message)


def _claim_stdout() -> Any:
    """Return a private text stream on the original stdout and send fd 1 to stderr."""
    protocol_fd = os.dup(1)
    os.dup2(2, 1)
    stream = os.fdopen(protocol_fd, "w", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr
    return stream


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m opensees_studio.run",
        description="Run analysis cases of an OpenSees Studio project and write the results.",
    )
    parser.add_argument("--project", help="project file (.osmodel), usually the pre-run snapshot")
    parser.add_argument(
        "--verify",
        nargs="*",
        default=None,
        metavar="KEY",
        help="solve the verification cases (all of them without keys) instead of a project",
    )
    parser.add_argument(
        "--check-stability",
        action="store_true",
        help="build the model and report its mechanisms (one 'stability' line) instead of running cases",
    )
    parser.add_argument(
        "--stability-timeout",
        type=float,
        default=None,
        metavar="SECONDS",
        help="soft time limit for the stability check (the parent may still kill it)",
    )
    parser.add_argument(
        "--material-test",
        type=int,
        default=None,
        metavar="ID",
        help="run the uniaxial material ID through --material-protocol (one 'material_test' line)",
    )
    parser.add_argument(
        "--material-protocol",
        default=None,
        metavar="JSON",
        help="the strain protocol of --material-test, a LoadProtocol as JSON",
    )
    parser.add_argument(
        "--cases",
        required=False,
        type=int,
        nargs="+",
        metavar="ID",
        help="case ids to run, in order",
    )
    parser.add_argument(
        "--out", required=False, help="output directory for results and manifest.json"
    )
    parser.add_argument(
        "--case-override",
        default=None,
        help="JSON file with a list of case objects that replace the same-id cases for this run",
    )
    parser.add_argument(
        "--record-db",
        default=None,
        help="also append every finished case to this results database (SQLite)",
    )
    parser.add_argument(
        ALLOW_CUSTOM_COMMANDS_FLAG,
        action="store_true",
        help="run the project's enabled custom Python blocks; without it such a project is refused",
    )
    args = parser.parse_args(argv)
    if args.verify is not None:
        return args
    if args.project is None:
        parser.error("--project is required unless --verify is given")
    if (args.material_test is None) != (args.material_protocol is None):
        parser.error("--material-test and --material-protocol go together")
    single = args.check_stability or args.material_test is not None
    if not single and (not args.cases or not args.out):
        parser.error(
            "--cases and --out are required unless --check-stability or --material-test is given"
        )
    return args


def _refuse_untrusted_blocks(project: Any, allowed: bool) -> None:
    """Raise when ``project`` would run custom Python blocks nobody trusted.

    The GUI asks when a file is opened and passes ``--allow-custom-commands``;
    a batch or a script has nobody to ask, so the blocks never run unannounced.
    """
    from opensees_studio.core.custom_commands import enabled_blocks, untrusted_blocks_message

    blocks = enabled_blocks(project.custom_commands)
    if blocks and not allowed:
        raise ValueError(untrusted_blocks_message(blocks))


def _check_stability(
    protocol: _Protocol,
    project_path: str,
    timeout_s: float | None = None,
    *,
    allow_custom_commands: bool = False,
) -> int:
    """``--check-stability``: one ``stability`` line with the report, exit 0."""
    from opensees_studio.services.persistence import load_project

    try:
        project = load_project(project_path, on_notice=protocol.log)
        project.validate_references()
        _refuse_untrusted_blocks(project, allow_custom_commands)
    except Exception as exc:
        protocol.emit(type="error", message=str(exc), traceback=traceback.format_exc())
        return EXIT_INVALID_PROJECT
    from opensees_studio.services.stability import check_stability

    protocol.log(
        f"Checking stability: {len(project.nodes)} nodes, {len(project.elements)} elements."
    )
    try:
        report = check_stability(
            project,
            timeout_s=timeout_s,
            progress=lambda phase, message: protocol.emit(
                type="stability_progress", phase=phase, message=message
            ),
        )
    except Exception as exc:
        protocol.emit(type="error", message=str(exc), traceback=traceback.format_exc())
        return EXIT_ANALYSIS_ERROR
    protocol.emit(type="stability", report=report.to_dict())
    return EXIT_OK


def _material_test(
    protocol: _Protocol, project_path: str, material_id: int, load_protocol: str
) -> int:
    """``--material-test``: one ``material_test`` line with the stress-strain history, exit 0."""
    from opensees_studio.services.material_tester import LoadProtocol, test_uniaxial_material
    from opensees_studio.services.persistence import load_project

    try:
        project = load_project(project_path, on_notice=protocol.log)
        material = next((m for m in project.materials if m.id == material_id), None)
        if material is None:
            raise ValueError(f"No material with id {material_id} in the project.")
        load = LoadProtocol.model_validate_json(load_protocol)
    except Exception as exc:
        protocol.emit(type="error", message=str(exc), traceback=traceback.format_exc())
        return EXIT_INVALID_PROJECT
    try:
        result = test_uniaxial_material(material, load, support=project.materials)
    except Exception as exc:
        protocol.emit(
            type="error",
            message=str(exc),
            error_type=type(exc).__name__,
            traceback=traceback.format_exc(),
        )
        return EXIT_ANALYSIS_ERROR
    protocol.emit(type="material_test", result=result.model_dump(mode="json"))
    return EXIT_OK


def _verify(protocol: _Protocol, keys: list[str], solver: str) -> int:
    """``--verify``: one ``verification_case`` line per case, exit 0 whatever they say."""
    from opensees_studio import __version__
    from opensees_studio.services.verification.record import find_cases, run_record, system_name

    try:
        cases = find_cases(keys)
    except ValueError as exc:
        protocol.emit(type="error", message=str(exc), traceback="")
        return EXIT_INVALID_PROJECT
    protocol.emit(
        type="verification_started",
        total=len(cases),
        version=__version__,
        solver=solver,
        system=system_name(),
    )
    run_record(cases, lambda r: protocol.emit(type="verification_case", record=r.to_dict()))
    return EXIT_OK


def _throttled(protocol: _Protocol, case_id: int) -> Any:
    """Progress callback emitting at most about 100 lines per case plus the last step."""
    last_emitted = {"step": -1}

    def on_progress(step: int, total: int) -> None:
        stride = max(1, total // 100)
        if (step == total or step % stride == 0) and step != last_emitted["step"]:
            last_emitted["step"] = step
            protocol.emit(type="progress", case_id=case_id, step=step, total=total)

    return on_progress


def _uses_eigen(case: Any) -> bool:
    """True when running ``case`` calls ``ops.eigen`` at least once."""
    from opensees_studio.core import ModalCase, ResponseSpectrumCase, TransientCase

    if isinstance(case, ModalCase | ResponseSpectrumCase):
        return True
    return isinstance(case, TransientCase) and (
        case.rayleigh_mode1_damping is not None or case.modal_damping is not None
    )


def _routed_to_arpack(project: Any, case: Any) -> bool:
    """True when ``case`` would run its eigen analysis with ARPACK."""
    from opensees_studio.core import ModalCase, ResponseSpectrumCase, TransientCase
    from opensees_studio.core.modal import (
        SOLVER_ARPACK,
        SOLVER_AUTO,
        free_dof_count,
        resolve_modal_solver,
    )

    if isinstance(case, TransientCase):
        # Modal damping asks for N modes, mode-1 Rayleigh for one, in the one
        # eigen call of the case (OpenSeesRunner._transient_eigen_modes).
        if case.modal_damping is not None:
            n_modes = case.modal_damping_modes
        elif case.rayleigh_mode1_damping is not None:
            n_modes = 1
        else:
            return False
        n_free = free_dof_count(project)
        n_modes = min(n_modes, max(n_free, 1))
        return resolve_modal_solver(SOLVER_AUTO, n_free, n_modes)[0] == SOLVER_ARPACK

    modal = case
    if isinstance(case, ResponseSpectrumCase):
        modal = next(
            (
                c
                for c in project.analyses
                if isinstance(c, ModalCase) and c.id == case.modal_case_id
            ),
            None,
        )
    if not isinstance(modal, ModalCase):
        return False
    try:
        solver, _reason = resolve_modal_solver(modal.solver, free_dof_count(project), modal.n_modes)
    except ValueError:
        return False  # the runner reports the refusal itself
    return solver == SOLVER_ARPACK


def _run_in_fresh_process(
    protocol: _Protocol, args: argparse.Namespace, case: Any
) -> tuple[dict[str, Any] | None, int]:
    """Run one case in a child CLI, relaying its protocol lines.

    Returns ``(manifest entry or None, exit code)``. The child writes its
    result files into the same output directory; its own ``manifest.json``
    is replaced by the parent's complete one afterwards.
    """
    cmd = [
        *analysis_cli_command(),
        "--project",
        str(args.project),
        "--cases",
        str(case.id),
        "--out",
        str(args.out),
    ]
    if args.case_override:
        cmd += ["--case-override", str(args.case_override)]
    if args.allow_custom_commands:
        cmd.append(ALLOW_CUSTOM_COMMANDS_FLAG)
    protocol.log(
        f"Case '{case.name}' uses ARPACK after an earlier eigen call: running it in a "
        "fresh process so its eigen call is the first of that process."
    )
    child = subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True, encoding="utf-8")
    entry: dict[str, Any] | None = None
    saw_error = False
    assert child.stdout is not None
    for line in child.stdout:
        line = line.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            protocol.log(line)
            continue
        kind = payload.get("type")
        if kind == "case_finished":
            entry = {k: v for k, v in payload.items() if k != "type"}
        elif kind == "error":
            saw_error = True
        protocol.emit(**payload)
    code = child.wait()
    if code != EXIT_OK and not saw_error:
        protocol.emit(
            type="error",
            message=f"Fresh process for case '{case.name}' exited with code {code}.",
            traceback="",
        )
    if code != EXIT_OK:
        return None, EXIT_ANALYSIS_ERROR
    if entry is None:
        protocol.emit(
            type="error",
            message=f"Fresh process for case '{case.name}' finished without a result.",
            traceback="",
        )
        return None, EXIT_ANALYSIS_ERROR
    return entry, EXIT_OK


def _engine(protocol: _Protocol, *, need_opensees: bool) -> Any:
    """The engine that solves here, or None after an ``error`` line saying why not.

    The parent passes the chosen engine in ``OPENSEES_STUDIO_ENGINE`` and the
    folder it found OpenSeesPy in (Options → Solver) in
    ``OPENSEES_STUDIO_ENGINE_PATH``, appended to ``sys.path`` here. The
    stability check always needs OpenSeesPy, whatever engine solves.
    """
    import os

    from opensees_studio.services.engines import (
        ENGINE_KEY_ENV,
        OpenSeesPyEngine,
        SolverSettings,
        activate_from_environment,
        engine_in_child,
    )

    activate_from_environment()
    engine = OpenSeesPyEngine() if need_opensees else engine_in_child()
    if engine is None:
        key = os.environ.get(ENGINE_KEY_ENV, "")
        protocol.emit(
            type="error",
            message=f"The engine '{key}' is not installed. Choose another in Options → Solver.",
            traceback="",
        )
        return None
    status = engine.status(SolverSettings(engine=engine.key))
    if not status.available:
        protocol.emit(type="error", message=status.message, traceback="")
        return None
    return engine


def main(argv: list[str] | None = None) -> int:
    # Before fd 1 moves: stderr carries OpenSees' and Python's own text, which
    # the parent decodes as UTF-8 whatever the console's code page is.
    use_utf8_streams()
    protocol = _Protocol(_claim_stdout())
    args = _parse_args(argv)
    material_test = args.material_test is not None
    verify = args.verify is not None
    engine = _engine(protocol, need_opensees=args.check_stability or material_test or verify)
    if engine is None:
        return EXIT_ANALYSIS_ERROR
    if verify:
        from opensees_studio.services.engines import opensees_status

        status = opensees_status()
        return _verify(protocol, args.verify, f"{status.name} {status.version or ''}".strip())
    if args.check_stability:
        return _check_stability(
            protocol,
            str(args.project),
            args.stability_timeout,
            allow_custom_commands=args.allow_custom_commands,
        )
    if material_test:
        return _material_test(
            protocol, str(args.project), args.material_test, args.material_protocol
        )

    from opensees_studio.core import Project
    from opensees_studio.services.persistence import load_project
    from opensees_studio.services.result_store import write_manifest, write_results

    out_dir = Path(args.out)
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        project = load_project(args.project, on_notice=protocol.log)
        if args.case_override:
            overrides = json.loads(Path(args.case_override).read_text(encoding="utf-8"))
            by_id = {int(c["id"]): c for c in overrides}
            analyses = [by_id.get(c.id, c) for c in project.analyses]
            project = Project.model_validate(
                {
                    **project.model_dump(mode="json", by_alias=True),
                    "analyses": [
                        a if isinstance(a, dict) else a.model_dump(mode="json", by_alias=True)
                        for a in analyses
                    ],
                }
            )
        project.validate_references()
        _refuse_untrusted_blocks(project, args.allow_custom_commands)
        cases = []
        for cid in args.cases:
            case = next((c for c in project.analyses if c.id == cid), None)
            if case is None:
                raise ValueError(f"No analysis case with id {cid} in the project.")
            cases.append(case)
    except Exception as exc:
        protocol.emit(type="error", message=str(exc), traceback=traceback.format_exc())
        return EXIT_INVALID_PROJECT

    from opensees_studio.services.engines import OPENSEES_PY, unsupported_cases
    from opensees_studio.services.results import eigen_solver_note

    refused = unsupported_cases(engine, cases)
    if refused:
        names = ", ".join(f"'{c.name}' ({c.type})" for c in refused)
        protocol.emit(
            type="error",
            message=(
                f"{engine.name} does not run {names}. It runs "
                f"{', '.join(sorted(engine.case_types))}; choose another engine in "
                "Options → Solver for these cases."
            ),
            traceback="",
        )
        return EXIT_ANALYSIS_ERROR
    # The ARPACK re-execution is an OpenSees rule (core.modal): only its eigen
    # calls share a start vector across a process.
    reexec_arpack = engine.key == OPENSEES_PY

    entries: list[dict[str, Any]] = []
    eigen_called = False
    protocol.log(f"Building model: {len(project.nodes)} nodes, {len(project.elements)} elements.")
    for case in cases:
        if reexec_arpack and eigen_called and _routed_to_arpack(project, case):
            entry, code = _run_in_fresh_process(protocol, args, case)
            if entry is None:
                write_manifest(out_dir, entries, str(args.project))
                return code
            entries.append(entry)
            continue
        protocol.emit(
            type="case_started", case_id=case.id, case_type=type(case).__name__, case_name=case.name
        )
        protocol.log(f"Running case '{case.name}' ({type(case).__name__}) ...")
        try:
            runner = engine.create_runner(project, on_progress=_throttled(protocol, case.id))
            results = runner.run(case, results_dir=out_dir)
            entry = write_results(results, out_dir)
        except Exception as exc:
            protocol.emit(
                type="error", message=_naming_the_case(case, exc), traceback=traceback.format_exc()
            )
            write_manifest(out_dir, entries, str(args.project))
            return EXIT_ANALYSIS_ERROR
        eigen_called = eigen_called or _uses_eigen(case)
        note = eigen_solver_note(results)
        if note:
            protocol.log(note)
        entries.append(entry)
        for warning in entry["warnings"]:
            protocol.log(f"Warning: {warning}")
        protocol.log("Analysis complete.")
        protocol.emit(type="case_finished", **entry)

    write_manifest(out_dir, entries, str(args.project))
    if args.record_db:
        _record(protocol, args, project, entries)
    return EXIT_OK


def _naming_the_case(case: Any, exc: Exception) -> str:
    """The error of a case, with the case named when the message does not name it."""
    message = str(exc)
    if message.startswith(("Case ", f"{type(case).__name__} {case.id}")):
        return message
    return f"Case '{case.name or case.id}' ({type(case).__name__}): {message}"


def _record(
    protocol: _Protocol, args: argparse.Namespace, project: Any, entries: list[dict[str, Any]]
) -> None:
    """``--record-db``: append the finished cases to the results database.

    Read back from the store, so a case that ran in a fresh process is recorded
    too. As in the GUI, a database failure is a warning: the results are written.
    """
    from opensees_studio.services.result_store import load_results
    from opensees_studio.services.results_db import record_results

    for entry in entries:
        try:
            results = load_results(entry, args.out)
            run_id = record_results(
                results, project_path=args.project, project=project, db_path=args.record_db
            )
        except Exception as exc:
            protocol.log(f"Warning: the results database was not written: {exc}")
            return
        if run_id is not None:
            protocol.log(f"Results recorded in {args.record_db} (run {run_id}).")


def _main_flushing() -> int:
    """``main`` with stderr flushed on every exit the CLI controls."""
    try:
        return main()
    finally:
        sys.stderr.flush()


if __name__ == "__main__":
    raise SystemExit(_main_flushing())
