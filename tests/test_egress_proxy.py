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
    assert b"405" in _run(b"GET http://github.com/ HTTP/1.1\r\nHost: github.com\r\n\r\n")
