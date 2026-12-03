"""Interruption exercise: stop a Spot job after its first checkpoint, resume in a new job.

    python -m launch.interrupt

1. Starts a job with a pause after each step (interrupt.hyperparameters in config/course.yaml).
2. Waits until state.json of the first checkpoint is in s3://<models>/<run>/checkpoints/.
3. StopTrainingJob, then waits for the status Stopped.
4. Starts a new job with the SAME checkpoint s3_uri and no pause; it must log
   «resumed from checkpoint at iteration N».
5. Finds that line in /aws/sagemaker/TrainingJobs and saves it to evidence/resume-log.txt.
"""
import argparse
import time

from launch.common import CONFIG, TOPIC, boto_session, record, run_id, split_s3, terraform_outputs
from launch.train import locations, start

POLL_SECONDS = 15


def wait_for(predicate, what, timeout_s):
    started = time.time()
    while time.time() - started < timeout_s:
        if predicate():
            print(f"{what}: after {time.time() - started:.0f} s")
            return
        time.sleep(POLL_SECONDS)
    raise SystemExit(f"timed out waiting for {what}")


def resume_lines(logs, job_name, tries=36):
    """The «resumed from checkpoint» lines of a job. A page of filter_log_events can be empty and
    still have a next one, so every page is read; CloudWatch can show the line a few minutes late."""
    pages = logs.get_paginator("filter_log_events")
    for attempt in range(tries):
        lines = [e["message"] for page in pages.paginate(logGroupName="/aws/sagemaker/TrainingJobs",
                                                         logStreamNamePrefix=job_name,
                                                         filterPattern='"resumed from checkpoint"')
                 for e in page["events"]]
        if lines or attempt == tries - 1:
            return lines
        time.sleep(POLL_SECONDS)


def main():
    argparse.ArgumentParser(prog="python -m launch.interrupt", description=__doc__.splitlines()[0]).parse_args()
    out = terraform_outputs()
    boto = boto_session()
    sm, s3, logs = boto.client("sagemaker"), boto.client("s3"), boto.client("logs")
    run = run_id("interrupt")
    where = locations(out["models_bucket"], run)
    bucket, prefix = split_s3(where["checkpoints"])
    hp = dict(CONFIG["interrupt"]["hyperparameters"])

    first = start(run, hp, "File", where=where, wait=False)
    print(f"started {first['job_name']}; waiting for the first checkpoint in {where['checkpoints']}")
    wait_for(lambda: s3.list_objects_v2(Bucket=bucket, Prefix=prefix + "state.json").get("KeyCount", 0) > 0,
             "first checkpoint", 30 * 60)
    sm.stop_training_job(TrainingJobName=first["job_name"])
    wait_for(lambda: sm.describe_training_job(TrainingJobName=first["job_name"])["TrainingJobStatus"] == "Stopped",
             "status Stopped", 15 * 60)
    from launch.train import describe
    record("training", {**first, **describe(boto, first["job_name"]), "interrupted": True})

    hp.pop("step-pause-seconds", None)
    second = start(run, hp, "File", where=where, wait=True)
    record("training", {**second, "resumed_from": first["job_name"]})
    lines = resume_lines(logs, second["job_name"])
    (TOPIC / "evidence" / "resume-log.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines) or "no resume line found: check the log stream of the second job")


if __name__ == "__main__":
    main()
