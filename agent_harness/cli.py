#!/usr/bin/env python3
"""Command-line entrypoint for the agent harness."""

import json
import os
import re
import subprocess
import time
from pathlib import Path

try:
    import readline

    readline.parse_and_bind("set bind-tty-special-chars off")
    readline.parse_and_bind("set input-meta on")
    readline.parse_and_bind("set output-meta on")
    readline.parse_and_bind("set convert-meta off")
    readline.parse_and_bind("set enable-meta-keybindings on")
except ImportError:
    pass

from anthropic import Anthropic
from dotenv import load_dotenv

from agent_harness import base
from agent_harness.tasks import TaskManager
from agent_harness.worktrees import EventBus, WorktreeManager

MiniTaskManager = TaskManager

load_dotenv(override=True)
if os.getenv("ANTHROPIC_BASE_URL"):
    os.environ.pop("ANTHROPIC_AUTH_TOKEN", None)

WORKDIR = Path.cwd()


def detect_repo_root(cwd: Path):
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode != 0:
            return None
        root = Path(result.stdout.strip())
        return root if root.exists() else None
    except Exception:
        return None


REPO_ROOT = detect_repo_root(WORKDIR) or WORKDIR
MODEL = os.environ["MODEL_ID"]
client = Anthropic(base_url=os.getenv("ANTHROPIC_BASE_URL"))

# Point reused helpers at repo-aware locations.
base.WORKDIR = WORKDIR
base.TASKS_DIR = REPO_ROOT / ".tasks"
base.TEAM_DIR = REPO_ROOT / ".team"
base.INBOX_DIR = base.TEAM_DIR / "inbox"
base.SKILLS_DIR = REPO_ROOT / "skills"
base.TRANSCRIPT_DIR = REPO_ROOT / ".transcripts"
base.client = client
base.MODEL = MODEL


TODO = base.TodoManager()
SKILLS = base.SkillLoader(base.SKILLS_DIR)
TASK_MGR = TaskManager(base.TASKS_DIR)
BG = base.BackgroundManager()
BUS = base.MessageBus()
TEAM = base.TeammateManager(BUS, TASK_MGR)
EVENTS = EventBus(REPO_ROOT / ".worktrees" / "events.jsonl")
WORKTREES = WorktreeManager(REPO_ROOT, TASK_MGR, EVENTS)
base.TODO = TODO
base.SKILLS = SKILLS
base.TASK_MGR = TASK_MGR
base.BG = BG
base.BUS = BUS
base.TEAM = TEAM
TRACE_MODE = False

SYSTEM = f"""You are mini_cc, a coding agent running at {WORKDIR}.
For simple requests like "write a function", "explain code", or "show an example",
answer directly in chat first instead of creating tasks or writing files.
Only create or edit files when the user explicitly asks to modify the workspace,
asks for a file to be created, or when a repo change is clearly required.
Use task_create/task_update/task_list and TodoWrite only for substantial multi-step
repo work, not for small self-contained answers.
For risky or parallel repo changes, bind tasks to worktrees and use worktree_* tools.
When you inspect code, cite concrete paths in your answer.
Skills available:
{SKILLS.descriptions()}"""

TOOL_HANDLERS = {
    "bash": lambda **kw: base.run_bash(kw["command"]),
    "read_file": lambda **kw: base.run_read(kw["path"], kw.get("limit")),
    "write_file": lambda **kw: base.run_write(kw["path"], kw["content"]),
    "edit_file": lambda **kw: base.run_edit(kw["path"], kw["old_text"], kw["new_text"]),
    "TodoWrite": lambda **kw: TODO.update(kw["items"]),
    "task": lambda **kw: base.run_subagent(kw["prompt"], kw.get("agent_type", "Explore")),
    "load_skill": lambda **kw: SKILLS.load(kw["name"]),
    "compress": lambda **kw: "Compressing...",
    "background_run": lambda **kw: BG.run(kw["command"], kw.get("timeout", 120)),
    "check_background": lambda **kw: BG.check(kw.get("task_id")),
    "task_create": lambda **kw: TASK_MGR.create(kw["subject"], kw.get("description", "")),
    "task_get": lambda **kw: TASK_MGR.get(kw["task_id"]),
    "task_update": lambda **kw: TASK_MGR.update(
        kw["task_id"],
        kw.get("status"),
        kw.get("add_blocked_by"),
        kw.get("remove_blocked_by"),
        kw.get("owner"),
    ),
    "task_list": lambda **kw: TASK_MGR.list_all(),
    "task_bind_worktree": lambda **kw: TASK_MGR.bind_worktree(
        kw["task_id"], kw["worktree"], kw.get("owner", "")
    ),
    "spawn_teammate": lambda **kw: TEAM.spawn(kw["name"], kw["role"], kw["prompt"]),
    "list_teammates": lambda **kw: TEAM.list_all(),
    "send_message": lambda **kw: BUS.send("lead", kw["to"], kw["content"], kw.get("msg_type", "message")),
    "read_inbox": lambda **kw: json.dumps(BUS.read_inbox("lead"), indent=2),
    "broadcast": lambda **kw: BUS.broadcast("lead", kw["content"], TEAM.member_names()),
    "shutdown_request": lambda **kw: base.handle_shutdown_request(kw["teammate"]),
    "plan_approval": lambda **kw: base.handle_plan_review(
        kw["request_id"], kw["approve"], kw.get("feedback", "")
    ),
    "idle": lambda **kw: "Lead does not idle.",
    "claim_task": lambda **kw: TASK_MGR.claim(kw["task_id"], "lead"),
    "worktree_create": lambda **kw: WORKTREES.create(
        kw["name"], kw.get("task_id"), kw.get("base_ref", "HEAD")
    ),
    "worktree_list": lambda **kw: WORKTREES.list_all(),
    "worktree_status": lambda **kw: WORKTREES.status(kw["name"]),
    "worktree_run": lambda **kw: WORKTREES.run(kw["name"], kw["command"]),
    "worktree_remove": lambda **kw: WORKTREES.remove(
        kw["name"], kw.get("force", False), kw.get("complete_task", False)
    ),
    "worktree_keep": lambda **kw: WORKTREES.keep(kw["name"]),
    "worktree_events": lambda **kw: EVENTS.list_recent(kw.get("limit", 20)),
}

TOOLS = list(base.TOOLS) + [
    {
        "name": "task_bind_worktree",
        "description": "Bind a task to a named worktree.",
        "input_schema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "integer"},
                "worktree": {"type": "string"},
                "owner": {"type": "string"},
            },
            "required": ["task_id", "worktree"],
        },
    },
    {
        "name": "worktree_create",
        "description": "Create a git worktree and optionally bind it to a task.",
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "task_id": {"type": "integer"},
                "base_ref": {"type": "string"},
            },
            "required": ["name"],
        },
    },
    {
        "name": "worktree_list",
        "description": "List worktrees tracked in .worktrees/index.json.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "worktree_status",
        "description": "Show git status for one worktree.",
        "input_schema": {
            "type": "object",
            "properties": {"name": {"type": "string"}},
            "required": ["name"],
        },
    },
    {
        "name": "worktree_run",
        "description": "Run a shell command in a named worktree directory.",
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "command": {"type": "string"},
            },
            "required": ["name", "command"],
        },
    },
    {
        "name": "worktree_remove",
        "description": "Remove a worktree and optionally mark its task completed.",
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "force": {"type": "boolean"},
                "complete_task": {"type": "boolean"},
            },
            "required": ["name"],
        },
    },
    {
        "name": "worktree_keep",
        "description": "Mark a worktree as kept without removing it.",
        "input_schema": {
            "type": "object",
            "properties": {"name": {"type": "string"}},
            "required": ["name"],
        },
    },
    {
        "name": "worktree_events",
        "description": "List recent worktree lifecycle events.",
        "input_schema": {
            "type": "object",
            "properties": {"limit": {"type": "integer"}},
        },
    },
]


def print_tool_log(name: str, tool_input: dict, output: str):
    if not TRACE_MODE and name in {
        "TodoWrite",
        "task_create",
        "task_get",
        "task_update",
        "task_list",
        "read_inbox",
        "list_teammates",
        "worktree_events",
    }:
        return
    if not TRACE_MODE and name == "load_skill":
        print(f"[tool:{name}] {tool_input.get('name', '')}")
        return
    preview = json.dumps(tool_input, ensure_ascii=True)
    if len(preview) > 160:
        preview = preview[:157] + "..."
    print(f"[tool:{name}] {preview}")
    text = str(output)
    if len(text) > 240:
        text = text[:237] + "..."
    print(text)


def print_response_blocks(blocks):
    for block in blocks:
        if hasattr(block, "text") and block.text:
            print(block.text)


def agent_loop(messages: list):
    rounds_without_todo = 0
    while True:
        base.microcompact(messages)
        if base.estimate_tokens(messages) > base.TOKEN_THRESHOLD:
            print("[auto-compact triggered]")
            messages[:] = base.auto_compact(messages)
        notifications = BG.drain()
        if notifications:
            text = "\n".join(
                f"[bg:{item['task_id']}] {item['status']}: {item['result']}" for item in notifications
            )
            messages.append({"role": "user", "content": f"<background-results>\n{text}\n</background-results>"})
        inbox = BUS.read_inbox("lead")
        if inbox:
            messages.append({"role": "user", "content": f"<inbox>{json.dumps(inbox, indent=2)}</inbox>"})
        response = client.messages.create(
            model=MODEL,
            system=SYSTEM,
            messages=messages,
            tools=TOOLS,
            max_tokens=8000,
        )
        messages.append({"role": "assistant", "content": response.content})
        if response.stop_reason != "tool_use":
            return
        results = []
        used_todo = False
        manual_compress = False
        for block in response.content:
            if block.type != "tool_use":
                continue
            if block.name == "compress":
                manual_compress = True
            handler = TOOL_HANDLERS.get(block.name)
            try:
                output = handler(**block.input) if handler else f"Unknown tool: {block.name}"
            except Exception as exc:
                output = f"Error: {exc}"
            print_tool_log(block.name, block.input, output)
            results.append({"type": "tool_result", "tool_use_id": block.id, "content": str(output)})
            if block.name == "TodoWrite":
                used_todo = True
        rounds_without_todo = 0 if used_todo else rounds_without_todo + 1
        if TODO.has_open_items() and rounds_without_todo >= 3:
            results.append({"type": "text", "text": "<reminder>Update your todos.</reminder>"})
        messages.append({"role": "user", "content": results})
        if manual_compress:
            print("[manual compact]")
            messages[:] = base.auto_compact(messages)
            return


def print_help():
    print("Commands: /help /status /compact /tasks /team /inbox /worktrees /events /trace /exit")


def print_status():
    print(f"workdir: {WORKDIR}")
    print(f"repo_root: {REPO_ROOT}")
    print(f"model: {MODEL}")
    print(f"git_worktree_support: {'yes' if WORKTREES.git_available else 'no'}")
    print(f"skills: {len(SKILLS.skills)}")
    print(f"trace_mode: {'on' if TRACE_MODE else 'off'}")


def main():
    print(f"mini_cc at {WORKDIR}")
    print(f"repo_root: {REPO_ROOT}")
    print(f"model: {MODEL}")
    if not WORKTREES.git_available:
        print("Note: not in a git repository. worktree_* tools will error.")
    print_help()

    history = []
    while True:
        try:
            query = input("\033[36mmini_cc >> \033[0m")
        except (EOFError, KeyboardInterrupt):
            break
        if query.strip().lower() in ("q", "exit", "/exit", ""):
            break
        if query.strip() == "/help":
            print_help()
            continue
        if query.strip() == "/status":
            print_status()
            continue
        if query.strip() == "/compact":
            if history:
                print("[manual compact via /compact]")
                history[:] = base.auto_compact(history)
            continue
        if query.strip() == "/tasks":
            print(TASK_MGR.list_all())
            continue
        if query.strip() == "/team":
            print(TEAM.list_all())
            continue
        if query.strip() == "/inbox":
            print(json.dumps(BUS.read_inbox("lead"), indent=2))
            continue
        if query.strip() == "/worktrees":
            print(WORKTREES.list_all())
            continue
        if query.strip() == "/events":
            print(EVENTS.list_recent())
            continue
        if query.strip() == "/trace":
            TRACE_MODE = not TRACE_MODE
            print(f"trace_mode: {'on' if TRACE_MODE else 'off'}")
            continue
        history.append({"role": "user", "content": query})
        agent_loop(history)
        response_content = history[-1]["content"]
        if isinstance(response_content, list):
            print_response_blocks(response_content)
        print()


if __name__ == "__main__":
    main()
