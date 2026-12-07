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
- The package **imports one thing from nodus-lang**, lazily: `nodus.runtime.capability`
  (`CapabilityPolicy`, `CapabilityDecision`) inside `narrowed_policy`. Otherwise it
  *emits Nodus source*: `run_plan`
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
the tests import it from the repo root. **The tests use whichever nodus-lang is
importable.** Until 2026-12-06 each test file also hard-coded
`sys.path.insert(0, r"C:\dev\Coding Language\src")`, so on this machine every run
tested the working tree whatever was installed. Now the `PYTHONPATH` in the command
above does that, as Gate 10a does. To test a PyPI release, use a venv with
`pip install -e ".[agent,dev]"` and no `PYTHONPATH`. `test_local_planner.py` skips when
`nodus-agent` is absent; nodus-agent needs Python 3.11+.

**CI** (`.github/workflows/ci.yml`, since 2026-12-06) has one job, **`test`**, the
required status check on `main` (branches up to date, applied to admins). It runs:
- pytest on 3.10 without `[agent]`, then on 3.11, 3.12 and 3.13 with `[agent]`, where
  any skip fails the step;
- pytest against `nodus-lang==5.8.0`, the floor (the steps above get the latest);
- the build, `twine check`, and `.github/wheel_smoke.py` against the installed wheel.
  The smoke test runs the README Usage example to its documented output and checks a
  refusal.

There is no `dependents` job: nothing depends on this package. Gate 10a at each
nodus-lang release covers the other direction. On 2026-12-06: 34 passed on nodus-lang
6.4.0 and on 5.8.0 from PyPI, and with `PYTHONPATH` at the working tree. If the job is
renamed, the protection rule has to change with it.

## Rules

- **Plan data reaches the driver as data, never as source.** `_DRIVER` is a fixed
  string; step names, tools and arguments arrive through `__plan_steps()`. Do not build
  Nodus source from a plan: every planner output would become an injection into the
  program that runs it (the comment above `_DRIVER` says so).
- **`run_plan` registers no tools.** The runtime must already have them; registering
  them here would grant authority rather than use it.
- **The narrowed grant is enforced in two layers** (#2; until then it was computed and
  never read). `run_plan` raises `PlanRejected` if a step's tool is outside
  `plan.granted_tools`, then runs under `narrowed_policy`, which wraps the runtime's own
  `capability_policy` for the duration of the run and restores it in a `finally`. The
  wrapper only ever removes authority: everything it does not refuse goes to the host's
  policy. `tests/test_narrowed_grant.py` has one test per layer that fails if that layer
  is removed (checked by removing each). It works on nodus-lang 5.8.0, the floor.
- **A failed tool fails its step** (#6, after 0.2.0). `tool_call` returns a map with
  `ok: false` rather than raising, so the driver's task checks `r["ok"] != true`,
  reports the map through `__plan_step_failed`, and `throw`s; `run_graph` then marks the
  step `failed` and its dependents `upstream_failed`. `run_plan`'s `ok` is True only if
  every status is `completed`, and `failures` holds the reasons (`run_graph` itself
  keeps only a string of one error). Nodus needs parentheses around an `if` condition:
  `if (cond) { ... }`.
- **An absent `after` and `after: []` are different.** Absent means "depends on the
  previous step"; `[]` declares a root. The fallback is per step, not per plan.
- Acyclicity is not checked on purpose: the driver can only reference a task already
  built, so a cycle cannot be expressed.

## Version

`pyproject.toml` (`version =`) is the only place. No `__version__`, no test pins it.

## Release

1. Bump `pyproject.toml`; run the suite.
2. PR to `main` and merge it.
3. Build from a clean `git worktree` of the merged `main` into a scratch directory:
   `python -m build` → `python -m twine check`. `dist/` is gitignored; until
   2026-12-06 the 0.1.0 wheel and sdist were tracked here, and the user chose to
   untrack them (they stay in history, commit `c491894`).
4. `python -m twine upload dist/nodus_workflow_ai-X.Y.Z*` (account-scoped token in
   `~/.pypirc`, which also created this project on first upload). **Never write a token
   into any file in any repo.**
5. Tag `vX.Y.Z` and create the GitHub release **only after** the upload succeeds. 0.1.0
   has neither a tag nor a release; 0.2.0 and later do.
6. `pip install nodus-workflow-ai==X.Y.Z` in a fresh venv to confirm. PyPI's JSON API
   and simple index lag for minutes after an upload; that is not a failed upload.

## Repo mechanics

- **Default branch is `main`, and it is protected** (since 2026-12-06): a PR, the
  `test` check, and an up-to-date branch are required, for admins too. The user merges. Commit with the
  `Co-Authored-By: Claude <model you are running> <noreply@anthropic.com>` trailer.
- A commit or PR body with `fix`/`close`/`resolve` before `#N` closes issue N on merge,
  even after "not". In this repo, `#93` and `#679` mean nodus-lang issues; write them as
  `nodus-lang#93` in commit text.
- `CHANGELOG.md` (added with #2): entries go in `[Unreleased]` in the same PR as the change.
- `Session Handoff Summary.md` at the root is gitignored: local notes on where work
  stopped, replaced each session, never committed.
- Write files containing backslashes with the editor tools, not shell heredocs.
