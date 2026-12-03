"""Read the prices the cost report needs from the public AWS price list (no account needed).

    python scripts/fetch_prices.py [--instance ml.g6.xlarge] [--out prices.json]

Bulk price list files: https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/index.json.
Writes prices.json with the date it was read and the publication date of every file.
Spot prices are not in the price list: Managed Spot Training is billed at the Spot rate of the
moment, so the report takes it from BillableTimeInSeconds and the bill of the run.
"""
import argparse
import datetime as dt
import json
import urllib.request
from pathlib import Path

BASE = "https://pricing.us-east-1.amazonaws.com"
REGION = "us-east-1"


def fetch(path):
    with urllib.request.urlopen(BASE + path, timeout=120) as response:
        return json.load(response)


def on_demand(offer, match):
    """{usagetype: (USD per unit, unit, description)} of the products whose attributes pass match()."""
    found = {}
    for sku, product in offer["products"].items():
        attributes = product.get("attributes", {})
        if not match(attributes):
            continue
        for term in offer["terms"]["OnDemand"].get(sku, {}).values():
            for dimension in term["priceDimensions"].values():
                found[attributes["usagetype"]] = (float(dimension["pricePerUnit"]["USD"]), dimension["unit"],
                                                  dimension["description"])
    return found


def savings_plan_rates(plan, usage_type):
    """{"1yr No Upfront": rate, …} of an ML Savings Plan for one usage type."""
    products = {p["sku"]: p["attributes"] for p in plan["products"]}
    rates = {}
    for term in plan["terms"]["savingsPlan"]:
        a = products[term["sku"]]
        for rate in term["rates"]:
            if rate["discountedUsageType"] == usage_type:
                rates[f"{a['purchaseTerm']} {a['purchaseOption']}"] = float(rate["discountedRate"]["price"])
    return rates


def collect(instance, sagemaker, plan, bedrock, cloudtrail, athena):
    host = f"USE1-Host:{instance}"
    sm = on_demand(sagemaker, lambda a: a.get("usagetype") in (host, f"USE1-Train:{instance}"))
    guard = on_demand(bedrock, lambda a: "Guardrail" in a.get("usagetype", ""))
    trail = on_demand(cloudtrail, lambda a: a.get("usagetype") in ("USE1-DataEventsRecorded", "USE1-PaidEventsRecorded"))
    scan = on_demand(athena, lambda a: a.get("usagetype") == "USE1-DataScannedInTB")
    return {
        "read_on": dt.date.today().isoformat(),
        "region": REGION,
        "published": {name: offer["publicationDate"] for name, offer in
                      [("AmazonSageMaker", sagemaker), ("AWSMachineLearningSavingsPlans", plan),
                       ("AmazonBedrock", bedrock), ("AWSCloudTrail", cloudtrail), ("AmazonAthena", athena)]},
        "instance": instance,
        "on_demand_hourly": {k.split(":")[0].removeprefix("USE1-"): v[0] for k, v in sm.items()},
        "savings_plan_hourly": savings_plan_rates(plan, host),
        "guardrail_per_text_unit": {k.removeprefix("USE1-"): v[0] for k, v in sorted(guard.items())},
        "cloudtrail_per_event": {k.removeprefix("USE1-"): v[0] for k, v in trail.items()},
        "athena_per_tb": next(iter(scan.values()))[0] if scan else None,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--instance", default="ml.g6.xlarge")
    parser.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "prices.json"))
    args = parser.parse_args(argv)
    offer = lambda code: fetch(f"/offers/v1.0/aws/{code}/current/{REGION}/index.json")  # noqa: E731
    region_index = fetch("/savingsPlan/v1.0/aws/AWSMachineLearningSavingsPlans/current/region_index.json")
    plan = fetch(next(r["versionUrl"] for r in region_index["regions"] if r["regionCode"] == REGION))
    prices = collect(args.instance, offer("AmazonSageMaker"), plan, offer("AmazonBedrock"),
                     offer("AWSCloudTrail"), offer("AmazonAthena"))
    Path(args.out).write_text(json.dumps(prices, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(prices, indent=2))


if __name__ == "__main__":
    main()
