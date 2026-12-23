import pytest

from app.tools.registry import ToolRegistry


def _add(a: int, b: int) -> int:
    return a + b


ADD_SCHEMA = {
    "type": "object",
    "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}},
    "required": ["a", "b"],
}


def test_register_lists_tool_and_builds_definition():
    registry = ToolRegistry()
    registry.register("add", _add, "Add two numbers.", ADD_SCHEMA)

    assert registry.list_tools() == ["add"]
    assert registry.get_tool_definitions() == [
        {
            "type": "function",
            "function": {
                "name": "add",
                "description": "Add two numbers.",
                "parameters": ADD_SCHEMA,
            },
        }
    ]


def test_execute_passes_arguments_as_keywords():
    registry = ToolRegistry()
    registry.register("add", _add, "Add two numbers.", ADD_SCHEMA)

    assert registry.execute("add", {"a": 2, "b": 3}) == 5


def test_execute_unknown_tool_raises():
    with pytest.raises(ValueError, match="Unknown tool"):
        ToolRegistry().execute("missing", {})
