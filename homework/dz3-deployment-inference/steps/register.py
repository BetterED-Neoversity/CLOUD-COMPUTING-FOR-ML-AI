"""Lab step 4b: a version in the model package group name("eta") with metrics and lineage.

    python -m steps.register --which current      after `steps.package --which current`
    python -m steps.register --which candidate    after `steps.package --which candidate`

ModelBuilder.register() of SDK v3 (the call Topic 7 puts into ModelStep): the ETA image by
digest, the serving package, evaluation.json as ModelMetrics, and the lineage keys in
CustomerMetadataProperties (docs/model-package.md). Every version starts as
PendingManualApproval: approval is a separate act of another role (steps/approve.py).
There is no tags argument: versions take the tags of the group, which Terraform created.
"""
import argparse
import json
import re
import sys

from steps.common import (CONFIG, TOPIC, boto_session, dataset_manifest_value, git_commit, homework2, image_by_digest,
                          latest, record, sdk_session, terraform_outputs)

# The API pattern of CustomerMetadataProperties (botocore model of CreateModelPackage).
KEY_RE = re.compile(r"^[\w\s.:/=+\-@]{1,128}$", re.UNICODE)
VALUE_RE = re.compile(r"^[\w\s.:/=+\-@]{1,256}$", re.UNICODE)


def encode_hyperparameters(hp, style=None):
    """kv: «learning-rate=0.07 max-leaf-nodes=63», which the API pattern allows; json is the option."""
    style = style or CONFIG["registry"]["hyperparameters_format"]
    items = {k: str(v) for k, v in sorted(hp.items())}
    if style == "json":
        return json.dumps(items, separators=(",", ":"))
    return " ".join(f"{k}={v}" for k, v in items.items())


def metadata(package, evaluation_entry, features):
    props = {
        "hyperparameters": encode_hyperparameters(package["hyperparameters"]),
        "dataset_manifest": dataset_manifest_value(features),
        "model_sha256": package["model_sha256"],
        "package_sha256": package["package_sha256"],
        "training_job_name": package["training_job_name"],
        "image_digest": package["training_image"].split("@", 1)[-1],
        "code_commit": git_commit(),
        "mlflow_run_id": package.get("mlflow_run_id") or "none",
        "features_version": features["features_version"],
        "source": "sagemaker-training",
        "evaluation_verdict": evaluation_entry["verdict"],
    }
    return props


def check_metadata(props):
    """(errors, warnings) against the botocore model of CreateModelPackage.

    Errors (too many keys, too long) are refused for sure. A value outside the documented
    character pattern is only a warning: whether the service enforces the pattern for a JSON
    string is what the first run finds out, so the call is made and the service answers."""
    errors, warnings = [], []
    if len(props) > 50:
        errors.append(f"{len(props)} keys, the API allows 50")
    for k, v in props.items():
        if not KEY_RE.match(k):
            errors.append(f"key {k!r} does not match the API pattern")
        if not 1 <= len(v) <= 256:
            errors.append(f"value of {k!r} has {len(v)} characters, the API allows 1-256")
        elif not VALUE_RE.match(v):
            warnings.append(f"value of {k!r} has characters outside the documented pattern: {v[:60]}")
    return errors, warnings


def build_builder(image, package_uri, role, session):
    from sagemaker.serve.model_builder import ModelBuilder
    return ModelBuilder(image_uri=image, s3_model_data_url=package_uri, role_arn=role,
                        env_vars={"TLC_MODEL_FILE": "model.skops", "TLC_LOG_LEVEL": "INFO"}, sagemaker_session=session)


def register(builder, group, evaluation_uri, props, description):
    from sagemaker.core.model_metrics import MetricsSource, ModelMetrics
    r = CONFIG["registry"]
    return builder.register(
        model_package_group_name=group,
        content_types=r["content_types"], response_types=r["response_types"],
        inference_instances=r["inference_instances"],
        approval_status="PendingManualApproval",
        model_metrics=ModelMetrics(model_statistics=MetricsSource(content_type="application/json", s3_uri=evaluation_uri)),
        customer_metadata_properties=props,
        description=description,
    )


def main():
    p = argparse.ArgumentParser(prog="python -m steps.register")
    p.add_argument("--which", choices=["current", "candidate"], required=True)
    a = p.parse_args()
    out, boto, hw = terraform_outputs(), boto_session(), homework2()
    package = latest("package", which=a.which)
    if a.which == "current":
        evaluation = {**hw["evaluation"]}
    else:
        evaluation = latest("evaluation", trial=package["training_job_name"])
    image = image_by_digest(boto, out["ecr_repository_url"], CONFIG["image_tag"])
    props = metadata(package, evaluation, hw["features"])
    errors, warnings = check_metadata(props)
    if errors:
        sys.exit("CustomerMetadataProperties would be refused:\n  " + "\n  ".join(errors))
    for w in warnings:
        print(f"warning: {w}")
    builder = build_builder(image, package["package_uri"], out["job_role_arn"], sdk_session(out["models_bucket"], boto))
    # The ARN, not the name: with a name SDK 3.25.0 searches the group and creates an untagged one
    # when the search finds nothing (sagemaker.core.model_registry.submit).
    from botocore.exceptions import ClientError
    try:
        arn = register(builder, out["model_package_group"]["arn"], evaluation["evaluation_uri"], props,
                       f"{a.which}: {package['training_job_name']}")
    except ClientError as e:
        if e.response["Error"]["Code"] == "ValidationException" and warnings:
            sys.exit(f"{e}\nthe service refused the metadata; a value outside the API pattern is the usual reason "
                     "(registry.hyperparameters_format is kv by default)")
        raise
    described = boto.client("sagemaker").describe_model_package(ModelPackageName=arn)
    path = TOPIC / "evidence" / f"model_package-{a.which}.json"
    path.write_text(json.dumps(described, indent=2, default=str, ensure_ascii=False), encoding="utf-8")
    record("registry", {"which": a.which, "model_package_arn": arn, "status": described["ModelApprovalStatus"],
                        "training_job_name": package["training_job_name"]})
    print(f"{arn}: {described['ModelApprovalStatus']}")


if __name__ == "__main__":
    main()
