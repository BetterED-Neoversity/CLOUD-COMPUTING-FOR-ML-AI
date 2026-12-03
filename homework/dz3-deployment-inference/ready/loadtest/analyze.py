"""Summary of a load test: p50 / p95 per step, the first throttling and whose it is (homework 3, step 5).

    python loadtest/analyze.py evidence/loadtest.csv evidence/loadtest_url.csv --png evidence/p50_p95.png

Per step: requests, requests per second, p50 and p95 of the successful calls, how many calls ended
with which outcome. The first step with ThrottlingException is the endpoint's limit (MaxConcurrency);
a Lambda429 in the control run is the limit of Lambda, before the request reached the endpoint.
"""
import argparse
import csv
import datetime as dt
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

THROTTLING = {"ThrottlingException": "endpoint (SageMaker)", "Lambda429": "Lambda (front)"}


def read(paths):
    rows = []
    for path in paths:
        with open(path, encoding="utf-8") as f:
            rows += list(csv.DictReader(f))
    for r in rows:
        r["step"], r["latency_ms"], r["cold"] = int(r["step"]), float(r["latency_ms"]), r["cold"] == "1"
    return rows


def percentiles(values):
    v = np.asarray(values, dtype=float)
    return {"p50": round(float(np.percentile(v, 50)), 1), "p95": round(float(np.percentile(v, 95)), 1)} if len(v) else {}


def bootstrap_ci(values, q, n=2000, seed=42):
    """95% interval of a percentile: resample calls, take the percentile of each resample."""
    v = np.asarray(values, dtype=float)
    if len(v) < 2:
        return None
    rng = np.random.default_rng(seed)
    stats = np.percentile(v[rng.integers(0, len(v), size=(n, len(v)))], q, axis=1)
    return [round(float(np.quantile(stats, 0.025)), 1), round(float(np.quantile(stats, 0.975)), 1)]


def summarize(rows):
    by = defaultdict(list)
    for r in rows:
        by[(r["mode"], r["step"])].append(r)
    steps, first_throttle = [], {}
    for (mode, step), part in sorted(by.items()):
        ok = [r for r in part if r["outcome"] == "ok"]
        warm = [r["latency_ms"] for r in ok if not r["cold"]]
        cold = [r["latency_ms"] for r in ok if r["cold"]]
        # duration of the step: from the first start to the end of the last call
        starts = [dt.datetime.fromisoformat(r["started"]).timestamp() for r in part]
        seconds = max(max(s + r["latency_ms"] / 1000 for s, r in zip(starts, part)) - min(starts), 1e-9)
        entry = {"mode": mode, "step": step, "requests": len(part), "rps": round(len(part) / seconds, 2),
                 "outcomes": dict(Counter(r["outcome"] for r in part)), "all": percentiles([r["latency_ms"] for r in ok]),
                 "warm": percentiles(warm), "cold": percentiles(cold), "cold_calls": len(cold),
                 "warm_p50_ci": bootstrap_ci(warm, 50), "warm_p95_ci": bootstrap_ci(warm, 95)}
        steps.append(entry)
        for code, owner in THROTTLING.items():
            if entry["outcomes"].get(code) and mode not in first_throttle:
                first_throttle[mode] = {"step": step, "outcome": code, "whose": owner, "count": entry["outcomes"][code]}
    return {"steps": steps, "first_throttling": first_throttle}


def plot(summary, png):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(7, 4))
    for mode in sorted({s["mode"] for s in summary["steps"]}):
        part = [s for s in summary["steps"] if s["mode"] == mode and s["warm"]]
        x = [s["step"] for s in part]
        ax.plot(x, [s["warm"]["p50"] for s in part], marker="o", label=f"{mode}: p50 (warm)")
        ax.plot(x, [s["warm"]["p95"] for s in part], marker="s", label=f"{mode}: p95 (warm)")
    for mode, t in summary["first_throttling"].items():
        ax.axvline(t["step"], linestyle="--", color="grey")
        ax.annotate(f"{t['outcome']} ({mode})", (t["step"], ax.get_ylim()[1] * 0.9), rotation=90, fontsize=8, ha="right")
    ax.set_xlabel("concurrent requests")
    ax.set_ylabel("latency, ms (client side)")
    ax.legend(fontsize=8)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(png, dpi=150)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("csv", nargs="+")
    p.add_argument("--png", default="evidence/p50_p95.png")
    p.add_argument("--out", default="evidence/loadtest_summary.json")
    a = p.parse_args(argv)
    summary = summarize(read(a.csv))
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    plot(summary, a.png)
    for s in summary["steps"]:
        print(f"{s['mode']:12s} step {s['step']:2d}: {s['requests']:4d} req, {s['rps']:6.2f} rps, warm {s['warm']}, "
              f"cold {s['cold']} ({s['cold_calls']}), {s['outcomes']}")
    print("first throttling:", json.dumps(summary["first_throttling"]))


if __name__ == "__main__":
    main()
