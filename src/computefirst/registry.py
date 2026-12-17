"""Operation registry: validation, file confinement, caching, output limits and response envelopes."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import sys
import time
import traceback
from functools import lru_cache
from importlib import metadata
from typing import Any

from . import __version__, artifacts, cache, config
from .context import Ctx, Op
from .errors import OpError
from .ops_data import OPS as DATA_OPS
from .ops_docs import OPS as DOC_OPS
from .ops_files import OPS as FILE_OPS
from .ops_math import OPS as MATH_OPS
from .ops_stats import OPS as STATS_OPS
from .security import resolve_input, sha256_file

OPS: dict[str, Op] = {op.name: op for op in [*FILE_OPS, *DATA_OPS, *DOC_OPS, *MATH_OPS, *STATS_OPS]}
OK_STATUSES = {"SUCCESS", "SUCCESS_WITH_WARNINGS"}
RANK = {
    "SUCCESS": 0,
    "SUCCESS_WITH_WARNINGS": 1,
    "PARTIAL": 2,
    "UNSUPPORTED": 3,
    "VALIDATION_FAILED": 4,
    "ERROR": 5,
}
_TYPES: dict[str, Any] = {
    "str": str,
    "int": int,
    "float": (int, float),
    "bool": bool,
    "list": list,
    "dict": dict,
}
_MAX_STR = 10000


def dumps(obj: Any) -> str:
    """Compact JSON: no whitespace, UTF-8, unknown types as strings."""
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False, default=str)


def _canon(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def _validate(spec: dict[str, tuple[str, bool, Any]], args: dict[str, Any]) -> dict[str, Any]:
    unknown = sorted(set(args) - set(spec))
    if unknown:
        raise OpError("VALIDATION_FAILED", f"unknown argument(s): {', '.join(unknown[:10])}")
    out: dict[str, Any] = {}
    for name, (type_name, required, default) in spec.items():
        value = args.get(name)
        if value is None:
            if required:
                raise OpError("VALIDATION_FAILED", f"missing required argument '{name}'")
            out[name] = default
            continue
        wrong_bool = isinstance(value, bool) and type_name != "bool"
        if wrong_bool or not isinstance(value, _TYPES[type_name]):
            raise OpError("VALIDATION_FAILED", f"argument '{name}' must be {type_name}")
        if isinstance(value, str) and len(value) > _MAX_STR:
            raise OpError("VALIDATION_FAILED", f"argument '{name}' is too long")
        if isinstance(value, list) and len(value) > 50:
            raise OpError("VALIDATION_FAILED", f"argument '{name}' has more than 50 items")
        out[name] = value
    return out


@lru_cache(maxsize=1)
def _versions() -> dict[str, str]:
    out = {"computefirst": __version__}
    for dist in ("duckdb", "openpyxl", "pypdf", "pdfplumber", "python-docx", "sympy", "scipy", "statsmodels"):
        try:
            out[dist] = metadata.version(dist)
        except metadata.PackageNotFoundError:
            continue
    return out


def _envelope(
    op: str,
    status: str,
    result: Any,
    checks: list[str],
    warnings: list[str],
    verification: str,
    cache_state: str,
    t0: float,
    **extra: Any,
) -> dict[str, Any]:
    env: dict[str, Any] = {
        "status": status,
        "op": op,
        "verification": verification,
        "checks": checks,
        "warnings": warnings,
        "result": result,
        "cache": cache_state,
        "ms": round((time.perf_counter() - t0) * 1000),
    }
    env.update({k: v for k, v in extra.items() if v is not None})
    return env


def run_request(name: Any, args: Any, mode: str = "minimal") -> dict[str, Any]:
    """Single entry point for CLI and MCP. Never raises; errors come back as envelopes."""
    t0 = time.perf_counter()
    label = str(name)[:80]
    try:
        return _dispatch(name, args, mode, t0)
    except OpError as exc:
        return _envelope(label, exc.status, {"message": exc.message}, [], [], "unverified", "off", t0)
    except Exception as exc:  # noqa: BLE001 - keep tracebacks and file contents out of responses
        if os.environ.get("COMPUTEFIRST_DEBUG") == "1":
            traceback.print_exc(file=sys.stderr)
        message = f"internal error ({type(exc).__name__})"
        return _envelope(label, "ERROR", {"message": message}, [], [], "unverified", "off", t0)


def _dispatch(name: Any, args: Any, mode: str, t0: float) -> dict[str, Any]:
    if mode not in config.MODES:
        raise OpError("VALIDATION_FAILED", "mode must be minimal, balanced or full")
    if not isinstance(name, str):
        raise OpError("VALIDATION_FAILED", "op must be a string")
    if args is None:
        args = {}
    if not isinstance(args, dict):
        raise OpError("VALIDATION_FAILED", "args must be an object")
    if name == "help":
        return _help(args, t0)
    if name == "batch":
        return _batch(args, mode, t0)
    op = OPS.get(name)
    if op is None:
        raise OpError("UNSUPPORTED", f"unknown operation '{name}'; run op='help' to list operations")
    return _execute(op, args, mode, t0)


def _execute(op: Op, args: dict[str, Any], mode: str, t0: float) -> dict[str, Any]:
    params = _validate(op.params, args)
    ctx = Ctx(mode=mode, args=params)
    for pname in op.file_params:
        if params.get(pname) is not None:
            ctx.paths[pname] = resolve_input(params[pname])
    digests = {k: sha256_file(p) for k, p in ctx.paths.items()}
    key_args = {k: v for k, v in params.items() if k not in op.file_params}
    key_text = _canon(
        {"op": op.name, "args": key_args, "inputs": digests, "mode": mode, "versions": _versions()}
    )
    key = hashlib.sha256(key_text.encode("utf-8")).hexdigest()
    use_cache = config.cache_enabled() and op.cacheable
    if use_cache:
        hit = cache.get(key)
        if hit is not None and hit.get("op") == op.name:
            hit["cache"] = "hit"
            hit["ms"] = round((time.perf_counter() - t0) * 1000)
            return hit

    outcome = op.fn(ctx)
    if {k: sha256_file(p) for k, p in ctx.paths.items()} != digests:
        raise OpError("VALIDATION_FAILED", "input file changed during execution; retry")

    status = outcome.status or ("SUCCESS_WITH_WARNINGS" if outcome.warnings else "SUCCESS")
    artifact_id = None
    if outcome.text is not None:
        artifact_id = key[:24]
        artifacts.save(artifact_id, outcome.text, "txt")
    cache_state = "miss" if use_cache else "off"
    env = _envelope(
        op.name,
        status,
        outcome.result,
        outcome.checks,
        outcome.warnings,
        outcome.verification,
        cache_state,
        t0,
        artifact_id=artifact_id,
    )
    full_id = hashlib.sha256((key + ":full").encode("utf-8")).hexdigest()[:24]
    if mode == "full":
        artifacts.save(full_id, dumps(env), "json")
        env["full_artifact_id"] = full_id
    elif len(dumps(env)) > config.MAX_OUTPUT_CHARS:
        # Never drop data silently: the complete envelope is saved and its id returned.
        artifacts.save(full_id, dumps(env), "json")
        env["full_artifact_id"] = full_id
        env["result"] = {"truncated": True, "hint": "output limit reached; fetch full_artifact_id"}
        env["warnings"] = [*env["warnings"], "output exceeded the limit; full result saved as artifact"]
        if env["status"] == "SUCCESS":
            env["status"] = "SUCCESS_WITH_WARNINGS"
    if use_cache and env["status"] in OK_STATUSES:
        cache.put(key, env)
    return env


def _batch(args: dict[str, Any], mode: str, t0: float) -> dict[str, Any]:
    calls = args.get("calls")
    if set(args) - {"calls"} or not isinstance(calls, list) or not calls:
        raise OpError("VALIDATION_FAILED", "batch needs args.calls: a non-empty list")
    if len(calls) > config.MAX_BATCH:
        raise OpError("VALIDATION_FAILED", f"batch limit is {config.MAX_BATCH} calls")
    results = []
    for call in calls:
        if not isinstance(call, dict) or not isinstance(call.get("op"), str) or call["op"] == "batch":
            results.append(
                _envelope(
                    "invalid",
                    "VALIDATION_FAILED",
                    {"message": "each call needs an op; batch cannot nest"},
                    [],
                    [],
                    "unverified",
                    "off",
                    t0,
                )
            )
        else:
            results.append(run_request(call["op"], call.get("args", {}), mode))
    worst = max((r["status"] for r in results), key=lambda s: RANK.get(s, 5))
    return _envelope(
        "batch", worst, {"results": results}, ["see each result's verification"], [], "internal", "off", t0
    )


def _help(args: dict[str, Any], t0: float) -> dict[str, Any]:
    params = _validate({"name": ("str", False, None)}, args)
    name = params["name"]
    if name is None:
        result: dict[str, Any] = {
            "tools": ["inspect(path)", "run(op,args,mode)", "fetch(artifact_id,range)"],
            "modes": list(config.MODES),
            "ops": {n: op.summary for n, op in OPS.items()},
            "batch": "run(op='batch', args={'calls':[{'op':..,'args':{..}}]})",
        }
    else:
        op = OPS.get(name)
        if op is None:
            raise OpError("UNSUPPORTED", f"unknown operation '{name}'")
        result = {
            "op": name,
            "summary": op.summary,
            "params": {p: {"type": t, "required": r, "default": d} for p, (t, r, d) in op.params.items()},
        }
    return _envelope("help", "SUCCESS", result, [], [], "internal", "off", t0)


def fetch_artifact(artifact_id: Any, rng: Any = "1:200") -> dict[str, Any]:
    t0 = time.perf_counter()
    try:
        match = re.fullmatch(r"\s*(\d+)\s*:\s*(\d+)\s*", rng if isinstance(rng, str) else "")
        if not match:
            raise OpError("VALIDATION_FAILED", "range must look like 1:200")
        start, end = int(match[1]), int(match[2])
        if start < 1 or end < start:
            raise OpError("VALIDATION_FAILED", "range start must be >= 1 and end >= start")
        result = artifacts.read_lines(artifact_id, start, min(end, start + 2000))
        return _envelope(
            "fetch", "SUCCESS", result, ["read from local artifact store"], [], "internal", "off", t0
        )
    except OpError as exc:
        return _envelope("fetch", exc.status, {"message": exc.message}, [], [], "unverified", "off", t0)


def cache_admin(action: str) -> dict[str, Any]:
    t0 = time.perf_counter()
    if action == "clear":
        removed = cache.clear()
        return _envelope("cache", "SUCCESS", {"removed": removed}, [], [], "internal", "off", t0)
    return _envelope("cache", "SUCCESS", cache.status(), [], [], "internal", "off", t0)


def doctor() -> dict[str, Any]:
    t0 = time.perf_counter()
    optional = {}
    for module in ("scipy", "statsmodels", "numpy"):
        optional[module] = importlib.util.find_spec(module) is not None
    result = {
        "version": __version__,
        "python": sys.version.split()[0],
        "roots": [str(p) for p in config.allowed_roots()],
        "cache_enabled": config.cache_enabled(),
        "cache_dir": str(config.home_dir()),
        "stats_extra_available": optional["scipy"] and optional["statsmodels"],
        "operations": len(OPS),
        "versions": _versions(),
    }
    warnings = (
        [] if result["stats_extra_available"] else ["stats extra missing: pip install 'computefirst[stats]'"]
    )
    status = "SUCCESS_WITH_WARNINGS" if warnings else "SUCCESS"
    return _envelope("doctor", status, result, [], warnings, "internal", "off", t0)
