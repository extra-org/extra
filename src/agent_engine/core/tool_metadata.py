"""Offline check that every tool tells the LLM what it does and what to pass.

The tool's Python file is the source of truth for what the model sees (#114):

- the function's **docstring** is the tool description;
- each parameter's ``Annotated[T, "..."]`` string is its description, which
  ``StructuredTool.from_function`` copies into the tool's input schema.

    def get_customer(
        customer_code: Annotated[str, "The unique customer code."],
    ) -> str:
        '''Look up a customer by code. Use when the user names a customer.'''

``agentctl validate`` fails on a tool whose description or any parameter
description is missing or blank, so the problem is found before the tool is
ever called. Problems are grouped per tool, one error per tool.

Detection is purely static, like ``plugin_stubs``: tool files are parsed
(``ast``), never executed. Anything the scan cannot positively identify — a
missing or unparseable file, a function it cannot find — is skipped and left
to the existing plugin checks and runtime loaders to report.

Parameters LangChain fills in at runtime are left out of the schema sent to the
model, so they are not checked. Being static, the scan recognizes them by the
names they are written with (see ``_is_runtime_injected``).
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path

from agent_engine.core.plugin_stubs import find_function
from agent_engine.core.spec import AgentSpec, GraphNode, SystemSpec

_FunctionDef = ast.FunctionDef | ast.AsyncFunctionDef


@dataclass(frozen=True)
class ToolMetadataError:
    """Everything wrong with one tool's LLM-facing metadata."""

    tool_id: str
    problems: tuple[str, ...]

    def __str__(self) -> str:
        lines = [f'Tool validation failed for "{self.tool_id}":']
        lines.extend(f"    - {problem}" for problem in self.problems)
        return "\n".join(lines)


def validate_tool_metadata(spec: SystemSpec, base_dir: Path) -> list[ToolMetadataError]:
    """Return one error per tool with a missing or blank description."""
    errors: list[ToolMetadataError] = []
    seen: set[str] = set()
    for node in _walk(spec.graph):
        if not isinstance(node.node, AgentSpec):
            continue
        for tool in node.node.tools:
            if tool.id in seen:
                continue
            seen.add(tool.id)
            path = base_dir / "plugins" / "tools" / f"{tool.id}.py"
            fn = _find_tool_function(path, tool.id)
            if fn is None:
                continue
            problems = _check_function(fn, tool.id)
            if problems:
                errors.append(ToolMetadataError(tool.id, tuple(problems)))
    return errors


def _walk(node: GraphNode) -> list[GraphNode]:
    nodes = [node]
    for child in node.children:
        nodes.extend(_walk(child))
    return nodes


def _find_tool_function(path: Path, tool_id: str) -> _FunctionDef | None:
    if not path.is_file():
        return None
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (SyntaxError, UnicodeDecodeError, OSError):
        return None
    return find_function(tree, tool_id, None)


def _check_function(fn: _FunctionDef, tool_id: str) -> list[str]:
    problems: list[str] = []
    docstring = ast.get_docstring(fn)
    if docstring is None:
        problems.append(
            f"Tool description is missing. Add a docstring to {tool_id}() saying "
            "what the tool does and when to use it."
        )
    elif not docstring.strip():
        problems.append(f"Tool description is empty. Fill in the docstring of {tool_id}().")
    for arg in (*fn.args.posonlyargs, *fn.args.args, *fn.args.kwonlyargs):
        if _is_runtime_injected(arg):
            continue
        description = _annotated_description(arg.annotation)
        if description is None:
            problems.append(
                f'Parameter "{arg.arg}" is missing a description. '
                f'Annotate it as {arg.arg}: Annotated[<type>, "<what to pass>"].'
            )
        elif not description.strip():
            problems.append(f'Parameter "{arg.arg}" has an empty description.')
    return problems


# LangChain drops these parameter names from every tool schema (``FILTERED_ARGS``).
_RUNTIME_ARG_NAMES = frozenset({"callbacks", "run_manager"})


def _is_runtime_injected(arg: ast.arg) -> bool:
    """True for a parameter LangChain fills in itself and never shows the model.

    Mirrors ``langchain_core`` tool-schema filtering:

    - ``callbacks`` / ``run_manager``, by name;
    - ``config: RunnableConfig`` — only the bare type; ``RunnableConfig | None``
      is still shown to the model;
    - ``ToolRuntime`` or ``ToolRuntime[...]``;
    - ``Annotated[T, Injected...]``: ``InjectedToolArg`` and its subclasses
      (``InjectedToolCallId``, LangGraph's ``InjectedState`` / ``InjectedStore``),
      bare or called.
    """
    if arg.arg in _RUNTIME_ARG_NAMES:
        return True
    annotation = arg.annotation
    if annotation is None:
        return False
    if _type_name(annotation) in {"RunnableConfig", "ToolRuntime"}:
        return True
    if isinstance(annotation, ast.Subscript):
        if _type_name(annotation.value) == "ToolRuntime":
            return True
        if _is_annotated(annotation.value) and isinstance(annotation.slice, ast.Tuple):
            return any(_is_injected_marker(item) for item in annotation.slice.elts[1:])
    return False


def _is_injected_marker(node: ast.expr) -> bool:
    """``InjectedState``, ``InjectedState("messages")``, ``tools.InjectedToolArg()``…"""
    target = node.func if isinstance(node, ast.Call) else node
    name = _type_name(target)
    return name is not None and name.startswith("Injected")


def _type_name(node: ast.expr) -> str | None:
    """The bare name of ``X`` or ``module.X``; None for anything else."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _annotated_description(annotation: ast.expr | None) -> str | None:
    """The first string in ``Annotated[T, ...]`` metadata, or None if there is none."""
    if not isinstance(annotation, ast.Subscript) or not _is_annotated(annotation.value):
        return None
    if not isinstance(annotation.slice, ast.Tuple):
        return None
    for item in annotation.slice.elts[1:]:
        if isinstance(item, ast.Constant) and isinstance(item.value, str):
            return item.value
    return None


def _is_annotated(node: ast.expr) -> bool:
    """``Annotated`` or ``<module>.Annotated`` (e.g. ``typing.Annotated``)."""
    if isinstance(node, ast.Name):
        return node.id == "Annotated"
    return isinstance(node, ast.Attribute) and node.attr == "Annotated"
