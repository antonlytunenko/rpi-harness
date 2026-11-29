# Sandbox image for the agent. Built once, run per item by harness/sandbox.py
# (read-only rootfs, workspace-only mount, dropped capabilities).
FROM node:22-bookworm-slim

# The agent CLI to install. Build one image per backend:
#   python -m harness build-image --agent <name>
ARG AGENT_NPM_PACKAGE=@github/copilot

# git authenticates to github.com through gh, which reads GH_TOKEN (injected per run).
# gh comes from GitHub's own apt repository: the Debian package is years old and
# lacks features the workflow relies on (e.g. `closingIssuesReferences`).
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      ca-certificates curl git python3 python3-pip python3-venv \
 && mkdir -p -m 755 /etc/apt/keyrings \
 && curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg \
      -o /etc/apt/keyrings/githubcli-archive-keyring.gpg \
 && chmod go+r /etc/apt/keyrings/githubcli-archive-keyring.gpg \
 && echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" \
      > /etc/apt/sources.list.d/github-cli.list \
 && apt-get update \
 && apt-get install -y --no-install-recommends gh \
 && rm -rf /var/lib/apt/lists/* \
 && npm install -g "${AGENT_NPM_PACKAGE}" \
 && git config --system --add safe.directory /workspace \
 && git config --system credential.https://github.com.helper '!gh auth git-credential'

COPY harness/egress_proxy.py /opt/harness/egress_proxy.py

WORKDIR /workspace
CMD ["copilot", "--help"]
