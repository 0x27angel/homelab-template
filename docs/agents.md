# Agent layer

This documentation describes the agent runtime that inspired this template's
layout. **It is not part of this template**: no agent code, configuration,
memory, skills, credentials or cron jobs are included in this repository.

## Runtime

The agent layer runs on the same host as the Compose stack and uses **Hermes
Agent**, a general-purpose agent runtime. It works through terminal and browser
tools, loads task-scoped skills on demand, keeps a small persistent memory, and
runs scheduled jobs.

## Two roles

Two instances share the runtime, each with a separate profile and its own
memory:

- a **technical role** for infrastructure, code, documentation and incident
  response;
- a **personal-life role** for health, food, recipes, contacts and personal
  planning.

The split keeps personal data out of infrastructure reports and prevents one
profile's context from bleeding into the other. They interact through a shared
kanban board rather than shared memory.

## Building blocks

- **Skills** — reusable procedures loaded only when a task matches them
  (deploy a stack, debug a container, wire an OIDC client).
- **Memory** — compact durable facts about the user and environment, separate
  from task skills.
- **Cron** — scheduled jobs for backups, digests and drift checks; script
  calls are preferred over free-form agent loops when the steps are
  deterministic.
- **Kanban** — a task board for handing work between the profiles and a human
  reviewer, with explicit dependencies and completion handoffs.

## Boundary

The agent layer is deliberately separate from this template: the template is
plain Docker Compose. An agent can operate it the same way a human does —
through the Docker API, files and the ingress — but nothing here depends on
one.
