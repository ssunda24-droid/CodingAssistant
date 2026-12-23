import os
import sys
import time
from pathlib import Path

import pytest
from mcp import StdioServerParameters

from app.mcp.connections import MCPConnectionPool, tool_result_text

# A real (tiny) MCP server, so these tests check real process handling.
FAKE_SERVER = StdioServerParameters(
    command=sys.executable,
    args=[str(Path(__file__).with_name("fake_mcp_server.py"))],
)


@pytest.fixture
def pool():
    pool = MCPConnectionPool()
    yield pool
    pool.close()


def call(pool, tool_name, arguments=None, timeout=10):
    result = pool.call_tool("fake", FAKE_SERVER, tool_name, arguments or {}, timeout)
    return tool_result_text(result, tool_name)


def is_running(pid: str) -> bool:
    try:
        os.kill(int(pid), 0)  # signal 0 only checks the process exists
    except ProcessLookupError:
        return False
    return True


def test_server_is_reused_between_calls(pool):
    first = call(pool, "process_id")

    assert call(pool, "process_id") == first
    assert call(pool, "process_id") == first


def test_tool_error_message_reaches_caller_and_server_stays_up(pool):
    pid = call(pool, "process_id")

    with pytest.raises(RuntimeError, match="failed on purpose"):
        call(pool, "fail")

    # A tool error is a normal answer, not a broken server.
    assert call(pool, "process_id") == pid


def test_crashed_server_is_restarted_on_next_call(pool):
    old_pid = call(pool, "process_id")

    with pytest.raises(RuntimeError, match="failed while running 'crash'"):
        call(pool, "crash")

    new_pid = call(pool, "process_id")
    assert new_pid != old_pid


def test_hung_call_times_out_and_server_is_restarted(pool):
    old_pid = call(pool, "process_id")

    with pytest.raises(TimeoutError, match="longer than 0.5 seconds"):
        call(pool, "sleep", {"seconds": 30}, timeout=0.5)

    new_pid = call(pool, "process_id")
    assert new_pid != old_pid


def test_close_stops_server_processes():
    pool = MCPConnectionPool()
    pid = call(pool, "process_id")
    assert is_running(pid)

    pool.close()

    # The process may take a moment to exit after its pipes close.
    for _ in range(50):
        if not is_running(pid):
            break
        time.sleep(0.05)

    assert not is_running(pid)


def test_close_without_any_calls_is_safe():
    MCPConnectionPool().close()
