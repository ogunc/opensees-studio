"""Run the tests nearest to what this branch changed.

    python tools/affected_tests.py             # against origin/main, uncommitted work included
    python tools/affected_tests.py --list      # name them, with the seconds each takes on Linux
    python tools/affected_tests.py --depth 1   # only the tests that import a changed module

A test file is near a changed module when it imports it, or imports a module
that does (``--depth 2``, the default), and so on. Changed test files always
run; a changed data file runs the tests that name it. The GUI files run in one
process, the others on several, the two groups side by side.

It is the inner loop, not the gate: a test that reaches the change through a
longer chain (most of them, through ``MainWindow``) is left to the pull request,
which runs everything on Linux.
"""

from __future__ import annotations

import argparse
import ast
import subprocess
import sys
from collections import defaultdict
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SRC = ROOT / "src"
WORKERS = 4


def module_of(path: Path) -> str:
    """The dotted name of a file under ``src`` or ``tests``."""
    base = SRC if path.is_relative_to(SRC) else ROOT
    parts = path.relative_to(base).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def imports_of(path: Path, known: set[str]) -> set[str]:
    """The project's own modules that ``path`` imports, inside functions too."""
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            for alias in node.names:
                full = f"{node.module}.{alias.name}"
                names.append(full if full in known else node.module)
        found.update(name for name in names if name in known)
    return found


def near(changed: set[str], imports: dict[str, set[str]], depth: int) -> set[str]:
    """The modules at most ``depth`` imports away from a changed one."""
    importers: dict[str, set[str]] = defaultdict(set)
    for module, targets in imports.items():
        for target in targets:
            importers[target].add(module)
    reached, edge = set(changed), set(changed)
    for _ in range(depth):
        edge = {m for target in edge for m in importers[target]} - reached
        reached |= edge
    return reached


@cache
def project_graph() -> tuple[dict[str, Path], dict[str, set[str]]]:
    """Every module of ``src`` and ``tests``: its file, and the modules it imports."""
    files = [p for d in (SRC, ROOT / "tests") for p in d.rglob("*.py")]
    paths = {module_of(p): p for p in files}
    return paths, {m: imports_of(p, set(paths)) - {m} for m, p in paths.items()}


def select(changed: list[str], depth: int) -> list[str]:
    """The test files to run for the changed paths (from the root, with ``/``)."""
    paths, imports = project_graph()
    by_path = {p.relative_to(ROOT).as_posix(): m for m, p in paths.items()}
    modules = {by_path[c] for c in changed if c in by_path}
    chosen = {
        paths[m].relative_to(ROOT).as_posix()
        for m in near(modules, imports, depth)
        if paths[m].name.startswith("test_")
    }
    data = [Path(c).name for c in changed if not c.endswith(".py")]
    if data:
        for path in (ROOT / "tests").rglob("*.py"):
            if path.name.startswith("test_"):
                text = path.read_text(encoding="utf-8")
                if any(name in text for name in data):
                    chosen.add(path.relative_to(ROOT).as_posix())
    return sorted(chosen)


def changed_paths(base: str) -> list[str]:
    """Paths that differ from where this branch left ``base``, untracked files included."""

    def git(*args: str) -> list[str]:
        out = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True)
        return out.stdout.splitlines()

    (fork,) = git("merge-base", base, "HEAD")
    untracked = git("ls-files", "--others", "--exclude-standard")
    return sorted({*git("diff", "--name-only", fork), *untracked})


def main(argv: list[str] | None = None) -> int:
    from tests.sharding import load_weights

    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--base", default="origin/main", help="branch to compare with")
    parser.add_argument("--depth", type=int, default=2, help="longest chain of imports to follow")
    parser.add_argument("--list", action="store_true", help="only name the tests")
    args = parser.parse_args(argv)

    files = select(changed_paths(args.base), args.depth)
    weights = load_weights()
    seconds = sum(weights.get(f, 0.0) for f in files)
    print(f"{len(files)} test file(s), about {seconds:.0f} s in one process on Linux")
    if args.list:
        for name in files:
            print(f"  {weights.get(name, 0.0):7.1f}  {name}")
        return 0
    gui = [f for f in files if f.startswith("tests/gui/")]
    other = [f for f in files if f not in gui]
    runs = [
        subprocess.Popen([sys.executable, "-m", "pytest", *extra, *group], cwd=ROOT)
        for group, extra in ((gui, []), (other, ["-n", str(WORKERS), "--dist", "loadgroup"]))
        if group
    ]
    return max((run.wait() != 0 for run in runs), default=0)


if __name__ == "__main__":
    raise SystemExit(main())
