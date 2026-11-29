"""Tests for the neutral workflow definition."""
from __future__ import annotations

import pathlib

import pytest

from harness.workflow import TOOLS, WorkflowError, load_workflow, parse_doc

ROOT = pathlib.Path(__file__).resolve().parent.parent / "workflows"


def test_parse_scalars_lists_and_verbatim_body():
    doc = parse_doc('---\nname: x\nscope: "**/*.py"\ntools:\n  - read\n  - edit\n---\n\nBody\n  keep\n')
    assert doc.meta == {"name": "x", "scope": "**/*.py", "tools": ["read", "edit"]}
    assert doc.body == "\nBody\n  keep\n"


@pytest.mark.parametrize(
    "text", ["no frontmatter\n", "---\nname: x\nno end\n", "---\n  - orphan\n---\n", "---\njunk\n---\n"]
)
def test_malformed_frontmatter_rejected(text):
    with pytest.raises(WorkflowError):
        parse_doc(text)


def test_repo_workflow_loads_and_uses_only_neutral_tools():
    wf = load_workflow(ROOT)
    assert wf.agent.meta["name"] == "harness"
    assert set(wf.phases) == {"research", "plan", "implement"}
    assert set(wf.rules) == {"research", "plan", "implement"}
    for doc in [wf.agent, *wf.phases.values()]:
        assert set(doc.meta["tools"]) <= set(TOOLS)


def test_neutral_files_use_only_the_neutral_frontmatter_vocabulary():
    allowed_keys = {"name", "description", "model", "tools", "scope"}
    for path in ROOT.rglob("*.md"):
        doc = parse_doc(path.read_text(), str(path))
        assert set(doc.meta) <= allowed_keys, f"{path}: {set(doc.meta) - allowed_keys}"
        assert set(doc.meta.get("tools", [])) <= set(TOOLS), path


def test_missing_orchestrator(tmp_path):
    with pytest.raises(WorkflowError, match="not found"):
        load_workflow(tmp_path)


def test_unknown_tool_rejected(tmp_path):
    (tmp_path / "harness.md").write_text("---\nname: h\ndescription: d\ntools:\n  - teleport\n---\nbody\n")
    with pytest.raises(WorkflowError, match="unknown tools"):
        load_workflow(tmp_path)


def test_missing_required_key_rejected(tmp_path):
    (tmp_path / "harness.md").write_text("---\nname: h\ntools:\n  - read\n---\nbody\n")
    with pytest.raises(WorkflowError, match="description"):
        load_workflow(tmp_path)
