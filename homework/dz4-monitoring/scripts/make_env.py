"""monitor.env: the names the scripts of this homework need, from the stacks of core, ingest, serve and pipeline.

    python3 scripts/make_env.py --out monitor.env [--train-stats-uri s3://…]     # `make env` does this
    source monitor.env

The outputs of the four stacks are read from their state in the state bucket of core, so it works
before the stack observe exists and without terraform init in the other folders. The names of observe
itself are built from the prefix, as observe builds them.
"""
import argparse
import os
import shlex
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import dz4lib as lib  # noqa: E402

ROOT = HERE.parent
STACKS = tuple(lib.STATE_KEYS)


def variables(o, prefix, owner):
    core, ingest, serve, pipeline = o["core"], o["ingest"], o["serve"], o["pipeline"]
    return {
        "TLC_NAME_PREFIX": prefix,
        "TLC_OWNER": owner,
        "DATA_BUCKET": core["buckets"]["data"],
        "MODELS_BUCKET": core["buckets"]["models"],
        "JOB_ROLE_ARN": core["roles"]["sagemaker_job"],
        "PIPELINE_ROLE_ARN": core["roles"]["sagemaker_job"],
        "ECR_REPOSITORY_URL": core["ecr_repository_url"],
        "ATHENA_WORKGROUP": ingest["athena"]["workgroup"],
        "ATHENA_DATABASE": ingest["athena"]["database"],
        "ATHENA_TRIPS_TABLE": ingest["athena"]["tables"]["validated_green"],
        "ENDPOINT": serve["endpoint"]["name"],
        "VARIANT": serve["endpoint"]["variant_name"],
        "FRONT_LOG_GROUP": serve["front"]["log_group"],
        "PREDICTION_LOG_PREFIX": serve["prediction_log"]["s3_prefix"].strip("/"),
        "PREDICTION_LOG_TABLE": serve["prediction_log"]["table"],
        "REPLAY_PARAMETER": serve["replay"]["parameter_name"],
        "TRAIN_PIPELINE": pipeline["pipeline"]["name"],
        "CD_FUNCTION": pipeline["cd"]["function_name"],
        "ROLLBACK_PARAMETER": pipeline["cd"]["rollback_parameter"],
        "MONITOR_NAMESPACE": f"{prefix}/eta-monitor",
        "MONITOR_PIPELINE": f"{prefix}-eta-monitor",
    }


def render(values):
    return "".join(f"export {k}={shlex.quote(str(v))}\n" for k, v in values.items())


def main(argv=None, read=None, aws=None, env=None, core=None):
    """Print the exports (or write them to --out). `read(stack)` returns a stack's outputs: tests inject it."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", help="write the exports here instead of printing them (with the baseline and the image)")
    p.add_argument("--train-stats-uri", default="", help="the baseline of Topic 4; default: found as `make start` finds it")
    a = p.parse_args(argv)
    env = os.environ if env is None else env
    core = core or ROOT.parent / "dz1-iac-containers" / "core"
    owner, prefix = lib.owner_and_prefix(core, env)
    aws = aws or lib.Aws()
    if read is None:
        read = lib.stack_reader(aws.s3, lib.state_bucket(core))
    values = variables({name: read(name) for name in STACKS}, prefix, owner)
    if a.out:
        repository = values["ECR_REPOSITORY_URL"].rsplit("/", 1)[-1]
        uri = lib.train_stats_uri(aws, values["DATA_BUCKET"], env, ROOT.parent / "dz2-sagemaker-training" / "evidence" / "jobs.json",
                                  a.train_stats_uri or env.get("TRAIN_STATS_URI", ""))
        lib.check_train_stats(aws.s3, uri)
        digest = lib.newest_processing_digest(aws.ecr, repository)
        values["PROCESSING_IMAGE_URI"] = f"{values['ECR_REPOSITORY_URL']}@{digest}"
        values["TRAIN_STATS_URI"] = uri
        tmp = Path(a.out + ".tmp")
        tmp.write_text(render(values), encoding="utf-8")
        tmp.replace(a.out)
        print(f"{a.out}: {len(values)} names, baseline {uri}")
    else:
        sys.stdout.write(render(values))
    return values


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
