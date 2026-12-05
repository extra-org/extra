# ADR 0012 — Tool and parameter descriptions live in the tool's code

- **Status:** Proposed
- **Date:** 2026-12-05

## Context

Issue #114 asks that everything the LLM learns about a local tool — what it
does, when to use it, and what each parameter means — be defined next to the
tool's implementation, and that missing or blank metadata fail
`agentctl validate` rather than surface at runtime.

Before this change the tool description came from YAML
(`tools.<id>.description`) and was passed to `StructuredTool.from_function`.
The function's docstring was never sent to the model. Parameter descriptions
already worked through `Annotated[T, "..."]`, which `StructuredTool` copies into
the input schema. #156 added a static check that reported undescribed
parameters as warnings, and #157 excluded parameters LangChain injects at
runtime. Most shipped examples and the `generate` stub took a single
undescribed `input: dict`, so the model saw one opaque object parameter.

## Decision

- **The docstring is the tool description.** The engine passes
  `inspect.getdoc(function)` to `StructuredTool.from_function`. Docstrings are
  idiomatic Python, already read by LangChain, and need no new API: tool files
  stay plain functions that do not import the engine. Convention: the
  docstring is written for the model; implementation notes go in comments.
- **`Annotated[T, "..."]` is the parameter description.** Unchanged from #156:
  the first string in the `Annotated` metadata.
- **Validation fails on missing metadata.** `agentctl validate` reports a
  missing or whitespace-only docstring, and a missing or whitespace-only
  parameter description, as errors. The check is static (`ast`), like the stub
  scan: tool files are parsed, never imported. Problems are grouped into one
  error per tool that names the tool and each offending parameter.
  Runtime-injected parameters remain excluded.
- **YAML `description` is deprecated, not removed.** It is optional in the
  parser and the published schema, and a tool may be declared with no keys
  (`lookup:`). `validate` warns while it is set. At runtime the docstring takes
  precedence; the YAML text is used only for a function without a docstring,
  so a project that skips `validate` still builds. If neither exists, graph
  build fails with a message naming the tool and file, before any model call.
- **Generated stubs follow the contract.** `agentctl generate` writes a
  docstring (seeded from a YAML description if present, otherwise a TODO) and
  one `Annotated` placeholder parameter. The existing stub scan still fails
  validation until the body is implemented.

### Alternative considered: a `@tool(description=...)` decorator

The issue's sketch used a decorator. It would separate model-facing text from
developer notes and give later per-tool settings (approval flags, tags) an
obvious home. It was not chosen because:

- it adds a public plugin API, and every tool file would import the engine;
- it is easily confused with LangChain's `@tool`, which returns a `BaseTool`
  rather than a function and would break the tool loader;
- the static check would have to resolve imports and aliases, and could only
  accept string literals for `description`;
- every existing tool would need a new import and decorator, whereas most
  already have a docstring.

The comment-for-notes convention covers the separation concern. The decorator
can be revisited if per-tool settings are introduced.

## Contract changes

- Model-facing text: a local tool's description is now its docstring. Projects
  whose docstrings held developer notes and whose YAML held the model text now
  send the docstring instead; `validate` warns on every YAML description so
  these are visible.
- `agentctl validate`: undescribed tools or parameters are now errors (they
  were warnings for parameters, and unchecked for tools). **Breaking** for
  projects with undescribed tools.
- YAML / JSON Schema: `tools.<id>.description` is optional and deprecated; a
  tool entry may be empty or null.
- `agentctl generate`: the tool stub shape changed from `input: dict` to a
  docstring plus an annotated parameter.
- Python API: `scan_tool_param_descriptions` was replaced by
  `validate_tool_metadata`, which returns `ToolMetadataError` values.
  `ToolSpec.description` is unchanged.

There is no HTTP API, persistence, or widget contract change. MCP tools are
unaffected: their descriptions come from the MCP server.

## Consequences

- The LLM-facing contract lives in one place, next to the code it describes,
  and incomplete metadata is caught before runtime.
- Docstrings become model-facing text; teams should review them as they would
  a prompt.
- Description quality beyond non-empty is not checked; a TODO placeholder
  passes the metadata check (the stub scan catches unimplemented stubs).
- Removing the deprecated YAML field is a later, separate breaking change.
