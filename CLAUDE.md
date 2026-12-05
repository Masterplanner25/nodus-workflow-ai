# nodus-workflow-ai — Claude instructions

## What this is, and where it sits

Runs a **generated plan** (a planner's flat list of steps) as a Nodus graph:
`validate_plan` checks the whole plan before any step runs and returns a `ValidatedPlan`
carrying `granted_tools`; `run_plan` turns it into a DAG (`resolve_edges`,
`plan_to_steps`) and runs it on a `NodusRuntime` the caller supplies. Published to
**PyPI** as `nodus-workflow-ai`. It is nodus-lang issue #93; the design record is
`docs/design/v5/07-generated-plans.md` in the language repo (`C:\dev\Coding Language`).

- It declares **`nodus-lang>=5.8.0`** (step names on `task()`, nodus-lang #679, shipped
  there) and is **deliberately uncapped**, per the comment in `pyproject.toml`.
- The package **imports nothing from nodus-lang.** It *emits Nodus source*: `run_plan`
  registers three host functions and runs the fixed `_DRIVER` program in `bridge.py`
  through `runtime.run_source`. So a nodus-lang change can break it without any import
  failing: syntax the driver uses stops parsing, or a builtin it calls (`task`, `graph`,
  `plan_graph`, `run_graph`, `tool_call`, `list_push`) changes.
- It is a **registered dependent**: nodus-lang's release Gate 10a runs this suite
  (`tools/nodus_lang_dependents.json` there). It was missing from that gate until
  nodus-lang #810.
- `nodus-agent` is an optional extra (`[agent]`), only for its planners.
- What it is deliberately **not** (planner, executor, loop) is in the README and
  `COMPANION_REPOS.md` § nodus-workflow-ai in the language repo.

## Running and testing

```powershell
cd C:\dev\nodus-workflow-ai
PYTHONPATH="C:/dev/Coding Language/src" "C:/dev/Coding Language/.venv/Scripts/python.exe" -m pytest -q
& "C:/dev/Coding Language/.venv/Scripts/python.exe" -m ruff check .
```

Both are clean today. The package is **not installed** in the language repo's `.venv`;
the tests import it from the repo root. **Each test file also hard-codes
`sys.path.insert(0, r"C:\dev\Coding Language\src")`**, so on this machine the tests use
the working tree of nodus-lang whatever is installed, and on any other machine that line
does nothing. `test_local_planner.py` skips when `nodus-agent` is absent (it is installed
editable in `.venv`).

**There is no CI in this repo.** A local run, and Gate 10a at each nodus-lang release,
are the only checks.

## Rules

- **Plan data reaches the driver as data, never as source.** `_DRIVER` is a fixed
  string; step names, tools and arguments arrive through `__plan_steps()`. Do not build
  Nodus source from a plan: every planner output would become an injection into the
  program that runs it (the comment above `_DRIVER` says so).
- **`run_plan` registers no tools.** The runtime must already have them; registering
  them here would grant authority rather than use it.
- **The narrowed grant is computed, not installed.** `run_plan` does not read
  `plan.granted_tools` or pass a policy to the runtime. The narrowing holds because the
  driver calls only the steps' own tools, and the tests assert the computed set, not a
  runtime refusal. If you change the driver to call anything else, that stops being true.
- **An absent `after` and `after: []` are different.** Absent means "depends on the
  previous step"; `[]` declares a root. The fallback is per step, not per plan.
- Acyclicity is not checked on purpose: the driver can only reference a task already
  built, so a cycle cannot be expressed.

## Version

`pyproject.toml` (`version =`) is the only place. No `__version__`, no test pins it.

## Release

1. Bump `pyproject.toml`; run the suite.
2. PR to `main` and merge it.
3. **`dist/` is tracked in git here** (the 0.1.0 wheel and sdist were committed). Clear
   it, then `python -m build` from a clean tree and `python -m twine check dist/*`.
   Decide with the user whether new builds get committed; the other companions do not.
4. `python -m twine upload dist/nodus_workflow_ai-X.Y.Z*` (account-scoped token in
   `~/.pypirc`, which also created this project on first upload). **Never write a token
   into any file in any repo.**
5. Tag `vX.Y.Z` and create the GitHub release **only after** the upload succeeds. 0.1.0
   has neither a tag nor a release.
6. `pip install nodus-workflow-ai==X.Y.Z` in a fresh venv to confirm. PyPI's JSON API
   and simple index lag for minutes after an upload; that is not a failed upload.

## Repo mechanics

- **Default branch is `main`.** It is not protected, but changes still go through a PR;
  the user merges. Commit with the
  `Co-Authored-By: Claude <model you are running> <noreply@anthropic.com>` trailer.
- A commit or PR body with `fix`/`close`/`resolve` before `#N` closes issue N on merge,
  even after "not". In this repo, `#93` and `#679` mean nodus-lang issues; write them as
  `nodus-lang#93` in commit text.
- There is no `CHANGELOG.md`.
- `Session Handoff Summary.md` at the root is gitignored: local notes on where work
  stopped, replaced each session, never committed.
- Write files containing backslashes with the editor tools, not shell heredocs.
