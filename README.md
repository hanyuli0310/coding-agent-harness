# Agent Harness

A modular coding-agent harness that gives a language model a controlled workspace, tool execution, task persistence, background jobs, teammate coordination, and task-scoped git worktrees.

This project is organized as a runtime package, not a collection of lesson scripts. The maintained implementation lives in `agent_harness/`; the small archive under `archive/learning/` keeps English-only reference material from the original build history.

## What It Does

- Runs a tool-using agent loop over Anthropic-compatible chat models.
- Provides workspace tools for shell commands, file reads, file writes, and exact-text edits.
- Tracks multi-step work in a persistent `.tasks/` task board.
- Runs long shell commands in background threads and feeds completion notifications back into the conversation.
- Supports subagents and persistent teammates with JSONL inboxes.
- Coordinates shutdown and plan review with request IDs.
- Creates task-scoped git worktrees for isolated execution lanes.
- Loads domain skills from local `SKILL.md` files on demand.

## Demo

Run the local demo without an API key:

```sh
python examples/demo_runtime.py
```

It demonstrates the persistent task board, dependency unblocking, worktree binding metadata, and lifecycle event stream:

```text
== Create a task graph ==
[ ] #1: Implement auth token refresh
[ ] #2: Wire login UI to auth refresh blocked_by=[1]

== Complete the task and unblock dependent work ==
[x] #1: Implement auth token refresh @lead wt=auth-refresh
[ ] #2: Wire login UI to auth refresh
```

See the full walkthrough in [docs/demo.md](docs/demo.md).

The demo intentionally avoids model calls so reviewers can run it immediately. The full CLI uses your configured Anthropic-compatible API credentials.

## Architecture

```text
agent_harness/
  base.py        Core tools, context compression, background jobs, messaging, team runtime
  tasks.py       Persistent task board and task/worktree binding
  worktrees.py   Git worktree lifecycle, event stream, isolated command execution
  cli.py         Anthropic-compatible CLI runtime and tool registry

agents/
  mini_cc.py     Compatibility entrypoint
  s_full.py      Compatibility entrypoint

examples/
  demo_runtime.py  API-free runtime demo

docs/
  demo.md       Demo walkthrough

archive/
  learning/      English-only historical scripts and docs
```

## Quick Start

```sh
git clone <your-repo-url>
cd agent-harness
pip install -r requirements.txt
cp .env.example .env
```

Set these values in `.env`:

```sh
ANTHROPIC_API_KEY=replace_with_your_key
MODEL_ID=claude-3-5-sonnet-latest
```

Run the CLI:

```sh
python -m agent_harness.cli
```

Compatibility entrypoints are also available:

```sh
python agents/mini_cc.py
python agents/s_full.py
```

## CLI Commands

```text
/help       Show commands
/status     Show runtime configuration
/tasks      List persistent tasks
/team       List teammate runtimes
/inbox      Read lead inbox
/worktrees  List tracked worktrees
/events     Show recent worktree lifecycle events
/compact    Compress conversation context
/trace      Toggle verbose tool logging
/exit       Quit
```

## Tool Surface

The runtime exposes tools for:

- Workspace actions: `bash`, `read_file`, `write_file`, `edit_file`
- Planning: `TodoWrite`, `task_create`, `task_get`, `task_update`, `task_list`
- Knowledge: `load_skill`
- Delegation: `task`, `spawn_teammate`, `send_message`, `broadcast`, `read_inbox`
- Runtime control: `background_run`, `check_background`, `compress`
- Governance: `shutdown_request`, `plan_approval`
- Isolation: `worktree_create`, `worktree_run`, `worktree_status`, `worktree_keep`, `worktree_remove`, `worktree_events`

## Tests

```sh
python -m pytest -q
```

## Project Scope

This harness is intentionally small enough to read end to end, but the package structure mirrors the shape of a production agent runtime: a core loop, a tool registry, durable task state, message passing, and isolated execution contexts.

The repository is English-only across maintained code, comments, tests, README, and retained archive material.

## License

MIT
