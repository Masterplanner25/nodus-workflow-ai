"""Turn a validated plan into a Nodus graph, and run it (#93 §4, §6).

A planner emits a flat list. A workflow is a DAG. Something has to decide the
edges, and this is that something.

**Decision B, with A as the fallback** (`07-generated-plans.md` §4.1): a step's
edges come from its own `after` when the planner emits one, and from position
when it does not. A sequence is a correct DAG, just a narrow one — so a planner
that has not learned to emit edges still produces something that runs, and one
that has gets its parallelism.

A serial chain alone would defeat the purpose: Nodus's orchestration value is the
DAG, and a bridge that can only emit sequences hands back the least interesting
shape.

**Not inferred from data flow.** That is where this wants to end up (§4.1) and it
needs a plan format declaring each step's inputs and outputs, which
`PlannerBackend` does not have. Adding it changes a published package's protocol
— a second decision, not a prerequisite.

**The wrong edge is a real new failure mode and is not hidden.** A model
asserting `after: ["analyze"]` on a step that does not need it costs parallelism;
asserting the reverse costs correctness. Validation bounds what it can name; it
cannot judge whether an edge is *right*.
"""

from __future__ import annotations

from typing import Any

from .validation import PlanRejected, ValidatedPlan

#: The builtins that invoke a tool by name (nodus-lang's `tool` capability
#: group). The first argument of each is the tool's name.
_TOOL_INVOKE_TARGETS = frozenset({"tool_call", "tool_invoke", "__action_tool"})

#: The Nodus driver. Fixed source, not generated — a plan's tool names and
#: arguments reach it as *data* through a host function, never as text spliced
#: into a program. Generating source per plan would make every planner output a
#: potential injection into the program that runs it.
_DRIVER = """
extern __plan_steps() -> list
extern __plan_result(result: any) -> nil
extern __plan_shape(groups: any) -> nil
extern __plan_step_failed(name: string, result: any) -> nil

fn main() {
    let plan = __plan_steps()
    let built = {}
    let nodes = []
    for entry in plan {
        let step_name = entry["name"]
        let tool_name = entry["tool"]
        let tool_args = entry["args"]
        let deps = []
        for dep in entry["after"] { deps = list_push(deps, built[dep]) }
        // tool_call reports a failed tool (it returned ok: false, raised, or
        // is unknown) as a map, not an error. Throwing makes run_graph mark
        // the step failed and skip its dependents; the map goes to the host
        // first, because run_graph keeps only a string of one error (#6).
        let node = task(fn() {
            let r = tool_call(tool_name, tool_args)
            if (r["ok"] != true) {
                __plan_step_failed(step_name, r)
                throw r
            }
            return r
        }, {"name": step_name, "deps": deps})
        built[entry["name"]] = node
        nodes = list_push(nodes, node)
    }
    let g = graph(nodes)
    // The plan is reported alongside the result because the DAG is the thing
    // worth proving. A caller cannot tell a diamond from a chain by watching
    // the order steps ran in -- both can produce the same order -- so
    // `parallel_groups` is what makes "these two ran in parallel" falsifiable.
    __plan_shape(plan_graph(g)["parallel_groups"])
    __plan_result(run_graph(g))
}
"""


def resolve_edges(plan: ValidatedPlan) -> list[dict[str, Any]]:
    """Give every step its dependencies — declared, or positional.

    Per-step, not per-plan: a plan may declare edges on some steps and not
    others, and falling back for the whole plan because one step was silent
    would discard the edges the planner *did* emit.

    Three cases, and the middle one is the reason decision B is worth having:

    ==========================  ===================================
    the planner said            this step depends on
    ==========================  ===================================
    ``"after": ["fetch"]``      exactly that
    ``"after": []``             nothing — it is a declared root
    nothing at all              the step before it (fallback A)
    ==========================  ===================================

    An explicit empty list and an absent key are different statements. Treating
    them the same would make a planner unable to say "these two run in
    parallel" without also saying it for every step it forgot to annotate.
    """
    resolved: list[dict[str, Any]] = []
    for index, entry in enumerate(plan.steps):
        step = dict(entry)
        if entry.get("after"):
            step["after"] = list(entry["after"])
        elif entry.get("after_explicit") or index == 0:
            step["after"] = []
        else:
            step["after"] = [plan.steps[index - 1]["name"]]
        resolved.append(step)
    return resolved


def plan_to_steps(plan: ValidatedPlan) -> list[dict[str, Any]]:
    """The value handed to the Nodus driver: name, tool, args, after."""
    return [
        {
            "name": step["name"],
            "tool": step["tool"],
            "args": dict(step["args"]),
            "after": list(step["after"]),
        }
        for step in resolve_edges(plan)
    ]


def narrowed_policy(granted_tools: frozenset[str], inner: Any = None) -> Any:
    """A `CapabilityPolicy` that refuses any tool outside *granted_tools* (§6).

    Every other request, and every granted tool, goes to *inner* (the host's
    own policy), so the narrowing can only remove authority: a tool the host
    refuses stays refused even when the plan declared it. With no inner
    policy, what is not a tool call is allowed, as it would be without one.
    """
    from nodus.runtime.capability import (  # noqa: PLC0415
        CapabilityDecision,
        CapabilityPolicy,
    )

    class _NarrowedToPlan(CapabilityPolicy):
        def check(self, request: Any) -> Any:
            if request.target in _TOOL_INVOKE_TARGETS:
                name = request.args[0] if request.args else None
                if name not in granted_tools:
                    return CapabilityDecision.deny(
                        f"tool {name!r} is not in this plan's grant"
                    )
            if inner is not None:
                return inner.check(request)
            return CapabilityDecision.allow()

    return _NarrowedToPlan()


def run_plan(plan: ValidatedPlan, runtime: Any) -> dict[str, Any]:
    """Run a validated plan on a `NodusRuntime`, returning the graph result.

    The runtime must already have the plan's tools registered; `validate_plan`
    is what established that they exist. This deliberately does not register
    anything itself — a bridge that installed tools would be granting authority
    rather than using it.

    **The plan runs under its narrowed grant** (#2). Two layers:

    * before anything runs, every step's tool must be in
      ``plan.granted_tools``, or `PlanRejected` is raised. A `ValidatedPlan` is
      a plain dataclass, so one can be altered after validation, or built
      without it;
    * for the duration of the run, ``runtime.capability_policy`` is wrapped in
      `narrowed_policy`, which refuses any tool call outside the grant and
      defers everything else to the host's policy. It is restored afterwards,
      even if the run raises. Do not share the runtime with a concurrent run
      while this is in progress: the narrowed policy is the runtime's policy
      until it returns.

    Until #2 the grant was computed and never read, so it held only because the
    driver calls nothing but the steps' own tools.

    **The result** (#6):

    * ``ok`` is True only if **every step completed**. A step whose tool fails
      (returns ``ok: false``, raises, or is unknown), or that the capability
      policy refuses, fails; the steps that depend on it are skipped
      (``upstream_failed``); independent steps still run. ``ok`` is then False
      and ``error`` names the failed and skipped steps.
    * ``failures`` maps each failed step to why: the tool's own result map, or
      for a refused step ``{"ok": False, "error": "Blocked: ..."}``.
    * ``result`` is ``run_graph``'s result (``statuses``, ``failed``, and
      ``steps``, which holds completed steps only); ``parallel_groups`` is the
      plan's shape.

    Through 0.2.0 a failed tool's step counted as completed, its dependents
    ran, and ``ok`` stayed True.
    """
    undeclared = sorted({step["tool"] for step in plan.steps} - set(plan.granted_tools))
    if undeclared:
        raise PlanRejected(
            [f"step tool {tool!r} is not in the plan's granted_tools" for tool in undeclared]
        )

    steps = plan_to_steps(plan)
    captured: dict[str, Any] = {}

    runtime.register_function("__plan_steps", lambda: steps, arity=0)
    runtime.register_function(
        "__plan_result", lambda result: captured.setdefault("result", result), arity=1
    )
    runtime.register_function(
        "__plan_shape", lambda groups: captured.setdefault("parallel_groups", groups), arity=1
    )
    tool_failures: dict[str, Any] = {}
    runtime.register_function(
        "__plan_step_failed",
        lambda name, result: tool_failures.setdefault(name, result),
        arity=2,
    )
    host_policy = getattr(runtime, "capability_policy", None)
    runtime.capability_policy = narrowed_policy(plan.granted_tools, host_policy)
    try:
        outcome = runtime.run_source(_DRIVER)
    finally:
        runtime.capability_policy = host_policy
    if not outcome.get("ok"):
        return {"ok": False, "error": outcome.get("error"), "result": None,
                "parallel_groups": None, "failures": {}}
    result = captured.get("result") or {}
    statuses = result.get("statuses") or {}
    failures = {
        name: tool_failures.get(name)
        or {"ok": False, "error": result.get("error") or f"step {name!r} failed"}
        for name in result.get("failed") or []
    }
    not_run = sorted(name for name, status in statuses.items() if status != "completed")
    reply = {
        "ok": not not_run,
        "result": result,
        "parallel_groups": captured.get("parallel_groups"),
        "stdout": outcome.get("stdout"),
        "failures": failures,
    }
    if not_run:
        reply["error"] = (
            f"{len(failures)} step(s) failed ({', '.join(sorted(failures))}); "
            f"not completed: {', '.join(not_run)}"
        )
    return reply
