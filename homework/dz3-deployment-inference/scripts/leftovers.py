"""What of Topic 6 is still in the account, and what of it costs money while idle (homework 3, step 8).

    python3 scripts/leftovers.py --prefix tlc > evidence/leftovers.txt

Real-time endpoints are billed every hour they exist, with or without calls: there must be none.
The serverless endpoint, the Lambda functions, the alarms and the replay schedule stay until the
end of homework 4: idle they cost nothing or cents.
"""
import os
import argparse


def listing(sm, lam, scheduler, cw, prefix):
    rows = []
    for e in sm.list_endpoints(NameContains=f"{prefix}-eta", MaxResults=100)["Endpoints"]:
        config = sm.describe_endpoint_config(EndpointConfigName=sm.describe_endpoint(EndpointName=e["EndpointName"])["EndpointConfigName"])
        serverless = all("ServerlessConfig" in v for v in config["ProductionVariants"])
        rows.append(("endpoint", e["EndpointName"], e["EndpointStatus"],
                     "no (serverless: billed per call)" if serverless else "YES: instances are billed every hour"))
    for c in sm.list_endpoint_configs(NameContains=f"{prefix}-eta", MaxResults=100)["EndpointConfigs"]:
        rows.append(("endpoint config", c["EndpointConfigName"], "", "no"))
    for m in sm.list_models(NameContains=f"{prefix}-eta", MaxResults=100)["Models"]:
        rows.append(("model", m["ModelName"], "", "no"))
    for page in lam.get_paginator("list_functions").paginate():
        for f in page["Functions"]:
            if f["FunctionName"].startswith(f"{prefix}-eta-"):
                rows.append(("lambda", f["FunctionName"], "", "no (per request)"))
    for start in (f"{prefix}-eta", f"{prefix}-ttl-"):
        for page in scheduler.get_paginator("list_schedules").paginate(NamePrefix=start):
            for s in page["Schedules"]:
                rows.append(("schedule", s["Name"], s["State"], "no (14 million invocations a month free)"))
    for a in cw.describe_alarms(AlarmNamePrefix=f"{prefix}-serve-")["MetricAlarms"]:
        rows.append(("alarm", a["AlarmName"], a["StateValue"], "$0.10 a month above the 10 free alarm metrics"))
    return rows


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--prefix", default=os.environ.get("TLC_NAME_PREFIX", "tlc"))
    a = p.parse_args(argv)
    import boto3

    rows = listing(boto3.client("sagemaker"), boto3.client("lambda"), boto3.client("scheduler"),
                   boto3.client("cloudwatch"), a.prefix)
    width = max((len(r[1]) for r in rows), default=10)
    for kind, name, state, idle in rows:
        print(f"{kind:16s} {name:{width}s} {state:10s} billed while idle: {idle}")
    hot = [r for r in rows if r[3].startswith("YES")]
    print(f"\n{len(rows)} resources; billed while idle: {len(hot)}" + (" -> delete them now: they are billed every hour" if hot else ""))


if __name__ == "__main__":
    main()
