"""Front of the ETA service: Function URL (AWS_IAM) -> SageMaker endpoint -> prediction log.

Entry point of the function name("eta-front") on the image target lambda of tlc-prep
(image_config.command = ["tlc_prep.front.handler"]). A signed POST carries

    {"instances": [{"trip_id": ..., <the 13 features of Topic 4>}, ...], "source": "replay"}

The front sends only the features to the endpoint, then writes one JSON line per instance:
to its log group (the function logs JSON, so the fields of `extra` become keys of the record)
and, as one object per request, to s3://<DATA_BUCKET>/<LOG_PREFIX>dt=<UTC date>/<request_id>.jsonl.
Raw features are not logged, only their hash (feature_hash: equal inputs give an equal hash).

Environment: ENDPOINT_NAME, DATA_BUCKET, LOG_PREFIX, MAX_INSTANCES, TARGET_VARIANT (optional).
"""
import base64
import datetime as dt
import hashlib
import json
import logging
import os
import time

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Topic 4, jobs/train.py: the columns the model was trained on, in this order
FEATURES = ["pu_location_id", "do_location_id", "pickup_hour", "day_of_week", "is_weekend", "is_rush_hour",
            "is_airport_trip", "pair_median_distance", "pair_trips", "pair_hour_median_speed", "pair_hour_trips",
            "pu_borough", "do_borough"]
SOURCES = {"replay", "client", "loadtest"}


class BadRequest(ValueError):
    pass


def feature_hash(features):
    """First 16 hex of SHA256 of the canonical JSON of the features: equal inputs, equal hash."""
    canonical = json.dumps({k: features.get(k) for k in FEATURES}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()[:16]


def parse(event, max_instances):
    body = event.get("body") or ""
    if event.get("isBase64Encoded"):
        body = base64.b64decode(body).decode()
    try:
        payload = json.loads(body)
    except json.JSONDecodeError as exc:
        raise BadRequest(f"body is not JSON: {exc.msg}") from exc
    instances = payload.get("instances") if isinstance(payload, dict) else None
    if not isinstance(instances, list) or not instances:
        raise BadRequest('expected {"instances": [{...}, ...]} with at least one trip')
    if len(instances) > max_instances:
        raise BadRequest(f"{len(instances)} instances, at most {max_instances} per request")
    if not all(isinstance(i, dict) for i in instances):
        raise BadRequest("every instance is an object of features")
    source = payload.get("source", "client")
    return instances, source if source in SOURCES else "client"


def answer(status, body):
    return {"statusCode": status, "headers": {"content-type": "application/json"}, "body": json.dumps(body)}


class Front:
    def __init__(self, runtime, s3, env=None, clock=time.perf_counter, now=None):
        env = env or os.environ
        self.runtime, self.s3 = runtime, s3
        self.endpoint = env["ENDPOINT_NAME"]
        self.bucket = env["DATA_BUCKET"]
        self.prefix = env.get("LOG_PREFIX", "predictions/green/")
        self.max_instances = int(env.get("MAX_INSTANCES", "500"))
        self.target_variant = env.get("TARGET_VARIANT", "")
        self.clock = clock
        self.now = now or (lambda: dt.datetime.now(dt.timezone.utc))

    def invoke(self, features):
        kwargs = {"EndpointName": self.endpoint, "ContentType": "application/json", "Accept": "application/json",
                  "Body": json.dumps({"instances": features}).encode()}
        if self.target_variant:
            kwargs["TargetVariant"] = self.target_variant
        started = self.clock()
        response = self.runtime.invoke_endpoint(**kwargs)
        body = json.loads(response["Body"].read())
        return body, response.get("InvokedProductionVariant", ""), (self.clock() - started) * 1000

    def handle(self, event, request_id):
        received = self.now()
        try:
            instances, source = parse(event, self.max_instances)
        except BadRequest as exc:
            logger.info("bad_request", extra={"request_id": request_id, "reason": str(exc)})
            return answer(400, {"request_id": request_id, "error": str(exc)})

        features = [{k: i.get(k) for k in FEATURES} for i in instances]
        try:
            body, variant, latency_ms = self.invoke(features)
        except Exception as exc:  # botocore ClientError: ModelError, ThrottlingException, ValidationError
            code = getattr(exc, "response", {}).get("Error", {}).get("Code", type(exc).__name__)
            logger.error("endpoint_error", extra={"request_id": request_id, "error": code, "detail": str(exc)[:300],
                                                  "instances_in_request": len(instances), "source": source})
            return answer(502, {"request_id": request_id, "error": code})

        predictions = body.get("predictions", [])
        if len(predictions) != len(instances):
            logger.error("endpoint_error", extra={"request_id": request_id, "error": "PredictionCountMismatch",
                                                  "detail": f"{len(predictions)} predictions for {len(instances)} instances"})
            return answer(502, {"request_id": request_id, "error": "PredictionCountMismatch"})

        common = {
            "request_id": request_id,
            "time": received.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "model_package_arn": body.get("model_package_arn") or "unknown",
            "model_version": str(body.get("model_version", "unknown")),
            "model_sha256": body.get("model_sha256", ""),
            "variant": variant,
            "latency_ms": round(latency_ms, 1),
            "instances_in_request": len(instances),
            "source": source,
        }
        lines = [{**common, "trip_id": str(inst.get("trip_id", "")), "feature_hash": feature_hash(feat),
                  "prediction": round(float(pred), 3)}
                 for inst, feat, pred in zip(instances, features, predictions)]
        key = f"{self.prefix}dt={received.date().isoformat()}/{request_id}.jsonl"
        self.s3.put_object(Bucket=self.bucket, Key=key, ContentType="application/x-ndjson",
                           Body="".join(json.dumps(line, separators=(",", ":")) + "\n" for line in lines).encode())
        for line in lines:
            logger.info("prediction", extra=line)
        return answer(200, {"request_id": request_id, "predictions": [line["prediction"] for line in lines],
                            "model_package_arn": common["model_package_arn"], "model_version": common["model_version"],
                            "variant": variant, "latency_ms": common["latency_ms"]})


_front = None


def handler(event, context):
    global _front
    if _front is None:  # clients live as long as the execution environment: reused while warm
        import boto3  # in the Lambda base image

        _front = Front(boto3.client("sagemaker-runtime"), boto3.client("s3"))
    return _front.handle(event, context.aws_request_id)
