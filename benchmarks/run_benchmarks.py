"""Local benchmark: ComputeFirst vs a naive baseline on the same synthetic tasks.

What is measured here (locally, reproducibly):
  - wall time and peak RSS of each run, each in its own subprocess;
  - size of the response a model would receive (characters), and an ESTIMATE of tokens (chars / 4).

What is NOT measured here: real Claude token usage. That needs a host run and explicit approval.
Token numbers in the output are labelled as estimates.
"""

from __future__ import annotations

import json
import os
import random
import resource
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPEATS = 5
HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"


def make_fixtures(work: Path) -> dict[str, Path]:
    rng = random.Random(7)
    csv = work / "big.csv"
    with csv.open("w", encoding="utf-8") as fh:
        fh.write("id,cat,x1,x2,y\n")
        for i in range(100_000):
            x1, x2 = rng.random(), rng.random()
            fh.write(f"{i},c{i % 12},{x1:.6f},{x2:.6f},{1 + 2 * x1 - x2 + rng.gauss(0, 0.1):.6f}\n")
    ols = work / "ols.csv"
    with ols.open("w", encoding="utf-8") as fh:
        fh.write("x1,x2,y\n")
        for _ in range(5_000):
            x1, x2 = rng.random(), rng.random()
            fh.write(f"{x1:.6f},{x2:.6f},{1 + 2 * x1 - x2 + rng.gauss(0, 0.1):.6f}\n")
    return {"big": csv, "ols": ols}


def run_cf(args: list[str], env: dict[str, str]) -> dict:
    cmd = [sys.executable, "-m", "computefirst", *args]
    return _timed(cmd, env)


def run_baseline(script: str, arg: str, env: dict[str, str]) -> dict:
    return _timed([sys.executable, "-c", script, arg], env)


def _timed(cmd: list[str], env: dict[str, str]) -> dict:
    t0 = time.perf_counter()
    proc = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=600)
    wall = time.perf_counter() - t0
    rss_mb = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / (1024 * 1024)  # cumulative max, see note
    return {"returncode": proc.returncode, "wall_s": wall, "stdout_chars": len(proc.stdout), "stderr": proc.stderr[-300:], "rss_mb_cumulative": rss_mb}


# Baseline: what an ordinary script run from Claude's Bash tool would do (stdlib only).
BASELINE_GROUP = """
import csv, sys, statistics, collections
sums = collections.defaultdict(float); n = collections.Counter()
with open(sys.argv[1], newline='') as fh:
    for row in csv.DictReader(fh):
        sums[row['cat']] += float(row['x1']); n[row['cat']] += 1
out = [f"{k},{sums[k]:.4f},{n[k]}" for k in sorted(sums)]
print("\\n".join(out))
"""

BASELINE_OLS = """
import csv, sys
import numpy as np
rows = list(csv.DictReader(open(sys.argv[1])))
X = np.array([[1.0, float(r['x1']), float(r['x2'])] for r in rows]); y = np.array([float(r['y']) for r in rows])
b = np.linalg.lstsq(X, y, rcond=None)[0]
print(b.tolist())
"""


def summarise(samples: list[dict]) -> dict:
    walls = [s["wall_s"] for s in samples]
    chars = samples[0]["stdout_chars"]
    return {
        "wall_s_median": round(statistics.median(walls), 3),
        "wall_s_range": [round(min(walls), 3), round(max(walls), 3)],
        "response_chars": chars,
        "response_tokens_estimate_chars_div_4": round(chars / 4),
        "ok": all(s["returncode"] == 0 for s in samples),
    }


def main() -> None:
    RESULTS.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="cf-bench-") as tmp:
        work = Path(tmp)
        files = make_fixtures(work)
        env = {**os.environ, "COMPUTEFIRST_ROOTS": str(work), "COMPUTEFIRST_HOME": str(work / "home")}
        tasks = {
            "groupby_100k_rows": (
                ["run", "data.aggregate", "--args", json.dumps({"path": str(files["big"]), "group_by": ["cat"], "metrics": [{"fn": "sum", "column": "x1"}, {"fn": "count"}], "limit": 100}), "--mode", "balanced"],
                ("script", BASELINE_GROUP, str(files["big"])),
            ),
            "ols_5k_rows": (
                ["run", "stats.ols", "--args", json.dumps({"path": str(files["ols"]), "y": "y", "x": ["x1", "x2"]})],
                ("script", BASELINE_OLS, str(files["ols"])),
            ),
            "symbolic_solve": (
                ["run", "math.solve", "--args", json.dumps({"equation": "x^3 - 6*x^2 + 11*x - 6 = 0"})],
                None,
            ),
        }
        report: dict = {"repeats": REPEATS, "note": "token figures are estimates (chars/4); no host usage measured", "tasks": {}}
        for name, (cf_args, baseline) in tasks.items():
            cf_samples = [run_cf(cf_args, env) for _ in range(REPEATS)]
            entry = {"computefirst": summarise(cf_samples)}
            if baseline is not None:
                _, script, arg = baseline
                base_samples = [run_baseline(script, arg, env) for _ in range(REPEATS)]
                entry["baseline_script"] = summarise(base_samples)
            report["tasks"][name] = entry
        overhead = run_cf(["help"], env)
        report["help_listing_chars"] = overhead["stdout_chars"]
    out = RESULTS / "latest.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
