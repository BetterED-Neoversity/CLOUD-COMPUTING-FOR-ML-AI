"""Lab step 3: Topic 4's evaluation job for the best trial, with the homework 2 model as «previous».

    python -m steps.evaluate_best                     the best trial of the latest tuning job
    python -m steps.evaluate_best --trial <job name>  another trial

The same jobs/evaluate.py and the same arguments as homework 2 (imported from Topic 4, not
copied): the out-of-time test 1-24 January 2025, bootstrap against the baseline and against the
current model, slices, latency, size and cost. 25-31 January stay untouched.
Result: s3://<models>/tuning/<trial>/evaluation.json and predictions.parquet.
"""
import argparse
import json
import sys

from steps.common import (CONFIG, T04, TOPIC, boto_session, course_tags, homework2, latest, name, record,
                          sdk_session, split_s3, terraform_outputs)

IN = "/opt/ml/processing/input"


def topic4():
    """launch.evaluate and launch.features of Topic 4: the argument builder and the S3 inputs."""
    sys.path.insert(0, str(T04))
    from launch import evaluate, features
    return evaluate, features


def trial_cost(boto, job_name):
    d = boto.client("sagemaker").describe_training_job(TrainingJobName=job_name)
    instance, count = d["ResourceConfig"]["InstanceType"], d["ResourceConfig"]["InstanceCount"]
    price = CONFIG["prices_usd_per_hour"][instance]
    billable = d["BillableTimeInSeconds"]
    return round(billable * count / 3600 * price, 6), {"instance_type": instance, "instance_count": count,
                                                         "billable_seconds": billable, "price_per_hour": price}


def main():
    p = argparse.ArgumentParser(prog="python -m steps.evaluate_best")
    p.add_argument("--trial", default=None)
    a = p.parse_args()
    t4eval, t4features = topic4()
    out, boto, hw = terraform_outputs(), boto_session(), homework2()
    tuning = latest("tuning")
    trial = next(t for t in tuning["trials"] if t["job_name"] == (a.trial or tuning["best"]))
    if trial["status"] != "Completed":
        sys.exit(f"{trial['job_name']} is {trial['status']}: choose a completed trial")
    candidate = {"job_name": trial["job_name"], "model_uri": trial["model_uri"], "image": tuning["image"]}
    previous = {"job_name": hw["current"]["job_name"], "model_uri": hw["current"]["model_uri"]}
    cost, details = trial_cost(boto, trial["job_name"])
    result_uri = f"s3://{out['models_bucket']}/tuning/{trial['job_name']}/"
    inputs = [t4features.s3_input("features", hw["features"]["features_uri"], f"{IN}/features"),
              t4features.s3_input("model", candidate["model_uri"], f"{IN}/model"),
              t4features.s3_input("previous", previous["model_uri"], f"{IN}/previous")]
    # cost, models and manifests reach the job as context.json, as in homework 2
    cbucket, ckey = split_s3(result_uri + "context.json")
    context = t4eval.build_context(details, candidate, previous, hw["features"])
    boto.client("s3").put_object(Bucket=cbucket, Key=ckey, Body=json.dumps(context).encode())
    inputs.append(t4features.s3_input("context", result_uri + "context.json", f"{IN}/context"))
    from sagemaker.core.processing import ScriptProcessor
    job = t4eval.CONFIG["jobs"]["evaluation"]
    processor = ScriptProcessor(
        role=out["job_role_arn"], image_uri=tuning["image"], command=["python3"],
        instance_type=job["instance_type"], instance_count=job["instance_count"], volume_size_in_gb=job["volume_gb"],
        max_runtime_in_seconds=job["max_runtime_s"], base_job_name=name("eval"),
        sagemaker_session=sdk_session(out["models_bucket"], boto), env={"PYTHONUNBUFFERED": "1"},
        tags=course_tags("eval"))
    processor.run(code=str(T04 / "jobs" / "evaluate.py"), inputs=inputs,
                  outputs=[t4features.s3_output("evaluation", result_uri, "/opt/ml/processing/output/evaluation")],
                  arguments=t4eval.build_arguments(cost),
                  wait=True, logs=True)
    job_name = processor.latest_job.processing_job_name
    bucket, key = split_s3(result_uri + "evaluation.json")
    evaluation = json.loads(boto.client("s3").get_object(Bucket=bucket, Key=key)["Body"].read())
    (TOPIC / "evidence" / f"evaluation-{trial['job_name']}.json").write_text(
        json.dumps(evaluation, indent=2, ensure_ascii=False), encoding="utf-8")
    record("evaluation", {"job_name": job_name, "trial": trial["job_name"], "previous": previous["job_name"],
                          "evaluation_uri": result_uri + "evaluation.json", "verdict": evaluation["verdict"],
                          "reasons": evaluation["reasons"], "mae": evaluation["metrics"]["overall"]["mae_candidate"]})
    print(f"{job_name}: verdict {evaluation['verdict']}", *evaluation["reasons"], sep="\n")
    if evaluation.get("previous_diff_ci") is None:
        print("no comparison with the current model: finish task B of homework 2 (compare_with_previous "
              "in Topic 4's jobs/evaluate.py) and run this step again")


if __name__ == "__main__":
    main()
