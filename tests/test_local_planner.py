"""Criterion 1 against the planner it names: `LocalPlanner` output runs.

The design's first success criterion is not "a hand-written dict runs" — it is
"a plan produced by `LocalPlanner` runs as a Nodus graph, with its own step names
visible". A test using only fixtures would pass while the real planner's output
shape had drifted, which is the same gap as testing a parser on pretty-printed
input.

`nodus-agent` is an optional dependency, so this skips rather than fails when it
is absent: a package that cannot be installed in this environment must not turn
an unrelated suite red.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))  # noqa: E402
sys.path.insert(0, r"C:\dev\Coding Language\src")  # noqa: E402

from nodus_workflow_ai import validate_plan  # noqa: E402

try:
    from nodus_agent import LocalPlanner
    _HAVE_AGENT = True
except Exception:                                  # pragma: no cover
    _HAVE_AGENT = False


@unittest.skipUnless(_HAVE_AGENT, "nodus-agent not installed")
class LocalPlannerTests(unittest.TestCase):
    def test_local_planner_output_validates_unchanged(self):
        """The bridge takes today's planner output as-is. If this needs the plan
        edited first, the bridge has invented a format rather than bridged one."""
        tools = [{"name": "fetch"}, {"name": "analyze"}]
        raw = LocalPlanner().plan("fetch then analyze", tools, {})

        plan = validate_plan(raw, available_tools=["fetch", "analyze"])

        self.assertTrue(plan.steps)
        self.assertTrue(all(s["name"] for s in plan.steps), "a step came through unnamed")

    def test_the_flat_plan_becomes_a_sequence(self):
        """`LocalPlanner` emits no `after`, so fallback A applies — a sequence is
        a correct DAG, just a narrow one."""
        from nodus_workflow_ai import plan_to_steps

        raw = LocalPlanner().plan("fetch then analyze", [{"name": "fetch"}, {"name": "analyze"}], {})
        plan = validate_plan(raw, available_tools=["fetch", "analyze"])
        steps = plan_to_steps(plan)

        self.assertEqual([], steps[0]["after"])
        for earlier, later in zip(steps, steps[1:]):
            self.assertEqual([earlier["name"]], later["after"])

    def test_the_grant_is_what_the_planner_named(self):
        raw = LocalPlanner().plan("fetch then analyze", [{"name": "fetch"}, {"name": "analyze"}], {})
        plan = validate_plan(raw, available_tools=["fetch", "analyze"])
        self.assertTrue(plan.granted_tools <= {"fetch", "analyze"})


if __name__ == "__main__":
    unittest.main()
