"""Task-scoped git worktree isolation."""

import json
import re
import subprocess
import time
from pathlib import Path

from agent_harness.tasks import TaskManager


class EventBus:
    def __init__(self, event_log_path: Path):
        self.path = event_log_path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self.path.write_text("")

    def emit(
        self,
        event: str,
        task: dict = None,
        worktree: dict = None,
        error: str = None,
    ):
        payload = {
            "event": event,
            "ts": time.time(),
            "task": task or {},
            "worktree": worktree or {},
        }
        if error:
            payload["error"] = error
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload) + "\n")

    def list_recent(self, limit: int = 20) -> str:
        count = max(1, min(int(limit or 20), 200))
        lines = self.path.read_text(encoding="utf-8").splitlines()
        items = []
        for line in lines[-count:]:
            try:
                items.append(json.loads(line))
            except Exception:
                items.append({"event": "parse_error", "raw": line})
        return json.dumps(items, indent=2)


class WorktreeManager:
    def __init__(self, repo_root: Path, tasks: TaskManager, events: EventBus):
        self.repo_root = repo_root
        self.tasks = tasks
        self.events = events
        self.dir = repo_root / ".worktrees"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.index_path = self.dir / "index.json"
        if not self.index_path.exists():
            self.index_path.write_text(json.dumps({"worktrees": []}, indent=2))
        self.git_available = self._is_git_repo()

    def _is_git_repo(self) -> bool:
        try:
            result = subprocess.run(
                ["git", "rev-parse", "--is-inside-work-tree"],
                cwd=self.repo_root,
                capture_output=True,
                text=True,
                timeout=10,
            )
            return result.returncode == 0
        except Exception:
            return False

    def _run_git(self, args: list) -> str:
        if not self.git_available:
            raise RuntimeError("Not in a git repository. worktree tools require git.")
        result = subprocess.run(
            ["git", *args],
            cwd=self.repo_root,
            capture_output=True,
            text=True,
            timeout=120,
        )
        if result.returncode != 0:
            message = (result.stdout + result.stderr).strip()
            raise RuntimeError(message or f"git {' '.join(args)} failed")
        return (result.stdout + result.stderr).strip() or "(no output)"

    def _load_index(self) -> dict:
        return json.loads(self.index_path.read_text())

    def _save_index(self, data: dict):
        self.index_path.write_text(json.dumps(data, indent=2))

    def _find(self, name: str):
        for worktree in self._load_index().get("worktrees", []):
            if worktree.get("name") == name:
                return worktree
        return None

    def _validate_name(self, name: str):
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,40}", name or ""):
            raise ValueError("Invalid worktree name. Use 1-40 chars: letters, numbers, ., _, -")

    def create(self, name: str, task_id: int = None, base_ref: str = "HEAD") -> str:
        self._validate_name(name)
        if self._find(name):
            raise ValueError(f"Worktree '{name}' already exists in index")
        if task_id is not None and not self.tasks.exists(task_id):
            raise ValueError(f"Task {task_id} not found")
        path = self.dir / name
        branch = f"wt/{name}"
        self.events.emit(
            "worktree.create.before",
            task={"id": task_id} if task_id is not None else {},
            worktree={"name": name, "base_ref": base_ref},
        )
        try:
            self._run_git(["worktree", "add", "-b", branch, str(path), base_ref])
            entry = {
                "name": name,
                "path": str(path),
                "branch": branch,
                "task_id": task_id,
                "status": "active",
                "created_at": time.time(),
            }
            index = self._load_index()
            index["worktrees"].append(entry)
            self._save_index(index)
            if task_id is not None:
                self.tasks.bind_worktree(task_id, name)
            self.events.emit(
                "worktree.create.after",
                task={"id": task_id} if task_id is not None else {},
                worktree={"name": name, "path": str(path), "branch": branch, "status": "active"},
            )
            return json.dumps(entry, indent=2)
        except Exception as exc:
            self.events.emit(
                "worktree.create.failed",
                task={"id": task_id} if task_id is not None else {},
                worktree={"name": name, "base_ref": base_ref},
                error=str(exc),
            )
            raise

    def list_all(self) -> str:
        worktrees = self._load_index().get("worktrees", [])
        if not worktrees:
            return "No worktrees in index."
        lines = []
        for worktree in worktrees:
            suffix = f" task={worktree['task_id']}" if worktree.get("task_id") else ""
            lines.append(
                f"[{worktree.get('status', 'unknown')}] {worktree['name']} -> "
                f"{worktree['path']} ({worktree.get('branch', '-')}){suffix}"
            )
        return "\n".join(lines)

    def status(self, name: str) -> str:
        worktree = self._find(name)
        if not worktree:
            return f"Error: Unknown worktree '{name}'"
        path = Path(worktree["path"])
        if not path.exists():
            return f"Error: Worktree path missing: {path}"
        result = subprocess.run(
            ["git", "status", "--short", "--branch"],
            cwd=path,
            capture_output=True,
            text=True,
            timeout=60,
        )
        text = (result.stdout + result.stderr).strip()
        return text or "Clean worktree"

    def run(self, name: str, command: str) -> str:
        dangerous = ["rm -rf /", "sudo", "shutdown", "reboot", "> /dev/"]
        if any(item in command for item in dangerous):
            return "Error: Dangerous command blocked"
        worktree = self._find(name)
        if not worktree:
            return f"Error: Unknown worktree '{name}'"
        path = Path(worktree["path"])
        if not path.exists():
            return f"Error: Worktree path missing: {path}"
        try:
            result = subprocess.run(
                command,
                shell=True,
                cwd=path,
                capture_output=True,
                text=True,
                timeout=300,
            )
            output = (result.stdout + result.stderr).strip()
            return output[:50000] if output else "(no output)"
        except subprocess.TimeoutExpired:
            return "Error: Timeout (300s)"

    def remove(self, name: str, force: bool = False, complete_task: bool = False) -> str:
        worktree = self._find(name)
        if not worktree:
            return f"Error: Unknown worktree '{name}'"
        self.events.emit(
            "worktree.remove.before",
            task={"id": worktree.get("task_id")} if worktree.get("task_id") is not None else {},
            worktree={"name": name, "path": worktree.get("path")},
        )
        try:
            args = ["worktree", "remove"]
            if force:
                args.append("--force")
            args.append(worktree["path"])
            self._run_git(args)
            if complete_task and worktree.get("task_id") is not None:
                task_id = worktree["task_id"]
                self.tasks.update(task_id, status="completed")
                self.tasks.unbind_worktree(task_id)
                self.events.emit("task.completed", task={"id": task_id}, worktree={"name": name})
            index = self._load_index()
            for item in index.get("worktrees", []):
                if item.get("name") == name:
                    item["status"] = "removed"
                    item["removed_at"] = time.time()
            self._save_index(index)
            self.events.emit(
                "worktree.remove.after",
                task={"id": worktree.get("task_id")} if worktree.get("task_id") is not None else {},
                worktree={"name": name, "path": worktree.get("path"), "status": "removed"},
            )
            return f"Removed worktree '{name}'"
        except Exception as exc:
            self.events.emit(
                "worktree.remove.failed",
                task={"id": worktree.get("task_id")} if worktree.get("task_id") is not None else {},
                worktree={"name": name, "path": worktree.get("path")},
                error=str(exc),
            )
            raise

    def keep(self, name: str) -> str:
        worktree = self._find(name)
        if not worktree:
            return f"Error: Unknown worktree '{name}'"
        index = self._load_index()
        kept = None
        for item in index.get("worktrees", []):
            if item.get("name") == name:
                item["status"] = "kept"
                item["kept_at"] = time.time()
                kept = item
        self._save_index(index)
        self.events.emit(
            "worktree.keep",
            task={"id": worktree.get("task_id")} if worktree.get("task_id") is not None else {},
            worktree={"name": name, "path": worktree.get("path"), "status": "kept"},
        )
        return json.dumps(kept, indent=2) if kept else f"Error: Unknown worktree '{name}'"
