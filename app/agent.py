import json
import re
from collections.abc import Callable
from typing import Any

from app.providers.base import LLMProvider
from app.tools.registry import ToolRegistry

# About 7,500 tokens (at roughly 4 characters per token). Older turns are
# dropped past this, so a long session can't overflow the model's context
# window. With Ollama's 16,384-token window this leaves room for the
# system prompt, tool descriptions, the current turn and the reply.
DEFAULT_MAX_HISTORY_CHARS = 30_000

# About 3,000 tokens. A longer tool result (a big file, long test output)
# is shortened, keeping its start and end, so one result can't fill the
# context window by itself.
DEFAULT_MAX_TOOL_RESULT_CHARS = 12_000

SYSTEM_PROMPT = (
    "You are a helpful coding assistant. "
    "Use available tools to complete the user's task. "

    "For questions about this project's coding standards, "
    "naming conventions, Python style, or code quality, "
    "you MUST call search_coding_standards first. "
    "These standards belong to the current project and are "
    "available through the search_coding_standards tool. "
    "Do not ask the user to identify a library when asking "
    "about project coding standards. "
    "Do not use Context7 for project coding standards. "

    "For coding tasks, retrieve the project standards when "
    "relevant, then perform the requested file operations "
    "and run tests when requested. Do not stop after "
    "retrieving coding standards. Continue working on the "
    "original user request until it is completed or you "
    "encounter a genuine blocker. "

    "Use descriptive snake_case names for functions and "
    "variables when appropriate. Follow the retrieved "
    "project standards rather than inventing standards. "

    "For programming documentation questions, use Context7. "
    "First call resolve_library_id with the library name "
    "and the user's question. Then use the exact "
    "Context7-compatible library ID returned by that tool "
    "when calling query_docs. Never pass a plain library "
    "name as libraryId. Do not guess or invent library IDs. "

    "Only use Context7 when the user asks a programming "
    "documentation or library-specific question. "
    "If the library is unclear, ask the user to clarify. "
    "Never switch to an unrelated library without a reason. "

    "After receiving a tool result, decide whether another "
    "tool is needed or whether you can answer the user. "
    "Do not invent tool results. "
    "When implementing code, use the available filesystem "
    "tools to create or edit files and the approved terminal "
    "tool to run requested tests. Inspect test results and "
    "fix failures before reporting completion. "

    "If a tool result has success false, read the error, "
    "correct the tool call, and try again instead of giving up."
)

FALLBACK_RESULT_INSTRUCTIONS = (
    "Continue with the original user request. "
    "Do not treat this tool result as the final "
    "answer unless the original request is "
    "complete. If more tools are needed, call "
    "them. For coding tasks, complete the file "
    "operations and run the requested tests. "
    "For coding standards, use the retrieved "
    "search_coding_standards result. For "
    "documentation, use the exact library ID "
    "returned by resolve_library_id."
)


Message = dict[str, Any]

# Called with the tool name and its arguments just before a tool runs.
ToolStartHook = Callable[[str, dict], None]
# Called with the tool name and its result ({"success": ..., ...}) after.
ToolEndHook = Callable[[str, dict], None]


def _size(messages: list[Message]) -> int:
    """Approximate size of messages in characters, as the model sees them."""
    return sum(
        len(json.dumps(message, ensure_ascii=False)) for message in messages
    )


class Agent:
    """Coordinates the LLM and executes tools in a loop.

    The agent remembers the conversation across calls to run(), so the
    user can ask follow-up questions. Call reset() to start over.
    """

    def __init__(
        self,
        provider: LLMProvider,
        tool_registry: ToolRegistry,
        max_iterations: int = 10,
        max_history_chars: int = DEFAULT_MAX_HISTORY_CHARS,
        max_tool_result_chars: int = DEFAULT_MAX_TOOL_RESULT_CHARS,
        on_tool_start: ToolStartHook | None = None,
        on_tool_end: ToolEndHook | None = None,
    ):
        self.provider = provider
        self.tool_registry = tool_registry
        self.max_iterations = max_iterations
        self.max_history_chars = max_history_chars
        self.max_tool_result_chars = max_tool_result_chars
        # Optional hooks so a user interface can show tool progress.
        self.on_tool_start = on_tool_start
        self.on_tool_end = on_tool_end
        # Each completed turn is the list of messages it added: the user's
        # message, any tool calls and results, and the final answer. Keeping
        # turns whole means trimming never separates a tool call from its
        # result, which would confuse the model.
        self.turns: list[list[Message]] = []

    def reset(self) -> None:
        """Forget the conversation so far."""
        self.turns = []

    @property
    def history(self) -> list[Message]:
        """All remembered messages, oldest first, without the system prompt."""
        return [message for turn in self.turns for message in turn]

    def run(self, user_input: str) -> str:
        """Answer one user message, using tools as needed.

        The turn is added to the history only when it ends with an answer.
        If the provider raises (for example, Ollama is down), nothing is
        remembered, so a half-finished turn can't corrupt the history.
        """
        turn: list[Message] = [{"role": "user", "content": user_input}]
        answer = self._run_turn(turn)

        turn.append({"role": "assistant", "content": answer})
        self.turns.append(turn)
        self._trim_history()

        return answer

    def _run_turn(self, turn: list[Message]) -> str:
        """Run the model and tools until the model answers. Adds to turn."""
        tool_definitions = self.tool_registry.get_tool_definitions()

        for _ in range(self.max_iterations):
            # The current turn always goes in whole; older turns fill
            # whatever room is left, newest first.
            room_for_history = self.max_history_chars - _size(turn)
            messages = [
                {"role": "system", "content": SYSTEM_PROMPT},
                *self._recent_history(room_for_history),
                *turn,
            ]
            response = self.provider.generate(
                messages,
                tools=tool_definitions,
            )

            tool_calls = response.get("tool_calls", []) or []
            content = response.get("content", "") or ""
            json_fallback = False

            # Handle Ollama responses that encode tool calls as JSON text.
            if not tool_calls and content.strip():
                parsed = self._extract_json_tool_call(content)

                if parsed is not None:
                    tool_calls = [parsed]
                    json_fallback = True

            # No tool request: return the model's final answer.
            if not tool_calls:
                if content.strip():
                    return content.strip()

                return (
                    "The model returned an empty response. "
                    "Please try your question again."
                )

            # Record the assistant's tool request.
            if json_fallback:
                turn.append(
                    {
                        "role": "assistant",
                        "content": json.dumps(tool_calls[0]),
                    }
                )
            else:
                turn.append(
                    {
                        "role": "assistant",
                        "content": content,
                        "tool_calls": tool_calls,
                    }
                )

            # Execute requested tools and return their results to the model.
            clarification = None

            for tool_call in tool_calls:
                function_data = tool_call.get("function", tool_call)
                tool_name = function_data.get("name") or "(missing name)"

                question = self._clarification_needed(function_data)
                if question:
                    # Not a model mistake: the user's request is ambiguous.
                    # Ask them rather than letting the model guess, but
                    # still answer the call so the history stays valid.
                    clarification = question
                    tool_result = {
                        "success": False,
                        "error": "The request is ambiguous, so the user "
                        "was asked to clarify.",
                    }
                else:
                    tool_result = self._run_with_hooks(function_data)

                result_text = json.dumps(tool_result, ensure_ascii=False)

                if json_fallback:
                    # Ollama's JSON-text fallback uses a user message
                    # to communicate the tool result back to the model.
                    turn.append(
                        {
                            "role": "user",
                            "content": (
                                f"Result from tool '{tool_name}':\n"
                                f"{result_text}\n\n"
                                f"{FALLBACK_RESULT_INSTRUCTIONS}"
                            ),
                        }
                    )
                else:
                    # Every tool call gets a reply, even a failed one, so
                    # the model always sees what happened to its request.
                    turn.append(
                        {
                            "role": "tool",
                            "name": tool_name,
                            "tool_call_id": tool_call.get("id"),
                            "content": result_text,
                        }
                    )

            if clarification:
                return clarification

        return (
            "I reached the maximum number of tool-call iterations "
            "before completing the request. Please try again."
        )

    def _run_with_hooks(self, function_data: dict) -> dict:
        """Run a tool call, telling the progress hooks before and after."""
        tool_name = function_data.get("name") or "(missing name)"
        arguments = function_data.get("arguments", {})

        if self.on_tool_start:
            self.on_tool_start(tool_name, arguments)

        tool_result = self._execute_tool_call(function_data)

        # The hook sees the full result; only the model's copy is shortened.
        if self.on_tool_end:
            self.on_tool_end(tool_name, tool_result)

        return self._limit_size(tool_result)

    def _execute_tool_call(self, function_data: dict) -> dict:
        """Run one tool call and describe the outcome for the model.

        Mistakes in the call itself (no name, unknown tool, bad arguments)
        are reported like any other tool error, so the model can fix its
        request and try again instead of the turn ending.
        """
        tool_name = function_data.get("name")
        if not tool_name:
            return self._tool_error(
                "The tool call has no name. Call one of the available tools."
            )

        if tool_name not in self.tool_registry.list_tools():
            return self._tool_error(f"There is no tool named '{tool_name}'.")

        arguments = function_data.get("arguments", {})

        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments) if arguments.strip() else {}
            except json.JSONDecodeError as error:
                return self._tool_error(
                    f"The arguments for '{tool_name}' are not valid JSON "
                    f"({error}). Send them as a JSON object."
                )

        if not isinstance(arguments, dict):
            return self._tool_error(
                f"The arguments for '{tool_name}' must be a JSON object, "
                f"not {type(arguments).__name__}."
            )

        try:
            result = self.tool_registry.execute(tool_name, arguments)
        except Exception as error:
            return {"success": False, "error": str(error)}

        return {"success": True, "result": result}

    def _limit_size(self, tool_result: dict) -> dict:
        """Shorten a result or error that is too long for the context.

        Keeps the first two thirds and the last third of the allowed size:
        the start of a file, and the end of command output (where pytest
        prints its summary), are usually the most useful parts.
        """
        key = "result" if "result" in tool_result else "error"
        value = tool_result[key]
        text = value if isinstance(value, str) else json.dumps(
            value, ensure_ascii=False
        )

        if len(text) <= self.max_tool_result_chars:
            return tool_result

        head_size = self.max_tool_result_chars * 2 // 3
        tail_size = self.max_tool_result_chars - head_size
        omitted = len(text) - head_size - tail_size
        shortened = (
            f"{text[:head_size]}\n\n"
            f"[... {omitted:,} characters omitted ...]\n\n"
            f"{text[-tail_size:]}"
        )

        return {
            **tool_result,
            key: shortened,
            "note": (
                f"This {key} was {len(text):,} characters, too long to show "
                "in full, so the middle was left out. To see a specific "
                "part of a file, use search_in_files to find it."
            ),
        }

    def _tool_error(self, message: str) -> dict:
        """A tool error that also lists the tools the model can call."""
        available = ", ".join(self.tool_registry.list_tools())
        return {
            "success": False,
            "error": f"{message} Available tools: {available}.",
        }

    def _recent_history(self, budget: int) -> list[Message]:
        """The newest whole turns that fit in budget characters."""
        kept: list[list[Message]] = []
        used = 0

        for turn in reversed(self.turns):
            used += _size(turn)
            if used > budget:
                break
            kept.insert(0, turn)

        return [message for turn in kept for message in turn]

    def _trim_history(self) -> None:
        """Drop the oldest turns until the history fits the budget.

        The most recent turn is always kept, even if it alone is too long.
        """
        while (
            len(self.turns) > 1
            and self._history_size() > self.max_history_chars
        ):
            self.turns.pop(0)

    def _history_size(self) -> int:
        return _size(self.history)

    def _extract_json_tool_call(self, content: str) -> dict | None:
        """Extract a JSON tool call from a model response."""
        if not content.strip():
            return None

        # First, try parsing the entire response as JSON.
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError:
            parsed = None

        if isinstance(parsed, dict):
            if (
                parsed.get("name") in self.tool_registry.list_tools()
                and "arguments" in parsed
            ):
                return parsed

        # Ollama may include explanatory text before or after the JSON.
        decoder = json.JSONDecoder()
        pattern = re.compile(
            r'\{\s*"name"\s*:\s*"[^"]+"\s*,\s*"arguments"\s*:'
        )

        for match in pattern.finditer(content):
            try:
                parsed, _ = decoder.raw_decode(content[match.start():])
            except json.JSONDecodeError:
                continue

            if (
                isinstance(parsed, dict)
                and parsed.get("name") in self.tool_registry.list_tools()
                and "arguments" in parsed
            ):
                return parsed

        return None

    def _clarification_needed(self, function_data: dict) -> str | None:
        """Return a question for the user if the request is too vague."""
        arguments = function_data.get("arguments", {})

        if function_data.get("name") == "resolve_library_id" and isinstance(
            arguments, dict
        ):
            library_name = str(
                arguments.get("libraryName", "")
            ).strip()

            if library_name.lower() in ("", "none", "null", "unknown"):
                return (
                    "Which programming library do you mean? "
                    "For example, FastAPI, Pydantic, or React."
                )

        return None
