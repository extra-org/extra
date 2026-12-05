"""Tests for the offline check that tools carry their LLM-facing metadata (#114).

A tool's docstring is its description and each parameter needs an
``Annotated[T, "..."]`` description. The scan is static (AST) — tool files are
parsed, never executed — so these tests write real tool files into tmp_path.
"""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent

from agent_engine.core.spec import (
    AgentSpec,
    BasePromptSet,
    GraphNode,
    ModelConfig,
    OrchestratorPromptSet,
    OrchestratorSpec,
    SystemMeta,
    SystemSpec,
    ToolSpec,
)
from agent_engine.core.tool_metadata import ToolMetadataError, validate_tool_metadata

_MODEL = ModelConfig(provider="fake", name="fake", temperature=None)


def agent(node_id: str, *tool_ids: str) -> GraphNode:
    spec = AgentSpec(
        id=node_id,
        name=node_id,
        description=f"{node_id} agent",
        model=_MODEL,
        prompts=BasePromptSet(),
        tools=tuple(ToolSpec(t, t) for t in tool_ids),
    )
    return GraphNode(node=spec)


def orchestrator(node_id: str, children: list[GraphNode]) -> GraphNode:
    spec = OrchestratorSpec(
        id=node_id,
        name=node_id,
        description=f"{node_id} orchestrator",
        model=_MODEL,
        prompts=OrchestratorPromptSet(),
    )
    return GraphNode(node=spec, children=tuple(children))


def system(graph: GraphNode) -> SystemSpec:
    return SystemSpec(meta=SystemMeta(name="test-system"), defaults=None, graph=graph)


def write_tool(base: Path, tool_id: str, source: str) -> None:
    path = base / "plugins" / "tools" / f"{tool_id}.py"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dedent(source), encoding="utf-8")


def problems(tmp_path: Path, source: str) -> list[str]:
    """Problems reported for a single ``get_customer`` tool ([] when valid)."""
    write_tool(tmp_path, "get_customer", source)
    errors = validate_tool_metadata(system(agent("a", "get_customer")), tmp_path)
    assert len(errors) <= 1
    return list(errors[0].problems) if errors else []


NO_DOC = (
    "Tool description is missing. Add a docstring to get_customer() saying "
    "what the tool does and when to use it."
)


def missing(param: str) -> str:
    return (
        f'Parameter "{param}" is missing a description. '
        f'Annotate it as {param}: Annotated[<type>, "<what to pass>"].'
    )


def empty(param: str) -> str:
    return f'Parameter "{param}" has an empty description.'


def test_fully_described_tool_is_valid(tmp_path: Path) -> None:
    assert (
        problems(
            tmp_path,
            '''\
            from typing import Annotated

            def get_customer(
                customer_code: Annotated[str, "The unique customer code."],
                include_inactive: Annotated[bool, "Whether to include inactive customers."] = False,
            ) -> str:
                """Look up a customer by code. Use when the user names a customer."""
                return customer_code
            ''',
        )
        == []
    )


def test_tool_without_parameters_only_needs_a_docstring(tmp_path: Path) -> None:
    source = 'def get_customer() -> str:\n    """List every customer."""\n    return ""\n'

    assert problems(tmp_path, source) == []


# -- tool description (docstring) ---------------------------------------------


def test_missing_docstring_is_reported(tmp_path: Path) -> None:
    assert problems(tmp_path, "def get_customer() -> str:\n    return ''\n") == [NO_DOC]


def test_blank_docstring_is_reported_empty(tmp_path: Path) -> None:
    source = 'def get_customer() -> str:\n    """   """\n    return ""\n'

    assert problems(tmp_path, source) == [
        "Tool description is empty. Fill in the docstring of get_customer()."
    ]


def test_comment_is_not_a_docstring(tmp_path: Path) -> None:
    source = "def get_customer() -> str:\n    # Look up a customer.\n    return ''\n"

    assert problems(tmp_path, source) == [NO_DOC]


def test_async_tool_docstring_is_read(tmp_path: Path) -> None:
    source = 'async def get_customer() -> str:\n    """List every customer."""\n    return ""\n'

    assert problems(tmp_path, source) == []


# -- parameter descriptions ---------------------------------------------------


def test_plain_parameter_is_reported_missing(tmp_path: Path) -> None:
    source = 'def get_customer(customer_code: str) -> str:\n    """Look up."""\n    return ""\n'

    assert problems(tmp_path, source) == [missing("customer_code")]


def test_unannotated_parameter_is_reported_missing(tmp_path: Path) -> None:
    source = 'def get_customer(customer_code):\n    """Look up."""\n    return ""\n'

    assert problems(tmp_path, source) == [missing("customer_code")]


def test_blank_and_whitespace_descriptions_are_reported_empty(tmp_path: Path) -> None:
    assert problems(
        tmp_path,
        '''\
        from typing import Annotated

        def get_customer(code: Annotated[str, ""], region: Annotated[str, "   "]) -> str:
            """Look up."""
            return code
        ''',
    ) == [empty("code"), empty("region")]


def test_typing_annotated_attribute_form_is_accepted(tmp_path: Path) -> None:
    assert (
        problems(
            tmp_path,
            '''\
            import typing

            def get_customer(customer_code: typing.Annotated[str, "The customer code."]) -> str:
                """Look up."""
                return customer_code
            ''',
        )
        == []
    )


def test_annotated_without_string_metadata_is_reported_missing(tmp_path: Path) -> None:
    """Only string metadata counts as a description for now; ``Field(...)`` does not."""
    assert problems(
        tmp_path,
        '''\
        from typing import Annotated
        from pydantic import Field

        def get_customer(customer_code: Annotated[str, Field(min_length=1)]) -> str:
            """Look up."""
            return customer_code
        ''',
    ) == [missing("customer_code")]


def test_every_bad_parameter_is_reported_including_keyword_only(tmp_path: Path) -> None:
    assert problems(
        tmp_path,
        '''\
        from typing import Annotated

        def get_customer(
            code: str, /, region: Annotated[str, "Sales region."], limit: int, *, verbose: bool
        ) -> str:
            """Look up."""
            return code
        ''',
    ) == [missing("code"), missing("limit"), missing("verbose")]


def test_star_args_and_kwargs_are_ignored(tmp_path: Path) -> None:
    source = 'def get_customer(*args, **kwargs) -> str:\n    """Look up."""\n    return ""\n'

    assert problems(tmp_path, source) == []


# -- several problems at once ---------------------------------------------------


def test_all_problems_of_one_tool_are_grouped_in_one_error(tmp_path: Path) -> None:
    write_tool(
        tmp_path,
        "get_customer",
        """\
        from typing import Annotated

        def get_customer(customer_code: str, include_inactive: Annotated[bool, " "]) -> str:
            return customer_code
        """,
    )

    errors = validate_tool_metadata(system(agent("a", "get_customer")), tmp_path)

    assert errors == [
        ToolMetadataError(
            "get_customer", (NO_DOC, missing("customer_code"), empty("include_inactive"))
        )
    ]
    assert str(errors[0]) == (
        'Tool validation failed for "get_customer":\n'
        f"    - {NO_DOC}\n"
        f"    - {missing('customer_code')}\n"
        f"    - {empty('include_inactive')}"
    )


def test_each_invalid_tool_gets_its_own_error(tmp_path: Path) -> None:
    write_tool(tmp_path, "lookup", "def lookup(query: str) -> str:\n    return query\n")
    write_tool(tmp_path, "ok", 'def ok() -> str:\n    """Fine."""\n    return ""\n')
    write_tool(tmp_path, "search", 'def search(q: str) -> str:\n    """Search."""\n    return q\n')
    spec = system(orchestrator("root", [agent("a", "lookup", "ok"), agent("b", "search")]))

    errors = validate_tool_metadata(spec, tmp_path)

    assert [e.tool_id for e in errors] == ["lookup", "search"]
    assert len(errors[0].problems) == 2
    assert len(errors[1].problems) == 1


# -- runtime-injected parameters: LangChain fills these in; the model never sees them --


def test_runnable_config_parameter_is_not_reported(tmp_path: Path) -> None:
    """The case from the #156 review: the model's schema only exposes ``query``."""
    assert (
        problems(
            tmp_path,
            '''\
            from typing import Annotated
            from langchain_core.runnables import RunnableConfig

            def get_customer(
                query: Annotated[str, "What to look up."], config: RunnableConfig
            ) -> str:
                """Look up."""
                return query
            ''',
        )
        == []
    )


def test_optional_runnable_config_is_still_reported(tmp_path: Path) -> None:
    """LangChain only hides a bare ``RunnableConfig``; an optional one reaches the model."""
    assert problems(
        tmp_path,
        '''\
        from langchain_core.runnables import RunnableConfig

        def get_customer(config: RunnableConfig | None = None) -> str:
            """Look up."""
            return ""
        ''',
    ) == [missing("config")]


def test_callback_parameters_are_not_reported(tmp_path: Path) -> None:
    source = (
        'def get_customer(callbacks=None, run_manager=None) -> str:\n    """Look up."""\n'
        '    return ""\n'
    )

    assert problems(tmp_path, source) == []


def test_tool_runtime_is_not_reported(tmp_path: Path) -> None:
    assert (
        problems(
            tmp_path,
            '''\
            from langchain.tools import ToolRuntime

            def get_customer(runtime: ToolRuntime, other: ToolRuntime[dict, dict]) -> str:
                """Look up."""
                return ""
            ''',
        )
        == []
    )


def test_injected_annotations_are_not_reported(tmp_path: Path) -> None:
    assert (
        problems(
            tmp_path,
            '''\
            from typing import Annotated
            from langchain_core import tools
            from langchain_core.tools import InjectedToolArg, InjectedToolCallId
            from langgraph.prebuilt import InjectedState, InjectedStore

            def get_customer(
                call_id: Annotated[str, InjectedToolCallId],
                arg: Annotated[str, InjectedToolArg()],
                qualified: Annotated[str, tools.InjectedToolArg],
                state: Annotated[dict, InjectedState],
                messages: Annotated[list, InjectedState("messages")],
                store: Annotated[object, InjectedStore()],
            ) -> str:
                """Look up."""
                return ""
            ''',
        )
        == []
    )


def test_injected_parameters_do_not_hide_undescribed_model_parameters(tmp_path: Path) -> None:
    assert problems(
        tmp_path,
        '''\
        from langchain_core.runnables import RunnableConfig

        def get_customer(query: str, config: RunnableConfig) -> str:
            """Look up."""
            return query
        ''',
    ) == [missing("query")]


def test_async_tool_parameters_are_scanned(tmp_path: Path) -> None:
    source = (
        'async def get_customer(customer_code: str) -> str:\n    """Look up."""\n'
        "    return customer_code\n"
    )

    assert problems(tmp_path, source) == [missing("customer_code")]


# -- scope ----------------------------------------------------------------------


def test_tool_shared_by_two_agents_is_reported_once(tmp_path: Path) -> None:
    write_tool(tmp_path, "lookup", "def lookup(query: str) -> str:\n    return query\n")
    spec = system(orchestrator("root", [agent("a", "lookup"), agent("b", "lookup")]))

    errors = validate_tool_metadata(spec, tmp_path)

    assert [e.tool_id for e in errors] == ["lookup"]


def test_unscannable_tools_are_skipped_without_crashing(tmp_path: Path) -> None:
    """Missing files, syntax errors and missing functions are reported elsewhere."""
    write_tool(tmp_path, "broken", "def broken(:\n")
    write_tool(tmp_path, "renamed", "def something_else(query: str) -> str:\n    return query\n")
    spec = system(orchestrator("root", [agent("a", "absent", "broken", "renamed")]))

    assert validate_tool_metadata(spec, tmp_path) == []
