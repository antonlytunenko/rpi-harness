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


@pytest.mark.parametrize("rel", ["phases/implement.md", "harness.md"])
def test_implement_final_comments_include_test_report(rel):
    text = (ROOT / rel).read_text(encoding="utf-8")
    assert text.count("**Test changes:**") == 2  # green and red paths
    assert text.count("**Final test run") == 2
    assert "<paste test output>" not in text
    assert "<full test output from last run>" not in text
    for marker in ("Implementation complete.", "Tests still failing after 3 fix iterations"):
        line = next(l for l in text.splitlines() if marker in l)
        assert line  # comment present
    assert text.count("🚀") >= 2
