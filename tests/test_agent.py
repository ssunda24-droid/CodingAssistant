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


def test_invalid_json_arguments_are_reported_so_model_can_retry():
    provider = ScriptedProvider(
        tool_call("add", "{not json"),
        tool_call("add", '{"a": 1, "b": 2}', call_id="call_2"),
        answer("3"),
    )

    assert run(provider) == "3"

    error = json.loads(provider.received[1][-1]["content"])
    assert error["success"] is False
    assert "not valid JSON" in error["error"]


def test_unknown_tool_is_reported_so_model_can_retry():
    provider = ScriptedProvider(
        tool_call("delete_everything", {}),
        tool_call("add", {"a": 1, "b": 1}, call_id="call_2"),
        answer("2"),
    )

    assert run(provider) == "2"

    error = json.loads(provider.received[1][-1]["content"])
    assert error["success"] is False
    assert "no tool named 'delete_everything'" in error["error"]
    assert "Available tools: add, fail, resolve_library_id" in error["error"]


def test_tool_call_without_name_is_reported():
    provider = ScriptedProvider(tool_call("", {}), answer("ok"))

    assert run(provider) == "ok"

    error = json.loads(provider.received[1][-1]["content"])
    assert "has no name" in error["error"]


def test_wrong_argument_names_are_reported():
    provider = ScriptedProvider(tool_call("add", {"x": 1}), answer("ok"))

    assert run(provider) == "ok"

    error = json.loads(provider.received[1][-1]["content"])
    assert error["success"] is False
    assert "unexpected keyword argument 'x'" in error["error"]


def test_every_tool_call_gets_a_reply():
    # Two calls in one response, one of them broken: both must be answered.
    provider = ScriptedProvider(
        {
            "content": "",
            "tool_calls": [
                {"id": "a", "function": {"name": "nope", "arguments": {}}},
                {"id": "b", "function": {"name": "add", "arguments": {"a": 1, "b": 1}}},
            ],
        },
        answer("done"),
    )

    run(provider)

    replies = [m for m in provider.received[1] if m["role"] == "tool"]
    assert [m["tool_call_id"] for m in replies] == ["a", "b"]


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


# Conversation memory


def test_follow_up_question_sees_earlier_conversation():
    provider = ScriptedProvider(answer("Paris."), answer("About 2 million."))
    agent = Agent(provider, make_registry())

    agent.run("What is the capital of France?")
    agent.run("What is its population?")

    second_call = provider.received[1]
    assert [m["role"] for m in second_call] == ["system", "user", "assistant", "user"]
    assert second_call[1]["content"] == "What is the capital of France?"
    assert second_call[2]["content"] == "Paris."
    assert second_call[3]["content"] == "What is its population?"


def test_tool_calls_from_earlier_turns_are_remembered():
    provider = ScriptedProvider(
        tool_call("add", {"a": 2, "b": 3}),
        answer("5"),
        answer("You asked me to add 2 and 3."),
    )
    agent = Agent(provider, make_registry())

    agent.run("add 2 and 3")
    agent.run("what did I ask?")

    roles = [m["role"] for m in provider.received[-1]]
    assert roles == ["system", "user", "assistant", "tool", "assistant", "user"]


def test_reset_forgets_the_conversation():
    provider = ScriptedProvider(answer("Paris."), answer("Which city?"))
    agent = Agent(provider, make_registry())

    agent.run("What is the capital of France?")
    agent.reset()
    agent.run("What is its population?")

    assert [m["role"] for m in provider.received[1]] == ["system", "user"]
    assert agent.history[0]["content"] == "What is its population?"


def test_failed_turn_is_not_remembered():
    class BrokenOnce(ScriptedProvider):
        def generate(self, messages, tools=None):
            if not self.received:
                self.received.append(messages)
                raise ConnectionError("Ollama is down")
            return super().generate(messages, tools)

    provider = BrokenOnce(answer("Hello!"))
    agent = Agent(provider, make_registry())

    try:
        agent.run("first try")
    except ConnectionError:
        pass

    assert agent.history == []
    assert agent.run("second try") == "Hello!"
    assert [m["content"] for m in agent.history] == ["second try", "Hello!"]


def test_system_prompt_is_sent_once_and_first():
    provider = ScriptedProvider(answer("a"), answer("b"))
    agent = Agent(provider, make_registry())

    agent.run("one")
    agent.run("two")

    roles = [m["role"] for m in provider.received[1]]
    assert roles.count("system") == 1
    assert roles[0] == "system"
    assert agent.history[0]["role"] == "user"  # not stored in history


def test_oldest_turns_are_dropped_when_history_is_too_long():
    provider = ScriptedProvider(*[answer("x" * 100) for _ in range(5)])
    agent = Agent(provider, make_registry(), max_history_chars=500)

    for number in range(5):
        agent.run(f"question {number}")

    remembered = [m["content"] for m in agent.history if m["role"] == "user"]
    assert remembered[-1] == "question 4"
    assert "question 0" not in remembered
    assert agent._history_size() <= 500


def test_latest_turn_is_kept_even_if_too_long():
    provider = ScriptedProvider(answer("x" * 1000))
    agent = Agent(provider, make_registry(), max_history_chars=100)

    agent.run("big")

    assert [m["content"] for m in agent.history] == ["big", "x" * 1000]


def test_clarification_question_is_remembered():
    provider = ScriptedProvider(
        tool_call("resolve_library_id", {"libraryName": "none", "query": "q"}),
        answer("Looking up FastAPI..."),
    )
    agent = Agent(provider, make_registry())

    question = agent.run("how do I use the library?")
    agent.run("FastAPI")

    # The follow-up "FastAPI" makes sense because the question is in history.
    second_call = provider.received[1]
    assert {"role": "assistant", "content": question} in second_call

    # The tool request that triggered the question still got a reply.
    roles = [m["role"] for m in second_call]
    assert roles == ["system", "user", "assistant", "tool", "assistant", "user"]


# Keeping tool results and history within the context window


def make_registry_with(name, function):
    registry = make_registry()
    registry.register(name, function, "Test tool.", {"type": "object", "properties": {}})
    return registry


def test_long_tool_result_is_shortened_keeping_start_and_end():
    big_output = "START" + "x" * 50_000 + "END"
    provider = ScriptedProvider(tool_call("big", {}), answer("ok"))
    agent = Agent(
        provider,
        make_registry_with("big", lambda: big_output),
        max_tool_result_chars=1_200,
    )

    agent.run("go")

    sent = json.loads(provider.received[1][-1]["content"])
    assert sent["success"] is True
    assert sent["result"].startswith("START")
    assert sent["result"].endswith("END")
    assert "characters omitted" in sent["result"]
    assert len(sent["result"]) < 1_300
    assert "too long to show in full" in sent["note"]


def test_short_tool_result_is_unchanged():
    provider = ScriptedProvider(tool_call("add", {"a": 1, "b": 2}), answer("3"))
    Agent(provider, make_registry(), max_tool_result_chars=100).run("go")

    assert json.loads(provider.received[1][-1]["content"]) == {"success": True, "result": 3}


def test_long_structured_result_is_shortened_too():
    # run_command returns a dict and list_files a list: both are measured
    # as the JSON the model would see.
    output = {"stdout": "line\n" * 10_000, "return_code": 0}
    provider = ScriptedProvider(tool_call("cmd", {}), answer("ok"))
    Agent(
        provider,
        make_registry_with("cmd", lambda: output),
        max_tool_result_chars=600,
    ).run("go")

    sent = json.loads(provider.received[1][-1]["content"])
    assert isinstance(sent["result"], str)
    assert "characters omitted" in sent["result"]


def test_long_error_is_shortened():
    def explode():
        raise ValueError("E" * 5_000)

    provider = ScriptedProvider(tool_call("explode", {}), answer("ok"))
    Agent(
        provider,
        make_registry_with("explode", explode),
        max_tool_result_chars=300,
    ).run("go")

    sent = json.loads(provider.received[1][-1]["content"])
    assert sent["success"] is False
    assert "characters omitted" in sent["error"]


def test_older_history_makes_room_for_a_large_current_turn():
    provider = ScriptedProvider(
        answer("first answer"),
        answer("second answer"),
        tool_call("big", {}),
        answer("done"),
    )
    agent = Agent(
        provider,
        make_registry_with("big", lambda: "y" * 700),
        max_history_chars=1_000,
        max_tool_result_chars=10_000,
    )
    agent.run("first question")
    agent.run("second question")

    agent.run("use the big tool")

    before_tool = [m.get("content") for m in provider.received[2]]
    after_tool = [m.get("content") for m in provider.received[3]]
    # Before the big result arrives, both earlier turns fit...
    assert "first question" in before_tool and "second question" in before_tool
    # ...afterwards, the oldest is left out of the request to make room.
    assert "first question" not in after_tool
    assert after_tool[-1].startswith('{"success": true')


# Progress hooks


def test_progress_hooks_see_each_tool_call_and_full_result():
    events = []
    provider = ScriptedProvider(
        tool_call("add", {"a": 1, "b": 2}),
        tool_call("fail", {}, call_id="call_2"),
        answer("done"),
    )
    agent = Agent(
        provider,
        make_registry(),
        on_tool_start=lambda name, args: events.append(("start", name, args)),
        on_tool_end=lambda name, result: events.append(("end", name, result)),
    )

    agent.run("go")

    assert events == [
        ("start", "add", {"a": 1, "b": 2}),
        ("end", "add", {"success": True, "result": 3}),
        ("start", "fail", {}),
        ("end", "fail", {"success": False, "error": "disk on fire"}),
    ]


def test_end_hook_gets_result_before_it_is_shortened():
    seen = []
    provider = ScriptedProvider(tool_call("big", {}), answer("ok"))
    Agent(
        provider,
        make_registry_with("big", lambda: "z" * 5_000),
        max_tool_result_chars=100,
        on_tool_end=lambda name, result: seen.append(result),
    ).run("go")

    assert seen == [{"success": True, "result": "z" * 5_000}]


def test_no_progress_for_clarification_questions():
    events = []
    provider = ScriptedProvider(
        tool_call("resolve_library_id", {"libraryName": "none", "query": "q"})
    )
    Agent(
        provider,
        make_registry(),
        on_tool_start=lambda *args: events.append(args),
    ).run("which library?")

    assert events == []  # nothing actually ran
