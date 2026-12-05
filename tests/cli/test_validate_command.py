"""Tests for the offline ``agentctl validate`` command / diagnostics."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from click.testing import CliRunner

from agent_engine.parsers.yaml.parser import YAMLParser
from agentctl.diagnostics import validate_spec
from agentctl.main import cli

REPO_ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = REPO_ROOT / "examples"


@pytest.fixture(autouse=True)
def _restore_sys() -> Iterator[None]:
    """validate registers plugin import roots on sys.path; restore after each test."""
    path_before = list(sys.path)
    mods_before = set(sys.modules)
    try:
        yield
    finally:
        sys.path[:] = path_before
        for name in set(sys.modules) - mods_before:
            sys.modules.pop(name, None)


def _ex(name: str) -> str:
    return str(EXAMPLES / name)


def _write(tmp_path: Path, body: str) -> str:
    cfg = tmp_path / "spec.yml"
    cfg.write_text(body, encoding="utf-8")
    return str(cfg)


# -- passing examples --------------------------------------------------------


def test_validate_reports_tool_tags(tmp_path: Path) -> None:
    spec = _write(
        tmp_path,
        "system: {name: t}\nagents: {a: {description: d, mcps: [bc]}}\ngraph: {a: }\n"
        "mcps: {bc: {url: 'https://x/mcp', tool_tags: ['policies']}}\n",
    )
    result = validate_spec(spec)
    assert result.ok, result.errors
    assert result.tool_tags == {"bc": ("policies",)}


def test_validate_passes_on_enterprise_knowledge_assistant_demo() -> None:
    """Smoke test for the richest example (`examples/enterprise-knowledge-assistant/agents.yaml`).

    This is the Enterprise Knowledge Assistant reference demo — multi-level
    orchestration, remote + authenticated + local MCPs, local tools,
    shared/agent-scoped resolvers, and all five hook lifecycle points. Nothing
    else in the test suite parses it, so it can silently drift out of sync with
    the schema. This
    is intentionally the same offline check `agentctl validate` runs: no LLM
    calls, no MCP network, no tool execution — hooks are imported/instantiated
    but their methods are never invoked.
    """
    result = validate_spec(_ex("enterprise-knowledge-assistant/agents.yaml"))
    assert result.ok, result.errors
    assert result.agents == 5
    assert result.mcp_servers == 3
    assert result.hooks == 5
    assert result.import_roots  # "." resolved relative to the spec file


def test_no_hook_spec_does_not_require_plugins_toml(tmp_path: Path) -> None:
    # A no-hook spec with no plugins/ dir at all must still validate.
    spec = _write(
        tmp_path,
        "system: {name: t}\nagents: {a: {description: d}}\ngraph: {a: }\n",
    )
    result = validate_spec(spec)
    assert result.ok, result.errors
    assert not (tmp_path / "plugins" / "plugins.toml").exists()


def test_validate_offline_for_unreachable_mcp(tmp_path: Path) -> None:
    # An obviously unreachable MCP URL still validates — no network is touched.
    spec = _write(
        tmp_path,
        "system: {name: t}\nagents: {a: {description: d, mcps: [bc]}}\n"
        "graph: {a: }\nmcps: {bc: {url: 'http://127.0.0.1:1/mcp'}}\n",
    )
    result = validate_spec(spec)
    assert result.ok, result.errors
    assert result.mcp_servers == 1


def test_validate_accepts_bedrock_model_config(tmp_path: Path) -> None:
    spec = _write(
        tmp_path,
        "system: {name: t}\n"
        "defaults:\n"
        "  model:\n"
        "    provider: bedrock\n"
        "    name: anthropic.claude-3-5-haiku-20241022-v1:0\n"
        "    region: us-east-1\n"
        "    temperature: 0.0\n"
        "    max_tokens: 512\n"
        "    top_p: 0.8\n"
        "agents: {a: {description: d}}\n"
        "graph: {a: }\n",
    )

    result = validate_spec(spec)

    assert result.ok, result.errors


def test_validate_accepts_gemini_model_config(tmp_path: Path) -> None:
    spec = _write(
        tmp_path,
        "system: {name: t}\n"
        "defaults:\n"
        "  model:\n"
        "    provider: gemini\n"
        "    name: gemini-2.5-flash\n"
        "    temperature: 0.2\n"
        "    max_tokens: 1024\n"
        "    top_p: 0.9\n"
        "agents: {a: {description: d}}\n"
        "graph: {a: }\n",
    )

    result = validate_spec(spec)

    assert result.ok, result.errors


def test_validate_accepts_openai_model_config(tmp_path: Path) -> None:
    spec = _write(
        tmp_path,
        "system: {name: t}\n"
        "defaults:\n"
        "  model:\n"
        "    provider: openai\n"
        "    name: gpt-4.1-mini\n"
        "    temperature: 0.2\n"
        "    max_tokens: 1024\n"
        "    top_p: 0.9\n"
        "agents: {a: {description: d}}\n"
        "graph: {a: }\n",
    )

    result = validate_spec(spec)

    assert result.ok, result.errors


def test_yaml_parser_preserves_bedrock_model_fields(tmp_path: Path) -> None:
    spec_path = _write(
        tmp_path,
        "system: {name: t}\n"
        "defaults:\n"
        "  model:\n"
        "    provider: bedrock\n"
        "    name: anthropic.claude-3-5-haiku-20241022-v1:0\n"
        "    region: us-east-1\n"
        "    temperature: 0.0\n"
        "    max_tokens: 512\n"
        "    top_p: 0.8\n"
        "agents: {a: {description: d}}\n"
        "graph: {a: }\n",
    )

    spec = YAMLParser().parse(spec_path)

    model = spec.graph.node.model
    assert model.provider == "bedrock"
    assert model.name == "anthropic.claude-3-5-haiku-20241022-v1:0"
    assert model.region == "us-east-1"
    assert model.temperature == 0.0
    assert model.max_tokens == 512
    assert model.top_p == 0.8


def test_validate_rejects_unsupported_model_provider(tmp_path: Path) -> None:
    spec = _write(
        tmp_path,
        "system: {name: t}\n"
        "defaults: {model: {provider: cohere, name: command-r}}\n"
        "agents: {a: {description: d}}\n"
        "graph: {a: }\n",
    )

    result = validate_spec(spec)

    assert not result.ok
    assert any("provider" in error and "bedrock" in error for error in result.errors)


# -- failing specs -----------------------------------------------------------


def test_validate_rejects_negative_temperature(tmp_path: Path) -> None:
    spec = _write(
        tmp_path,
        "system: {name: t}\n"
        "defaults: {model: {provider: anthropic, name: claude-haiku-4-5, temperature: -0.5}}\n"
        "agents: {a: {description: d}}\n"
        "graph: {a: }\n",
    )
    result = validate_spec(spec)
    assert not result.ok
    assert any("temperature" in e for e in result.errors)


def test_validate_rejects_non_numeric_temperature(tmp_path: Path) -> None:
    spec = _write(
        tmp_path,
        "system: {name: t}\n"
        "defaults: {model: {provider: anthropic, name: claude-haiku-4-5, temperature: hot}}\n"
        "agents: {a: {description: d}}\n"
        "graph: {a: }\n",
    )
    result = validate_spec(spec)
    assert not result.ok
    assert any("temperature" in e for e in result.errors)


def test_validate_fails_on_invalid_tool_tags(tmp_path: Path) -> None:
    spec = _write(
        tmp_path,
        "system: {name: t}\nagents: {a: {description: d, mcps: [bc]}}\ngraph: {a: }\n"
        "mcps: {bc: {url: 'https://x/mcp', tool_tags: ['']}}\n",
    )
    result = validate_spec(spec)
    assert not result.ok
    assert any("tool_tags" in e for e in result.errors)


def test_validate_fails_on_missing_import_root(tmp_path: Path) -> None:
    spec = _write(
        tmp_path,
        "system: {name: t}\nagents: {a: {description: d}}\ngraph: {a: }\n"
        "plugins: {import_roots: ['does_not_exist']}\n",
    )
    result = validate_spec(spec)
    assert not result.ok
    assert any("import root not found" in e for e in result.errors)


def test_validate_fails_on_plugin_hook_not_in_manifest(tmp_path: Path) -> None:
    spec = _write(
        tmp_path,
        "system: {name: t}\nagents: {a: {description: d}}\ngraph: {a: }\n"
        "hooks: {before_mcp_request: [{plugin: nope, method: x}]}\n",
    )
    result = validate_spec(spec)
    assert not result.ok
    assert any("hooks:" in e and "nope" in e for e in result.errors)


def test_validate_fails_on_missing_file() -> None:
    result = validate_spec("/no/such/spec.yml")
    assert not result.ok
    assert any("not found" in e for e in result.errors)


# -- CLI wiring (exit codes) -------------------------------------------------


def test_cli_validate_exit_zero() -> None:
    runner = CliRunner()
    res = runner.invoke(
        cli,
        ["--log-level", "WARNING", "validate", _ex("enterprise-knowledge-assistant/agents.yaml")],
    )
    assert res.exit_code == 0
    assert "validation passed" in res.output


def _spec_with_tool(tmp_path: Path, tool_source: str, *, yaml_tool: str = "lookup:") -> str:
    tools = tmp_path / "plugins" / "tools"
    tools.mkdir(parents=True)
    (tools / "lookup.py").write_text(tool_source, encoding="utf-8")
    return _write(
        tmp_path,
        f"system: {{name: t}}\ntools:\n  {yaml_tool}\n"
        "agents: {a: {description: d, tools: [lookup]}}\ngraph: {a: }\n",
    )


_DESCRIBED_TOOL = (
    "from typing import Annotated\n\n"
    "def lookup(query: Annotated[str, 'What to look up.']) -> str:\n"
    '    """Look things up in the knowledge base."""\n'
    "    return query\n"
)


def test_fully_described_tool_passes_without_warnings(tmp_path: Path) -> None:
    spec = _spec_with_tool(tmp_path, _DESCRIBED_TOOL)

    result = validate_spec(spec)
    res = CliRunner().invoke(cli, ["--log-level", "WARNING", "validate", spec])

    assert result.ok, result.errors
    assert result.warnings == []
    assert res.exit_code == 0
    assert "warnings:" not in res.output


def test_missing_tool_metadata_fails_validation(tmp_path: Path) -> None:
    spec = _spec_with_tool(tmp_path, "def lookup(query: str) -> str:\n    return query\n")

    result = validate_spec(spec)
    res = CliRunner().invoke(cli, ["--log-level", "WARNING", "validate", spec])

    assert not result.ok
    assert result.errors == [
        'Tool validation failed for "lookup":\n'
        "    - Tool description is missing. Add a docstring to lookup() saying what the "
        "tool does and when to use it.\n"
        '    - Parameter "query" is missing a description. '
        'Annotate it as query: Annotated[<type>, "<what to pass>"].'
    ]
    assert res.exit_code != 0
    assert 'Validation failed:\n  ✗ Tool validation failed for "lookup":\n    - Tool' in (
        res.output
    )


def test_blank_tool_metadata_fails_validation(tmp_path: Path) -> None:
    spec = _spec_with_tool(
        tmp_path,
        "from typing import Annotated\n\n"
        "def lookup(query: Annotated[str, '  ']) -> str:\n"
        '    """  """\n'
        "    return query\n",
    )

    result = validate_spec(spec)

    assert not result.ok
    assert "Tool description is empty" in result.errors[0]
    assert 'Parameter "query" has an empty description.' in result.errors[0]


def test_runtime_injected_parameter_is_not_reported(tmp_path: Path) -> None:
    """LangChain fills ``config`` in at runtime; the model never sees it."""
    spec = _spec_with_tool(
        tmp_path,
        "from typing import Annotated\n"
        "from langchain_core.runnables import RunnableConfig\n\n"
        "def lookup(query: Annotated[str, 'What to look up.'], config: RunnableConfig) -> str:\n"
        '    """Look things up."""\n'
        "    return query\n",
    )

    result = validate_spec(spec)

    assert result.ok, result.errors


def test_yaml_tool_description_is_deprecated_but_still_passes(tmp_path: Path) -> None:
    spec = _spec_with_tool(
        tmp_path, _DESCRIBED_TOOL, yaml_tool="lookup: {description: Look things up.}"
    )

    result = validate_spec(spec)
    res = CliRunner().invoke(cli, ["--log-level", "WARNING", "validate", spec])

    assert result.ok, result.errors
    assert result.warnings == [
        "tools.lookup.description is deprecated: the tool's docstring is its description. "
        "Move the text into the docstring of lookup() in plugins/tools/lookup.py and "
        "remove it from the YAML."
    ]
    assert res.exit_code == 0
    assert "warnings:\n  ! tools.lookup.description is deprecated" in res.output


def test_yaml_tool_description_does_not_replace_a_missing_docstring(tmp_path: Path) -> None:
    spec = _spec_with_tool(
        tmp_path,
        "from typing import Annotated\n\n"
        "def lookup(query: Annotated[str, 'What to look up.']) -> str:\n    return query\n",
        yaml_tool="lookup: {description: Look things up.}",
    )

    result = validate_spec(spec)

    assert not result.ok
    assert "Tool description is missing" in result.errors[0]


def test_warnings_are_shown_alongside_errors(tmp_path: Path) -> None:
    spec = _spec_with_tool(
        tmp_path, _DESCRIBED_TOOL, yaml_tool="lookup: {description: Look things up.}"
    )
    # Break the spec so validation fails for an unrelated reason.
    Path(spec).write_text(
        Path(spec).read_text(encoding="utf-8") + "plugins: {import_roots: [missing_dir]}\n",
        encoding="utf-8",
    )

    res = CliRunner().invoke(cli, ["--log-level", "WARNING", "validate", spec])

    assert res.exit_code != 0
    assert "Validation failed" in res.output
    assert "tools.lookup.description is deprecated" in res.output


def test_cli_validate_exit_nonzero_on_failure(tmp_path: Path) -> None:
    spec = _write(tmp_path, "system: {name: t}\n")  # missing graph -> invalid
    runner = CliRunner()
    res = runner.invoke(cli, ["--log-level", "WARNING", "validate", spec])
    assert res.exit_code != 0
    assert "Validation failed" in res.output


# -- fallback model validation -------------------------------------------------


def test_validate_accepts_fallback_model(tmp_path: Path) -> None:
    spec = _write(
        tmp_path,
        "system: {name: t}\n"
        "defaults:\n"
        "  model:\n"
        "    provider: anthropic\n"
        "    name: claude-sonnet-4-6\n"
        "    fallback:\n"
        "      provider: openai\n"
        "      name: gpt-4o\n"
        "agents: {a: {description: d}}\n"
        "graph: {a: }\n",
    )
    result = validate_spec(spec)
    assert result.ok, result.errors


def test_validate_rejects_nested_fallbacks(tmp_path: Path) -> None:
    spec = _write(
        tmp_path,
        "system: {name: t}\n"
        "defaults:\n"
        "  model:\n"
        "    provider: anthropic\n"
        "    name: claude-sonnet-4-6\n"
        "    fallback:\n"
        "      provider: openai\n"
        "      name: gpt-4o\n"
        "      fallback:\n"
        "        provider: gemini\n"
        "        name: gemini-2.5-flash\n"
        "agents: {a: {description: d}}\n"
        "graph: {a: }\n",
    )
    result = validate_spec(spec)
    assert not result.ok
    assert any("Nested fallbacks are not supported" in e for e in result.errors)


def test_validate_rejects_invalid_fallback_fields(tmp_path: Path) -> None:
    spec = _write(
        tmp_path,
        "system: {name: t}\n"
        "defaults:\n"
        "  model:\n"
        "    provider: anthropic\n"
        "    name: claude-sonnet-4-6\n"
        "    fallback:\n"
        "      provider: openai\n"
        "      name: gpt-4o\n"
        "      temperature: -0.5\n"
        "agents: {a: {description: d}}\n"
        "graph: {a: }\n",
    )
    result = validate_spec(spec)
    assert not result.ok
    assert any("fallback.temperature" in e and "non-negative number" in e for e in result.errors)
