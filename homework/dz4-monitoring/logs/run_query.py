"""Run one Logs Insights query over the last N hours and save the result as CSV (homework 4, step 7).

    python3 logs/run_query.py --query logs/errors_by_version.sql --log-group /aws/lambda/tlc-eta-front \
        --hours 72 --out evidence/logs-errors-by-version.csv
    python3 logs/run_query.py --query logs/front_cost.query --log-group /aws/lambda/tlc-eta-front \
        --hours 72 --out evidence/logs-front-cost.csv --price-gb-second 0.0000166667 --price-request 0.0000002

The language comes from the extension: .sql is SQL, .ppl is PPL, .query is the Logs Insights
query language. With the two prices the cost query gets a column usd_calculated
(GB-seconds × price + invocations × price): a calculation from the price list, not a bill.
Logs Insights bills the data it scans, so keep the time range as short as the question.
"""
import argparse
import csv
import time
from pathlib import Path

LANGUAGE = {".sql": "SQL", ".ppl": "PPL", ".query": "CWLI"}


def run(client, query, log_group, start, end, language, poll_s=1.0, timeout_s=300):
    kwargs = {"startTime": int(start), "endTime": int(end), "queryString": query, "queryLanguage": language}
    # SQL names its log groups inside the query; the other two languages take them as a parameter
    if language != "SQL":
        kwargs["logGroupNames"] = [log_group]
    query_id = client.start_query(**kwargs)["queryId"]
    waited = 0.0
    while True:
        result = client.get_query_results(queryId=query_id)
        if result["status"] in ("Complete", "Failed", "Cancelled", "Timeout"):
            break
        if waited > timeout_s:
            raise TimeoutError(f"query {query_id} still {result['status']} after {timeout_s} s")
        time.sleep(poll_s)
        waited += poll_s
    if result["status"] != "Complete":
        raise RuntimeError(f"query {query_id} ended {result['status']}")
    rows = [{f["field"]: f["value"] for f in row if not f["field"].startswith("@ptr")} for row in result["results"]]
    return rows, result.get("statistics", {})


def add_cost(rows, price_gb_second, price_request):
    for r in rows:
        if "gb_seconds_total" in r:
            usd = float(r["gb_seconds_total"]) * price_gb_second + int(float(r["invocations"])) * price_request
            r["usd_calculated"] = f"{usd:.6f}"
    return rows


def main(argv=None, client=None, now=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--query", required=True)
    p.add_argument("--log-group", required=True)
    p.add_argument("--hours", type=float, default=72)
    p.add_argument("--out", required=True)
    p.add_argument("--price-gb-second", type=float, default=0.0)
    p.add_argument("--price-request", type=float, default=0.0)
    a = p.parse_args(argv)
    path = Path(a.query)
    language = LANGUAGE[path.suffix]
    query = path.read_text(encoding="utf-8").replace("${log_group}", a.log_group)
    if client is None:
        import boto3

        client = boto3.client("logs")
    end = now if now is not None else time.time()
    rows, stats = run(client, query, a.log_group, end - a.hours * 3600, end, language)
    if a.price_gb_second or a.price_request:
        rows = add_cost(rows, a.price_gb_second, a.price_request)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    fields = sorted({k for r in rows for k in r}) or ["no_rows"]
    with open(out, "w", newline="", encoding="utf-8") as f:
        f.write(f"# query: {path.name}; scanned bytes: {stats.get('bytesScanned', 'n/a')}\n")
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    print(f"{out}: {len(rows)} rows, {stats.get('bytesScanned', 'n/a')} bytes scanned")
    return rows


if __name__ == "__main__":
    main()
