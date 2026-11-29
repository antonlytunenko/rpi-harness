"""A non-Copilot backend used to prove the harness does not depend on Copilot."""
from __future__ import annotations

from harness.backends.base import AgentBackend


class FakeBackend(AgentBackend):
    name = "fake"
    image = "fake-agent-image:latest"
    model_token_env = "HARNESS_FAKE_TOKEN"
    allowed_hosts = ("api.fake.ai",)
    npm_package = "fake-agent-cli"

    def command(self, prompt):
        return ["fake-agent", "--prompt", prompt]

    def credential_env(self, model_token):
        return {"FAKE_API_KEY": model_token}

    def render(self, workflow):
        return {
            ".fake/agent.md": workflow.agent.body,
            **{f".fake/{p}.md": d.body for p, d in workflow.phases.items()},
        }
