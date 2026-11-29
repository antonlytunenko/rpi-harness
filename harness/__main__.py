"""CLI: ``run`` processes exactly one issue or PR; ``render`` writes/checks agent files."""
from __future__ import annotations

import argparse
import logging
import pathlib
import sys

from harness.backends import BACKENDS, DEFAULT_BACKEND, get_backend
from harness.image import build_image
from harness.run import run_item
from harness.workflow import WorkflowError, load_workflow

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
    run.add_argument("--agent", choices=sorted(BACKENDS), default=DEFAULT_BACKEND)

    render = sub.add_parser(
        "render", help="render the neutral workflow into a backend's file layout"
    )
    render.add_argument("--agent", choices=sorted(BACKENDS), default=DEFAULT_BACKEND)
    render.add_argument("--out", default=".", help="directory to write into (default: .)")
    render.add_argument(
        "--check",
        action="store_true",
        help="write nothing; exit 1 if files under --out differ from the rendered output",
    )

    build = sub.add_parser("build-image", help="build the sandbox image for a backend")
    build.add_argument("--agent", choices=sorted(BACKENDS), default=DEFAULT_BACKEND)
    return parser


def _render(agent: str, out: str, check: bool) -> int:
    try:
        workflow = load_workflow(pathlib.Path(HARNESS_ROOT) / "workflows")
    except WorkflowError as exc:
        print(f"invalid workflow: {exc}", file=sys.stderr)
        return 1
    files = get_backend(agent).render(workflow)
    root = pathlib.Path(out)
    drift = [
        rel for rel, content in files.items()
        if not (root / rel).is_file() or (root / rel).read_text() != content
    ]
    if check:
        for rel in drift:
            print(f"out of date: {rel}", file=sys.stderr)
        return 1 if drift else 0
    for rel, content in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
        print(f"wrote {rel}")
    return 0


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    args = build_parser().parse_args(argv)
    if args.command == "build-image":
        return build_image(get_backend(args.agent), HARNESS_ROOT)
    if args.command == "render":
        return _render(args.agent, args.out, args.check)
    pathlib.Path(args.work_dir).mkdir(parents=True, exist_ok=True)
    return run_item(
        args.repo, args.kind, args.number, args.work_dir, HARNESS_ROOT,
        backend=get_backend(args.agent),
    )


if __name__ == "__main__":
    sys.exit(main())
