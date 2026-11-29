"""Agent-neutral workflow definition.

The research -> plan -> implement workflow lives in ``workflows/`` as plain markdown
with a small, backend-independent frontmatter vocabulary:

* ``workflows/harness.md``            the orchestrator (state machine): ``name``,
                                      ``description``, ``tools`` and an optional ``model``
                                      hint (backends decide whether it applies to them)
* ``workflows/phases/<phase>.md``     one task prompt per phase: ``description``, ``tools``
* ``workflows/rules/<phase>.md``      file-scoped constraints: ``scope`` (a glob)

``tools`` use a neutral vocabulary (:data:`TOOLS`). Backends translate the workflow
into whatever layout their agent reads (see :mod:`harness.backends`).
"""
from __future__ import annotations

import pathlib
from dataclasses import dataclass, field

TOOLS = ("search", "read", "edit", "shell", "repo")


class WorkflowError(ValueError):
    """The workflow definition is missing or malformed."""


@dataclass(frozen=True)
class Doc:
    """A markdown document: neutral frontmatter plus the verbatim body."""

    meta: dict
    body: str


@dataclass(frozen=True)
class Workflow:
    agent: Doc
    phases: dict[str, Doc] = field(default_factory=dict)
    rules: dict[str, Doc] = field(default_factory=dict)


def _unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def parse_doc(text: str, source: str = "<doc>") -> Doc:
    """Split *text* into frontmatter (``key: value`` / ``key:`` + ``- item`` lists) and body.

    The body is returned verbatim (everything after the closing ``---`` line).
    """
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].rstrip("\r\n") != "---":
        raise WorkflowError(f"{source}: missing frontmatter")
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].rstrip("\r\n") == "---")
    except StopIteration:
        raise WorkflowError(f"{source}: unterminated frontmatter") from None

    meta: dict = {}
    key: str | None = None
    for raw in lines[1:end]:
        line = raw.rstrip("\r\n")
        if not line.strip():
            continue
        if line.lstrip().startswith("- "):
            if key is None or not isinstance(meta.get(key), list):
                raise WorkflowError(f"{source}: list item without a list key: {line!r}")
            meta[key].append(_unquote(line.lstrip()[2:].strip()))
            continue
        name, sep, value = line.partition(":")
        if not sep or line[0].isspace():
            raise WorkflowError(f"{source}: cannot parse frontmatter line {line!r}")
        key = name.strip()
        value = value.strip()
        meta[key] = _unquote(value) if value else []
    return Doc(meta=meta, body="".join(lines[end + 1:]))


def _require(doc: Doc, source: str, *keys: str) -> None:
    for key in keys:
        if key not in doc.meta:
            raise WorkflowError(f"{source}: missing '{key}' in frontmatter")
    unknown = [t for t in doc.meta.get("tools", []) if t not in TOOLS]
    if unknown:
        raise WorkflowError(f"{source}: unknown tools {unknown}; expected {list(TOOLS)}")


def _load_dir(directory: pathlib.Path, required: tuple[str, ...]) -> dict[str, Doc]:
    docs: dict[str, Doc] = {}
    if directory.is_dir():
        for path in sorted(directory.glob("*.md")):
            doc = parse_doc(path.read_text(), str(path))
            _require(doc, str(path), *required)
            docs[path.stem] = doc
    return docs


def load_workflow(root: str | pathlib.Path) -> Workflow:
    """Load the neutral workflow definition from *root* (the ``workflows/`` directory)."""
    root = pathlib.Path(root)
    agent_path = root / "harness.md"
    if not agent_path.is_file():
        raise WorkflowError(f"workflow orchestrator not found: {agent_path}")
    agent = parse_doc(agent_path.read_text(), str(agent_path))
    _require(agent, str(agent_path), "name", "description", "tools")
    return Workflow(
        agent=agent,
        phases=_load_dir(root / "phases", ("description", "tools")),
        rules=_load_dir(root / "rules", ("scope",)),
    )
