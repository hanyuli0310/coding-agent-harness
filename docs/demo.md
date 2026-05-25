# Demo

This demo runs locally without an API key. It shows the durable task board, task dependencies, task ownership, worktree binding metadata, and lifecycle events.

```sh
python examples/demo_runtime.py
```

Expected output:

```text
== Create a task graph ==
[ ] #1: Implement auth token refresh
[ ] #2: Wire login UI to auth refresh blocked_by=[1]

== Claim and bind an isolated execution lane ==
{
  "id": 1,
  "subject": "Implement auth token refresh",
  "description": "Add retry-safe refresh flow.",
  "status": "in_progress",
  "owner": "lead",
  "blockedBy": [],
  "worktree": "auth-refresh"
}

== Complete the task and unblock dependent work ==
[x] #1: Implement auth token refresh @lead wt=auth-refresh
[ ] #2: Wire login UI to auth refresh

== Recent lifecycle events ==
[
  {
    "event": "worktree.create.after",
    "task": {
      "id": 1,
      "status": "in_progress"
    },
    "worktree": {
      "name": "auth-refresh",
      "status": "active"
    }
  },
  {
    "event": "task.completed",
    "task": {
      "id": 1,
      "status": "completed"
    },
    "worktree": {
      "name": "auth-refresh"
    }
  }
]
```

The full CLI adds model-backed tool use, file editing, background jobs, subagents, teammates, and real git worktree execution:

```sh
python -m agent_harness.cli
```
