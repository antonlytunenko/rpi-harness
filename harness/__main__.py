"""CLI: ``python -m harness run`` processes exactly one issue or PR and exits."""
from __future__ import annotations

import argparse
import logging
import pathlib
import sys

from harness.run import run_item

HARNESS_ROOT = str(pathlib.Path(__file__).resolve().parent.parent)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="harness")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="process a single issue or PR and exit")
    run.add_argument("--repo", required=True, help="GitHub repository URL")
    run.add_argument("--kind", required=True, choices=["issue", "pr"])
    run.add_argument("--number", required=True, type=int, help="issue or PR number")
    run.add_argument(
        "--work-dir",
        required=True,
        help="Directory under which the temporary workspace is created",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    args = build_parser().parse_args(argv)
    pathlib.Path(args.work_dir).mkdir(parents=True, exist_ok=True)
    return run_item(args.repo, args.kind, args.number, args.work_dir, HARNESS_ROOT)


if __name__ == "__main__":
    sys.exit(main())
