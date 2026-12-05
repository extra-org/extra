from typing import Annotated

_DEFAULT_CRITERIA = ["Maturity", "Ecosystem", "Learning curve", "Performance"]


def generate_decision_matrix(
    options: Annotated[list[str], "The technologies to compare, e.g. ['Kafka', 'RabbitMQ']."],
    criteria: Annotated[
        list[str] | None,
        "Dimensions to compare them on. Defaults to maturity, ecosystem, learning "
        "curve and performance.",
    ] = None,
    scores: Annotated[
        dict[str, str] | None,
        "Short findings per cell, keyed 'option/criterion', e.g. "
        "{'Kafka/Maturity': 'Very mature'}. Missing cells show n/a.",
    ] = None,
) -> str:
    """Build a markdown comparison table of technologies against criteria.

    Use once the repository analysis and official documentation have been
    gathered, to present the comparison side by side.
    """
    options = [str(o).strip() for o in options if str(o).strip()]
    if not options:
        return "No options provided. Call again with the technologies to compare."

    rows_criteria = [str(c) for c in criteria or []] or _DEFAULT_CRITERIA
    cells = scores or {}

    header = "| Criterion | " + " | ".join(options) + " |"
    separator = "| --- " * (len(options) + 1) + "|"
    rows = [
        "| "
        + criterion
        + " | "
        + " | ".join(str(cells.get(f"{option}/{criterion}", "n/a")) for option in options)
        + " |"
        for criterion in rows_criteria
    ]
    return "\n".join([header, separator, *rows])
