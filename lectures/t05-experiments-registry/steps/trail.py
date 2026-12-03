"""Lab step 5: who approved and from which role — CloudTrail Event history, the last 90 days.

    python -m steps.trail

Looks up UpdateModelPackage and CreateModelPackage events (management events, free in Event
history) and prints time, event, role session, status asked for, error. Events appear in Event
history from under a minute to a few minutes after the call, not always in call order.
"""
import json

from steps.common import EVIDENCE, boto_session, terraform_outputs


def rows(events, group):
    out = []
    for e in events:
        detail = json.loads(e["CloudTrailEvent"])
        params = detail.get("requestParameters") or {}
        target = params.get("modelPackageArn") or params.get("modelPackageGroupName") or ""
        if group not in target and group not in (detail.get("errorMessage") or ""):
            continue  # a refused call has no requestParameters: its group is only in the error message
        identity = detail.get("userIdentity", {})
        out.append({"time": e["EventTime"].isoformat() if hasattr(e["EventTime"], "isoformat") else str(e["EventTime"]),
                    "event": e["EventName"],
                    "who": identity.get("arn", "").split(":")[-1],
                    "status": params.get("modelApprovalStatus"),
                    "error": detail.get("errorCode")})
    return out


def main():
    out, ct = terraform_outputs(), boto_session().client("cloudtrail")
    events = []
    for name in ("CreateModelPackage", "UpdateModelPackage"):
        pages = ct.get_paginator("lookup_events").paginate(
            LookupAttributes=[{"AttributeKey": "EventName", "AttributeValue": name}])
        events += [e for page in pages for e in page["Events"]]
    found = sorted(rows(events, out["model_package_group"]["name"]), key=lambda r: r["time"])
    EVIDENCE.mkdir(exist_ok=True)
    (EVIDENCE / "cloudtrail-registry.json").write_text(json.dumps(found, indent=2), encoding="utf-8")
    if not found:
        print("no events yet: CloudTrail Event history shows a call several minutes later; run make trail again")
    for r in found:
        print(f"{r['time']}  {r['event']:<20} {r['who']:<45} {r['status'] or '':<16} {r['error'] or ''}")


if __name__ == "__main__":
    main()
