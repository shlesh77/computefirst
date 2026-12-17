"""Cache invalidation, CLI, MCP handshake, network isolation and the tool-definition budget."""

from __future__ import annotations

import asyncio
import json
import os
import socket
import subprocess
import sys

import pytest
from helpers import call

from computefirst import cache
from computefirst.registry import cache_admin, run_request


@pytest.fixture
def cache_on(monkeypatch):
    monkeypatch.setenv("COMPUTEFIRST_CACHE", "1")


def test_cache_is_off_by_default(sample_csv):
    assert call("data.profile", {"path": str(sample_csv)})["cache"] == "off"


def test_cache_hit_then_invalidation_on_content_change(cache_on, sample_csv):
    first = call("data.profile", {"path": str(sample_csv)})
    assert first["cache"] == "miss"
    second = call("data.profile", {"path": str(sample_csv)})
    assert second["cache"] == "hit"
    assert second["result"] == first["result"]
    sample_csv.write_text(sample_csv.read_text(encoding="utf-8") + "9,z,1,1\n", encoding="utf-8")
    third = call("data.profile", {"path": str(sample_csv)})
    assert third["cache"] == "miss"
    assert third["result"]["rows"] == first["result"]["rows"] + 1


def test_cache_key_includes_mode_and_parameters(cache_on, sample_csv):
    call("data.profile", {"path": str(sample_csv)}, mode="minimal")
    assert call("data.profile", {"path": str(sample_csv)}, mode="balanced")["cache"] == "miss"
    assert call("data.aggregate", {"path": str(sample_csv), "metrics": [{"fn": "count"}]})["cache"] == "miss"
    assert (
        call("data.aggregate", {"path": str(sample_csv), "metrics": [{"fn": "count"}], "limit": 5})["cache"]
        == "miss"
    )


def test_cache_clear_and_status(cache_on, sample_csv):
    call("data.profile", {"path": str(sample_csv)})
    assert cache_admin("status")["result"]["entries"] >= 1
    assert cache_admin("clear")["result"]["removed"] >= 1
    assert call("data.profile", {"path": str(sample_csv)})["cache"] == "miss"


def test_cache_expiry(cache_on, sample_csv, monkeypatch):
    from computefirst import config

    call("data.profile", {"path": str(sample_csv)})
    monkeypatch.setattr(config, "CACHE_TTL_S", -1)
    assert cache.get("nonexistent") is None
    assert call("data.profile", {"path": str(sample_csv)})["cache"] == "miss"


def test_cli_run_returns_compact_json(sample_csv, isolated_env):
    cmd = [
        sys.executable,
        "-m",
        "computefirst",
        "run",
        "data.profile",
        "--args",
        json.dumps({"path": str(sample_csv)}),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, env=os.environ.copy(), timeout=120)
    assert proc.returncode == 0, proc.stderr
    env = json.loads(proc.stdout)
    assert env["status"] in ("SUCCESS", "SUCCESS_WITH_WARNINGS")
    assert "\n" not in proc.stdout.strip()


def test_cli_rejects_bad_json_args():
    proc = subprocess.run(
        [sys.executable, "-m", "computefirst", "run", "data.profile", "--args", "{bad"],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert proc.returncode == 1
    assert json.loads(proc.stdout)["status"] == "VALIDATION_FAILED"


def test_help_lists_operations_and_describes_one():
    listing = run_request("help", {}, "minimal")
    assert "stats.ols" in listing["result"]["ops"]
    one = run_request("help", {"name": "stats.ols"}, "minimal")
    assert "x" in one["result"]["params"]


def test_batch_runs_several_calls(sample_csv):
    env = run_request(
        "batch",
        {
            "calls": [
                {"op": "file.inspect", "args": {"path": str(sample_csv)}},
                {"op": "math.eval", "args": {"expression": "1/2"}},
            ]
        },
        "minimal",
    )
    assert [r["op"] for r in env["result"]["results"]] == ["file.inspect", "math.eval"]
    assert env["status"] == "SUCCESS"


def test_core_makes_no_network_calls(sample_csv, root, monkeypatch):
    """Block sockets for the whole run; every supported operation must still complete."""

    class Blocked:
        def __init__(self, *a, **k):
            raise RuntimeError("network access attempted")

    monkeypatch.setattr(socket, "socket", Blocked)
    from helpers import make_pdf

    pdf = root / "n.pdf"
    pdf.write_bytes(make_pdf(["offline"]))
    results = [
        call("data.profile", {"path": str(sample_csv)}),
        call("stats.describe", {"path": str(sample_csv), "column": "score"}),
        call("doc.extract", {"path": str(pdf)}),
        call("math.solve", {"equation": "x^2 = 9"}),
    ]
    assert all(r["status"] in ("SUCCESS", "SUCCESS_WITH_WARNINGS") for r in results), results


def test_mcp_handshake_exposes_three_tools_within_budget(sample_csv, isolated_env):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def roundtrip():
        params = StdioServerParameters(
            command=sys.executable, args=["-m", "computefirst", "serve"], env=dict(os.environ)
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                result = await session.call_tool("inspect", {"path": str(sample_csv)})
                return tools.tools, result

    tools, result = asyncio.run(roundtrip())
    assert sorted(t.name for t in tools) == ["fetch", "inspect", "run"]
    budget_chars = sum(len(t.name) + len(t.description or "") + len(json.dumps(t.inputSchema)) for t in tools)
    assert budget_chars / 4 <= 1000, f"tool definitions estimated at {budget_chars / 4:.0f} tokens"
    payload = json.loads(result.content[0].text)
    assert payload["status"] == "SUCCESS"
    assert payload["result"]["kind"] == "csv"
