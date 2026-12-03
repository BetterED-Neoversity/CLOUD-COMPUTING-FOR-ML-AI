"""Start the features Processing job (ScriptProcessor, SDK v3) on the dataset manifests of Topic 3.

    python -m launch.features --manifest curated/manifests/green/<v1>.json --manifest curated/manifests/green/<v2>.json

The job reads curated/ only through the manifests: each manifest names its curated prefix.
Result: s3://<data>/features/<features_version>/ with train/, valid/, test/, train_stats.json.
"""
import argparse
import json
import sys

from launch.common import (CONFIG, TOPIC, boto_session, image_uri, name, processing_tags, record, run_id,
                           sdk_session, split_s3, terraform_outputs)

IN = "/opt/ml/processing/input"


def s3_input(input_name, uri, local_path):
    from sagemaker.core.shapes import ProcessingInput, ProcessingS3Input
    return ProcessingInput(input_name=input_name, s3_input=ProcessingS3Input(
        s3_uri=uri, local_path=local_path, s3_data_type="S3Prefix", s3_input_mode="File",
        s3_data_distribution_type="FullyReplicated"))


def s3_output(output_name, uri, local_path):
    from sagemaker.core.shapes import ProcessingOutput, ProcessingS3Output
    return ProcessingOutput(output_name=output_name, s3_output=ProcessingS3Output(
        s3_uri=uri, local_path=local_path, s3_upload_mode="EndOfJob"))


def read_manifests(boto, bucket, keys):
    s3, found = boto.client("s3"), []
    for key in keys:
        obj = s3.get_object(Bucket=bucket, Key=key)
        body = json.loads(obj["Body"].read())
        prefix = body["curated_prefix"]
        curated = prefix if prefix.startswith("s3://") else f"s3://{bucket}/{prefix}"
        found.append({"key": key, "version_id": obj.get("VersionId"), "dataset_version": body["dataset_version"],
                      "curated_uri": curated.rstrip("/") + "/", "months": [m["month"] for m in body["months"]]})
    return found


def build_inputs(bucket, manifests):
    inputs = [s3_input("zones", f"s3://{bucket}/raw/taxi_zone_lookup.csv", f"{IN}/zones")]
    for m in manifests:
        dv = m["dataset_version"]
        inputs.append(s3_input(f"manifest-{dv}"[:60], f"s3://{bucket}/{m['key']}", f"{IN}/manifests/{dv}"))
        inputs.append(s3_input(f"curated-{dv}"[:60], m["curated_uri"], f"{IN}/curated/{dv}"))
    return inputs


def build_arguments(features_version, manifests):
    w = CONFIG["windows"]
    args = ["--features-version", features_version]
    # one argument per manifest: SageMaker takes at most 256 characters in each ContainerArguments item
    for m in manifests:
        ref = json.dumps({k: m[k] for k in ("dataset_version", "key", "version_id")}, separators=(",", ":"))
        if len(ref) > 256:
            sys.exit(f"the reference of {m['key']} is {len(ref)} characters, SageMaker takes 256: use a shorter DATASET_VERSION")
        args += ["--manifest-ref", ref]
    for key in ("train_from", "train_to", "valid_from", "valid_to", "test_from", "test_to", "holdout_from"):
        args += [f"--{key.replace('_', '-')}", w[key]]
    return args


def save_evidence(boto, bucket, features_uri, manifests):
    """Copies for hw2-evidence.zip: the cloud resources go away, the archive stays."""
    s3, evidence = boto.client("s3"), TOPIC / "evidence"
    _, prefix = split_s3(features_uri)
    for name in ("train_stats.json", "features_manifest.json", "_schema.json"):
        s3.download_file(bucket, prefix + name, str(evidence / name))
    for m in manifests:
        kwargs = {"VersionId": m["version_id"]} if m.get("version_id") else {}
        body = s3.get_object(Bucket=bucket, Key=m["key"], **kwargs)["Body"].read()
        (evidence / f"dataset-manifest-{m['dataset_version']}.json").write_bytes(body)


def build_processor(role, image, session):
    from sagemaker.core.processing import ScriptProcessor
    job = CONFIG["jobs"]["features"]
    return ScriptProcessor(
        role=role, image_uri=image, command=["python3"],
        instance_type=job["instance_type"], instance_count=job["instance_count"],
        volume_size_in_gb=job["volume_gb"], max_runtime_in_seconds=job["max_runtime_s"],
        base_job_name=name("features"), sagemaker_session=session,
        env={"PYTHONUNBUFFERED": "1"}, tags=processing_tags("prep"))


def main():
    p = argparse.ArgumentParser(prog="python -m launch.features")
    p.add_argument("--manifest", action="append", required=True, help="S3 key of a dataset version manifest")
    p.add_argument("--features-version", default=None)
    a = p.parse_args()
    out = terraform_outputs()
    boto = boto_session()
    manifests = read_manifests(boto, out["data_bucket"], a.manifest)
    features_version = a.features_version or run_id("f")
    features_uri = f"s3://{out['data_bucket']}/features/{features_version}/"
    image = image_uri(boto, out["ecr_repository_url"])
    processor = build_processor(out["job_role_arn"], image, sdk_session(out["models_bucket"], boto))
    processor.run(code=str(TOPIC / "jobs" / "features.py"), inputs=build_inputs(out["data_bucket"], manifests),
                  outputs=[s3_output("features", features_uri, "/opt/ml/processing/output/features")],
                  arguments=build_arguments(features_version, manifests), wait=True, logs=True)
    job = processor.latest_job.processing_job_name
    save_evidence(boto, out["data_bucket"], features_uri, manifests)
    record("features", {"job_name": job, "features_version": features_version, "features_uri": features_uri,
                        "image": image, "manifests": manifests})
    print(f"features job {job} -> {features_uri}")
    print(f"next: make train RUN=run1   (bucket {split_s3(features_uri)[0]})")


if __name__ == "__main__":
    main()
