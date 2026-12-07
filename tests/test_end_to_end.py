"""A generated plan actually runs as a Nodus graph — criterion 1, end to end.

The unit tests next door check the contract; this checks the substrate claim the
whole design rests on: that `task` / `graph` / `run_graph` already execute a
plan built from data, so the library needs a bridge rather than an executor.

It also proves the two properties a generated graph was previously missing — its
own step names in the result map, and real parallelism from declared edges —
which only became true with nodus-lang #679.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))  # noqa: E402

from nodus.runtime.embedding import NodusRuntime  # noqa: E402
from nodus.services.tool_runtime import TOOL_REGISTRY, _ensure_registry  # noqa: E402

from nodus_workflow_ai import run_plan, validate_plan  # noqa: E402


class _Recorder:
    """Tools that record the order they ran in.

    The order is what makes "did nothing run before the rejection" and "did
    these two run in parallel" answerable. A verdict alone answers neither.
    """

    def __init__(self) -> None:
        self.calls: list[str] = []

    def tool(self, name: str):
        def handler(**args):
            self.calls.append(name)
            return {"ok": True, "value": name}
        return handler


def _register(recorder: _Recorder, names: list[str]) -> None:
    _ensure_registry()
    for name in names:
        TOOL_REGISTRY[name] = {
            "handler": recorder.tool(name),
            "spec": {"name": name, "description": name, "parameters": {}},
        }


class EndToEndTests(unittest.TestCase):
    def setUp(self) -> None:
        self.recorder = _Recorder()
        self.names = ["plan.fetch", "plan.analyze", "plan.report"]
        _register(self.recorder, self.names)
        self.addCleanup(self._unregister)

    def _unregister(self) -> None:
        for name in self.names:
            TOOL_REGISTRY.pop(name, None)

    def _run(self, *steps):
        plan = validate_plan(
            {"objective": "test", "steps": list(steps)},
            available_tools=self.names,
        )
        runtime = NodusRuntime(timeout_ms=None)
        return run_plan(plan, runtime)

    def test_a_sequential_plan_runs_every_step_in_order(self):
        outcome = self._run(
            {"name": "fetch", "tool": "plan.fetch"},
            {"name": "analyze", "tool": "plan.analyze"},
            {"name": "report", "tool": "plan.report"},
        )
        self.assertTrue(outcome["ok"], outcome.get("error"))
        self.assertEqual(["plan.fetch", "plan.analyze", "plan.report"], self.recorder.calls)

    def test_the_result_carries_the_plans_own_step_names(self):
        """Criterion 1, and the half that was empty before nodus-lang #679: the
        per-step results were computed and discarded."""
        outcome = self._run(
            {"name": "fetch", "tool": "plan.fetch"},
            {"name": "analyze", "tool": "plan.analyze"},
        )
        self.assertTrue(outcome["ok"], outcome.get("error"))
        steps = (outcome.get("result") or {}).get("steps") or {}
        self.assertIn("fetch", steps)
        self.assertIn("analyze", steps)

    def test_declared_edges_produce_a_real_dag_not_a_chain(self):
        """Criterion 3, and `parallel_groups` is what proves it.

        A first version of this asserted the *call order* — root first, then the
        two branches in any order. That cannot fail: a serial chain
        fetch->analyze->report produces exactly that order too. Watching the
        order a diamond runs in cannot distinguish it from a chain, so the
        assertion has to be on the shape the scheduler was given.
        """
        outcome = self._run(
            {"name": "fetch", "tool": "plan.fetch", "after": []},
            {"name": "analyze", "tool": "plan.analyze", "after": ["fetch"]},
            {"name": "report", "tool": "plan.report", "after": ["fetch"]},
        )
        self.assertTrue(outcome["ok"], outcome.get("error"))
        groups = outcome["parallel_groups"]
        self.assertEqual(2, len(groups), f"expected two levels, got {groups}")
        self.assertEqual(["fetch"], groups[0])
        self.assertEqual({"analyze", "report"}, set(groups[1]),
                         "the two branches were serialised into separate levels")

    def test_an_unannotated_plan_really_is_a_chain(self):
        """The control for the test above. Without declared edges the fallback
        is a sequence, and `parallel_groups` shows three levels rather than two
        — so the previous test is measuring the edges, not the substrate."""
        outcome = self._run(
            {"name": "fetch", "tool": "plan.fetch"},
            {"name": "analyze", "tool": "plan.analyze"},
            {"name": "report", "tool": "plan.report"},
        )
        self.assertTrue(outcome["ok"], outcome.get("error"))
        self.assertEqual(3, len(outcome["parallel_groups"]), outcome["parallel_groups"])

    def test_a_failing_tool_surfaces_as_a_failed_step_by_name(self):
        """A generated run reports failure the way a declared one does."""
        def boom(**args):
            return {"ok": False, "error": "tool exploded"}

        TOOL_REGISTRY["plan.boom"] = {"handler": boom, "spec": {"name": "plan.boom"}}
        self.addCleanup(lambda: TOOL_REGISTRY.pop("plan.boom", None))

        plan = validate_plan(
            {"objective": "t", "steps": [{"name": "explode", "tool": "plan.boom"}]},
            available_tools=["plan.boom"],
        )
        outcome = run_plan(plan, NodusRuntime(timeout_ms=None))
        # Through 0.2.0 this only asserted "explode" in str(result), which the
        # step's name satisfied whatever its status; the step was "completed"
        # and the run ok (#6).
        self.assertFalse(outcome["ok"])
        self.assertEqual(["explode"], outcome["result"]["failed"])
        self.assertEqual({"explode": "failed"}, outcome["result"]["statuses"])
        self.assertEqual({"explode": {"ok": False, "error": "tool exploded"}},
                         outcome["failures"])

    def test_nothing_runs_when_the_plan_is_rejected(self):
        """Criterion 2 against the real substrate, not just the validator."""
        from nodus_workflow_ai import PlanRejected

        with self.assertRaises(PlanRejected):
            plan = validate_plan(
                {"objective": "t", "steps": [
                    {"name": "ok", "tool": "plan.fetch"},
                    {"name": "bad", "tool": "plan.missing"},
                ]},
                available_tools=self.names,
            )
            run_plan(plan, NodusRuntime(timeout_ms=None))

        self.assertEqual([], self.recorder.calls, "a tool ran before the plan was rejected")


if __name__ == "__main__":
    unittest.main()
