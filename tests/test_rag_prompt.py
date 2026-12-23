import pytest

from app.mcp.rag import retriever
from app.mcp.rag.server import search_coding_standards

STANDARDS = """# Python Standards

## Naming
- Use snake_case for functions.
- Use PascalCase for classes.

## Testing
- Every bug fix needs a test.
"""


@pytest.fixture(autouse=True)
def knowledge_base(tmp_path, monkeypatch):
    (tmp_path / "python_standards.md").write_text(STANDARDS)
    monkeypatch.setattr(retriever, "KNOWLEDGE_BASE", tmp_path)


def test_result_contains_instructions_standards_and_question():
    # The MCP tool function itself, so this checks the wiring as well.
    result = search_coding_standards("How should I name functions?")

    assert "using only the retrieved coding standards" in result  # POML task
    assert "Use snake_case for functions." in result  # retrieved standard
    assert "# Question\n\nHow should I name functions?" in result
    assert "# Output Format" in result


def test_markdown_structure_is_kept():
    result = search_coding_standards("How should I name functions?")

    # Headings and bullets stay on their own lines, not one paragraph.
    assert "## Naming\n- Use snake_case for functions.\n- Use PascalCase" in result


def test_question_is_not_labelled_as_a_user_message():
    result = search_coding_standards("naming?")

    assert "USER:" not in result
    assert "SYSTEM:" not in result
