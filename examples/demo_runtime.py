#!/usr/bin/env python3
"""Run a local demo of the task board and event stream without an API key."""

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent_harness.tasks import TaskManager
from agent_harness.worktrees import EventBus


def print_section(title: str):
    print(f"\n== {title} ==")


def main():
    with tempfile.TemporaryDirectory() as tmp:
        workspace = Path(tmp)
        tasks = TaskManager(workspace / ".tasks")
        events = EventBus(workspace / ".worktrees" / "events.jsonl")

        print_section("Create a task graph")
        backend = json.loads(tasks.create("Implement auth token refresh", "Add retry-safe refresh flow."))
        frontend = json.loads(tasks.create("Wire login UI to auth refresh", "Depends on backend auth flow."))
        tasks.update(frontend["id"], add_blocked_by=[backend["id"]])
        print(tasks.list_all())

        print_section("Claim and bind an isolated execution lane")
        tasks.claim(backend["id"], "lead")
        tasks.bind_worktree(backend["id"], "auth-refresh", "lead")
        events.emit(
            "worktree.create.after",
            task={"id": backend["id"], "status": "in_progress"},
            worktree={"name": "auth-refresh", "status": "active"},
        )
        print(tasks.get(backend["id"]))

        print_section("Complete the task and unblock dependent work")
        tasks.update(backend["id"], status="completed")
        events.emit(
            "task.completed",
            task={"id": backend["id"], "status": "completed"},
            worktree={"name": "auth-refresh"},
        )
        print(tasks.list_all())

        print_section("Recent lifecycle events")
        print(events.list_recent())


if __name__ == "__main__":
    main()
