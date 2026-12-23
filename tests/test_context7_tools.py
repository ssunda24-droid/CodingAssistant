import pytest

from app.mcp import context7_tools


@pytest.fixture
def fake_context7(monkeypatch):
    """Replace the network call with a fake and start with no known IDs."""
    calls = []

    def fake_run(tool_name, arguments):
        calls.append((tool_name, arguments))
        if tool_name == "resolve-library-id":
            return "Matches:\n- Library ID: /tiangolo/fastapi\n- Other: /pydantic/pydantic"
        return "FastAPI docs..."

    monkeypatch.setattr(context7_tools, "_run_context7_tool", fake_run)
    monkeypatch.setattr(context7_tools, "_valid_library_ids", set())
    return calls


def test_query_docs_accepts_id_returned_by_resolve(fake_context7):
    context7_tools.resolve_library_id("FastAPI", "routing")

    assert context7_tools.query_docs("/tiangolo/fastapi", "routing") == "FastAPI docs..."
    assert fake_context7[-1] == (
        "query-docs",
        {"libraryId": "/tiangolo/fastapi", "query": "routing"},
    )


@pytest.mark.parametrize("library_id", ["fastapi", "tiangolo/fastapi", "/fastapi", ""])
def test_query_docs_rejects_malformed_ids(fake_context7, library_id):
    with pytest.raises(ValueError, match="Invalid Context7 library ID"):
        context7_tools.query_docs(library_id, "q")
    assert fake_context7 == []


def test_query_docs_rejects_ids_never_returned(fake_context7):
    # Stops the model from inventing a plausible-looking ID.
    with pytest.raises(ValueError, match="not returned by Context7"):
        context7_tools.query_docs("/made/up", "q")
    assert fake_context7 == []
