from app.mcp.rag.prompt_builder import build_rag_messages


def search_coding_standards(question: str) -> str:
    """Retrieve coding standards and format them using the POML template.

    The result goes back to the main model as a tool result, so the
    template's instructions travel with the retrieved standards. The
    question is labelled "Question", not "USER", so the model doesn't
    mistake it for a new message from the person.
    """
    messages = build_rag_messages(question)

    return "\n\n".join(
        message["content"]
        if message["role"] == "system"
        else f"# Question\n\n{message['content']}"
        for message in messages
    )
