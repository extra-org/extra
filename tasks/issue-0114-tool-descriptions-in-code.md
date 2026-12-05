# Issue 114 — Tool and parameter descriptions in code, enforced by validate

## Goal / authorization

Finish [issue 114](https://github.com/extra-org/extra/issues/114) in one PR.
The tool's Python file becomes the source of truth for everything the LLM sees
about a local tool. `agentctl validate` fails when that metadata is missing or
blank. Earlier steps are already merged: #156 reports parameters without
descriptions as warnings, and #157 skips parameters LangChain injects at
runtime.

The tool description moves out of YAML, which changes the tool contract. Per
CLAUDE.md this needs maintainer approval before merge: post the proposal
(below) on the issue and record it in an ADR.

## Context / read first

AGENTS.md, .ai/README.md; project-architecture, senior-python-engineering,
yaml-schema, mcp-tools, testing, documentation, architecture-review and
git-workflow skills; task 0007; ADR 0011 for ADR format.

How it works today:

- Tool description: YAML `tools.<id>.description` → `ToolSpec.description` →
  `StructuredTool.from_function(description=...)` in `graph_builder.py`. The
  function's docstring is never sent to the model.
- Parameter descriptions: `Annotated[T, "..."]`. `StructuredTool` already copies
  these into the input schema, so propagation works and only enforcement is
  missing.
- `core/tool_metadata.py` parses tool files with `ast` (never imports them) and
  returns warnings. `agentctl/diagnostics.py` adds them to `result.warnings`.
- `agentctl generate` writes `def <id>(input: dict) -> str` with the YAML
  description as the docstring. 4 of the 5 example tools still use that
  single-`dict` shape.
- `examples/config.schema.json` marks tool `description` as required.

## Design (docstring chosen; to confirm on the issue)

1. **The docstring is the tool description.** It needs no new decorator or
   import, and LangChain already reads it. Statically: `ast.get_docstring(fn)`.
   At runtime: `inspect.getdoc(fn)`. Convention: the docstring is written for
   the model; implementation notes go in comments.

   A `@tool(description=...)` decorator was considered and rejected; the ADR
   records why. It would add a new public plugin API and make every tool file
   import the engine, which today they don't. It is easy to confuse with
   LangChain's `@tool`, which returns a `BaseTool`, not a function. The static
   checker would have to resolve imports and aliases and could only accept
   string literals. Every tool would also need to migrate. Its advantage was
   keeping developer notes apart from model-facing text; the convention above
   covers that. If per-tool settings (approval flags, tags) arrive later, the
   decorator can be revisited then.
2. **`Annotated[T, "..."]` is the parameter description.** No change; this is
   what #156 already checks.
3. **YAML `description` is deprecated, not removed.**
   - It is still parsed, so existing configs keep loading.
   - `validate` warns when it is set: *"tools.<id>.description is deprecated;
     move it to the docstring of plugins/tools/<id>.py"*.
   - At runtime the docstring wins. YAML is used only as a fallback when there
     is no docstring, so an unvalidated project does not crash at graph build.
     Removal is a later major release.
4. **Missing metadata fails validation.** Errors are grouped per tool in the
   issue's format:

   ```text
   Tool validation failed for "get_customer":
     - Tool description is missing.
     - Parameter "customer_code" is missing a description.
     - Parameter "include_inactive" has an empty description.
   ```

## Scope / files allowed to change

Core:
- `src/agent_engine/core/tool_metadata.py`: check the docstring (missing or
  blank); return one grouped result per tool and rename the function to fit
  (e.g. `validate_tool_metadata`); update the module docstring, which still
  says "warnings, first step".
- `src/agentctl/diagnostics.py`: send tool-metadata problems to `errors`; add
  the YAML-description deprecation warning.
- `src/agent_engine/engine/langgraph/graph/graph_builder.py`: description =
  docstring, else the YAML value.
- `src/agent_engine/core/spec.py`, `src/agent_engine/parsers/yaml/parser.py`:
  keep `ToolSpec.description` (default `""`) so the parser accepts configs
  without it; no other parser change.
- `examples/config.schema.json`: drop `description` from the tool's
  `required`; mark it deprecated in its description text.

Generator:
- `src/agent_engine/generate/generator.py` `_tool_stub`: write a docstring
  (from YAML if present, otherwise a `TODO: describe what this tool does and
  when to use it` line) and an annotated example parameter instead of a bare
  `input: dict`. The stub body still raises `NotImplementedError`, so the
  existing stub check flags it until implemented.

Examples (all must pass `make validate`):
- `examples/starter/plugins/tools/block_card.py`
- `examples/mcp-server/plugins/tools/echo.py`
- `examples/enterprise-knowledge-assistant/plugins/tools/build_learning_plan.py`
- `examples/enterprise-knowledge-assistant/plugins/tools/generate_decision_matrix.py`
- `examples/hitl-approval-demo/plugins/tools/write_demo_message.py`
- Their `agent.yml` files: remove tool `description`.

Rewrite each from `input: dict` to typed, annotated parameters. Rewrite the
docstrings for the model: what the tool does and when to use it. Move
implementation notes (e.g. "Local tools take one dict…") into comments,
because the docstring is now sent to the LLM.

Docs:
- `docs/mcp-and-tools.mdx`: the docstring is the tool description,
  `Annotated` gives parameter descriptions, and both are required.
- `docs/YAML_SPEC.md`, `docs/yaml-spec.mdx`: `tools.<id>.description` is
  deprecated.
- `docs/cli.mdx`: the validate output example, if it shows tools.
- `docs/adr/0012-tool-metadata-in-code.md`: new ADR.
- This task and `tasks/README.md`.

Tests:
- `tests/core/test_tool_metadata.py`: valid tool; missing docstring; blank
  docstring; missing parameter description; blank parameter description;
  several errors in one tool, grouped in one message; runtime-injected
  parameters still skipped; async tools; unreadable or missing files still
  skipped.
- `tests/agentctl/` (or wherever diagnostics are tested): validate fails with
  the grouped message; the YAML description gives a deprecation warning and
  does not fail on its own.
- Graph builder: the docstring reaches the `StructuredTool` description and
  takes precedence over YAML; YAML is the fallback when there is no docstring;
  `Annotated` text appears in `tool.args_schema` / `tool_call_schema`.
- Generator: the stub contains a docstring and an annotated parameter.
- `tests/examples/test_hitl_approval_demo.py` and any other example tests
  updated for the new signatures.
- Parser / schema parity: a config without a tool `description` loads.

## Requirements / acceptance criteria

Issue criteria:
- [x] Tool descriptions are defined in the tool implementation file.
- [x] Every exposed tool parameter has its own description.
- [x] Tool generation finds the tool and its parameters directly from the
      source file.
- [x] Tool descriptions are propagated to the generated tool definition.
- [x] Parameter descriptions are propagated to the generated input schema.
- [x] YAML is no longer the source of truth for tool descriptions.
- [x] Missing tool descriptions fail validation.
- [x] Missing parameter descriptions fail validation.
- [x] Blank or whitespace-only descriptions fail validation.
- [x] Validation happens during `agentctl validate`, before runtime.
- [x] Errors name the tool and the exact parameter.
- [x] Missing metadata is never first discovered at execution.
- [x] Tests cover valid tools, missing tool descriptions, missing parameter
      descriptions, blank descriptions and multiple errors.

Project criteria:
- [x] All shipped examples and freshly generated projects pass
      `make validate` (once their stubs are implemented).
- [x] Existing configs with YAML descriptions still load (deprecation warning
      only).
- [ ] The ADR is merged with the code; maintainer approval is recorded on #114.
- [ ] The commit is marked breaking (`feat(tools)!:` with a `BREAKING CHANGE:`
      footer), so release-please bumps correctly.

## Out of scope

MCP tool descriptions (they come from the server). Internal engine tools
(`executed_tools_tool`). A `@tool` decorator or any new plugin API. Removing
`ToolSpec.description` or the YAML key (a later major release). Checking
description quality beyond non-empty. Resolver or hook metadata.

## Order of work

1. Post the design proposal on #114 and draft ADR 0012.
2. TDD in `tool_metadata.py`: docstring checks, grouped errors, switch to
   errors in diagnostics.
3. Graph builder precedence (docstring > YAML) with tests.
4. Parser, schema and deprecation warning.
5. Generator stub.
6. Rewrite the examples; `make validate` on each.
7. Docs, then `make check` and `git diff --check`.

## Risks / open questions

- **Example behavior change.** Moving from `input: dict` to typed parameters
  changes what the model sends. Check example tests and any e2e scenario that
  asserts on tool arguments.
- **Docstrings now reach the LLM.** Any project whose docstrings contain
  internal notes will send them once the YAML description is no longer used.
  Call this out in the changelog and docs.
- **Maintainer may prefer a decorator** (the issue's sketch uses `@tool(...)`).
  We chose the docstring; the proposal comment explains why. If they push
  back, design steps 1 and 3 change; the checker and examples largely don't.
- **Third-party projects break at validate.** This is intended per the issue;
  the error message must say exactly what to add.

## Commands / expected final report

`make check`, `make validate` for every example, `git diff --check`. Report
per AGENTS.md section 9: test counts, a sample validate failure, the
deprecation warning text, and the list of breaking changes.

## Implementation / validation result

Implemented as designed above. `validate_tool_metadata` (replacing
`scan_tool_param_descriptions`) returns one `ToolMetadataError` per tool, and
`agentctl validate` reports them as errors. A YAML tool `description` gives a
deprecation warning. The graph builder uses the docstring, falling back to the
YAML text, and raises a clear build error if neither exists. The parser and the
schema accept tools with no keys. The `generate` stub has a docstring and an
`Annotated` placeholder parameter. All five example tools now have typed,
described parameters, and their YAML descriptions were removed.

Sample failure:

```text
Validation failed:
  ✗ Tool validation failed for "lookup":
    - Tool description is missing. Add a docstring to lookup() saying what the tool does and when to use it.
    - Parameter "query" is missing a description. Annotate it as query: Annotated[<type>, "<what to pass>"].
```

Gate: `make check` passed (ruff format/lint, mypy on 368 files, 1,638 tests,
generated-stub check) using the project's `.venv` tools. `make validate` and
`agentctl validate` passed for every example spec, and `git diff --check` is
clean. A freshly generated project fails validate only on the unimplemented
stub, not on metadata.

Found while working, not changed:
- The published schema has no top-level `execution` key, so every example
  fails JSON Schema validation on it (also true on `main`).
- A system-wide `ruff` on PATH reports about 60 errors in untouched WhatsApp
  tests; the project's pinned `ruff` does not.
- The tutorial said a generated stub does not stop `validate` from succeeding;
  it does. That passage was rewritten here.

Remaining: post the design comment on #114, then commit as
`feat(tools)!:` with a `BREAKING CHANGE:` footer.
