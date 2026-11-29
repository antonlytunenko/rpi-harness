"""Tests for harness.tokens."""
from harness.backends import get_backend
import pytest

from harness.tokens import EnvTokenProvider, MissingCredentialError, build_agent_env
from tests.fakes import FakeBackend

COPILOT = get_backend("copilot")


class PerRepo:
    def token_for(self, repo_url):
        return {"https://github.com/o/a": "tok-a"}.get(repo_url)


def test_env_provider_returns_same_token_for_every_repo(monkeypatch):
    monkeypatch.setenv("HARNESS_GH_TOKEN", "t")
    p = EnvTokenProvider()
    assert p.token_for("https://github.com/o/a") == p.token_for("https://github.com/o/b") == "t"


def test_no_repo_token_raises(monkeypatch):
    monkeypatch.delenv("HARNESS_GH_TOKEN", raising=False)
    with pytest.raises(MissingCredentialError, match="HARNESS_GH_TOKEN"):
        build_agent_env("https://github.com/o/a", COPILOT)


def test_repo_and_model_tokens_are_separate(monkeypatch):
    monkeypatch.setenv("HARNESS_GH_TOKEN", "repo-tok")
    monkeypatch.setenv("HARNESS_COPILOT_TOKEN", "model-tok")
    assert build_agent_env("https://github.com/o/a", COPILOT) == {
        "GH_TOKEN": "repo-tok",
        "GITHUB_TOKEN": "repo-tok",
        "COPILOT_GITHUB_TOKEN": "model-tok",
    }


def test_model_credential_mapping_is_the_backends(monkeypatch):
    monkeypatch.setenv("HARNESS_GH_TOKEN", "repo-tok")
    monkeypatch.setenv("HARNESS_FAKE_TOKEN", "k")
    env = build_agent_env("https://github.com/o/a", FakeBackend())
    assert env["FAKE_API_KEY"] == "k" and "COPILOT_GITHUB_TOKEN" not in env


def test_model_token_falls_back_to_repo_token(monkeypatch):
    monkeypatch.setenv("HARNESS_GH_TOKEN", "repo-tok")
    monkeypatch.delenv("HARNESS_COPILOT_TOKEN", raising=False)
    assert build_agent_env("https://github.com/o/a", COPILOT)["COPILOT_GITHUB_TOKEN"] == "repo-tok"


def test_custom_provider_resolves_per_repo(monkeypatch):
    monkeypatch.setenv("HARNESS_COPILOT_TOKEN", "m")
    assert build_agent_env("https://github.com/o/a", COPILOT, PerRepo())["GH_TOKEN"] == "tok-a"
    with pytest.raises(MissingCredentialError):
        build_agent_env("https://github.com/o/other", COPILOT, PerRepo())


def test_backend_without_fallback_never_gets_the_repo_token_as_model_token(monkeypatch):
    monkeypatch.setenv("HARNESS_GH_TOKEN", "repo-tok")
    monkeypatch.delenv("HARNESS_FAKE_TOKEN", raising=False)
    with pytest.raises(MissingCredentialError, match="HARNESS_FAKE_TOKEN"):
        build_agent_env("https://github.com/o/a", FakeBackend())


def test_backend_extra_env_is_included(monkeypatch):
    class Quiet(FakeBackend):
        extra_env = {"DISABLE_TELEMETRY": "1"}

    monkeypatch.setenv("HARNESS_GH_TOKEN", "r")
    monkeypatch.setenv("HARNESS_FAKE_TOKEN", "k")
    assert build_agent_env("https://github.com/o/a", Quiet())["DISABLE_TELEMETRY"] == "1"


def test_claude_requires_its_own_credential(monkeypatch):
    monkeypatch.setenv("HARNESS_GH_TOKEN", "repo-tok")
    monkeypatch.delenv("HARNESS_CLAUDE_TOKEN", raising=False)
    with pytest.raises(MissingCredentialError, match="HARNESS_CLAUDE_TOKEN"):
        build_agent_env("https://github.com/o/a", get_backend("claude"))


def test_claude_env_has_api_key_and_no_copilot_token(monkeypatch):
    monkeypatch.setenv("HARNESS_GH_TOKEN", "repo-tok")
    monkeypatch.setenv("HARNESS_CLAUDE_TOKEN", "sk-ant-api03-x")
    env = build_agent_env("https://github.com/o/a", get_backend("claude"))
    assert env["ANTHROPIC_API_KEY"] == "sk-ant-api03-x"
    assert env["GH_TOKEN"] == "repo-tok"
    assert "COPILOT_GITHUB_TOKEN" not in env and "repo-tok" not in env["ANTHROPIC_API_KEY"]


def test_keyless_backend_needs_only_the_repo_token(monkeypatch):
    monkeypatch.setenv("HARNESS_GH_TOKEN", "repo-tok")
    env = build_agent_env("https://github.com/o/a", get_backend("opencode"))
    assert env["GH_TOKEN"] == "repo-tok" and env["GITHUB_TOKEN"] == "repo-tok"
    assert env["OPENCODE_DISABLE_AUTOUPDATE"] == "true"
    assert not any("KEY" in k or "COPILOT" in k or "ANTHROPIC" in k for k in env)


def test_keyless_backend_still_requires_the_repo_token(monkeypatch):
    monkeypatch.delenv("HARNESS_GH_TOKEN", raising=False)
    with pytest.raises(MissingCredentialError, match="HARNESS_GH_TOKEN"):
        build_agent_env("https://github.com/o/a", get_backend("opencode"))
