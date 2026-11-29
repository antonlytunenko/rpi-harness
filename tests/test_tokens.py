"""Tests for harness.tokens."""
from harness.tokens import EnvTokenProvider, build_agent_env


class PerRepo:
    def token_for(self, repo_url):
        return {"https://github.com/o/a": "tok-a"}.get(repo_url)


def test_env_provider_returns_same_token_for_every_repo(monkeypatch):
    monkeypatch.setenv("HARNESS_GH_TOKEN", "t")
    p = EnvTokenProvider()
    assert p.token_for("https://github.com/o/a") == p.token_for("https://github.com/o/b") == "t"


def test_no_repo_token_means_no_env(monkeypatch):
    monkeypatch.delenv("HARNESS_GH_TOKEN", raising=False)
    assert build_agent_env("https://github.com/o/a") is None


def test_repo_and_model_tokens_are_separate(monkeypatch):
    monkeypatch.setenv("HARNESS_GH_TOKEN", "repo-tok")
    monkeypatch.setenv("HARNESS_COPILOT_TOKEN", "model-tok")
    env = build_agent_env("https://github.com/o/a")
    assert env == {
        "GH_TOKEN": "repo-tok",
        "GITHUB_TOKEN": "repo-tok",
        "COPILOT_GITHUB_TOKEN": "model-tok",
    }


def test_model_token_falls_back_to_repo_token(monkeypatch):
    monkeypatch.setenv("HARNESS_GH_TOKEN", "repo-tok")
    monkeypatch.delenv("HARNESS_COPILOT_TOKEN", raising=False)
    assert build_agent_env("https://github.com/o/a")["COPILOT_GITHUB_TOKEN"] == "repo-tok"


def test_custom_provider_resolves_per_repo(monkeypatch):
    monkeypatch.setenv("HARNESS_COPILOT_TOKEN", "m")
    assert build_agent_env("https://github.com/o/a", PerRepo())["GH_TOKEN"] == "tok-a"
    assert build_agent_env("https://github.com/o/other", PerRepo()) is None
