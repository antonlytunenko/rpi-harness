"""Tiny helpers for writing the YAML frontmatter agents expect."""
from __future__ import annotations

_SPECIAL_START = set("*&!|>%@`'\"{[,#?:-")


def scalar(value: str) -> str:
    """Quote *value* only when YAML would misread it as plain text."""
    needs_quotes = (
        not value
        or value[0] in _SPECIAL_START
        or ": " in value
        or " #" in value
        or value.endswith(":")
    )
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"' if needs_quotes else value


def frontmatter(fields: list[tuple[str, object]]) -> str:
    """Render ``key: value`` pairs; lists become ``- item`` lines, dicts ``k: v`` lines."""
    lines = ["---"]
    for key, value in fields:
        if isinstance(value, dict):
            lines.append(f"{key}:")
            lines.extend(f"  {k}: {str(v).lower() if isinstance(v, bool) else scalar(str(v))}"
                         for k, v in value.items())
        elif isinstance(value, list):
            lines.append(f"{key}:")
            lines.extend(f"  - {item}" for item in value)
        else:
            lines.append(f"{key}: {scalar(str(value))}")
    lines.append("---")
    return "\n".join(lines) + "\n"
