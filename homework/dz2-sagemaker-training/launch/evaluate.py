"""Start the evaluation Processing job (ScriptProcessor, ml.t3.medium) for a training run.

    python -m launch.evaluate                              the latest completed run, no comparison
    python -m launch.evaluate --previous run1-YYYYMMDD-101500   also compare with that run

The training cost is computed here from DescribeTrainingJob (the job role cannot describe jobs)
and passed to the job, which applies the gates. Result: s3://<models>/<run>/evaluation.json and
predictions.parquet; a copy of evaluation.json goes to evidence/.
"""
import argparse
import json

from launch.common import (CONFIG, TOPIC, boto_session, image_uri, load_jobs, name, processing_tags, record,
                           sdk_session, split_s3, terraform_outputs)
from launch.features import s3_input, s3_output

IN = "/opt/ml/processing/input"


def completed(run=None):
    runs = [t for t in load_jobs().get("training", [])
            if t.get("status") == "Completed" and t.get("model_uri") and "ddp_nodes" not in t]
    if run:
        runs = [t for t in runs if t["run"] == run]
    if not runs:
        raise SystemExit(f"no completed training run {run or ''} in evidence/jobs.json")
    return runs[-1]


def training_cost(boto, job_name):
    """BillableTimeInSeconds x InstanceCount / 3600 x on-demand price. For Managed Spot the discount
    is already inside BillableTimeInSeconds; without InstanceCount a 2-node job costs half."""
    d = boto.client("sagemaker").describe_training_job(TrainingJobName=job_name)
    instance, count = d["ResourceConfig"]["InstanceType"], d["ResourceConfig"]["InstanceCount"]
    price = CONFIG["prices_usd_per_hour"][instance]
    billable = d["BillableTimeInSeconds"]
    return round(billable * count / 3600 * price, 6), {"instance_type": instance, "instance_count": count,
                                                         "billable_seconds": billable, "price_per_hour": price}


def build_context(details, candidate, previous, features):
    """Cost, model, previous model and dataset manifests: too long for job arguments (SageMaker takes at
    most 256 characters in each), so they reach the job as a file of their own (input «context»)."""
    model = {k: candidate[k] for k in ("job_name", "model_uri", "image")}
    model["training_job_name"] = model.pop("job_name")
    prev = {"training_job_name": previous["job_name"], "model_uri": previous["model_uri"]} if previous else None
    refs = [{k: m[k] for k in ("key", "version_id", "dataset_version")} for m in features["manifests"]]
    return {"cost": details, "model": model, "previous": prev, "dataset_manifest": refs}


def build_arguments(cost):
    g, w = CONFIG["gates"], CONFIG["windows"]
    return ["--test-from", w["test_from"], "--test-to", w["test_to"],
            "--bootstrap-resamples", str(g["bootstrap_resamples"]), "--confidence", str(g["confidence"]),
            "--non-inferiority-minutes", str(g["non_inferiority_minutes"]), "--min-slice-rows", str(g["min_slice_rows"]),
            "--max-artifact-bytes", str(g["max_artifact_bytes"]), "--max-latency-ratio", str(g["max_latency_ratio"]),
            "--train-cost-usd", str(cost), "--train-budget-usd", str(g["train_budget_usd"]),
            "--context-file", f"{IN}/context/context.json"]


def main():
    p = argparse.ArgumentParser(prog="python -m launch.evaluate")
    p.add_argument("--run", default=None, help="run folder of the candidate (default: the latest completed)")
    p.add_argument("--previous", default=None, help="run folder of the previous model to compare with")
    a = p.parse_args()
    out = terraform_outputs()
    boto = boto_session()
    candidate = completed(a.run)
    previous = completed(a.previous) if a.previous else None
    features = next(f for f in reversed(load_jobs()["features"]) if f["features_version"] == candidate["features_version"])
    cost, details = training_cost(boto, candidate["job_name"])
    result_uri = f"s3://{out['models_bucket']}/{candidate['run']}/"

    inputs = [s3_input("features", features["features_uri"], f"{IN}/features"),
              s3_input("model", candidate["model_uri"], f"{IN}/model")]
    if previous:
        inputs.append(s3_input("previous", previous["model_uri"], f"{IN}/previous"))
    cbucket, ckey = split_s3(result_uri + "context.json")
    context = build_context(details, candidate, previous, features)
    boto.client("s3").put_object(Bucket=cbucket, Key=ckey, Body=json.dumps(context).encode())
    inputs.append(s3_input("context", result_uri + "context.json", f"{IN}/context"))
    from sagemaker.core.processing import ScriptProcessor
    job = CONFIG["jobs"]["evaluation"]
    processor = ScriptProcessor(
        role=out["job_role_arn"], image_uri=image_uri(boto, out["ecr_repository_url"]), command=["python3"],
        instance_type=job["instance_type"], instance_count=job["instance_count"], volume_size_in_gb=job["volume_gb"],
        max_runtime_in_seconds=job["max_runtime_s"], base_job_name=name("eval"),
        sagemaker_session=sdk_session(out["models_bucket"], boto), env={"PYTHONUNBUFFERED": "1"},
        tags=processing_tags("eval"))
    processor.run(code=str(TOPIC / "jobs" / "evaluate.py"), inputs=inputs,
                  outputs=[s3_output("evaluation", result_uri, "/opt/ml/processing/output/evaluation")],
                  arguments=build_arguments(cost), wait=True, logs=True)
    job_name = processor.latest_job.processing_job_name
    bucket, key = split_s3(result_uri + "evaluation.json")
    evaluation = json.loads(boto.client("s3").get_object(Bucket=bucket, Key=key)["Body"].read())
    pbucket, pkey = split_s3(result_uri + "predictions.parquet")
    boto.client("s3").download_file(pbucket, pkey, str(TOPIC / "evidence" / f"predictions-{candidate['run']}.parquet"))
    (TOPIC / "evidence" / f"evaluation-{candidate['run']}.json").write_text(json.dumps(evaluation, indent=2, ensure_ascii=False), encoding="utf-8")
    record("evaluation", {"job_name": job_name, "run": candidate["run"], "previous": a.previous,
                          "evaluation_uri": result_uri + "evaluation.json", "predictions_uri": result_uri + "predictions.parquet",
                          "verdict": evaluation["verdict"], "reasons": evaluation["reasons"]})
    print(f"{job_name}: verdict {evaluation['verdict']}", *evaluation["reasons"], sep="\n")


if __name__ == "__main__":
    main()
