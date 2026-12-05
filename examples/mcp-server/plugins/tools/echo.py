from typing import Annotated


def echo(text: Annotated[str, "The text to send back unchanged."]) -> str:
    """Echo the text back unchanged. Use to check that the MCP wiring works."""
    return text
