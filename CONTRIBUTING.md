# Contributing

Thanks for your interest. This project is in an early phase; the bar for
incoming changes is on architecture cleanliness rather than feature
breadth.

## Contributing without code

Most of what helps is not code. Open an issue from a
[template](https://github.com/ogunc/opensees-studio/issues/new/choose):

| I want to… | Template |
|---|---|
| Contribute an example with a known answer (textbook, paper, hand calculation, an OpenSees script, another program) | **Validation case** |
| Report that a number or a design check is wrong | **Calculation error** |
| Report a crash or something that does not work | **Bug report** |
| Ask for a new feature | **Feature request** |

Questions go to the
[Issues](https://github.com/ogunc/opensees-studio/issues) of this repository.
Translations (`data/i18n/`), help pages (`data/help/`), tutorials and testing
new releases on your system help too. The templates are in English and
Spanish; write in either.

## Branches and pull request target

- `main` is the integration branch. Ordinary feature and fix pull requests
  target `main`; start every change from an up-to-date `main`.
- `develop` is the maintainer's personal, experimental branch. It is not
  the general integration target: do not base work on it or open pull
  requests against it. Changes from it reach `main` through selected,
  reviewed pull requests.

`main` is protected: a change enters it only through a pull request whose required
check `test (ubuntu-latest, 3.12)` is green and that the owner has approved. A new
commit dismisses an earlier approval, and force pushes to `main` and deleting it are
blocked. The owner merges.

In a fork, with this repository added as the `upstream` remote:

```bash
git fetch upstream
git switch -c fix/short-name upstream/main
```

Before you ask for review, bring in the latest `main` (merge it, or rebase
your own branch on it) so the pull request shows only your change. One pull
request does one thing; say in the description when one depends on another.

## Dev setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[gui,dev]"     # `[dev]` alone has no Qt: the app will not start
pre-commit install
```

Building the end-user bundle instead (or as well) needs the packaging extra:
`pip install -e ".[gui,dev,packaging]"`, then `python packaging/build.py`.
See [`packaging/README.md`](packaging/README.md).

## Before opening a PR

```bash
ruff check src tests
ruff format --check src tests
python tools/typecheck.py       # the same mypy ratchet CI enforces
lint-imports                    # the layering, also enforced in CI
pytest tests/unit tests/integration tests/tools
pytest tests/gui                # one process; check the exit code, not only the count
```

Fast loop while working on one area: `pytest -m "not slow"` skips the
tests that spawn extra interpreters (`tests/integration/test_cli_result_parity.py`).
CI does not skip them.

A pull request's CI runs the lint, the type check, import-linter and every suite,
the GUI one included, on Linux with Python 3.12, in parallel shards behind the
required check `test (ubuntu-latest, 3.12)`, in about 5 minutes. Windows, Python 3.13
and 3.14 and the headless unit run follow on every push to `main`, weekly, and on demand
(Actions → CI → Run workflow with the `full` box). macOS runs only when its box is ticked there and blocks nothing;
help from somebody who uses it is welcome. While working, `python tools/affected_tests.py` runs
the tests nearest to what you changed.

### The mypy ratchet

`[tool.mypy]` is strict, and the codebase has a backlog of errors, so the
check is a budget rather than a clean run: `tools/mypy-budget.txt` holds the
number of errors tolerated today and **may only go down**. Fixing errors and
lowering the number in the same commit is always welcome; raising it is not.

If a mypy or typeshed upgrade moves the count on its own, update the budget
in that commit and say so in the message. The budget is measured with the
mypy version pinned in `.github/workflows/ci.yml`.

## Architectural rules (enforced in review)

1. `core/` may not import Qt or `openseespy`. Period.
2. `services/` may not import Qt.
3. `views/` may not import `openseespy` directly — go through a service.
4. Public functions and methods need type hints and a docstring.
5. New domain entities go through Pydantic validation.
6. Long-running operations (>50 ms) run off the GUI thread.
7. No SAP2000 file is ever committed (`.s2k`, `.$2k`, `.sdb`, `.e2k`, or any file
   holding the program control table SAP2000 writes); tests build that text
   at run time.

`CLAUDE.md` collects the gotchas that are easy to break by accident (the
unsaved-changes prompt, the grid guard, how the analysis child is spawned,
the generated catalog, the eigen-determinism rule). Read it before touching
those areas.

## Commit style

Conventional Commits — `feat:`, `fix:`, `refactor:`, `docs:`, `test:`,
`chore:`, `ci:`.

## Releases

A release is a tag `v<version>` on `main`, and pushing the tag is what
publishes: `.github/workflows/desktop.yml` builds the Linux, Windows and macOS
bundles, smoke-tests each one, scans each for SAP2000 files and licence data
(`tools/scan_bundles.py`), writes `SHA256SUMS.txt` and publishes the
GitHub release with the version's `CHANGELOG.md` section as its body. Prepare
it the same way either way: a pull request that sets `__version__` in
`src/opensees_studio/__init__.py`, moves `Unreleased` under the new version
and opens a fresh `Unreleased`, merged into `main`.

**From a workstation**, tag the merge commit and push the tag:

```bash
git tag -a v0.0.87 -m "OpenSees Studio 0.0.87" -m "<one line summary>"
git push origin v0.0.87
```

**From the cloud** (or anywhere a tag cannot be pushed), run the Release
workflow on `main`: Actions → Release → Run workflow, version `0.0.87`, or
through the REST API:

```bash
gh api repos/ogunc/opensees-studio/actions/workflows/release.yml/dispatches \
  -f ref=main -f inputs[version]=0.0.87
```

`.github/workflows/release.yml` refuses unless `__version__` on `main` is that
version, the newest CI run on `main` is for `main`'s head commit and green,
and the tag does not exist yet. Wait for the full CI run of the merge commit
to finish before dispatching. It then creates the annotated tag on that commit
(the title line `OpenSees Studio <version>` and a summary line taken from the
changelog section by `tools/release_notes.py --summary`), pushes it with the
workflow token and calls `desktop.yml` with the tag, which builds and
publishes. Its permissions are `contents: write` (the tag and the release) and
`actions: read` (main's CI runs).

If a check fails before the tag is created, fix the cause through a pull
request and dispatch again. Once the tag exists a new dispatch stops at it: a
job that failed for a passing cause (no runner, a network error) is re-run
from that run ("Re-run failed jobs"). A re-run uses the workflow files of the
run, so when the workflow itself needs a fix, merge it, delete the tag (a
maintainer, from a workstation or the Tags page; nothing is published before
the publish job succeeds) and dispatch again.
