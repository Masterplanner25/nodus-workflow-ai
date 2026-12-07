# Contributing to nodus-workflow-ai

## Setup

```bash
git clone https://github.com/Masterplanner25/nodus-workflow-ai.git
cd nodus-workflow-ai
pip install -e ".[agent,dev]"   # [agent] needs Python 3.11+
pytest tests/ -q
```

The tests use whichever `nodus-lang` is installed. To run them against a
nodus-lang checkout, put its `src` first on `PYTHONPATH`.

## Rules that carry the weight

- **Plan data reaches the driver as data, never as source.** `_DRIVER` in
  `bridge.py` is a fixed Nodus program; step names, tools and arguments arrive
  through host functions. Building Nodus source from a plan would make every
  planner output an injection into the program that runs it.
- **`run_plan` registers no tools.** The runtime must already have them;
  registering them here would grant authority rather than use it.
- **The narrowed grant only removes authority.** `run_plan` refuses a step whose
  tool is outside `plan.granted_tools`, then runs under `narrowed_policy`, which
  defers everything it doesn't refuse to the host's own capability policy.
  `tests/test_narrowed_grant.py` has one test per layer; each fails if its layer
  is removed.
- **An absent `after` and `after: []` are different.** Absent means "after the
  previous step"; `[]` declares a root.
- **This package emits Nodus source**, so a nodus-lang change can break it without
  any import failing. Run the suite against the nodus-lang you're targeting.

## Changing the API or behaviour

Read [Compatibility](README.md#compatibility) in the README before changing a
public name, the plan format, what validation refuses, or the nodus-lang floor. In
the PR, say what existing planners and callers will see.

## Submitting changes

`main` is protected. Every change goes through a pull request, including the
maintainer's.

1. Fork the repo, or create a branch from `main`.
2. Add tests for any new behaviour.
3. Add an entry under `## [Unreleased]` in `CHANGELOG.md`, in the same PR.
4. Open a pull request saying what changes and why.
5. CI (`.github/workflows/ci.yml`) runs one job, **`test`**:
   - pytest on Python 3.10 (without `[agent]`), and on 3.11, 3.12 and 3.13 with
     `[agent]`, where any skip fails the run;
   - pytest against nodus-lang 5.8.0, the oldest release `pyproject.toml` allows;
   - builds the wheel and sdist and checks them with `twine check`;
   - installs the wheel and runs the README's Usage example
     (`.github/wheel_smoke.py`).

   The PR can merge only when `test` passes and the branch is up to date with
   `main`. Use "Update branch" on the PR if it falls behind.

## Security

See [SECURITY.md](SECURITY.md). Report vulnerabilities privately, not as issues.
