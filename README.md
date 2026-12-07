# nodus-workflow-ai

Run a **generated plan** as a Nodus graph: validated as a whole before any step
runs, under a capability grant narrowed to what the plan declared.

Design record: `docs/design/v5/07-generated-plans.md` in the
[nodus-lang](https://github.com/Masterplanner25/Nodus) repo. Issue:
[#93](https://github.com/Masterplanner25/Nodus/issues/93).

## What this is not

- **Not a planner.** `nodus-agent` has two (`LocalPlanner`, `LLMPlanner`).
- **Not an executor.** `task` / `graph` / `run_graph` already run a graph built
  from data at runtime.
- **Not a loop.** `goal … over … until` is the loop.

The execution substrate already existed. What was missing was the bridge from a
planner's flat list of steps to a DAG, and a contract for what is checked before
a generated plan is allowed to run.

## Usage

```python
from nodus import NodusRuntime
from nodus.services.tool_runtime import TOOL_REGISTRY, _ensure_registry
from nodus_workflow_ai import validate_plan, run_plan, PlanRejected

# The host's tools. The driver invokes them with `tool_call`, which reads
# nodus-lang's process-wide TOOL_REGISTRY; a handler takes the step's args as
# keyword arguments and returns a map with "ok".
def fetch(url):
    return {"ok": True, "value": f"page at {url}"}

def analyze():
    return {"ok": True, "value": "3 findings"}

_ensure_registry()  # loads nodus-lang's built-in tools first
for name, handler in {"demo.fetch": fetch, "demo.analyze": analyze}.items():
    TOOL_REGISTRY[name] = {"handler": handler,
                           "spec": {"name": name, "description": name, "parameters": {}}}

# A planner's output. `nodus_agent.LocalPlanner().plan(objective, tools, context)`
# returns this shape too, without step names or `after`.
raw = {
    "objective": "fetch then analyze",
    "steps": [
        {"name": "fetch", "tool": "demo.fetch", "args": {"url": "https://example.com"}},
        {"name": "analyze", "tool": "demo.analyze"},
    ],
}

try:
    plan = validate_plan(raw, available_tools=["demo.fetch", "demo.analyze"])
except PlanRejected as rejected:
    for finding in rejected.findings:
        print("rejected:", finding)
else:
    outcome = run_plan(plan, NodusRuntime(timeout_ms=None))
    print(outcome["ok"])
    print({name: step["value"] for name, step in outcome["result"]["steps"].items()})
    print(outcome["parallel_groups"])
```

```text
True
{'fetch': 'page at https://example.com', 'analyze': '3 findings'}
[['fetch'], ['analyze']]
```

Things the example depends on, as the code stands:

- **Where tools must be registered.** `run_plan` registers none. Tools added with
  `NodusRuntime.tool_registry.register(...)` are *not* visible to the driver's
  `tool_call`, which reads only `nodus.services.tool_runtime.TOOL_REGISTRY`; a plan
  naming one validates, then each step fails with `Unknown tool`.
- **Step names.** A step without `"name"` is named by position: `step_1`, `step_2`, ...
  `LocalPlanner` emits no names, so its plans report `step_1`, `step_2`.
- **`outcome["ok"]` is True only if every step completed.** A step **fails** when its
  tool returns `{"ok": False, ...}`, raises, or is unknown, or when the capability
  policy refuses it. Then:
  - the steps that depend on it don't run (status `upstream_failed`), and
    independent steps still do;
  - `outcome["ok"]` is `False`, and `outcome["error"]` names the failed and skipped
    steps;
  - `outcome["failures"]` maps each failed step to why: the tool's own result, or
    `{"ok": False, "error": "Blocked: ..."}` for a refused step;
  - `outcome["result"]` still has `statuses`, `failed`, and `steps`, which holds
    completed steps only.

  Through 0.2.0 a failed tool's step counted as completed, its dependents ran, and
  `outcome["ok"]` stayed `True` (#6).

## The two things that carry the weight

### Validation happens before anything runs

A declared workflow is checked by the compiler. A generated one has no compiler,
so the checks have to be somewhere, and *"the model was careful"* is not
somewhere.

> A plan that will fail at step 7 because a tool does not exist is rejected at
> step 0. The run has not touched the world yet; after step 1 it has.

Checked: every named tool exists, every tool is permitted (when the host says
what it permits), the plan is under its step ceiling, names are unique, and every
`after` names a step that is actually in the plan.

Not checked, deliberately: **acyclicity and dependency resolution**, which come
free from construction — a dependency is a task *value*, so you cannot reference
one you do not have, and closing a cycle would need a forward reference. A second
implementation of a guarantee the substrate already gives is the one that drifts.

### The grant is narrowed to the plan

A generated plan runs under **the tools it declared**, not the host's ambient
policy. The plan names its tools before it runs; that list is exactly the grant
it needs. A plan attempting a tool it did not declare is refused — not because
the tool is forbidden in general, but because *this plan* did not ask for it.

That is a real strengthening over "run the plan with the host's policy", and it
costs nothing to compute: the tool list is already being collected for the
existence check.

How it is enforced, in two layers:

- `run_plan` refuses, before any step runs, a plan whose steps name a tool
  outside its `granted_tools` (`PlanRejected`). A `ValidatedPlan` is a plain
  dataclass, so one can be altered after validation.
- While the plan runs, the runtime's `capability_policy` is wrapped in
  `narrowed_policy(plan.granted_tools, host_policy)`, which refuses any tool
  call outside the grant and passes everything else to the host's policy, so
  it can only remove authority. The host's policy is restored afterwards.
  Do not share the runtime with a concurrent run while a plan is running.

## Dependency edges

A planner emits a flat list; a workflow is a DAG. Something has to decide the
edges.

| the planner said | this step depends on |
|---|---|
| `"after": ["fetch"]` | exactly that |
| `"after": []` | nothing — a declared root |
| nothing at all | the step before it |

An explicit empty list and an absent key are **different statements**. Collapsing
them would make a planner unable to declare parallelism without also annotating
every step it forgot.

The fallback is per step, not per plan: a plan may annotate some steps and not
others, and falling back wholesale because one step was silent would discard the
edges the planner *did* emit.

Edges are **not** inferred from data flow. That is where this wants to end up,
and it needs a plan format declaring each step's inputs and outputs, which
`PlannerBackend` does not have — a change to a published package's protocol, and
a second decision rather than a prerequisite.

## What this does not promise

**A generated plan's goal is not statically satisfiable.** For a declared goal,
`reached("label")` is checked against checkpoint literals in the source. A
generated plan has no literals — the predicate and the steps both come from the
model, so checking one against the other proves only that the model was
self-consistent. Synthesising labels to make the existing check pass would give a
check that cannot fail, which reads as a guarantee and is worse than an absent
one. **The budget bounds the loop; nothing else does.**

**A generated run is not resumable across processes.** A declared workflow
rebuilds from source on resume; a generated graph was built from a value that
existed in one process. This is the one place a generated workflow is genuinely
weaker than a declared one, and it should not be discovered by a user.

**A wrong edge is a real failure mode.** A model asserting `after: ["analyze"]`
on a step that does not need it costs parallelism; asserting the reverse costs
correctness. Validation bounds what a plan can *name*; it cannot judge whether an
edge is right.

## Requirements

`nodus-lang >= 5.8.0` — step names on `task()` landed in
[#679](https://github.com/Masterplanner25/Nodus/issues/679), and without them a
generated run reports an empty `steps` map.

`nodus-agent` is optional, and only for its planners.

## Compatibility

What code depends on:
- **`validate_plan`, `run_plan`, `PlanRejected` and `ValidatedPlan`**, their
  arguments, and the shape of `run_plan`'s result (`ok`, `error`, `failures`,
  `result["statuses"]` / `["failed"]` / `["steps"]`, `parallel_groups`).
- **The plan format a planner produces**: `steps` with `name`, `tool`, `args`
  and `after`, including the difference between an absent `after` and `after: []`.
- **What validation refuses, and the narrowed grant.** A plan that validated
  before should still validate, and a step can never use a tool outside
  `granted_tools`.
- **nodus-lang `>=5.8.0`, deliberately uncapped.** CI runs the suite against
  nodus-lang 5.8.0 and the latest release; nodus-lang's own release gate runs it
  against nodus-lang's source.

**What counts as breaking:**

| Change | Effect on existing code | Kind |
|---|---|---|
| A public name or argument removed or renamed, or the result's shape changed | Callers break | Breaking |
| The plan format changed, or a plan that validated is now refused | Planner output that ran no longer runs | Breaking |
| Raising the nodus-lang floor | Installs on older nodus-lang can't upgrade | Breaking |
| Validation refuses something unsafe it let through | A plan that should never have run now doesn't | A fix; listed under Security or Fixed |
| A new optional argument, result field or check that only reports | None | Compatible |

The narrowed grant only ever removes authority, so tightening it is a fix even
when it refuses something that ran before. Before 1.0, a compatible change takes a
patch release and a breaking change a minor release (0.x → 0.x+1). A breaking
change's CHANGELOG entry opens by saying what breaks.

## Tests

```
pip install -e ".[agent,dev]"
pytest tests/ -q
```

The tests use whichever nodus-lang is installed. To test against a nodus-lang
checkout, put its `src` first: `PYTHONPATH=path/to/nodus-lang/src pytest tests/ -q`
(nodus-lang's release gate does that). `[agent]` needs Python 3.11 or newer;
without it, the planner tests skip.

## Contributing and license

See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).
MIT — see [LICENSE](LICENSE).
