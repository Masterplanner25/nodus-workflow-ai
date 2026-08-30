"""The five success criteria from `07-generated-plans.md` §10.

Two of them (2 and 4) are called out in the design as needing **source-level or
negative** assertions rather than behavioural ones, because both pass
accidentally against a plan that happens not to exercise them:

* a plan naming a missing tool must be rejected **before any step runs** — a test
  that only checks `ok is False` passes on an implementation that rejects at the
  failing step, which is the thing being ruled out;
* a plan attempting a tool it did not declare must be refused **even when the
  host's ambient policy would allow it** — a test run against a host that
  forbids the tool anyway proves nothing about the narrowing.

So both are asserted by observing what ran, not by observing the verdict.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))  # noqa: E402
sys.path.insert(0, r"C:\dev\Coding Language\src")  # noqa: E402

from nodus.runtime.embedding import NodusRuntime  # noqa: E402

from nodus_workflow_ai import (  # noqa: E402
    PlanRejected,
    plan_to_steps,
    resolve_edges,
    run_plan,
    validate_plan,
)

TOOLS = ["fetch", "analyze", "report"]


def _plan(*steps, objective="do the thing"):
    return {"objective": objective, "steps": list(steps), "planner": "test"}


def _runtime(recorder: list) -> NodusRuntime:
    """A runtime whose tools record the order they ran in.

    The recorder is what makes criteria 2 and 4 falsifiable: an empty list is
    proof that nothing touched the world, which `ok is False` alone is not.
    """
    runtime = NodusRuntime(timeout_ms=None)
    for name in TOOLS:
        runtime.register_function(
            f"tool_{name}", (lambda n: (lambda: recorder.append(n) or n))(name), arity=0
        )
    return runtime


class Criterion1_PlanRunsWithItsOwnNames(unittest.TestCase):
    def test_a_validated_plan_carries_its_step_names(self):
        plan = validate_plan(
            _plan(
                {"name": "fetch", "tool": "fetch"},
                {"name": "analyze", "tool": "analyze"},
            ),
            available_tools=TOOLS,
        )
        self.assertEqual(["fetch", "analyze"], [s["name"] for s in plan.steps])

    def test_an_unnamed_step_still_gets_a_name(self):
        """A planner that does not name its steps still produces an inspectable
        graph — an unnamed generated step is the hole #679 closed."""
        plan = validate_plan(_plan({"tool": "fetch"}), available_tools=TOOLS)
        self.assertEqual(["step_1"], [s["name"] for s in plan.steps])


class Criterion2_RejectedBeforeAnyStepRuns(unittest.TestCase):
    """The rule: a plan that will fail at step 7 is rejected at step 0."""

    def test_a_missing_tool_is_rejected(self):
        with self.assertRaises(PlanRejected) as caught:
            validate_plan(
                _plan({"name": "a", "tool": "fetch"}, {"name": "b", "tool": "nope"}),
                available_tools=TOOLS,
            )
        self.assertIn("does not exist", str(caught.exception))

    def test_nothing_ran_before_the_rejection(self):
        """The assertion the design asks for. `ok is False` would pass on an
        implementation that rejects at the failing step; an empty recorder is
        what proves the world was untouched."""
        ran: list[str] = []
        runtime = _runtime(ran)
        raw = _plan({"name": "a", "tool": "fetch"}, {"name": "b", "tool": "nope"})

        with self.assertRaises(PlanRejected):
            validated = validate_plan(raw, available_tools=TOOLS)
            run_plan(validated, runtime)

        self.assertEqual([], ran, "a step ran before the plan was rejected")

    def test_every_finding_is_reported_not_just_the_first(self):
        """A planner emitting one bad name has probably emitted several."""
        with self.assertRaises(PlanRejected) as caught:
            validate_plan(
                _plan({"name": "a", "tool": "nope"}, {"name": "b", "tool": "alsonope"}),
                available_tools=TOOLS,
            )
        self.assertEqual(2, len(caught.exception.findings), caught.exception.findings)

    def test_an_ungranted_tool_is_rejected_before_running(self):
        with self.assertRaises(PlanRejected) as caught:
            validate_plan(
                _plan({"name": "a", "tool": "report"}),
                available_tools=TOOLS,
                permitted_tools=["fetch", "analyze"],
            )
        self.assertIn("has not granted", str(caught.exception))

    def test_an_unknown_ambient_policy_is_not_an_empty_one(self):
        """`permitted_tools=None` means "do not check". Treating it as an empty
        set would reject every plan on a runtime that simply did not say."""
        plan = validate_plan(_plan({"name": "a", "tool": "report"}), available_tools=TOOLS)
        self.assertEqual(frozenset({"report"}), plan.granted_tools)

    def test_a_dangling_after_is_a_plan_defect(self):
        """The planner named a step that is not in its own output. Construction
        would only ever see a missing dependency value."""
        with self.assertRaises(PlanRejected) as caught:
            validate_plan(
                _plan({"name": "a", "tool": "fetch", "after": ["ghost"]}),
                available_tools=TOOLS,
            )
        self.assertIn("not a step in this plan", str(caught.exception))

    def test_a_plan_over_the_ceiling_is_rejected(self):
        big = _plan(*[{"name": f"s{i}", "tool": "fetch"} for i in range(5)])
        with self.assertRaises(PlanRejected) as caught:
            validate_plan(big, available_tools=TOOLS, max_steps=3)
        self.assertIn("over the ceiling", str(caught.exception))


class Criterion3_DeclaredEdgesGiveParallelism(unittest.TestCase):
    def test_declared_edges_are_used(self):
        plan = validate_plan(
            _plan(
                {"name": "fetch", "tool": "fetch", "after": []},
                {"name": "analyze", "tool": "analyze", "after": ["fetch"]},
                {"name": "report", "tool": "report", "after": ["fetch"]},
            ),
            available_tools=TOOLS,
        )
        edges = {s["name"]: s["after"] for s in plan_to_steps(plan)}
        self.assertEqual([], edges["fetch"])
        self.assertEqual(["fetch"], edges["analyze"])
        self.assertEqual(["fetch"], edges["report"],
                         "two steps behind one root should not have been serialised")

    def test_a_plan_with_no_edges_falls_back_to_a_sequence(self):
        """Fallback A. A sequence is a correct DAG, just a narrow one — so a
        planner that has not learned to emit edges still runs."""
        plan = validate_plan(
            _plan(
                {"name": "one", "tool": "fetch"},
                {"name": "two", "tool": "analyze"},
                {"name": "three", "tool": "report"},
            ),
            available_tools=TOOLS,
        )
        edges = {s["name"]: s["after"] for s in plan_to_steps(plan)}
        self.assertEqual([], edges["one"])
        self.assertEqual(["one"], edges["two"])
        self.assertEqual(["two"], edges["three"])

    def test_an_explicit_empty_after_is_a_root_not_a_silence(self):
        """The distinction decision B rests on. `"after": []` says *nothing
        blocks this*; an absent key says *did not say*. Collapsing them would
        make a planner unable to declare parallelism without annotating every
        step it forgot."""
        plan = validate_plan(
            _plan(
                {"name": "one", "tool": "fetch"},
                {"name": "two", "tool": "analyze", "after": []},
            ),
            available_tools=TOOLS,
        )
        edges = {s["name"]: s["after"] for s in plan_to_steps(plan)}
        self.assertEqual([], edges["two"], "an explicit root was serialised behind step 1")

    def test_the_fallback_is_per_step_not_per_plan(self):
        """A plan may annotate some steps and not others. Falling back for the
        whole plan because one step was silent would discard the edges the
        planner did emit."""
        plan = validate_plan(
            _plan(
                {"name": "one", "tool": "fetch"},
                {"name": "two", "tool": "analyze"},
                {"name": "three", "tool": "report", "after": ["one"]},
            ),
            available_tools=TOOLS,
        )
        edges = {s["name"]: s["after"] for s in plan_to_steps(plan)}
        self.assertEqual(["one"], edges["three"])
        self.assertEqual(["one"], edges["two"], "the un-annotated step lost its fallback")


class Criterion4_TheGrantIsNarrowedToTheDeclaration(unittest.TestCase):
    """§6. A plan runs under the tools it declared, not the ambient policy."""

    def test_the_grant_is_exactly_what_the_plan_declared(self):
        plan = validate_plan(
            _plan({"name": "a", "tool": "fetch"}, {"name": "b", "tool": "analyze"}),
            available_tools=TOOLS,
        )
        self.assertEqual(frozenset({"fetch", "analyze"}), plan.granted_tools)

    def test_a_tool_the_host_allows_is_still_not_granted_unless_declared(self):
        """The assertion the design singles out. The host permits all three
        tools; the plan declares one; the grant is one. A test where the host
        forbade `report` anyway would prove nothing about narrowing."""
        plan = validate_plan(
            _plan({"name": "a", "tool": "fetch"}),
            available_tools=TOOLS,
            permitted_tools=TOOLS,          # the host allows everything
        )
        self.assertNotIn("report", plan.granted_tools)
        self.assertNotIn("analyze", plan.granted_tools)
        self.assertEqual(frozenset({"fetch"}), plan.granted_tools)

    def test_the_grant_comes_from_the_same_traversal_that_validated(self):
        """A grant derived elsewhere could disagree with the list that was
        checked — which is the whole failure mode this avoids."""
        plan = validate_plan(
            _plan({"name": "a", "tool": "fetch"}, {"name": "b", "tool": "fetch"}),
            available_tools=TOOLS,
        )
        self.assertEqual(frozenset({"fetch"}), plan.granted_tools)


class Criterion5_NoFalseStaticGuarantee(unittest.TestCase):
    """§5.1. Nothing here claims a generated plan's goal is statically checked."""

    def test_validation_does_not_claim_reachability(self):
        import nodus_workflow_ai.validation as validation

        source = validation.__doc__ or ""
        self.assertIn("goal satisfiability", source)
        self.assertIn("not", source.lower())

    def test_no_reachability_check_exists(self):
        """Asserting the absence, because the tempting fix — synthesising
        checkpoint labels so the existing check passes — would produce a check
        that cannot fail, which reads as a guarantee."""
        import nodus_workflow_ai.validation as validation

        names = [n for n in dir(validation) if "reach" in n.lower()]
        self.assertEqual([], names)


class EdgeResolutionUnitTests(unittest.TestCase):
    def test_resolve_edges_leaves_the_first_step_a_root(self):
        plan = validate_plan(_plan({"name": "only", "tool": "fetch"}), available_tools=TOOLS)
        self.assertEqual([], resolve_edges(plan)[0]["after"])


if __name__ == "__main__":
    unittest.main()
