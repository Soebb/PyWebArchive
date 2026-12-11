"""Command-line interface for PyWebArchive."""

from __future__ import annotations

import argparse
import asyncio
import sys

from ._bridge import PyWebArchiveError, archive_url, setup_runtime


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pywebarchive",
        description="Save a web page as a self-contained HTML archive.",
    )
    subparsers = parser.add_subparsers(dest="command")

    setup_parser = subparsers.add_parser(
        "setup", help="install Node.js dependencies and Chromium"
    )
    setup_parser.set_defaults(action="setup")

    capture_parser = subparsers.add_parser(
        "capture", help="capture a URL and save it as HTML"
    )
    capture_parser.add_argument("url", help="absolute HTTP or HTTPS URL")
    capture_parser.add_argument(
        "-o", "--output", default="archive.html", help="output HTML path"
    )
    capture_parser.add_argument(
        "--timeout", type=int, default=60_000, help="navigation timeout in ms"
    )
    capture_parser.add_argument(
        "--wait-until",
        choices=("commit", "domcontentloaded", "load", "networkidle"),
        default="networkidle",
        help="navigation state to wait for",
    )
    capture_parser.add_argument(
        "--wait-after-load",
        type=int,
        default=2_000,
        help="additional delay after navigation in ms",
    )
    capture_parser.set_defaults(action="capture")

    return parser


async def _run_capture(args: argparse.Namespace) -> int:
    path = await archive_url(
        args.url,
        args.output,
        timeout=args.timeout,
        wait_until=args.wait_until,
        wait_after_load=args.wait_after_load,
    )
    print(f"Saved: {path}")
    return 0


def main() -> None:
    parser = _build_parser()
    args = parser.parse_args()

    if args.command is None:
        parser.print_help()
        raise SystemExit(0)

    try:
        if args.action == "setup":
            runtime = setup_runtime()
            print(f"Runtime ready: {runtime}")
            return
        raise SystemExit(asyncio.run(_run_capture(args)))
    except (PyWebArchiveError, OSError, ValueError) as exc:
        print(f"PyWebArchive error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
