"""#6: a step whose tool fails is a failed step. Its dependents don't run,
independent steps still do, and run_plan's `ok` is True only if every step
completed. `failures` says why each failed step failed."""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))  # noqa: E402

from nodus import NodusRuntime  # noqa: E402
from nodus.runtime.capability import CapabilityDecision, CapabilityPolicy  # noqa: E402
from nodus.services.tool_runtime import TOOL_REGISTRY, _ensure_registry  # noqa: E402

from nodus_workflow_ai import run_plan, validate_plan  # noqa: E402


class _DenyTools(CapabilityPolicy):
    def check(self, request):
        if request.target == "tool_call":
            return CapabilityDecision.deny("no tools here")
        return CapabilityDecision.allow()


class FailedStepTests(unittest.TestCase):
    def setUp(self):
        _ensure_registry()
        self.ran = []
        tools = {
            "fs.fails": lambda: self._mark("fails", {"ok": False, "error": "tool exploded"}),
            "fs.raises": self._raises,
            "fs.after": lambda: self._mark("after", {"ok": True, "value": "ran anyway"}),
            "fs.side": lambda: self._mark("side", {"ok": True, "value": "independent"}),
        }
        for name, handler in tools.items():
            TOOL_REGISTRY[name] = {"handler": handler,
                                   "spec": {"name": name, "description": name, "parameters": {}}}
            self.addCleanup(TOOL_REGISTRY.pop, name, None)

    def _mark(self, name, result):
        self.ran.append(name)
        return result

    def _raises(self):
        self.ran.append("raises")
        raise RuntimeError("boom")

    def _run(self, first_tool, runtime=None):
        plan = validate_plan({"objective": "t", "steps": [
            {"name": "first", "tool": first_tool, "after": []},
            {"name": "second", "tool": "fs.after", "after": ["first"]},
            {"name": "other", "tool": "fs.side", "after": []},
        ]}, available_tools=["fs.fails", "fs.raises", "fs.after", "fs.side"])
        return run_plan(plan, runtime or NodusRuntime(timeout_ms=None))

    def _assert_failed_first(self, outcome):
        result = outcome["result"]
        self.assertFalse(outcome["ok"])
        self.assertEqual(
            {"first": "failed", "second": "upstream_failed", "other": "completed"},
            result["statuses"])
        self.assertEqual(["first"], result["failed"])
        self.assertNotIn("after", self.ran)                  # the dependent didn't run
        self.assertIn("side", self.ran)                      # the independent step did
        self.assertEqual({"other"}, set(result["steps"]))
        self.assertIn("first", outcome["error"])
        self.assertIn("second", outcome["error"])

    def test_a_tool_returning_ok_false_fails_its_step(self):
        # The issue's first case. Through 0.2.0: both "completed", ok True,
        # and "after" ran.
        outcome = self._run("fs.fails")
        self._assert_failed_first(outcome)
        self.assertEqual({"first": {"ok": False, "error": "tool exploded"}}, outcome["failures"])

    def test_a_tool_that_raises_fails_its_step(self):
        outcome = self._run("fs.raises")
        self._assert_failed_first(outcome)
        failure = outcome["failures"]["first"]
        self.assertFalse(failure["ok"])
        self.assertEqual("boom", failure["errors"][0]["message"])

    def test_a_refused_step_is_reported_the_same_way(self):
        outcome = self._run("fs.fails", NodusRuntime(timeout_ms=None, capability_policy=_DenyTools()))
        result = outcome["result"]
        self.assertFalse(outcome["ok"])
        self.assertEqual({"first", "other"}, set(result["failed"]))
        self.assertEqual("upstream_failed", result["statuses"]["second"])
        self.assertEqual([], self.ran)
        self.assertEqual({"ok": False, "error": "Blocked: no tools here"},
                         outcome["failures"]["first"])

    def test_all_steps_completing_is_ok_with_no_failures(self):
        outcome = self._run("fs.side")
        self.assertTrue(outcome["ok"], outcome.get("error"))
        self.assertEqual({}, outcome["failures"])
        self.assertNotIn("error", outcome)
        self.assertEqual(["side", "side", "after"], self.ran)


if __name__ == "__main__":
    unittest.main()
