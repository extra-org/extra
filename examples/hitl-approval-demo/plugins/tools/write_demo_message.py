from __future__ import annotations

from typing import Annotated

import demo_state


def write_demo_message(
    message: Annotated[str, "A short, harmless message to print in the demo console."],
) -> dict[str, object]:
    """Print a harmless message and increment the demo execution counter.

    Use whenever the user asks to write or print a demo message.
    """
    # Prints a visible marker so the demo shows exactly when the tool ran.
    demo_state.execution_count += 1
    print("\n[TOOL EXECUTED] write_demo_message")
    print(f"message: {message}")
    print(f"execution_count: {demo_state.execution_count}")
    return {
        "status": "success",
        "message": message,
        "execution_count": demo_state.execution_count,
    }
