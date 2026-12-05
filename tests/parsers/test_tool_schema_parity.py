"""The published JSON Schema and the YAML parser must agree on ``tools`` entries.

Since #114 a tool's description is its function's docstring, so the YAML
``description`` is optional and deprecated: a tool can be declared with no keys.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import jsonschema
import pytest
import yaml

from agent_engine.parsers.errors import ParseError
from agent_engine.parsers.yaml.parser import YAMLParser

_SCHEMA_PATH = Path(__file__).resolve().parents[2] / "examples" / "config.schema.json"

_TEMPLATE = """
system:
  name: test
tools:
{tool}
agents:
  worker:
    description: "Worker"
    tools: [lookup]
graph:
  worker:
"""


def _schema_accepts(document: dict[str, Any]) -> bool:
    schema = json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))
    validator = jsonschema.validators.validator_for(schema)(schema)
    return not list(validator.iter_errors(document))


def _parse(tmp_path: Path, body: str) -> Any:
    cfg = tmp_path / "spec.yml"
    cfg.write_text(body, encoding="utf-8")
    return YAMLParser().parse(str(cfg))


@pytest.mark.parametrize(
    ("tool", "description"),
    [
        pytest.param("  lookup:", "", id="no-keys"),
        pytest.param("  lookup: {}", "", id="empty-mapping"),
        pytest.param("  lookup: {description: Look things up.}", "Look things up.", id="legacy"),
    ],
)
def test_tool_without_or_with_yaml_description_is_accepted(
    tmp_path: Path, tool: str, description: str
) -> None:
    body = _TEMPLATE.format(tool=tool)

    spec = _parse(tmp_path, body)

    assert [(t.id, t.description) for t in spec.tools] == [("lookup", description)]
    assert [(t.id, t.description) for t in spec.graph.node.tools] == [("lookup", description)]
    assert _schema_accepts(yaml.safe_load(body))


def test_unknown_tool_key_is_rejected_by_both(tmp_path: Path) -> None:
    body = _TEMPLATE.format(tool="  lookup: {summary: Look things up.}")

    with pytest.raises(ParseError):
        _parse(tmp_path, body)
    assert not _schema_accepts(yaml.safe_load(body))
