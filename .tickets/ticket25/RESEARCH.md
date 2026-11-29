# Research: Egress allowlist (issue #25)

## Problem Analysis
The issue asks how the egress allowlist restricts the agent's network access. Findings only; no changes proposed.

**Network topology (harness/sandbox.py)**
- The agent container runs on a Docker `--internal` network with no route out; its only path is an allowlisting proxy sidecar, and there is no fallback to open networking (sandbox.py:8-11, 138).
- Agent env sets `HTTPS_PROXY/HTTP_PROXY` (upper and lower case) to `http://<proxy>:3128` and blanks `NO_PROXY/no_proxy` (sandbox.py:94-96).
- The proxy starts on the internal network only, then is attached to the default `bridge` so it alone can reach the internet (sandbox.py:102-109, 139-144).
- Readiness: the harness polls proxy logs for `LISTENING` up to 15s; otherwise `SandboxSetupError` (sandbox.py:146-152). On setup failure the agent is not run and exit code 125 is returned (sandbox.py:187-190).
- On completion the proxy's logs are replayed: `DENY` at warning level, `ALLOW`/`FAIL` at info, then proxy and network are removed (sandbox.py:155-164, 202-203).
- Both agent and proxy containers get hardening: read-only rootfs, all caps dropped, no-new-privileges, non-root uid/gid (sandbox.py:54-60). Proxy limited to 256m memory / 128 pids (sandbox.py:115-116).

**Allowlist composition**
- Base hosts: `github.com`, `api.github.com`, `codeload.github.com`, `*.githubusercontent.com` (sandbox.py:32-37).
- The runner appends backend hosts: `GITHUB_HOSTS + backend.allowed_hosts` (harness/runner.py:25). Claude backend adds `api.anthropic.com` (harness/backends/claude.py:52); Copilot backend adds `api.githubcopilot.com` and `*.githubcopilot.com` (harness/backends/copilot.py:25).
- Each host is passed to the proxy as a `--allow` argument (sandbox.py:120-121).
- The Claude backend also sets telemetry/autoupdate/nonessential-traffic disable env vars (claude.py:54-58), consistent with keeping egress to the single provider host.

**Proxy enforcement (harness/egress_proxy.py)**
- Stdlib-only HTTPS CONNECT proxy (egress_proxy.py:1-10).
- Only `CONNECT host:port` requests are accepted; any other method gets `405` and a `DENY` log (egress_proxy.py:43-51, 92-97).
- Only port 443 is allowed (`ALLOWED_PORT`, line 17); other ports get `403` (line 100-103).
- Host matching (lines 23-40): case-insensitive, trailing dot ignored; exact match for plain patterns; `*.example.com` matches subdomains only, not the apex. An empty host is denied. Because matching is by hostname string, IP literals do not match any pattern and are denied (per module docstring, line 6; no IP-specific code).
- Allowed requests: upstream connection with 10s timeout; failure yields `502` and a `FAIL` log; success yields `200` and `ALLOW` log, then bidirectional byte piping (lines 105-117). The proxy does not inspect TLS payloads.
- Header read has 10s timeout and 8192-byte cap (lines 18-20, 82-90). Listens on 0.0.0.0:3128 within the internal network (line 122).

**Tests**: tests/test_egress_proxy.py and tests/test_sandbox.py cover these modules (not reviewed in depth).

## Affected Files
- harness/sandbox.py — network isolation, proxy lifecycle, base allowlist.
- harness/egress_proxy.py — allowlist enforcement.
- harness/runner.py:25 — merges backend hosts.
- harness/backends/base.py:8,27, claude.py:52, copilot.py:25 — per-backend hosts.
- tests/test_egress_proxy.py, tests/test_sandbox.py, tests/test_backends.py — existing coverage.

## Technical Constraints
- Python with `from __future__ import annotations` and union syntax (3.10+); proxy must remain stdlib-only and independent of the harness package (egress_proxy.py:8-9).
- Proxy runs from the agent image at `/opt/harness/egress_proxy.py` (sandbox.py:28).
- Restriction relies on clients honouring the proxy env vars, but the `--internal` network is what actually blocks direct traffic (sandbox.py:8-9).

## Open Questions
1. Observation: the allowlist is hostname-based and the proxy resolves DNS itself for allowed hosts; the agent cannot resolve names on the internal network. Is DNS-based exfiltration via the proxy in scope? Unverified.
2. `*.githubusercontent.com` is broad (includes user-content hosts); is that intended? Unverified.
3. Whether the proxy sidecar on the default bridge can reach other host-local/private addresses via an allowed hostname's DNS is not addressed in the code.
