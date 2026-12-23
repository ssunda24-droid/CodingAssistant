import json

from app.agent import Agent
from app.tools.registry import ToolRegistry


class ScriptedProvider:
    """A fake LLM that returns pre-written responses in order.

    It also records the messages it was sent on each call, so tests can
    check what the agent passed back to the model.
    """

    def __init__(self, *responses):
        self.responses = list(responses)
        self.received = []

    def generate(self, messages, tools=None):
        self.received.append([dict(m) for m in messages])
        return self.responses.pop(0)


def answer(text):
    return {"content": text, "tool_calls": []}


def tool_call(name, arguments, call_id="call_1"):
    return {
        "content": "",
        "tool_calls": [
            {"id": call_id, "function": {"name": name, "arguments": arguments}}
        ],
    }


def make_registry():
    registry = ToolRegistry()
    schema = {"type": "object", "properties": {}}

    registry.register("add", lambda a, b: a + b, "Add.", schema)

    def fail():
        raise ValueError("disk on fire")

    registry.register("fail", fail, "Always fails.", schema)
    registry.register("resolve_library_id", lambda **kw: "ids", "Context7.", schema)
    return registry


def run(provider, prompt="do it", **kwargs):
    return Agent(provider, make_registry(), **kwargs).run(prompt)


def test_plain_answer_is_returned_without_tools():
    provider = ScriptedProvider(answer("  Hello!  "))

    assert run(provider) == "Hello!"
    assert len(provider.received) == 1


def test_tool_result_is_sent_back_to_model():
    provider = ScriptedProvider(
        tool_call("add", {"a": 2, "b": 3}),
        answer("The sum is 5."),
    )

    assert run(provider) == "The sum is 5."

    tool_message = provider.received[1][-1]
    assert tool_message["role"] == "tool"
    assert tool_message["tool_call_id"] == "call_1"
    assert json.loads(tool_message["content"]) == {"success": True, "result": 5}


def test_tool_error_is_reported_to_model_so_it_can_recover():
    provider = ScriptedProvider(
        tool_call("fail", {}),
        answer("That failed, so I stopped."),
    )

    assert run(provider) == "That failed, so I stopped."

    result = json.loads(provider.received[1][-1]["content"])
    assert result == {"success": False, "error": "disk on fire"}


def test_arguments_given_as_json_string_are_parsed():
    provider = ScriptedProvider(
        tool_call("add", '{"a": 1, "b": 1}'),
        answer("2"),
    )

    assert run(provider) == "2"
    assert json.loads(provider.received[1][-1]["content"])["result"] == 2


def test_invalid_json_arguments_stop_with_message():
    provider = ScriptedProvider(tool_call("add", "{not json"))

    assert "invalid arguments" in run(provider)


def test_unknown_tool_stops_with_message():
    provider = ScriptedProvider(tool_call("delete_everything", {}))

    assert run(provider) == "The model requested an unknown tool: delete_everything"


def test_json_tool_call_written_as_text_is_executed():
    # Some Ollama models write the tool call as JSON in the message text
    # instead of using the tool_calls field.
    provider = ScriptedProvider(
        answer('Sure, calling it: {"name": "add", "arguments": {"a": 4, "b": 5}} now'),
        answer("9"),
    )

    assert run(provider) == "9"

    fallback_result = provider.received[1][-1]
    assert fallback_result["role"] == "user"
    assert "Result from tool 'add'" in fallback_result["content"]
    assert '"result": 9' in fallback_result["content"]


def test_json_text_naming_unknown_tool_is_treated_as_answer():
    text = '{"name": "not_a_tool", "arguments": {}}'

    assert run(ScriptedProvider(answer(text))) == text


def test_vague_library_name_asks_user_to_clarify():
    provider = ScriptedProvider(
        tool_call("resolve_library_id", {"libraryName": "none", "query": "q"})
    )

    assert "Which programming library" in run(provider)


def test_empty_model_response_returns_retry_message():
    assert "empty response" in run(ScriptedProvider(answer("   ")))


def test_stops_after_max_iterations():
    provider = ScriptedProvider(*[tool_call("add", {"a": 1, "b": 1})] * 3)

    assert "maximum number of tool-call iterations" in run(provider, max_iterations=3)
    assert len(provider.received) == 3
