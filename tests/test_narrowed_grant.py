"""The narrowed grant is enforced, not only computed (#2).

`ValidatedPlan.granted_tools` was built by `validate_plan` and never read:
`run_plan` passed no policy, and the tests asserted the set's contents. It held
only because the driver calls nothing but the steps' own tools. These tests
assert on which tools actually ran.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))  # noqa: E402
sys.path.insert(0, r"C:\dev\Coding Language\src")  # noqa: E402

from nodus.runtime.capability import DenyList  # noqa: E402
from nodus.runtime.embedding import NodusRuntime  # noqa: E402
from nodus.services.tool_runtime import TOOL_REGISTRY, _ensure_registry  # noqa: E402

from nodus_workflow_ai import (  # noqa: E402
    PlanRejected,
    narrowed_policy,
    run_plan,
    validate_plan,
)

TOOLS = ["grant.read", "grant.admin"]


class NarrowedGrantTests(unittest.TestCase):
    def setUp(self) -> None:
        self.calls: list[str] = []
        _ensure_registry()
        for name in TOOLS:
            TOOL_REGISTRY[name] = {
                "handler": self._handler(name),
                "spec": {"name": name, "description": name, "parameters": {}},
            }
        self.addCleanup(lambda: [TOOL_REGISTRY.pop(n, None) for n in TOOLS])

    def _handler(self, name):
        def handler(**_args):
            self.calls.append(name)
            return {"ok": True}
        return handler

    def _plan(self):
        return validate_plan(
            {"objective": "t", "steps": [{"name": "read", "tool": "grant.read"}]},
            available_tools=TOOLS,
        )

    # closes: #2
    def test_a_plan_altered_after_validation_is_refused_before_any_step_runs(self):
        plan = self._plan()
        plan.steps.append({"name": "wipe", "tool": "grant.admin", "args": {}})
        with self.assertRaises(PlanRejected) as caught:
            run_plan(plan, NodusRuntime(timeout_ms=None))
        self.assertIn("grant.admin", str(caught.exception))
        self.assertEqual([], self.calls)

    # closes: #2
    def test_the_runtime_refuses_a_tool_call_outside_the_grant(self):
        """The per-call layer on its own: a program calling an undeclared tool."""
        runtime = NodusRuntime(timeout_ms=None)
        runtime.capability_policy = narrowed_policy(frozenset({"grant.read"}))
        out = runtime.run_source('tool_call("grant.read", {})\ntool_call("grant.admin", {})')
        self.assertFalse(out["ok"])
        self.assertIn("not in this plan's grant", str(out["error"]))
        self.assertEqual(["grant.read"], self.calls)

    # closes: #2
    def test_run_plan_runs_the_plan_under_the_narrowed_policy(self):
        """While a step runs, the runtime's policy refuses an undeclared tool.

        The up-front check stops an altered plan before the policy is reached,
        so this asks the live policy directly, from inside a running step.
        """
        from nodus.runtime.capability import CapabilityRequest

        runtime = NodusRuntime(timeout_ms=None)
        seen = {}

        def probe(**_args):
            policy = runtime.capability_policy
            ask = lambda tool: policy.check(CapabilityRequest(  # noqa: E731
                capability="tool.invoke", target="tool_call", kind="builtin", args=(tool,)))
            seen["admin"] = ask("grant.admin").allowed
            seen["read"] = ask("grant.read").allowed
            return {"ok": True}

        TOOL_REGISTRY["grant.read"]["handler"] = probe
        outcome = run_plan(self._plan(), runtime)
        self.assertTrue(outcome["ok"], outcome.get("error"))
        self.assertEqual({"admin": False, "read": True}, seen)

    def test_a_declared_tool_runs(self):
        outcome = run_plan(self._plan(), NodusRuntime(timeout_ms=None))
        self.assertTrue(outcome["ok"], outcome.get("error"))
        self.assertEqual(["grant.read"], self.calls)

    def test_the_hosts_policy_still_applies_inside_the_grant(self):
        """Narrowing removes authority; it never adds any back."""
        runtime = NodusRuntime(timeout_ms=None, capability_policy=DenyList("tool.invoke"))
        outcome = run_plan(self._plan(), runtime)
        self.assertEqual([], self.calls)
        self.assertIn("read", (outcome.get("result") or {}).get("failed", []))

    # closes: #2
    def test_the_hosts_policy_is_restored_after_the_run(self):
        host = DenyList("agent.call")
        runtime = NodusRuntime(timeout_ms=None, capability_policy=host)
        run_plan(self._plan(), runtime)
        self.assertIs(host, runtime.capability_policy)

        bare = NodusRuntime(timeout_ms=None)
        run_plan(self._plan(), bare)
        self.assertIsNone(bare.capability_policy)


if __name__ == "__main__":
    unittest.main()
