"""Two calls of the Function URL: unsigned (expect 403) and signed with SigV4 (expect 200). Homework 3, step 2.

    python3 scripts/url_call.py --url <function URL> --unsigned evidence/unsigned_403.txt --signed evidence/signed_200.txt

The same trip in both requests. A file holds the status line, the response headers that matter
and the body, so the reviewer sees what the service answered, not a screenshot of it.
"""
import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tlc-prep" / "src"))

SAMPLE = {"instances": [{"trip_id": "2024-12-24T08:05:00|74|75|0", "pu_location_id": 74, "do_location_id": 75,
                         "pickup_hour": 8, "day_of_week": 2, "is_weekend": False, "is_rush_hour": True,
                         "is_airport_trip": False, "pair_median_distance": 1.39, "pair_trips": 4028,
                         "pair_hour_median_speed": 9.8,
                         "pair_hour_trips": 41, "pu_borough": "Manhattan", "do_borough": "Manhattan"}],
          "source": "client"}


def send(url, body, headers):
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=70) as r:
            return r.status, dict(r.headers.items()), r.read().decode()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers.items()), exc.read().decode(errors="replace")


def signed_headers(url, body, session=None):
    import boto3
    from botocore.auth import SigV4Auth
    from botocore.awsrequest import AWSRequest

    session = session or boto3.Session()
    request = AWSRequest(method="POST", url=url, data=body, headers={"Content-Type": "application/json"})
    SigV4Auth(session.get_credentials().get_frozen_credentials(), "lambda", session.region_name).add_auth(request)
    return dict(request.headers.items())


def record(path, label, status, headers, body):
    keep = {k: v for k, v in headers.items() if k.lower() in {"content-type", "x-amzn-requestid", "x-amzn-errortype"}}
    text = f"# {label}\nHTTP {status}\n" + "".join(f"{k}: {v}\n" for k, v in keep.items()) + f"\n{body}\n"
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(text, encoding="utf-8")
    print(text)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--url", required=True)
    p.add_argument("--unsigned", default="evidence/unsigned_403.txt")
    p.add_argument("--signed", default="evidence/signed_200.txt")
    a = p.parse_args(argv)
    body = json.dumps(SAMPLE).encode()
    record(a.unsigned, "unsigned request", *send(a.url, body, {"Content-Type": "application/json"}))
    record(a.signed, "signed request (SigV4, service lambda)", *send(a.url, body, signed_headers(a.url, body)))


if __name__ == "__main__":
    main()
