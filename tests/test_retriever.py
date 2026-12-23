import pytest

from app.mcp.rag import retriever

STANDARDS = """# Python Standards

## Naming
Use snake_case for functions and variables.

## Error Handling
Raise specific exceptions instead of bare except.

## Documentation
Every public function needs a docstring.
"""


@pytest.fixture
def knowledge_base(tmp_path, monkeypatch):
    (tmp_path / "python_standards.md").write_text(STANDARDS)
    monkeypatch.setattr(retriever, "KNOWLEDGE_BASE", tmp_path)
    return tmp_path


def test_returns_most_relevant_section_first(knowledge_base):
    result = retriever.retrieve_context("how should I handle errors and exceptions?", top_k=1)

    assert "## Error Handling" in result
    assert "## Naming" not in result
    assert result.startswith("Source: python_standards.md")


def test_broad_question_returns_every_section(knowledge_base):
    result = retriever.retrieve_context("What coding standards does this project use?")

    for heading in ("## Naming", "## Error Handling", "## Documentation"):
        assert heading in result


def test_no_match_falls_back_to_whole_document(knowledge_base):
    result = retriever.retrieve_context("kubernetes deployment")

    assert result == f"Source: python_standards.md\n{STANDARDS}"


def test_empty_knowledge_base(tmp_path, monkeypatch):
    monkeypatch.setattr(retriever, "KNOWLEDGE_BASE", tmp_path)

    assert retriever.retrieve_context("naming") == "No coding standards documents were found."


def test_top_k_must_be_positive(knowledge_base):
    with pytest.raises(ValueError):
        retriever.retrieve_context("naming", top_k=0)
