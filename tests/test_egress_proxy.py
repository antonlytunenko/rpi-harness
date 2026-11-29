"""Tests for the allowlisting CONNECT proxy."""
from __future__ import annotations

import asyncio

import pytest

from harness.egress_proxy import handle, host_allowed, parse_connect

PATTERNS = ["github.com", "*.githubcopilot.com"]


@pytest.mark.parametrize(
    "host,expected",
    [
        ("github.com", True),
        ("GitHub.com.", True),
        ("api.githubcopilot.com", True),
        ("a.b.githubcopilot.com", True),
        ("githubcopilot.com", False),      # wildcard is subdomains only
        ("evilgithub.com", False),
        ("github.com.evil.com", False),
        ("notgithubcopilot.com", False),
        ("1.1.1.1", False),
        ("", False),
    ],
)
def test_host_allowed(host, expected):
    assert host_allowed(host, PATTERNS) is expected


@pytest.mark.parametrize(
    "line,expected",
    [
        ("CONNECT github.com:443 HTTP/1.1", ("github.com", 443)),
        ("CONNECT [::1]:443 HTTP/1.1", ("::1", 443)),
        ("GET http://github.com/ HTTP/1.1", None),
        ("CONNECT github.com HTTP/1.1", None),
        ("CONNECT github.com:abc HTTP/1.1", None),
        ("garbage", None),
    ],
)
def test_parse_connect(line, expected):
    assert parse_connect(line) == expected


async def _request(raw: bytes) -> bytes:
    reader = asyncio.StreamReader()
    reader.feed_data(raw)
    reader.feed_eof()

    class W:
        def __init__(self):
            self.buf = b""
            self.closed = False

        def write(self, d):
            self.buf += d

        async def drain(self):
            pass

        def close(self):
            self.closed = True

    w = W()
    await handle(reader, w, PATTERNS)
    return w.buf


def _run(raw: bytes) -> bytes:
    return asyncio.run(_request(raw))


def test_unlisted_host_is_denied():
    assert b"403" in _run(b"CONNECT example.com:443 HTTP/1.1\r\n\r\n")


def test_listed_host_on_wrong_port_is_denied():
    assert b"403" in _run(b"CONNECT github.com:22 HTTP/1.1\r\n\r\n")


def test_ip_literal_is_denied():
    assert b"403" in _run(b"CONNECT 140.82.112.3:443 HTTP/1.1\r\n\r\n")


def test_plain_http_is_rejected():
    # port 80 is on no rule, so the request is refused (403) before any connection is made
    assert b"403" in _run(b"GET http://github.com/ HTTP/1.1\r\nHost: github.com\r\n\r\n")


# --- explicit host:port rules (e.g. a local Ollama) ------------------------

def test_split_rule_defaults_to_443():
    from harness.egress_proxy import split_rule
    assert split_rule("github.com") == ("github.com", 443)
    assert split_rule("host.docker.internal:11434") == ("host.docker.internal", 11434)


def test_port_rule_allows_only_that_port_and_not_443():
    rules = ["host.docker.internal:11434"]
    assert host_allowed("host.docker.internal", rules, 11434)
    assert not host_allowed("host.docker.internal", rules, 443)
    assert not host_allowed("host.docker.internal", rules, 22)
    assert not host_allowed("other.internal", rules, 11434)


def test_plain_rule_still_means_443_only():
    assert host_allowed("github.com", ["github.com"], 443)
    assert not host_allowed("github.com", ["github.com"], 11434)


def test_handle_denies_ollama_port_unless_listed():
    assert b"403" in _run(b"CONNECT host.docker.internal:11434 HTTP/1.1\r\n\r\n")


# --- plain-HTTP forwarding (Ollama) -----------------------------------------

def test_parse_http_forward_rewrites_to_origin_form_and_forces_close():
    from harness.egress_proxy import parse_http_forward
    head = (b"POST http://host.docker.internal:11434/v1/chat/completions HTTP/1.1\r\n"
            b"Host: host.docker.internal:11434\r\nProxy-Connection: keep-alive\r\n"
            b"Connection: keep-alive\r\nContent-Length: 2\r\n\r\n")
    host, port, out = parse_http_forward(head)
    assert (host, port) == ("host.docker.internal", 11434)
    assert out.startswith(b"POST /v1/chat/completions HTTP/1.1\r\n")
    assert b"keep-alive" not in out.lower()
    assert out.endswith(b"Content-Length: 2\r\nConnection: close\r\n\r\n")


@pytest.mark.parametrize("line", [
    "GET /relative HTTP/1.1",
    "GET https://github.com/ HTTP/1.1",
    "GET http://user@host:11434/ HTTP/1.1",
    "GET http://host:abc/ HTTP/1.1",
])
def test_parse_http_forward_rejects_other_shapes(line):
    from harness.egress_proxy import parse_http_forward
    assert parse_http_forward(line.encode() + b"\r\n\r\n") is None


def test_plain_http_to_an_unlisted_port_or_host_is_denied():
    assert b"403" in _run(b"GET http://host.docker.internal:11434/ HTTP/1.1\r\n\r\n")
    assert b"403" in _run(b"GET http://example.com:8080/ HTTP/1.1\r\n\r\n")


def test_plain_http_to_a_tls_port_is_never_forwarded():
    # port 80 is not listed; and even a listed 443 host must stay on CONNECT
    assert b"405" in _run(b"GET http://github.com:443/ HTTP/1.1\r\n\r\n")


def test_plain_http_to_a_listed_port_is_forwarded():
    async def go():
        seen = {}

        async def upstream(r, w):
            seen["head"] = await r.readuntil(b"\r\n\r\n")
            w.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok")
            await w.drain()
            w.close()

        srv = await asyncio.start_server(upstream, "127.0.0.1", 0)
        port = srv.sockets[0].getsockname()[1]
        reader = asyncio.StreamReader()
        reader.feed_data(f"GET http://127.0.0.1:{port}/api/tags HTTP/1.1\r\nHost: x\r\n\r\n".encode())
        # a real client keeps its side open until the response has arrived
        asyncio.get_running_loop().call_later(0.3, reader.feed_eof)

        class W:
            buf = b""
            def write(self, d): self.buf += d
            async def drain(self): pass
            def close(self): pass

        w = W()
        await handle(reader, w, [f"127.0.0.1:{port}"])
        srv.close()
        return seen["head"], w.buf

    head, resp = asyncio.run(go())
    assert head.startswith(b"GET /api/tags HTTP/1.1\r\n") and b"Connection: close" in head
    assert resp.endswith(b"ok")
