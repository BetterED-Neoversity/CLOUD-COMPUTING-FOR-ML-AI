"""EMF metrics for the Lambda front of Topic 6 (homework 4, step 2).

The front is the module `tlc_prep/front.py` of the library of Topic 2 (`../t02-iac-containers/tlc-prep/src/tlc_prep/front.py`).
It already writes one JSON log line `prediction` per trip, with `request_id`, `model_version`, `prediction` and
`latency_ms`, so this fragment adds only the metrics. aws-lambda-powertools is in the lambda image
(`requirements-lambda.txt` of tlc-prep), and the stack of Topic 6 sets `EMF_NAMESPACE` to `<prefix>/eta-front`.

Powertools writes the metrics as Embedded Metric Format lines into the function's log: CloudWatch turns them
into metrics, no PutMetricData call and no extra permission are needed.

Dimensions are ModelVersion and service (Powertools adds service). request_id is never a dimension: every
value of a dimension makes a separate metric, billed every month.
"""
import os

# --- 1. at module level of front.py, next to the other imports ---------------------
from aws_lambda_powertools import Metrics
from aws_lambda_powertools.metrics import MetricUnit

metrics = Metrics(namespace=os.environ.get("EMF_NAMESPACE", "tlc/eta-front"), service="eta-front")


# --- 2. one call per answered trip, in the loop of Front.handle that logs «prediction» -
def record_prediction(model_version, predicted_minutes):
    """Two metrics with the dimension ModelVersion; the log line with request_id is the one the front already writes."""
    if "ModelVersion" not in metrics.dimension_set:  # one value per request: a request is answered by one version
        metrics.add_dimension(name="ModelVersion", value=str(model_version))
    metrics.add_metric(name="Predictions", unit=MetricUnit.Count, value=1)
    metrics.add_metric(name="PredictedDurationSec", unit=MetricUnit.Seconds, value=round(predicted_minutes * 60, 1))


# --- 3. decorate `def handler(event, context)` of front.py: the metrics are flushed when it returns ---
#
#     @metrics.log_metrics
#     def handler(event, context):
#         ...
#
# and in Front.handle, inside `for line in lines:` after logger.info("prediction", extra=line):
#
#         record_prediction(line["model_version"], line["prediction"])
