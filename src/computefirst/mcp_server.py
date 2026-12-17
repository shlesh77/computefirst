"""MCP stdio server exposing exactly three tools: inspect, run, fetch."""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from .registry import dumps, fetch_artifact, run_request

mcp = FastMCP("computefirst")


@mcp.tool()
def inspect(path: str) -> str:
    """Identify a local file by content; returns type, size, sha256 and supported ops."""
    return dumps(run_request("file.inspect", {"path": path}, "minimal"))


@mcp.tool()
def run(op: str, args: dict | None = None, mode: str = "minimal") -> str:
    """Run an operation. op='help' lists ops; op='batch' with args={'calls':[{op,args}]}. mode: minimal|balanced|full."""
    return dumps(run_request(op, args or {}, mode))


@mcp.tool()
def fetch(artifact_id: str, range: str = "1:200") -> str:
    """Read a line range of a saved artifact, e.g. range '201:400'."""
    return dumps(fetch_artifact(artifact_id, range))


def serve() -> None:
    mcp.run()
