# CodingAssistant

[![Tests](https://github.com/ssunda24-droid/CodingAssistant/actions/workflows/tests.yml/badge.svg)](https://github.com/ssunda24-droid/CodingAssistant/actions/workflows/tests.yml)

CodingAssistant is a command-line coding assistant built around a local Ollama language model. It can inspect and edit files in the project, run a small set of approved development commands, retrieve the project's Python coding standards, and look up programming documentation through Context7.

## Features

- Conversational coding help using Ollama and the `qwen2.5-coder:7b` model by default.
- Tool calling for file reading, writing, listing, searching, and targeted edits.
- A filesystem MCP server that confines file access to the project and excludes common secret and generated-file locations.
- A restricted terminal tool for commands such as `pwd`, `ls`, `git status`, `git diff`, and `pytest`.
- Local coding-standard retrieval from Markdown files under `knowledge_base/`.
- Context7 documentation lookup for library-specific programming questions.
- A provider interface with Ollama and Groq implementations.

## Architecture

```mermaid
flowchart TD
		U[User] --> CLI[CLI: app/cli.py]
		CLI --> A[Agent: app/agent.py]
		A --> P[Ollama provider]
		A --> R[Tool registry]
		R --> FS[Filesystem MCP server]
		R --> TERM[Approved terminal tool]
		R --> RAG[Local standards MCP server]
		R --> C7[Context7 MCP server]
		FS --> FSL[Project filesystem utilities]
		RAG --> KB[knowledge_base Markdown]
		C7 --> DOCS[Library documentation]
		FS --> A
		TERM --> A
		RAG --> A
		C7 --> A
		A --> P
		P --> CLI
		CLI --> U
```

The CLI builds a `ToolRegistry` and passes it, together with an `OllamaProvider`, to the `Agent`. On each turn, the agent sends the conversation and registered tool definitions to the model. If the model requests a tool, the agent validates and executes it, appends the result to the conversation, and asks the model to continue. The loop is capped at 10 iterations.

The local filesystem and coding-standards MCP servers are started over stdio when called. Context7 is also launched over stdio using `npx` and `@upstash/context7-mcp`. The coding-standards retriever ranks Markdown sections by keyword overlap; it does not currently use embeddings or a vector database.

## Technology Stack

- **Python 3.10+** for the CLI, agent, providers, and tools.
- **Ollama** for local model inference (`qwen2.5-coder:7b` by default).
- **Model Context Protocol (MCP)** Python SDK for local stdio MCP clients and servers.
- **Context7 MCP** (`@upstash/context7-mcp`) for external library documentation.
- **Requests** for the Ollama HTTP API.
- **Groq Python SDK** for the optional Groq provider implementation.
- **POML** for the coding-standards prompt: the MCP server renders the retrieved standards through `app/mcp/rag/coding_standards.poml`, so the instructions to answer only from the project's standards reach the model with them. POML runs a bundled Node.js renderer (installed with the `poml` package).
- **pytest** for automated tests.

## Requirements

- Python 3.10 or newer.
- Ollama installed and running locally.
- Node.js and npm available on `PATH` for Context7 lookups. Context7 is only needed when using documentation lookup.
- Internet access when using Context7 or installing Python packages.

## Setup

Run these commands from the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install mcp pytest
ollama pull qwen2.5-coder:7b
```

The application imports the MCP SDK, but `mcp` is not currently listed in `requirements.txt`, so it is installed separately above. `pytest` is included as a development/test dependency in the command because it is needed to run the test suite.

Start Ollama if it is not already running. On systems where the Ollama service is not started automatically, run:

```bash
ollama serve
```

Keep that process running, then open another terminal in the repository root and launch the assistant:

```bash
python -m app.cli
```

Enter a prompt at `You:`. The assistant remembers the conversation, so you can ask follow-up questions such as "now add a docstring to it". While it works, each tool call is shown on its own line, such as `→ read_file(path=app/cli.py)  ✓`, with `✗` and a short reason when a call fails or a command (such as a test run) exits with an error. Type `/reset` to start a new conversation, or `exit` to quit. In long sessions the oldest messages are forgotten first. The CLI uses Ollama by default; set `CODING_ASSISTANT_PROVIDER=groq` and `GROQ_API_KEY` to use Groq instead.

## Example Prompts

```text
List the Python files in this project.
Search the project for TODO comments.
Read test_workspace/greeting.py and explain what it does.
What naming conventions does this project follow?
Look up the current pytest documentation for parametrized tests.
```

The assistant is expected to use the coding-standards tool for questions about this project's conventions and Context7 for library documentation questions.

## Tools

| Tool | Purpose |
| --- | --- |
| `read_file` | Read a project text file. |
| `write_file` | Create or overwrite a project text file. |
| `list_files` | List files and directories under the project root. |
| `search_in_files` | Search project files for matching text. |
| `edit_file` | Replace one unique text occurrence in a file. |
| `run_command` | Run commands permitted by the terminal allowlist. |
| `search_coding_standards` | Retrieve relevant sections from local coding standards. |
| `resolve_library_id` | Find a Context7 library ID before requesting documentation. |
| `query_docs` | Retrieve documentation for a previously resolved Context7 library ID. |

Filesystem operations reject paths outside the project root and block `.env` files, virtual environments, Git metadata, common generated directories, and `.pem`/`.key` files. The terminal tool does not invoke a shell and accepts only a limited set of development commands; it is not a general-purpose command runner.

## Tests

Run the test suite from the repository root with the virtual environment activated:

```bash
python -m pytest
```

The unit tests in `tests/` cover the agent loop, tool registry, filesystem sandbox, terminal allowlist, Context7 ID validation, and coding-standards retrieval. They use fakes in place of the LLM and MCP servers, so they need no network, Ollama, or API keys. `pytest.ini` also collects the example tests in `test_workspace/`.

Check code style and common mistakes with the linter (settings in `ruff.toml`). Many problems can be fixed automatically with `--fix`:

```bash
ruff check .
ruff check . --fix
```

GitHub Actions (`.github/workflows/tests.yml`) runs the linter and the tests on every push and pull request.

The `scripts/check_*.py` files are manual checks, not pytest tests. Most need a live service (Ollama, Groq or Context7). Run them from the repository root with `python -m`, for example `python -m scripts.check_agent_recovery`.

## Project Structure

```text
app/
	agent.py                 LLM/tool orchestration loop
	settings.py              Settings read from environment variables
	cli.py                   CLI entry point and tool registration
	providers/               Ollama and Groq provider adapters
	tools/                   Tool registry, filesystem utilities, terminal allowlist
	mcp/                     MCP clients, servers, Context7 adapter, and RAG
knowledge_base/             Local standards documents used by retrieval
test_workspace/             Small example files for assistant tasks
tests/                      Offline pytest unit tests
scripts/                    Manual checks against live services
requirements.txt            Python package requirements
ruff.toml                   Linter settings
.github/workflows/          GitHub Actions: lint and tests on every push
```

## Configuration Notes

Settings come from environment variables. All are optional.

| Variable | Default | Purpose |
| --- | --- | --- |
| `OLLAMA_MODEL` | `qwen2.5-coder:7b` | Ollama model to use. It must already be downloaded with `ollama pull`. |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Address of the Ollama server. |
| `OLLAMA_NUM_CTX` | `16384` | Tokens Ollama reads per request. Ollama's own default (2048) is too small for the conversation and tool results. Larger values use more memory. |
| `CODING_ASSISTANT_PROVIDER` | `ollama` | `ollama` or `groq`. |
| `CODING_ASSISTANT_ROOT` | this repository | The project folder the assistant may read, edit and run commands in. A home folder, a folder above it, or `/` is refused. |
| `CODING_ASSISTANT_DEBUG` | off | Set to `1` to show MCP connection messages and server logs. |
| `GROQ_MODEL` | `openai/gpt-oss-20b` | Model for the Groq provider. |
| `GROQ_API_KEY` | none | Required when `CODING_ASSISTANT_PROVIDER=groq`. |

For example, to try another model with debug output:

```bash
OLLAMA_MODEL=llama3.1:8b CODING_ASSISTANT_DEBUG=1 python -m app.cli
```

The CLI prints the model and project folder it is using when it starts. An invalid setting stops it with a one-line explanation.

- The assistant only works inside the project folder (`CODING_ASSISTANT_ROOT`, or this repository by default), wherever the CLI is started from.
- Tool results longer than 12,000 characters are shortened, keeping the start and end, so one large file or test run can't fill the model's context.
- Launch the app with `python -m app.cli`.
- Each MCP server (filesystem, coding standards, Context7) starts on its first tool call and stays running until the app exits, so later calls are fast. A server that crashes or takes longer than 120 seconds is restarted on the next call. Restart the app to pick up changes to a server's code.
