# Security Policy

## Supported versions

Fixes go into a new release of the latest minor version. They are not backported.

| Version | Supported |
|---|---|
| 0.3.x | Yes |
| 0.2.x | No: a step whose tool fails counts as completed, its dependents still run, and the run reports `ok: True` (#6) |
| 0.1.x | No: the narrowed grant (`granted_tools`) is computed but never enforced, so a plan can call a tool it never declared (#2) |

## Reporting a vulnerability

Please **do not** open a public GitHub issue for security vulnerabilities.

Report privately to: **shawnknight@the-master-plan.com**

Include a description, steps to reproduce, and potential impact.
You will receive a response within 72 hours.
