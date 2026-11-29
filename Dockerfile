# Sandbox image for the agent. Built once, run per item by harness/sandbox.py
# (read-only rootfs, workspace-only mount, dropped capabilities).
FROM node:22-bookworm-slim

# The agent CLI to install. Build one image per backend:
#   python -m harness build-image --agent <name>
ARG AGENT_NPM_PACKAGE=@github/copilot

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      ca-certificates git gh python3 python3-pip python3-venv \
 && rm -rf /var/lib/apt/lists/* \
 && npm install -g "${AGENT_NPM_PACKAGE}" \
 && git config --system --add safe.directory /workspace

COPY harness/egress_proxy.py /opt/harness/egress_proxy.py

WORKDIR /workspace
CMD ["copilot", "--help"]
