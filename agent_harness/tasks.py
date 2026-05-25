"""Persistent task board used by the harness runtime."""

import json
import time
from pathlib import Path


class TaskManager:
    def __init__(self, tasks_dir: Path):
        self.dir = tasks_dir
        self.dir.mkdir(parents=True, exist_ok=True)

    def _next_id(self) -> int:
        ids = []
        for path in self.dir.glob("task_*.json"):
            try:
                ids.append(int(path.stem.split("_")[1]))
            except Exception:
                pass
        return max(ids, default=0) + 1

    def _path(self, task_id: int) -> Path:
        return self.dir / f"task_{task_id}.json"

    def _load(self, task_id: int) -> dict:
        path = self._path(task_id)
        if not path.exists():
            raise ValueError(f"Task {task_id} not found")
        task = json.loads(path.read_text())
        task.setdefault("owner", None)
        task.setdefault("blockedBy", [])
        task.setdefault("worktree", "")
        task.setdefault("created_at", time.time())
        task.setdefault("updated_at", time.time())
        return task

    def _save(self, task: dict):
        task["updated_at"] = time.time()
        self._path(task["id"]).write_text(json.dumps(task, indent=2))

    def create(self, subject: str, description: str = "") -> str:
        task = {
            "id": self._next_id(),
            "subject": subject,
            "description": description,
            "status": "pending",
            "owner": None,
            "blockedBy": [],
            "worktree": "",
            "created_at": time.time(),
            "updated_at": time.time(),
        }
        self._save(task)
        return json.dumps(task, indent=2)

    def get(self, task_id: int) -> str:
        return json.dumps(self._load(task_id), indent=2)

    def exists(self, task_id: int) -> bool:
        return self._path(task_id).exists()

    def update(
        self,
        task_id: int,
        status: str = None,
        add_blocked_by: list = None,
        remove_blocked_by: list = None,
        owner: str = None,
    ) -> str:
        task = self._load(task_id)
        if status:
            task["status"] = status
            if status == "completed":
                for other_path in self.dir.glob("task_*.json"):
                    other = json.loads(other_path.read_text())
                    if task_id in other.get("blockedBy", []):
                        other["blockedBy"] = [
                            item for item in other.get("blockedBy", []) if item != task_id
                        ]
                        other.setdefault("worktree", "")
                        other.setdefault("owner", None)
                        other.setdefault("created_at", time.time())
                        other["updated_at"] = time.time()
                        other_path.write_text(json.dumps(other, indent=2))
            if status == "deleted":
                self._path(task_id).unlink(missing_ok=True)
                return f"Task {task_id} deleted"
        if add_blocked_by:
            task["blockedBy"] = sorted(set(task["blockedBy"] + add_blocked_by))
        if remove_blocked_by:
            task["blockedBy"] = [item for item in task["blockedBy"] if item not in remove_blocked_by]
        if owner is not None:
            task["owner"] = owner
        self._save(task)
        return json.dumps(task, indent=2)

    def list_all(self) -> str:
        tasks = [json.loads(path.read_text()) for path in sorted(self.dir.glob("task_*.json"))]
        if not tasks:
            return "No tasks."
        lines = []
        for task in tasks:
            marker = {
                "pending": "[ ]",
                "in_progress": "[>]",
                "completed": "[x]",
            }.get(task.get("status"), "[?]")
            owner = f" @{task['owner']}" if task.get("owner") else ""
            blocked = f" blocked_by={task['blockedBy']}" if task.get("blockedBy") else ""
            worktree = f" wt={task['worktree']}" if task.get("worktree") else ""
            lines.append(f"{marker} #{task['id']}: {task['subject']}{owner}{worktree}{blocked}")
        return "\n".join(lines)

    def claim(self, task_id: int, owner: str) -> str:
        task = self._load(task_id)
        task["owner"] = owner
        task["status"] = "in_progress"
        self._save(task)
        return f"Claimed task #{task_id} for {owner}"

    def bind_worktree(self, task_id: int, worktree: str, owner: str = "") -> str:
        task = self._load(task_id)
        task["worktree"] = worktree
        if owner:
            task["owner"] = owner
        if task["status"] == "pending":
            task["status"] = "in_progress"
        self._save(task)
        return json.dumps(task, indent=2)

    def unbind_worktree(self, task_id: int) -> str:
        task = self._load(task_id)
        task["worktree"] = ""
        self._save(task)
        return json.dumps(task, indent=2)
