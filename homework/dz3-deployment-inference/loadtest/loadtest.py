"""Load test of the serverless endpoint in steps of concurrency (homework 3, step 5). Provided as is.

    python loadtest/loadtest.py --endpoint tlc-eta --steps 1,2,4,6,8,10,12 --seconds 30
    python loadtest/loadtest.py --url <function URL> --steps 1,2,3,4 --seconds 30 --out evidence/loadtest_url.csv

Main run: straight into InvokeEndpoint, because the Lambda concurrency of a new account is lowered
and a 429 of Lambda would hide where the endpoint itself starts to throttle. Control run: through
the Function URL (SigV4), end to end, to see the latency the client sees.

At each step N threads send requests back to back for --seconds; every request is one CSV row:
step, worker, started (UTC), latency_ms, outcome (ok, ThrottlingException, ModelError, Lambda429, …),
cold. A call is marked cold when it is the first call of a worker at a step that needs more
concurrent containers than any step before. The service, not the client, decides which request
waits for a new container: in the course run the marked calls took 580 ms (p50), while the ten
calls that waited 5.5-6.7 s for a container were unmarked. Read container starts from ModelSetupTime.
The replay stays on during the run: a replay request may land in the measurements, which is fine.
Throttled requests are not retried here: the point is to see them. A client in production retries
with exponential backoff and jitter.
"""
import argparse
import csv
import datetime as dt
import json
import random
import threading
import time
from pathlib import Path

FIELDS = ["mode", "step", "worker", "started", "latency_ms", "outcome", "cold"]


def payload(trips):
    return {"instances": [random.choice(trips)]}


def endpoint_caller(runtime, endpoint):
    def call(body):
        try:
            response = runtime.invoke_endpoint(EndpointName=endpoint, ContentType="application/json",
                                               Accept="application/json", Body=json.dumps(body).encode())
            response["Body"].read()
            return "ok"
        except Exception as exc:  # botocore ClientError carries the code of the service
            return getattr(exc, "response", {}).get("Error", {}).get("Code", type(exc).__name__)
    return call


def url_caller(url, session=None):
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tlc-prep" / "src"))
    from tlc_prep.replay import signed_post  # SigV4 for a Function URL, the same code as the replay loader

    def call(body):
        status = signed_post(url, {**body, "source": "loadtest"}, session=session)
        # 429: Lambda itself refused (concurrency); 502: the front got an error from the endpoint
        return {200: "ok", 429: "Lambda429", 403: "Forbidden403", 502: "Endpoint502"}.get(status, f"HTTP{status}")
    return call


def run_step(call, trips, step, seconds, cold_workers, mode, clock=time.perf_counter, now=None):
    now = now or (lambda: dt.datetime.now(dt.timezone.utc))
    rows, lock = [], threading.Lock()
    stop_at = clock() + seconds

    def worker(w):
        first = True
        while clock() < stop_at:
            started = now()
            t0 = clock()
            outcome = call(payload(trips))
            ms = (clock() - t0) * 1000
            with lock:
                rows.append({"mode": mode, "step": step, "worker": w, "started": started.isoformat(timespec="milliseconds"),
                             "latency_ms": round(ms, 1), "outcome": outcome, "cold": int(first and w in cold_workers)})
            first = False

    threads = [threading.Thread(target=worker, args=(w,)) for w in range(step)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return rows


def run(call, trips, steps, seconds, mode, pause=5.0):
    rows, peak = [], 0
    for step in steps:
        # workers above the previous peak may need new containers: their first call is marked cold
        cold_workers = set(range(peak, step))
        rows += run_step(call, trips, step, seconds, cold_workers, mode)
        peak = max(peak, step)
        done = [r for r in rows if r["step"] == step]
        bad = sum(r["outcome"] != "ok" for r in done)
        print(f"step {step:2d}: {len(done):4d} requests, {bad:3d} not ok", flush=True)
        time.sleep(pause)
    return rows


def load_trips(path):
    import gzip

    with gzip.open(path, "rt", encoding="utf-8") as f:
        trips = [json.loads(line) for line in f]
    for t in trips:  # only the features go to the endpoint
        t.pop("trip_id", None)
        t.pop("pickup_datetime", None)
    return trips


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    target = p.add_mutually_exclusive_group(required=True)
    target.add_argument("--endpoint", help="serverless endpoint name: the main run")
    target.add_argument("--url", help="Function URL of the front: the control run")
    p.add_argument("--steps", default="1,2,4,6,8,10,12")
    p.add_argument("--seconds", type=float, default=30)
    p.add_argument("--trips", default="data/replay/days/2024-12-24.jsonl.gz")
    p.add_argument("--out", default="evidence/loadtest.csv")
    a = p.parse_args(argv)
    steps = [int(s) for s in a.steps.split(",")]
    trips = load_trips(a.trips)
    if a.endpoint:
        import boto3
        from botocore.config import Config

        # no retries in the client: a throttled request must show up as ThrottlingException
        runtime = boto3.client("sagemaker-runtime", config=Config(retries={"max_attempts": 1, "mode": "standard"},
                                                                 max_pool_connections=max(steps) + 2))
        call, mode = endpoint_caller(runtime, a.endpoint), "endpoint"
    else:
        call, mode = url_caller(a.url), "function_url"
    rows = run(call, trips, steps, a.seconds, mode)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} rows in {out}")


if __name__ == "__main__":
    main()
