"""nodus-workflow-ai — run a generated plan as a Nodus graph (#93).

Design record: `docs/design/v5/07-generated-plans.md` in the nodus-lang repo.

What this is **not**: a planner (`nodus-agent` has two), an executor
(`run_graph` is the executor), or a loop (`goal … over … until` is the loop).
The execution substrate already exists; what was missing is the bridge between a
planner's flat list of steps and a DAG, and a contract for what is checked
before a generated plan runs.

Two things carry the weight:

* `validate_plan` — the whole plan is checked **before any step runs**. A plan
  that will fail at step 7 is rejected at step 0, while the run has not touched
  the world yet.
* the narrowed grant — a plan runs under the tools it *declared*, not the host's
  ambient policy. `run_plan` refuses a plan whose steps name a tool outside its
  `granted_tools`, and runs it under `narrowed_policy`, which refuses any tool
  call outside the grant even where the host would have allowed it.
"""

from .bridge import narrowed_policy, plan_to_steps, resolve_edges, run_plan
from .validation import (
    DEFAULT_MAX_STEPS,
    PlanRejected,
    ValidatedPlan,
    validate_plan,
)

__all__ = [
    "DEFAULT_MAX_STEPS",
    "PlanRejected",
    "ValidatedPlan",
    "narrowed_policy",
    "plan_to_steps",
    "resolve_edges",
    "run_plan",
    "validate_plan",
]
