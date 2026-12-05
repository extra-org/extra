"""The tool definition the model receives comes from the tool's source file (#114).

The function's docstring is the tool description; ``Annotated`` strings are the
parameter descriptions in its input schema. The deprecated YAML ``description``
is only a fallback for a function without a docstring.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import pytest
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.tools import BaseTool
from langchain_core.utils.function_calling import convert_to_openai_tool

from agent_engine.core.spec import (
    AgentSpec,
    BasePromptSet,
    GraphNode,
    ModelConfig,
    SystemMeta,
    SystemSpec,
    ToolSpec,
)
from agent_engine.engine.langgraph.engine import LangGraphEngine

_MODEL = ModelConfig(provider="fake", name="fake", temperature=None)


class ToolCapturingModel:
    """Fake chat model that records the tools it is bound with and answers directly."""

    def __init__(self) -> None:
        self.tools: list[BaseTool] = []

    def bind_tools(self, tools: list[Any]) -> ToolCapturingModel:
        self.tools = list(tools)
        return self

    async def ainvoke(self, messages: list[Any]) -> AIMessage:
        return AIMessage(content="done")


def _spec(yaml_description: str) -> SystemSpec:
    agent = AgentSpec(
        id="agent",
        name="agent",
        description="agent",
        model=_MODEL,
        prompts=BasePromptSet(),
        tools=(ToolSpec("get_customer", yaml_description),),
        auto_mode=True,
    )
    return SystemSpec(
        meta=SystemMeta(name="tool-descriptions"), defaults=None, graph=GraphNode(node=agent)
    )


def _write_tool(base_dir: Path, code: str) -> None:
    tools_dir = base_dir / "plugins" / "tools"
    tools_dir.mkdir(parents=True, exist_ok=True)
    (tools_dir / "get_customer.py").write_text(code, encoding="utf-8")


async def _bound_tool(base_dir: Path, yaml_description: str) -> BaseTool:
    model = ToolCapturingModel()
    async with LangGraphEngine(
        base_dir, model_factory=lambda *a, **kw: cast(BaseChatModel, model)
    ) as engine:
        await engine.build(_spec(yaml_description))
        await engine.run("hi")
    [tool] = model.tools
    return tool


_DESCRIBED_TOOL = '''\
from typing import Annotated


def get_customer(
    customer_code: Annotated[str, "The unique customer code, e.g. C-1042."],
    include_inactive: Annotated[bool, "Whether inactive customers are included."] = False,
) -> str:
    """Retrieve a customer by code.

    Use when the user asks about a specific customer.
    """
    return customer_code
'''


@pytest.mark.asyncio
async def test_docstring_is_the_tool_description(tmp_path: Path) -> None:
    _write_tool(tmp_path, _DESCRIBED_TOOL)

    tool = await _bound_tool(tmp_path, "")

    assert tool.name == "get_customer"
    assert tool.description == (
        "Retrieve a customer by code.\n\nUse when the user asks about a specific customer."
    )


@pytest.mark.asyncio
async def test_annotated_strings_are_parameter_descriptions_in_the_schema(
    tmp_path: Path,
) -> None:
    _write_tool(tmp_path, _DESCRIBED_TOOL)

    tool = await _bound_tool(tmp_path, "")

    # The function definition bound to the model, as a tool-calling provider receives it.
    properties = convert_to_openai_tool(tool)["function"]["parameters"]["properties"]
    assert properties["customer_code"]["description"] == "The unique customer code, e.g. C-1042."
    assert properties["customer_code"]["type"] == "string"
    assert properties["include_inactive"]["description"] == (
        "Whether inactive customers are included."
    )
    assert properties["include_inactive"]["type"] == "boolean"


@pytest.mark.asyncio
async def test_docstring_takes_precedence_over_deprecated_yaml_description(
    tmp_path: Path,
) -> None:
    _write_tool(tmp_path, _DESCRIBED_TOOL)

    tool = await _bound_tool(tmp_path, "Stale YAML text.")

    assert tool.description.startswith("Retrieve a customer by code.")
    assert "Stale YAML text." not in tool.description


@pytest.mark.asyncio
async def test_yaml_description_is_the_fallback_without_a_docstring(tmp_path: Path) -> None:
    _write_tool(
        tmp_path, "def get_customer(customer_code: str) -> str:\n    return customer_code\n"
    )

    tool = await _bound_tool(tmp_path, "Look up a customer.")

    assert tool.description == "Look up a customer."


@pytest.mark.asyncio
async def test_async_tool_docstring_is_the_tool_description(tmp_path: Path) -> None:
    _write_tool(
        tmp_path,
        "async def get_customer(customer_code: str) -> str:\n"
        '    """Retrieve a customer by code."""\n'
        "    return customer_code\n",
    )

    tool = await _bound_tool(tmp_path, "")

    assert tool.description == "Retrieve a customer by code."


@pytest.mark.asyncio
async def test_tool_with_no_description_anywhere_fails_at_build(tmp_path: Path) -> None:
    _write_tool(
        tmp_path, "def get_customer(customer_code: str) -> str:\n    return customer_code\n"
    )

    with pytest.raises(
        ValueError, match=r'Tool "get_customer" has no description: add a docstring'
    ):
        await _bound_tool(tmp_path, "   ")
