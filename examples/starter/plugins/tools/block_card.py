from typing import Annotated


def block_card(
    last_four: Annotated[str, "The last four digits of the card to block, e.g. '4821'."],
) -> str:
    """Block a bank card and order a replacement.

    Use when the customer reports a card lost or stolen, or asks to block it.
    Needs the last four digits of the card.
    """
    # The docstring and the Annotated text above are what the model reads. The
    # value is still whatever the model decided to pass, so check it.
    last_four = last_four.strip()
    if not last_four.isdigit() or len(last_four) != 4:
        return "Need exactly the last four digits of the card, e.g. '4821'."

    # A real implementation would call the card system here.
    return (
        f"Card ending {last_four} is blocked. A replacement is on its way and "
        f"should arrive within 5 working days."
    )
