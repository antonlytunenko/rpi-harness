"""Allowlisting HTTPS CONNECT proxy (stdlib only).

Runs as a sidecar container next to the sandboxed agent. The agent sits on a
Docker ``--internal`` network with no route out, so this proxy is its only path
to the internet. It tunnels ``CONNECT host:443`` for allowlisted hostnames (plus
explicit ``host:port`` rules, e.g. a local Ollama). Plain ``http://`` requests are
forwarded only to those explicit non-443 rules. Everything else is refused (other
ports, IP literals, unlisted hosts).

It is copied into the agent image and runs there, so it must not import anything
from the rest of the harness package.
"""
from __future__ import annotations

import argparse
import asyncio
import sys

ALLOWED_PORT = 443
HEADER_TIMEOUT_S = 10
CONNECT_TIMEOUT_S = 10
MAX_HEADER_BYTES = 8192


def split_rule(rule: str) -> tuple[str, int]:
    """Split an allowlist rule into ``(host pattern, port)``.

    ``example.com`` means port 443; ``example.com:11434`` allows exactly that port
    (and then *not* 443). Used for non-TLS endpoints such as a local Ollama.
    """
    name, sep, port = rule.rpartition(":")
    if sep and port.isdigit():
        return name, int(port)
    return rule, ALLOWED_PORT


def host_allowed(host: str, patterns: list[str], port: int = ALLOWED_PORT) -> bool:
    """Return True when *host*:*port* matches an allowlist rule.

    ``example.com`` matches exactly; ``*.example.com`` matches any subdomain but
    not ``example.com`` itself. A rule without a port covers port 443 only; a
    ``host:port`` rule covers exactly that port. Matching is case-insensitive and
    ignores a trailing dot.
    """
    host = host.lower().rstrip(".")
    if not host:
        return False
    for rule in patterns:
        pattern, rule_port = split_rule(rule)
        if rule_port != port:
            continue
        pattern = pattern.lower().rstrip(".")
        if pattern.startswith("*."):
            if host.endswith(pattern[1:]) and len(host) > len(pattern) - 1:
                return True
        elif host == pattern:
            return True
    return False


def parse_connect(request_line: str) -> tuple[str, int] | None:
    """Parse ``CONNECT host:port HTTP/1.x``; return ``(host, port)`` or None."""
    parts = request_line.split()
    if len(parts) != 3 or parts[0].upper() != "CONNECT":
        return None
    host, sep, port = parts[1].rpartition(":")
    if not sep or not port.isdigit():
        return None
    return host.strip("[]"), int(port)


_HOP_HEADERS = (b"connection", b"proxy-connection", b"keep-alive")


def parse_http_forward(head: bytes) -> tuple[str, int, bytes] | None:
    """Rewrite a proxy-style ``METHOD http://host:port/path`` request for the origin.

    Returns ``(host, port, rewritten head)`` or None when *head* is not such a request.
    The request is forced to ``Connection: close`` so one connection carries exactly
    one request to the one destination that was checked; the client reconnects (and is
    checked again) for the next.
    """
    lines = head.split(b"\r\n")
    parts = lines[0].decode("latin-1").split()
    if len(parts) != 3 or not parts[1].lower().startswith("http://"):
        return None
    method, target, version = parts
    rest = target[len("http://"):]
    authority, slash, path = rest.partition("/")
    host, sep, port = authority.rpartition(":")
    if not sep:
        host, port = authority, "80"
    if not host or "@" in authority or not port.isdigit():
        return None
    out = [f"{method} /{path} {version}".encode("latin-1")]
    out += [
        line for line in lines[1:]
        if line and line.split(b":", 1)[0].strip().lower() not in _HOP_HEADERS
    ]
    out.append(b"Connection: close")
    return host.strip("[]"), int(port), b"\r\n".join(out) + b"\r\n\r\n"


def _log(verdict: str, detail: str) -> None:
    print(f"{verdict} {detail}", file=sys.stderr, flush=True)


async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    except (ConnectionError, asyncio.CancelledError):
        pass
    finally:
        try:
            writer.close()
        except Exception:
            pass


async def _reply(writer: asyncio.StreamWriter, status: str) -> None:
    writer.write(f"HTTP/1.1 {status}\r\nConnection: close\r\n\r\n".encode())
    await writer.drain()
    writer.close()


async def handle(
    reader: asyncio.StreamReader, writer: asyncio.StreamWriter, patterns: list[str]
) -> None:
    try:
        head = await asyncio.wait_for(
            reader.readuntil(b"\r\n\r\n"), timeout=HEADER_TIMEOUT_S
        )
    except (asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
        writer.close()
        return
    if len(head) > MAX_HEADER_BYTES:
        await _reply(writer, "431 Request Header Fields Too Large")
        return

    request_line = head.split(b"\r\n", 1)[0].decode("latin-1")
    target = parse_connect(request_line)
    forward: bytes | None = None
    if target is None:
        # Plain HTTP is only for explicit non-443 rules (a local Ollama), never for
        # the TLS hosts: those must stay encrypted end to end through CONNECT.
        plain = parse_http_forward(head)
        if plain is None or plain[1] == ALLOWED_PORT:
            _log("DENY", f"non-CONNECT request: {request_line[:80]!r}")
            await _reply(writer, "405 Method Not Allowed")
            return
        host, port, forward = plain
    else:
        host, port = target

    if not host_allowed(host, patterns, port):
        _log("DENY", f"{host}:{port}")
        await _reply(writer, "403 Forbidden")
        return

    try:
        up_reader, up_writer = await asyncio.wait_for(
            asyncio.open_connection(host, port), timeout=CONNECT_TIMEOUT_S
        )
    except (OSError, asyncio.TimeoutError) as exc:
        _log("FAIL", f"{host}:{port} {exc}")
        await _reply(writer, "502 Bad Gateway")
        return

    _log("ALLOW", f"{host}:{port}" + (" http" if forward is not None else ""))
    if forward is None:
        writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
        await writer.drain()
    else:
        up_writer.write(forward)
        await up_writer.drain()
    await asyncio.gather(_pipe(reader, up_writer), _pipe(up_reader, writer))


async def serve(port: int, patterns: list[str]) -> None:
    server = await asyncio.start_server(
        lambda r, w: handle(r, w, patterns), "0.0.0.0", port, limit=MAX_HEADER_BYTES
    )
    _log("LISTENING", f"port={port} allow={','.join(patterns)}")
    async with server:
        await server.serve_forever()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=3128)
    parser.add_argument("--allow", action="append", default=[], metavar="HOST")
    args = parser.parse_args()
    asyncio.run(serve(args.port, args.allow))


if __name__ == "__main__":
    main()
