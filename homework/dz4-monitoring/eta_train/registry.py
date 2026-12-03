"""v1 in the registry: what the pipeline takes from it and how the result is compared with it.

Clients are passed in, so the tests run with botocore Stubber and no account.
The keys of CustomerMetadataProperties are the ones Topic 5 writes when it registers a version.
"""
import json
from urllib.parse import urlparse

# |MAE(new) - MAE(v1)| <= 1 % of MAE(v1) on the same test window counts as reproduced.
MAE_TOLERANCE = 0.01
# MaeThreshold is a ceiling against a broken model, not the deciding gate: verdict of Topic 4
# (better than the baseline, not worse than the previous model, slices) decides. It is v1's MAE on
# January × 1.5, so that February, a harder month, is judged by verdict and not by January's number.
THRESHOLD_FACTOR = 1.5


def read_json(s3, uri):
    parsed = urlparse(uri)
    body = s3.get_object(Bucket=parsed.netloc, Key=parsed.path.lstrip("/"))["Body"].read()
    return json.loads(body)


def latest_approved(sagemaker, group):
    packages = sagemaker.list_model_packages(ModelPackageGroupName=group, ModelApprovalStatus="Approved",
                                             SortBy="CreationTime", SortOrder="Descending", MaxResults=1)
    summaries = packages["ModelPackageSummaryList"]
    if not summaries:
        raise SystemExit(f"no Approved version in {group}: approve v1 first (Topic 6, homework 3) or make restore-checkpoint of Topic 6")
    return sagemaker.describe_model_package(ModelPackageName=summaries[0]["ModelPackageArn"])


def served_approved(sagemaker, group, endpoint):
    described = sagemaker.describe_endpoint(EndpointName=endpoint)
    if described["EndpointStatus"] != "InService":
        raise SystemExit(f"Wait for {endpoint} to become InService before running make v1-config.")
    config = sagemaker.describe_endpoint_config(EndpointConfigName=described["EndpointConfigName"])
    variants = config["ProductionVariants"]
    if len(variants) != 1 or not variants[0].get("ServerlessConfig"):
        raise SystemExit(f"{endpoint} is not the single-variant serverless endpoint from Topic 6.")
    model = sagemaker.describe_model(ModelName=variants[0]["ModelName"])
    container = model.get("PrimaryContainer") or model["Containers"][0]
    arn = container.get("ModelPackageName")
    if not arn or f":model-package/{group}/" not in arn:
        raise SystemExit(f"{endpoint} must serve a registered version of {group} from Topic 6.")
    package = sagemaker.describe_model_package(ModelPackageName=arn)
    if package["ModelApprovalStatus"] != "Approved":
        raise SystemExit(f"{arn} is not Approved. Restore the approved version from Topic 6.")
    return package


def evaluation_uri(package):
    return package["ModelMetrics"]["ModelQuality"]["Statistics"]["S3Uri"]


def parse_hyperparameters(value):
    """The hyperparameters of a version: «key=value key=value» (the form Topic 5 writes) or an older JSON string."""
    value = (value or "").strip()
    if value.startswith("{"):
        return {k: str(v) for k, v in json.loads(value).items()}
    return dict(pair.split("=", 1) for pair in value.split() if "=" in pair)


def manifest_keys(value):
    """The dataset manifests of a version: keys separated by spaces (the form Topic 5 writes) or an older JSON list."""
    value = (value or "").strip()
    if value.startswith("["):
        return list(json.loads(value))
    return value.split()


def v1_config(sagemaker, s3, group, endpoint=None):
    package = served_approved(sagemaker, group, endpoint) if endpoint else latest_approved(sagemaker, group)
    container = package["InferenceSpecification"]["Containers"][0]
    metadata = package.get("CustomerMetadataProperties", {})
    evaluation = read_json(s3, evaluation_uri(package))
    mae = evaluation["metrics"]["overall"]["mae_candidate"]
    return {
        "v1_package_arn": package["ModelPackageArn"],
        "inference_image_uri": container["Image"],
        "inference_env": container.get("Environment", {}),
        "hyperparameters": parse_hyperparameters(metadata.get("hyperparameters", "")),
        "v1_mae": mae,
        "mae_threshold": round(mae * THRESHOLD_FACTOR, 4),
    }


def months_of_v1(s3, metadata, data_bucket):
    """(month, sha256) of the dataset manifests v1 was trained on."""
    if metadata.get("trainset_manifest"):
        return months_of_trainset(read_json(s3, metadata["trainset_manifest"]))
    keys = manifest_keys(metadata.get("dataset_manifest", ""))
    months = set()
    for key in keys:
        uri = key if key.startswith("s3://") else f"s3://{data_bucket}/{key}"
        for month in read_json(s3, uri)["months"]:
            months.add((month["month"], month["sha256"]))
    return months


def months_of_trainset(trainset):
    return {(m["month"], m["sha256"]) for role in trainset["roles"].values() for m in role["months"]}


def compare_with_v1(sagemaker, s3, config, new_arn):
    v1 = sagemaker.describe_model_package(ModelPackageName=config["v1_package_arn"])
    new = sagemaker.describe_model_package(ModelPackageName=new_arn)
    trainset = read_json(s3, new["CustomerMetadataProperties"]["trainset_manifest"])
    v1_months = months_of_v1(s3, v1.get("CustomerMetadataProperties", {}), config["data_bucket"])
    new_months = months_of_trainset(trainset)

    baseline_evaluation = read_json(s3, evaluation_uri(v1))
    evaluation = read_json(s3, evaluation_uri(new))
    baseline_window = baseline_evaluation.get("test_window") or {}
    test_window = evaluation.get("test_window")
    same_test_window = bool(baseline_window.get("from") and baseline_window.get("to") and baseline_window == test_window)
    baseline_metrics = baseline_evaluation["metrics"]["overall"]
    metrics = evaluation["metrics"]["overall"]
    baseline_rows, test_rows = baseline_metrics.get("n"), metrics.get("n")
    same_test_rows = isinstance(baseline_rows, int) and baseline_rows > 0 and baseline_rows == test_rows
    mae_v1, mae_new = baseline_metrics["mae_candidate"], metrics["mae_candidate"]
    return {
        "v1": config["v1_package_arn"],
        "new": new_arn,
        "baseline_test_window": baseline_window,
        "test_window": test_window,
        "same_test_window": same_test_window,
        "baseline_test_rows": baseline_rows,
        "test_rows": test_rows,
        "same_test_rows": same_test_rows,
        "months_v1": sorted(m for m, _ in v1_months),
        "months_new": sorted(m for m, _ in new_months),
        "same_months": v1_months == new_months,
        "mae_v1": mae_v1,
        "mae_new": mae_new,
        "mae_relative_diff": round(abs(mae_new - mae_v1) / mae_v1, 4),
        "mae_within_tolerance": abs(mae_new - mae_v1) <= MAE_TOLERANCE * mae_v1,
    }
