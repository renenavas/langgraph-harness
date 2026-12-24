from typing import Any

import pytest
from langchain_core.messages import AIMessage, ToolMessage

from langgraph_harness import Harness, ToolRegistry, WaitTool, WakeupStore, allow_all


class _WaitLLM:
    """Emite una llamada real de tool; después responde sin usar una API."""

    def __init__(self, args):
        self.args = args
        self.results = []

    def invoke(self, messages):
        if isinstance(messages[-1], ToolMessage):
            self.results.append(messages[-1])
            return AIMessage(content="listo")
        return AIMessage(content="", tool_calls=[{
            "name": "ScheduleWakeup",
            "args": self.args,
            "id": "wait-call",
            "type": "tool_call",
        }])


def _harness(monkeypatch, tmp_path, args, tool=None):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    store = WakeupStore(str(tmp_path / "wakeups.db"))
    harness = Harness(ToolRegistry([tool if tool is not None else WaitTool()]), policy=allow_all(), wakeup_store=store,
                      summarize=False, verbose=False)
    harness.llm = _WaitLLM(args)
    return harness, store


@pytest.mark.parametrize("args,invalid_field", [
    ({"seconds": 0, "reason": "poll"}, "seconds"),
    ({"seconds": 61, "reason": "poll"}, "seconds"),
    ({"seconds": "not a number", "reason": "poll"}, "seconds"),
    ({"seconds": 1}, "reason"),
])
def test_invalid_wait_args_return_tool_error(monkeypatch, tmp_path, args, invalid_field):
    harness, store = _harness(monkeypatch, tmp_path, args)
    try:
        assert harness.run("t-invalid", "esperá") == "listo"
        result, = harness.llm.results
        assert result.tool_call_id == "wait-call"
        assert result.name == "ScheduleWakeup"
        assert result.content.startswith("ERROR:")
        assert invalid_field in result.content
        assert store.pending() == []
    finally:
        store.close()


def test_valid_wait_still_suspends_and_resumes(monkeypatch, tmp_path):
    harness, store = _harness(monkeypatch, tmp_path, {"seconds": "1", "reason": "poll"})
    try:
        assert harness.run("t-valid", "esperá") is None
        wakeup, = store.pending()
        assert wakeup.thread_id == "t-valid"
        assert wakeup.payload["wait_seconds"] == 1.0
        assert wakeup.payload["reason"] == "poll"
        assert not harness.llm.results
        assert harness.resume("t-valid") == "listo"
        result, = harness.llm.results
        assert result.tool_call_id == "wait-call"
        assert result.content.startswith("OK")
    finally:
        store.close()


class _JsonSchemaWait(WaitTool):
    """Las tools externas también pueden declarar un schema JSON, no Pydantic."""

    args_schema: dict[str, Any] = {
        "title": "WaitInput",
        "type": "object",
        "properties": {"seconds": {"type": "number"}, "reason": {"type": "string"}},
        "required": ["seconds", "reason"],
    }


def test_json_schema_wait_keeps_existing_interrupt_behavior(monkeypatch, tmp_path):
    harness, store = _harness(monkeypatch, tmp_path, {"seconds": 1, "reason": "poll"}, _JsonSchemaWait())
    try:
        assert harness.run("t-json", "esperá") is None
        wakeup, = store.pending()
        assert wakeup.payload["wait_seconds"] == 1.0
        assert harness.resume("t-json") == "listo"
    finally:
        store.close()
