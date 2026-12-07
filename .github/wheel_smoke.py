"""Smoke-test the installed wheel. Run by CI from /tmp, so the checkout can't
shadow it.

Checks py.typed and LICENSE ship, nodus-lang is the only requirement, and the
README's Usage example runs to its documented output against the nodus-lang
that pip resolved. This package emits Nodus source rather than importing much,
so running a plan end to end is the check that the source it emits still
parses and runs.
"""
import importlib.metadata
import importlib.resources

import nodus_workflow_ai

assert "/tmp/wheel-venv/" in nodus_workflow_ai.__file__, nodus_workflow_ai.__file__
assert importlib.resources.files("nodus_workflow_ai").joinpath("py.typed").is_file(), "py.typed missing"
assert any(f.name == "LICENSE" for f in importlib.metadata.files("nodus-workflow-ai")), "LICENSE missing"
requires = [r for r in (importlib.metadata.requires("nodus-workflow-ai") or []) if "extra ==" not in r]
assert [r.split(">")[0].split("=")[0].strip() for r in requires] == ["nodus-lang"], requires

# The README's Usage example.
from nodus import NodusRuntime  # noqa: E402
from nodus.services.tool_runtime import TOOL_REGISTRY, _ensure_registry  # noqa: E402
from nodus_workflow_ai import PlanRejected, run_plan, validate_plan  # noqa: E402


def fetch(url):
    return {"ok": True, "value": f"page at {url}"}


def analyze():
    return {"ok": True, "value": "3 findings"}


_ensure_registry()
for name, handler in {"demo.fetch": fetch, "demo.analyze": analyze}.items():
    TOOL_REGISTRY[name] = {"handler": handler,
                           "spec": {"name": name, "description": name, "parameters": {}}}

raw = {
    "objective": "fetch then analyze",
    "steps": [
        {"name": "fetch", "tool": "demo.fetch", "args": {"url": "https://example.com"}},
        {"name": "analyze", "tool": "demo.analyze"},
    ],
}
plan = validate_plan(raw, available_tools=["demo.fetch", "demo.analyze"])
outcome = run_plan(plan, NodusRuntime(timeout_ms=None))
assert outcome["ok"] is True, outcome
steps = {name: step["value"] for name, step in outcome["result"]["steps"].items()}
assert steps == {"fetch": "page at https://example.com", "analyze": "3 findings"}, steps
assert outcome["parallel_groups"] == [["fetch"], ["analyze"]], outcome["parallel_groups"]

# Validation refuses a tool the host doesn't offer, before anything runs.
try:
    validate_plan({"objective": "x", "steps": [{"tool": "demo.nope"}]},
                  available_tools=["demo.fetch"])
except PlanRejected as rejected:
    assert rejected.findings, "PlanRejected without findings"
else:
    raise AssertionError("an unknown tool was not rejected")

print("ok", importlib.metadata.version("nodus-lang"), nodus_workflow_ai.__file__)
