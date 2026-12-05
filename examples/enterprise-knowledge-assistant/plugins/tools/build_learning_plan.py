from typing import Annotated

_LEVELS = ("beginner", "intermediate", "advanced")


def build_learning_plan(
    topics: Annotated[list[str], "Topics to learn, in the order they should be studied."],
    experience_level: Annotated[
        str, "The learner's experience level: beginner, intermediate or advanced."
    ] = "beginner",
    weeks: Annotated[
        int | None, "Total length of the plan in weeks. Defaults to one week per topic."
    ] = None,
) -> str:
    """Build a phased, week-by-week learning roadmap in markdown.

    Use once the research findings are collected, to turn the ordered topics
    into a plan to present to the user.
    """
    topics = [str(t).strip() for t in topics if str(t).strip()]
    if not topics:
        return "No topics provided. Call again with an ordered list of topics."

    level = experience_level if experience_level in _LEVELS else "beginner"
    total_weeks = max(weeks or len(topics), 1)
    per_topic = max(total_weeks // len(topics), 1)

    lines = [f"# Learning plan ({level}, ~{total_weeks} weeks)", ""]
    week = 1
    for topic in topics:
        end = min(week + per_topic - 1, total_weeks)
        span = f"Week {week}" if end == week else f"Weeks {week}-{end}"
        lines.append(f"- **{span}:** {topic}")
        week = end + 1
    lines.append("")
    lines.append("Adjust pace as needed — each phase builds on the previous one.")
    return "\n".join(lines)
