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


class FakeToolUse:
    def __init__(self, name: str, block_id: str, tool_input: dict):
        self.type = "tool_use"
        self.name = name
        self.id = block_id
        self.input = tool_input


class FakeText:
    def __init__(self, text: str):
        self.type = "text"
        self.text = text


class FakeResponse:
    def __init__(self, stop_reason: str, content: list):
        self.stop_reason = stop_reason
        self.content = content


class FakeMessagesAPI:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if not self.responses:
            raise AssertionError("No fake responses left")
        return self.responses.pop(0)


class MiniCCAgentLoopTests(unittest.TestCase):
    def test_agent_loop_executes_tool_and_appends_tool_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            module = load_mini_cc_module(Path(tmp))
            fake_api = FakeMessagesAPI(
                [
                    FakeResponse(
                        "tool_use",
                        [FakeToolUse("bash", "tool-1", {"command": "echo hi"})],
                    ),
                    FakeResponse(
                        "end_turn",
                        [FakeText("done")],
                    ),
                ]
            )
            module.client = types.SimpleNamespace(messages=fake_api)
            module.base.client = module.client

            history = [{"role": "user", "content": "say hi"}]
            module.agent_loop(history)

            self.assertEqual(len(fake_api.calls), 2)
            self.assertEqual(history[1]["role"], "assistant")
            self.assertEqual(history[2]["role"], "user")
            tool_result = history[2]["content"][0]
            self.assertEqual(tool_result["type"], "tool_result")
            self.assertEqual(tool_result["tool_use_id"], "tool-1")
            self.assertIn("hi", tool_result["content"])
            self.assertEqual(history[3]["role"], "assistant")

    def test_agent_loop_returns_without_tool_execution_for_direct_answer(self):
        with tempfile.TemporaryDirectory() as tmp:
            module = load_mini_cc_module(Path(tmp))
            fake_api = FakeMessagesAPI(
                [
                    FakeResponse(
                        "end_turn",
                        [FakeText("Here is a direct answer.")],
                    )
                ]
            )
            module.client = types.SimpleNamespace(messages=fake_api)
            module.base.client = module.client

            history = [{"role": "user", "content": "write binary search code"}]
            module.agent_loop(history)

            self.assertEqual(len(fake_api.calls), 1)
            self.assertEqual(len(history), 2)
            self.assertEqual(history[1]["role"], "assistant")
            self.assertEqual(history[1]["content"][0].text, "Here is a direct answer.")


if __name__ == "__main__":
    unittest.main()
