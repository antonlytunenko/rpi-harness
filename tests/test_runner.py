"""Tests for harness.runner: sandbox by default, host only via explicit override."""
from unittest.mock import MagicMock, patch

from harness.runner import invoke_agent


def test_sandboxed_by_default_with_scoped_token(monkeypatch):
    monkeypatch.delenv("HARNESS_ALLOW_HOST", raising=False)
    monkeypatch.setenv("HARNESS_GH_TOKEN", "tok")
    monkeypatch.setenv("HARNESS_COPILOT_TOKEN", "model-tok")
    with (
        patch("harness.runner.run_in_sandbox", return_value=0) as sb,
        patch("harness.runner.subprocess.run") as host,
    ):
        code = invoke_agent("/ws", "run harness")

    host.assert_not_called()
    args, kwargs = sb.call_args
    assert args[0] == "/ws"
    assert args[1][:3] == ["copilot", "-p", "run harness"]
    assert "--allow-all-tools" in args[1]
    assert kwargs["env"]["GH_TOKEN"] == "tok"
    assert kwargs["env"]["COPILOT_GITHUB_TOKEN"] == "model-tok"
    assert code == 0


def test_refuses_without_token_and_never_falls_back_to_host(monkeypatch):
    monkeypatch.delenv("HARNESS_ALLOW_HOST", raising=False)
    monkeypatch.delenv("HARNESS_GH_TOKEN", raising=False)
    with (
        patch("harness.runner.run_in_sandbox") as sb,
        patch("harness.runner.subprocess.run") as host,
    ):
        code = invoke_agent("/ws", "p")

    sb.assert_not_called()
    host.assert_not_called()
    assert code == 2


def test_host_override_runs_gh_copilot_in_cwd(monkeypatch, tmp_path):
    monkeypatch.setenv("HARNESS_ALLOW_HOST", "1")
    with (
        patch("harness.runner.subprocess.run", return_value=MagicMock(returncode=42)) as host,
        patch("harness.runner.run_in_sandbox") as sb,
    ):
        code = invoke_agent(str(tmp_path), "run harness")

    sb.assert_not_called()
    args, kwargs = host.call_args
    assert args[0][:3] == ["gh", "copilot", "--"]
    assert kwargs["cwd"] == str(tmp_path)
    assert code == 42


def test_returns_sandbox_exit_code(monkeypatch):
    monkeypatch.delenv("HARNESS_ALLOW_HOST", raising=False)
    monkeypatch.setenv("HARNESS_GH_TOKEN", "t")
    with patch("harness.runner.run_in_sandbox", return_value=124):
        assert invoke_agent("/ws", "p") == 124
