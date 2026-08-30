"""Validate a generated plan **as a whole, before any step runs** (#93 §5).

A declared workflow is checked by the compiler. A generated one has no compiler,
so the checks have to be somewhere, and "the model was careful" is not somewhere.

The rule, and the reason it is a rule rather than a preference:

    A plan that will fail at step 7 because a tool does not exist should be
    rejected at step 0. The run has not touched the world yet; after step 1 it
    has.

That is the same instinct as `goal_validation.py` rejecting an unreachable
`reached("label")` at compile time rather than looping forever, applied at the
only moment a generated plan has that is equivalent to compile time: **after
generation, before execution.**

What is *not* checked here, deliberately:

* **acyclicity and dependency resolution.** Both come free from construction
  (§2.2) — a dependency is a task *value*, so you cannot reference one you do
  not have, and closing a cycle would need a forward reference. Re-checking them
  here would be a second implementation of a guarantee the substrate already
  gives, and the second one is the one that drifts.
* **goal satisfiability.** A generated plan's predicate and its steps come from
  the same model, so checking one against the other proves only that the model
  was self-consistent (§5.1). A check that cannot fail reads as a guarantee,
  which is worse than an absent one. The budget bounds the loop; nothing else
  does, and the docs say so.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

#: Default ceiling on how many steps a generated plan may contain.
#: A plan is bounded by *something* before it runs; `goal`'s budget bounds
#: iterations of the loop, not the size of one plan.
DEFAULT_MAX_STEPS = 50


class PlanRejected(Exception):
    """A generated plan failed validation. Raised before any step runs.

    Carries every finding rather than the first: a planner emitting one bad tool
    name has probably emitted several, and reporting them one run at a time makes
    a model's output harder to fix than it needs to be.
    """

    def __init__(self, findings: list[str]) -> None:
        self.findings = list(findings)
        super().__init__("; ".join(self.findings))


@dataclass
class ValidatedPlan:
    """A plan that may run, and the grant it may run under.

    `granted_tools` is the narrowed capability (§6): the tools the plan declared,
    which is exactly the grant it needs. It is computed here rather than by the
    caller because the same traversal already collects them for the existence
    check — and a grant derived somewhere else could disagree with the list that
    was validated.
    """

    steps: list[dict[str, Any]]
    granted_tools: frozenset[str]
    objective: str | None = None
    findings: list[str] = field(default_factory=list)


def _step_name(index: int, raw: dict[str, Any]) -> str:
    name = raw.get("name")
    if isinstance(name, str) and name.strip():
        return name.strip()
    # A planner that does not name its steps still gets names, because an
    # unnamed generated step is exactly the inspectability hole #679 closed.
    # Derived from position, which is stable within one plan.
    return f"step_{index + 1}"


def validate_plan(
    plan: dict[str, Any],
    *,
    available_tools: Iterable[str],
    permitted_tools: Iterable[str] | None = None,
    max_steps: int = DEFAULT_MAX_STEPS,
) -> ValidatedPlan:
    """Check a plan against §5's contract. Raises `PlanRejected` on any failure.

    Args:
        plan: a planner's output — `{"objective": str, "steps": [...]}`.
        available_tools: every tool the registry actually has. A step naming
            something outside this set can never run.
        permitted_tools: what the host's policy allows, when the caller knows it.
            `None` means "do not check" — an unknown ambient policy is not the
            same as an empty one, and treating it as empty would reject every
            plan on a runtime that simply did not tell us.
        max_steps: the plan's own ceiling.

    Returns a `ValidatedPlan` carrying the narrowed grant (§6).
    """
    findings: list[str] = []

    raw_steps = plan.get("steps") if isinstance(plan, dict) else None
    if not isinstance(raw_steps, list):
        raise PlanRejected(["plan has no 'steps' list"])
    if not raw_steps:
        raise PlanRejected(["plan has no steps"])
    if len(raw_steps) > max_steps:
        findings.append(
            f"plan has {len(raw_steps)} steps, over the ceiling of {max_steps}"
        )

    available = set(available_tools)
    permitted = None if permitted_tools is None else set(permitted_tools)

    steps: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    declared: set[str] = set()

    for index, raw in enumerate(raw_steps):
        if not isinstance(raw, dict):
            findings.append(f"step {index + 1} is not a map")
            continue

        name = _step_name(index, raw)
        if name in seen_names:
            # The graph refuses this too, but refusing here keeps the promise
            # that a rejected plan is rejected *before* anything runs rather
            # than at construction time inside the runtime.
            findings.append(f"duplicate step name '{name}'")
        seen_names.add(name)

        tool = raw.get("tool")
        if not isinstance(tool, str) or not tool.strip():
            findings.append(f"step '{name}' names no tool")
        else:
            tool = tool.strip()
            declared.add(tool)
            if tool not in available:
                findings.append(f"step '{name}' names tool '{tool}', which does not exist")
            elif permitted is not None and tool not in permitted:
                findings.append(
                    f"step '{name}' names tool '{tool}', which the host has not granted"
                )

        # Whether the planner said anything about this step's edges is
        # recorded here, once. An explicit `[]` means "nothing blocks this";
        # an absent key means "did not say", and the bridge falls back to
        # position for the second and not the first. Reconstructing that
        # distinction downstream is impossible once `after` is normalised.
        after_explicit = isinstance(raw, dict) and "after" in raw
        after = raw.get("after", [])
        if after is None:
            after = []
        if isinstance(after, str):
            after = [after]
        if not isinstance(after, list):
            findings.append(f"step '{name}' has a non-list 'after'")
            after = []

        args = raw.get("args", {})
        if not isinstance(args, dict):
            findings.append(f"step '{name}' has non-map 'args'")
            args = {}

        steps.append({
            "name": name,
            "tool": tool if isinstance(tool, str) else "",
            "args": args,
            "after": [a for a in after if isinstance(a, str)],
            "after_explicit": after_explicit,
            "description": raw.get("description"),
        })

    # Edges are checked here rather than left to construction, because a
    # dangling `after` is a *plan* defect: the planner named a step that is not
    # in its own output. Construction would only see a missing dependency value.
    for entry in steps:
        for dep in entry["after"]:
            if dep not in seen_names:
                findings.append(
                    f"step '{entry['name']}' declares after '{dep}', which is not a step in this plan"
                )

    if findings:
        raise PlanRejected(findings)

    return ValidatedPlan(
        steps=steps,
        granted_tools=frozenset(declared),
        objective=plan.get("objective") if isinstance(plan, dict) else None,
    )
