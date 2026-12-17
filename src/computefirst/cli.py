"""Command-line interface. Prints one compact JSON envelope per call."""

from __future__ import annotations

import argparse
import json
import sys

from . import __version__, config
from .registry import cache_admin, doctor, dumps, fetch_artifact, run_request

OK_EXIT = {"SUCCESS", "SUCCESS_WITH_WARNINGS", "PARTIAL"}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="computefirst", description="Local computation for Claude Code.")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    inspect = sub.add_parser("inspect", help="identify a file by content")
    inspect.add_argument("path")
    run = sub.add_parser("run", help="run an operation (use op 'help' to list them)")
    run.add_argument("op")
    run.add_argument("--args", default="{}", help="JSON object of arguments")
    run.add_argument("--mode", default="minimal", choices=config.MODES)
    fetch = sub.add_parser("fetch", help="read a line range of an artifact")
    fetch.add_argument("artifact_id")
    fetch.add_argument("--range", default="1:200")
    helper = sub.add_parser("help", help="list operations or describe one")
    helper.add_argument("op", nargs="?")
    cache = sub.add_parser("cache", help="cache status or clear")
    cache.add_argument("action", choices=["status", "clear"])
    sub.add_parser("doctor", help="environment and configuration report")
    sub.add_parser("serve", help="run the MCP server on stdio")
    return parser


def main(argv: list[str] | None = None) -> int:
    ns = build_parser().parse_args(argv)
    if ns.cmd == "serve":
        from .mcp_server import serve

        serve()
        return 0
    if ns.cmd == "inspect":
        env = run_request("file.inspect", {"path": ns.path}, "minimal")
    elif ns.cmd == "run":
        try:
            args = json.loads(ns.args)
        except json.JSONDecodeError:
            print(dumps({"status": "VALIDATION_FAILED", "result": {"message": "--args is not valid JSON"}}))
            return 1
        env = run_request(ns.op, args, ns.mode)
    elif ns.cmd == "fetch":
        env = fetch_artifact(ns.artifact_id, ns.range)
    elif ns.cmd == "help":
        env = run_request("help", {"name": ns.op} if ns.op else {}, "minimal")
    elif ns.cmd == "cache":
        env = cache_admin(ns.action)
    else:
        env = doctor()
    print(dumps(env))
    return 0 if env["status"] in OK_EXIT else 1


def console() -> None:
    sys.exit(main())
