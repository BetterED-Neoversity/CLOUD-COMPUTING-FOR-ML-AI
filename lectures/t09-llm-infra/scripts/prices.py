"""Read the prices of this lab from the public AWS price list (no account, no credentials).

    python scripts/prices.py > prices.json

Every value is USD in us-east-1, with the usage type it came from and the publication date
of its offer file, so a cost in the lesson can be traced to a price list of a given day.
"""
import json
import sys
import urllib.request

BASE = "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/{offer}/current/us-east-1/index.json"

# name -> (offer, usage type, unit the lesson uses)
# Nova 2 Lite: the on-demand Standard rate of the in-Region/Geo route, which the US Geo profile
# us.amazon.nova-2-lite-v1:0 bills at (the global cross-Region usage types end in -cross-region-global).
# Claude Haiku 5.5 is an AWS Marketplace product: its rows are in AmazonBedrockFoundationModels, and the
# usage types are shared by several models, so the row is picked by its service name as well.
ITEMS = {
    "nova_2_lite_input_per_1k": ("AmazonBedrock", "USE1-Nova2.0Lite-input-tokens", "1K tokens"),
    "nova_2_lite_output_per_1k": ("AmazonBedrock", "USE1-Nova2.0Lite-output-tokens", "1K tokens"),
    "titan_embed_v2_per_1k": ("AmazonBedrock", "USE1-TitanEmbeddingV2-Text-input-tokens", "1K tokens"),
    "haiku_5_5_input_per_1m": ("AmazonBedrockFoundationModels", "USE1-MP:USE1_input_tokens_standard-Units", "1M tokens",
                               "Claude Haiku 5.5 (Amazon Bedrock Edition)"),
    "haiku_5_5_output_per_1m": ("AmazonBedrockFoundationModels", "USE1-MP:USE1_output_tokens_standard-Units", "1M tokens",
                                "Claude Haiku 5.5 (Amazon Bedrock Edition)"),
    "cohere_embed_multilingual_per_1m": ("AmazonBedrockFoundationModels", "USE1-MP:USE1_InputTokenCount-Units", "1M tokens", "Embed Multilingual"),
    "s3_vectors_storage_gb_month": ("AmazonS3", "Vectors-TimedStorage-ByteHrs", "GB-Mo"),
    "s3_vectors_put_per_gb": ("AmazonS3", "Vectors-Put-Bytes", "GB"),
    "s3_vectors_query_request": ("AmazonS3", "Vectors-Request-Tier3", "Requests"),
    "opensearch_serverless_ocu_hour": ("AmazonES", "USE1-SearchOCU", "OCU-hours"),
    "sagemaker_ml_g5_xlarge_hour": ("AmazonSageMaker", "USE1-Host:ml.g5.xlarge", "Hrs"),
    "sagemaker_ml_g6_xlarge_hour": ("AmazonSageMaker", "USE1-Host:ml.g6.xlarge", "Hrs"),
    "cloudwatch_custom_metric_month": ("AmazonCloudWatch", "CW:MetricMonitorUsage", "Metrics"),
    "cloudwatch_alarm_month": ("AmazonCloudWatch", "CW:AlarmMonitorUsage", "Alarms"),
    "cloudwatch_logs_ingest_gb": ("AmazonCloudWatch", "USE1-DataProcessing-Bytes", "GB"),
}


def load(offer, cache):
    if offer not in cache:
        with urllib.request.urlopen(BASE.format(offer=offer), timeout=120) as response:
            cache[offer] = json.load(response)
    return cache[offer]


def find(document, usage_type, unit, model=None):
    terms = document["terms"].get("OnDemand", {})
    for sku, product in document["products"].items():
        attributes = product["attributes"]
        if attributes.get("usagetype") != usage_type:
            continue
        if model and model not in (attributes.get("model"), attributes.get("titleModelName"), attributes.get("servicename")):
            continue
        for term in terms.get(sku, {}).values():
            for dimension in term["priceDimensions"].values():
                # the first tier: tiered prices (custom metrics) start at beginRange 0
                if dimension["unit"] == unit and dimension.get("beginRange", "0") == "0":
                    return float(dimension["pricePerUnit"]["USD"]), dimension["description"]
    raise LookupError(f"{usage_type} ({model or 'any model'}) not found")


def main():
    cache, out = {}, {"region": "us-east-1", "offers": {}, "prices": {}}
    for name, spec in ITEMS.items():
        offer, usage_type, unit = spec[:3]
        model = spec[3] if len(spec) > 3 else None
        document = load(offer, cache)
        out["offers"][offer] = document.get("publicationDate")
        price, description = find(document, usage_type, unit, model)
        out["prices"][name] = {"usd": price, "unit": unit, "usage_type": usage_type, "description": description}
    json.dump(out, sys.stdout, indent=2, ensure_ascii=False)
    print()


if __name__ == "__main__":
    main()
