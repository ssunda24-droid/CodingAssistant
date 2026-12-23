"""Manual check: the agent recovers from a failed tool call.

Runs the real tools through the real MCP filesystem server, with a fake
model in place of Ollama. The fake model asks for an edit that can't
work, then reads the file. The script checks that the failed edit was
reported to the model, the file is unchanged, and the run still finished.

Run from the project root:

    python -m scripts.check_agent_recovery
"""

import json

from app.agent import Agent
from app.cli import build_registry
from app.settings import project_root

SAMPLE_PATH = "test_workspace/recovery_sample.py"
SAMPLE_CONTENT = "def greet(name):\n    return f'Hello, {name}!'\n"


class FakeProvider:
    """Simulates an LLM that recovers after a tool error."""

    def __init__(self):
        self.calls = 0
        self.tool_results = []

    def generate(self, messages, tools=None):
        self.calls += 1

        # Keep each tool result the agent sends back, for checking later.
        if messages[-1]["role"] == "tool":
            self.tool_results.append(json.loads(messages[-1]["content"]))

        if self.calls == 1:
            # Request an edit using text that doesn't exist.
            return {
                "content": "",
                "tool_calls": [{
                    "function": {
                        "name": "edit_file",
                        "arguments": {
                            "path": SAMPLE_PATH,
                            "old_text": "def greet(user):",
                            "new_text": "def greet(person):",
                        },
                    },
                    "id": "call_1",
                }],
            }

        if self.calls == 2:
            # Check whether the file remained unchanged.
            return {
                "content": "",
                "tool_calls": [{
                    "function": {
                        "name": "read_file",
                        "arguments": {"path": SAMPLE_PATH},
                    },
                    "id": "call_2",
                }],
            }

        return {
            "content": (
                "The edit failed because the target text was not found. "
                "I read the file afterward and confirmed its contents."
            ),
            "tool_calls": [],
        }


def main() -> int:
    sample = project_root() / SAMPLE_PATH
    sample.write_text(SAMPLE_CONTENT, encoding="utf-8")

    try:
        provider = FakeProvider()
        agent = Agent(provider=provider, tool_registry=build_registry())
        answer = agent.run(
            "Try the invalid edit, then read the file and explain the result."
        )

        edit_result, read_result = provider.tool_results
        checks = {
            "edit failure was reported to the model": (
                edit_result["success"] is False
                and "not found" in edit_result["error"]
            ),
            "read succeeded after the failure": (
                read_result["success"] is True
                and read_result["result"] == SAMPLE_CONTENT
            ),
            "file is unchanged": (
                sample.read_text(encoding="utf-8") == SAMPLE_CONTENT
            ),
            "agent finished with an answer": provider.calls == 3,
        }
    finally:
        sample.unlink(missing_ok=True)

    print("\nFINAL ANSWER:\n", answer)
    print()
    for name, passed in checks.items():
        print(f"{'PASS' if passed else 'FAIL'}: {name}")

    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
