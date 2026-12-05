# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Versioning: [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [Unreleased]

---

## [0.2.0] — 2026-12-05

**A call that worked can now fail**: `run_plan` raises `PlanRejected` for a
plan whose steps name a tool outside its `granted_tools`. A plan straight from
`validate_plan` never does; one altered after validation, or built by hand,
can. That is why this is a minor.

### Fixed

- **#2: The narrowed grant was computed but never enforced.** `validate_plan`
  built `ValidatedPlan.granted_tools` and nothing read it: `run_plan` passed no
  policy to the runtime. The grant held only because the driver calls nothing
  but the steps' own tools. Now there are two layers:
  - before anything runs, every step's tool must be in `granted_tools`, or
    `run_plan` raises `PlanRejected`;
  - for the duration of the run, the runtime's `capability_policy` is wrapped
    in `narrowed_policy`, which refuses any tool call outside the grant and
    defers everything else to the host's policy (it can only remove
    authority). The host's policy is restored afterwards.

  `run_plan` sets the narrowed policy on the runtime it is given, so do not
  share that runtime with a concurrent run while a plan is running.

### Added

- `narrowed_policy(granted_tools, inner=None)`, the `CapabilityPolicy` above.

---

## [0.1.0] — 2026-08-30

Initial release (nodus-lang #93): `validate_plan` checks a generated plan
before any step runs; `run_plan` turns it into a Nodus graph, with edges from
each step's `after` or, failing that, its position.
