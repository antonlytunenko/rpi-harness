"""Tests for harness.runner: sandbox by default, host only via explicit override."""
from unittest.mock import MagicMock, patch

from harness.backends import get_backend
from harness.runner import invoke_agent
from harness.sandbox import GITHUB_HOSTS
from tests.fakes import FakeBackend


def test_sandboxed_by_default_using_backend_command_env_and_hosts(monkeypatch):
    monkeypatch.delenv("HARNESS_ALLOW_HOST", raising=False)
    monkeypatch.delenv("HARNESS_IMAGE", raising=False)
    monkeypatch.setenv("HARNESS_GH_TOKEN", "tok")
    monkeypatch.setenv("HARNESS_FAKE_TOKEN", "model-tok")
    with (
        patch("harness.runner.run_in_sandbox", return_value=0) as sb,
        patch("harness.runner.subprocess.run") as host,
    ):
        code = invoke_agent("/ws", "run harness", FakeBackend())

    host.assert_not_called()
    args, kwargs = sb.call_args
    assert args[0] == "/ws"
    assert args[1] == ["fake-agent", "--prompt", "run harness"]
    assert kwargs["env"] == {
        "GH_TOKEN": "tok", "GITHUB_TOKEN": "tok", "FAKE_API_KEY": "model-tok",
    }
    cfg = kwargs["config"]
    assert cfg.image == "fake-agent-image:latest"
    assert cfg.allowed_hosts == GITHUB_HOSTS + ("api.fake.ai",)
    assert code == 0


def test_copilot_backend_through_the_same_runner(monkeypatch):
    monkeypatch.delenv("HARNESS_ALLOW_HOST", raising=False)
    monkeypatch.setenv("HARNESS_GH_TOKEN", "tok")
    monkeypatch.setenv("HARNESS_COPILOT_TOKEN", "model-tok")
    with patch("harness.runner.run_in_sandbox", return_value=0) as sb:
        invoke_agent("/ws", "p", get_backend("copilot"))
    args, kwargs = sb.call_args
    assert args[1] == ["copilot", "-p", "p", "--allow-all-tools"]
    assert kwargs["env"]["COPILOT_GITHUB_TOKEN"] == "model-tok"
    assert "*.githubcopilot.com" in kwargs["config"].allowed_hosts


def test_image_override_from_environment(monkeypatch):
    monkeypatch.delenv("HARNESS_ALLOW_HOST", raising=False)
    monkeypatch.setenv("HARNESS_GH_TOKEN", "t")
    monkeypatch.setenv("HARNESS_IMAGE", "custom:1")
    monkeypatch.setenv("HARNESS_FAKE_TOKEN", "k")
    with patch("harness.runner.run_in_sandbox", return_value=0) as sb:
        invoke_agent("/ws", "p", FakeBackend())
    assert sb.call_args.kwargs["config"].image == "custom:1"


def test_refuses_without_token_and_never_falls_back_to_host(monkeypatch):
    monkeypatch.delenv("HARNESS_ALLOW_HOST", raising=False)
    monkeypatch.delenv("HARNESS_GH_TOKEN", raising=False)
    with (
        patch("harness.runner.run_in_sandbox") as sb,
        patch("harness.runner.subprocess.run") as host,
    ):
        code = invoke_agent("/ws", "p", FakeBackend())

    sb.assert_not_called()
    host.assert_not_called()
    assert code == 2


def test_host_override_uses_backend_host_command_in_cwd(monkeypatch, tmp_path):
    monkeypatch.setenv("HARNESS_ALLOW_HOST", "1")
    with (
        patch("harness.runner.subprocess.run", return_value=MagicMock(returncode=42)) as host,
        patch("harness.runner.run_in_sandbox") as sb,
    ):
        code = invoke_agent(str(tmp_path), "run harness", get_backend("copilot"))

    sb.assert_not_called()
    args, kwargs = host.call_args
    assert args[0][:3] == ["gh", "copilot", "--"]
    assert kwargs["cwd"] == str(tmp_path)
    assert code == 42


def test_returns_sandbox_exit_code(monkeypatch):
    monkeypatch.delenv("HARNESS_ALLOW_HOST", raising=False)
    monkeypatch.setenv("HARNESS_GH_TOKEN", "t")
    monkeypatch.setenv("HARNESS_FAKE_TOKEN", "k")
    with patch("harness.runner.run_in_sandbox", return_value=124):
        assert invoke_agent("/ws", "p", FakeBackend()) == 124


def test_claude_backend_through_the_same_runner(monkeypatch):
    monkeypatch.delenv("HARNESS_ALLOW_HOST", raising=False)
    monkeypatch.delenv("HARNESS_IMAGE", raising=False)
    monkeypatch.setenv("HARNESS_GH_TOKEN", "repo")
    monkeypatch.setenv("HARNESS_CLAUDE_TOKEN", "sk-ant-api03-k")
    with patch("harness.runner.run_in_sandbox", return_value=0) as sb:
        invoke_agent("/ws", "p", get_backend("claude"))
    args, kwargs = sb.call_args
    assert args[1][:2] == ["claude", "-p"]
    assert kwargs["env"]["ANTHROPIC_API_KEY"] == "sk-ant-api03-k"
    assert kwargs["config"].image == "rpi-harness-agent-claude:latest"
    assert kwargs["config"].allowed_hosts == GITHUB_HOSTS + ("api.anthropic.com",)


def test_claude_without_model_credential_is_refused(monkeypatch):
    monkeypatch.delenv("HARNESS_ALLOW_HOST", raising=False)
    monkeypatch.setenv("HARNESS_GH_TOKEN", "repo")
    monkeypatch.delenv("HARNESS_CLAUDE_TOKEN", raising=False)
    with patch("harness.runner.run_in_sandbox") as sb:
        assert invoke_agent("/ws", "p", get_backend("claude")) == 2
    sb.assert_not_called()
