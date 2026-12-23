"""Keep MCP servers running and reuse them for every tool call.

Starting a server costs far more than calling a tool on it: about 0.25 s
for the local Python servers and about 2 s for Context7 through npx.
Each server is now started on its first call and reused after that.

The agent is synchronous but the MCP client is async, so one background
thread runs an event loop that owns every server connection. Each
connection is a single long-running task that opens the server, then
handles calls from a queue. Keeping the whole connection inside one task
matters: the MCP client uses anyio task groups, which must be opened and
closed by the same task.
"""

import asyncio
import atexit
import threading
from collections.abc import Callable
from concurrent.futures import (
    Future,
    InvalidStateError,
)
from concurrent.futures import TimeoutError as FutureTimeoutError

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from app.settings import debug_log, mcp_server_log

DEFAULT_CALL_TIMEOUT_SECONDS = 120
SHUTDOWN_TIMEOUT_SECONDS = 5


def tool_result_text(result, tool_name: str) -> str:
    """Return a tool result's text, or raise if the tool reported an error."""
    output = "\n".join(
        item.text for item in result.content if hasattr(item, "text")
    )

    if result.is_error:
        raise RuntimeError(output or f"{tool_name} failed")

    return output


def _settle(reply: Future, result=None, error: BaseException | None = None) -> None:
    """Deliver a result unless the caller already gave up on it."""
    try:
        if error is not None:
            reply.set_exception(error)
        else:
            reply.set_result(result)
    except InvalidStateError:
        pass  # cancelled after a timeout


def _root_cause(error: BaseException) -> BaseException:
    """Unwrap anyio's ExceptionGroups to the error that actually happened."""
    while isinstance(error, BaseExceptionGroup) and len(error.exceptions) == 1:
        error = error.exceptions[0]
    return error


class _Connection:
    """One running MCP server and the task that talks to it."""

    def __init__(self, name: str, params: StdioServerParameters):
        self.name = name
        self.params = params
        self.requests: asyncio.Queue = asyncio.Queue()
        # Set as soon as this connection stops taking requests, before the
        # server has finished shutting down, so new calls go elsewhere.
        self.closed = False
        self.task = asyncio.create_task(self._serve())

    @property
    def usable(self) -> bool:
        return not self.closed and not self.task.done()

    async def _serve(self) -> None:
        with mcp_server_log() as errlog:
            async with stdio_client(self.params, errlog=errlog) as streams:
                read_stream, write_stream = streams
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    debug_log(f"[MCP] Started {self.name}")
                    try:
                        await self._handle_requests(session)
                    finally:
                        self.closed = True

        debug_log(f"[MCP] Stopped {self.name}")

    async def _handle_requests(self, session: ClientSession) -> None:
        while True:
            request = await self.requests.get()
            if request is None:  # shutdown signal
                break

            tool_name, arguments, reply = request
            if reply.done():  # caller gave up (timeout)
                continue

            debug_log(f"[MCP] Calling {self.name} {tool_name}")
            try:
                result = await session.call_tool(
                    tool_name,
                    arguments=arguments,
                )
            except Exception as error:
                _settle(reply, error=RuntimeError(
                    f"MCP server '{self.name}' failed while running "
                    f"'{tool_name}': {error}. It will be restarted on the "
                    "next call."
                ))
                # The session may be broken; let the next call
                # start a fresh server.
                raise
            else:
                _settle(reply, result=result)

    def fail_waiting_requests(self, error: BaseException) -> None:
        """Release callers still waiting when the server stops."""
        while not self.requests.empty():
            request = self.requests.get_nowait()
            if request is not None:
                _settle(request[2], error=error)


class MCPConnectionPool:
    """Starts MCP servers on first use and keeps them for later calls."""

    def __init__(self):
        self._lock = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._connections: dict[str, _Connection] = {}

    def call_tool(
        self,
        name: str,
        params: StdioServerParameters,
        tool_name: str,
        arguments: dict,
        timeout: float = DEFAULT_CALL_TIMEOUT_SECONDS,
    ):
        """Call a tool on the named server, starting the server if needed.

        Returns the MCP CallToolResult. If the server crashed or the call
        timed out, the server is restarted on the next call.
        """
        reply: Future = Future()
        self._run_in_loop(
            lambda: self._submit(name, params, tool_name, arguments, reply)
        )

        try:
            return reply.result(timeout=timeout)
        except FutureTimeoutError:
            reply.cancel()
            self._run_in_loop(lambda: self._discard(name))
            raise TimeoutError(
                f"MCP tool '{tool_name}' on '{name}' took longer than "
                f"{timeout} seconds. The server will be restarted."
            ) from None

    def close(self) -> None:
        """Stop every server and the background thread."""
        with self._lock:
            loop, thread = self._loop, self._thread
            self._loop = self._thread = None

        if loop is None:
            return

        stopping = asyncio.run_coroutine_threadsafe(self._stop_all(), loop)
        try:
            stopping.result(timeout=SHUTDOWN_TIMEOUT_SECONDS)
        except Exception:
            pass  # best effort at exit; never block shutdown

        loop.call_soon_threadsafe(loop.stop)
        thread.join(timeout=SHUTDOWN_TIMEOUT_SECONDS)

    # Everything below runs on the background event loop.

    def _submit(self, name, params, tool_name, arguments, reply) -> None:
        connection = self._connections.get(name)

        if connection is None or not connection.usable:
            connection = _Connection(name, params)
            connection.task.add_done_callback(
                lambda task, c=connection: self._on_stopped(c, task)
            )
            self._connections[name] = connection

        connection.requests.put_nowait((tool_name, arguments, reply))

    def _on_stopped(self, connection: _Connection, task: asyncio.Task) -> None:
        if self._connections.get(connection.name) is connection:
            del self._connections[connection.name]

        if task.cancelled():
            error: BaseException = RuntimeError(
                f"MCP server '{connection.name}' was stopped."
            )
        else:
            failure = task.exception()
            if failure is None:
                error = RuntimeError(
                    f"MCP server '{connection.name}' stopped unexpectedly."
                )
            else:
                error = _root_cause(failure)
                debug_log(f"[MCP] {connection.name} failed: {error!r}")

        connection.fail_waiting_requests(error)

    def _discard(self, name: str) -> None:
        connection = self._connections.pop(name, None)
        if connection is not None:
            connection.closed = True
            connection.task.cancel()

    async def _stop_all(self) -> None:
        connections = list(self._connections.values())
        self._connections.clear()

        for connection in connections:
            connection.requests.put_nowait(None)

        if connections:
            await asyncio.wait(
                [connection.task for connection in connections],
                timeout=SHUTDOWN_TIMEOUT_SECONDS,
            )

        for connection in connections:
            connection.task.cancel()

    def _run_in_loop(self, function: Callable[[], None]) -> None:
        """Run a function on the background loop and wait for it."""
        loop = self._ensure_loop()
        done: Future = Future()

        def run() -> None:
            try:
                function()
            except BaseException as error:
                done.set_exception(error)
            else:
                done.set_result(None)

        loop.call_soon_threadsafe(run)
        done.result()

    def _ensure_loop(self) -> asyncio.AbstractEventLoop:
        with self._lock:
            if self._loop is None:
                loop = asyncio.new_event_loop()
                thread = threading.Thread(
                    target=loop.run_forever,
                    name="mcp-connections",
                    daemon=True,
                )
                thread.start()
                self._loop, self._thread = loop, thread
            return self._loop


# One shared pool for the whole app, closed when the program exits.
pool = MCPConnectionPool()
atexit.register(pool.close)
