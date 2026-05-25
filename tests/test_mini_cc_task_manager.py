import importlib.util
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = REPO_ROOT / "agent_harness" / "cli.py"


def load_mini_cc_module(temp_cwd: Path):
    fake_anthropic = types.ModuleType("anthropic")

    class FakeAnthropic:
        def __init__(self, *args, **kwargs):
            self.messages = types.SimpleNamespace(create=None)

    fake_dotenv = types.ModuleType("dotenv")
    setattr(fake_anthropic, "Anthropic", FakeAnthropic)
    setattr(fake_dotenv, "load_dotenv", lambda override=True: None)

    previous_anthropic = sys.modules.get("anthropic")
    previous_dotenv = sys.modules.get("dotenv")
    previous_cwd = Path.cwd()
    previous_sys_path = list(sys.path)

    spec = importlib.util.spec_from_file_location("mini_cc_under_test", MODULE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load {MODULE_PATH}")
    module = importlib.util.module_from_spec(spec)

    sys.modules["anthropic"] = fake_anthropic
    sys.modules["dotenv"] = fake_dotenv
    sys.path.insert(0, str(REPO_ROOT))
    try:
        os.chdir(temp_cwd)
        os.environ.setdefault("MODEL_ID", "test-model")
        spec.loader.exec_module(module)
        return module
    finally:
        os.chdir(previous_cwd)
        sys.path[:] = previous_sys_path
        if previous_anthropic is None:
            sys.modules.pop("anthropic", None)
        else:
            sys.modules["anthropic"] = previous_anthropic
        if previous_dotenv is None:
            sys.modules.pop("dotenv", None)
        else:
            sys.modules["dotenv"] = previous_dotenv


class MiniTaskManagerTests(unittest.TestCase):
    def test_bind_and_unbind_worktree_persist_on_task(self):
        with tempfile.TemporaryDirectory() as tmp:
            module = load_mini_cc_module(Path(tmp))
            task_mgr = module.MiniTaskManager(Path(tmp) / ".tasks")

            created = task_mgr.create("Implement feature", "desc")
            task_id = int(module.json.loads(created)["id"])

            bound = module.json.loads(task_mgr.bind_worktree(task_id, "feat-lane", "lead"))
            self.assertEqual(bound["worktree"], "feat-lane")
            self.assertEqual(bound["owner"], "lead")
            self.assertEqual(bound["status"], "in_progress")

            unbound = module.json.loads(task_mgr.unbind_worktree(task_id))
            self.assertEqual(unbound["worktree"], "")

    def test_completing_task_removes_dependency_from_blocked_tasks(self):
        with tempfile.TemporaryDirectory() as tmp:
            module = load_mini_cc_module(Path(tmp))
            task_mgr = module.MiniTaskManager(Path(tmp) / ".tasks")

            first = module.json.loads(task_mgr.create("First task", "desc"))
            second = module.json.loads(task_mgr.create("Second task", "desc"))

            updated_second = module.json.loads(
                task_mgr.update(second["id"], add_blocked_by=[first["id"]])
            )
            self.assertEqual(updated_second["blockedBy"], [first["id"]])

            task_mgr.update(first["id"], status="completed")
            reloaded_second = module.json.loads(task_mgr.get(second["id"]))
            self.assertEqual(reloaded_second["blockedBy"], [])


class WorktreeManagerTests(unittest.TestCase):
    def test_create_rejects_unknown_task_before_git_operations(self):
        with tempfile.TemporaryDirectory() as tmp:
            module = load_mini_cc_module(Path(tmp))
            task_mgr = module.MiniTaskManager(Path(tmp) / ".tasks")
            events = module.EventBus(Path(tmp) / ".worktrees" / "events.jsonl")
            manager = module.WorktreeManager(Path(tmp), task_mgr, events)

            with self.assertRaises(ValueError):
                manager.create("feature-lane", task_id=999)

    def test_run_returns_clear_error_for_unknown_worktree(self):
        with tempfile.TemporaryDirectory() as tmp:
            module = load_mini_cc_module(Path(tmp))
            task_mgr = module.MiniTaskManager(Path(tmp) / ".tasks")
            events = module.EventBus(Path(tmp) / ".worktrees" / "events.jsonl")
            manager = module.WorktreeManager(Path(tmp), task_mgr, events)

            self.assertEqual(
                manager.run("missing-lane", "pwd"),
                "Error: Unknown worktree 'missing-lane'",
            )


if __name__ == "__main__":
    unittest.main()
