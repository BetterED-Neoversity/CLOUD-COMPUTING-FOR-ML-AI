"""Command line of the lab: python -m eta_train <command> --config out/config.json

    definition  build the definition offline and save it as JSON (no AWS)
    upsert      create or update the pipeline eta-train [AWS]
    start       start an execution with parameters NAME=VALUE [AWS]
    v1-config   read the approved version served by the Topic 6 endpoint [AWS]
    compare-v1  compare a new version with v1: months, SHA-256, MAE [AWS]
"""
import argparse
import json
import sys

from eta_train import registry
from eta_train.config import load, save


def _pipeline(config, offline, code_version):
    from eta_train.pipeline import build_pipeline
    from eta_train.session import make_session

    return build_pipeline(config, make_session(config, offline=offline), code_version=code_version)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m eta_train")
    parser.add_argument("command", choices=["definition", "upsert", "start", "v1-config", "compare-v1"])
    parser.add_argument("--config", default="out/config.json")
    parser.add_argument("--code-version", default="local", help="git SHA of the code; CI passes $GITHUB_SHA")
    parser.add_argument("--out", default="out/definition.json")
    parser.add_argument("--package-arn", help="compare-v1: the new version")
    parser.add_argument("--spot", choices=["0", "1"], default="1",
                        help="definition, upsert: 1 = Managed Spot training (default), 0 = on-demand")
    parser.add_argument("params", nargs="*", help="start: NAME=VALUE parameters of the execution")
    args = parser.parse_args(argv)
    config = load(args.config)
    config["spot"] = args.spot == "1"

    if args.command == "definition":
        definition = json.loads(_pipeline(config, True, args.code_version).definition())
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(definition, f, indent=2)
        steps = _names(definition["Steps"])
        print(json.dumps({"out": args.out, "steps": steps, "parameters": [p["Name"] for p in definition["Parameters"]]}))
        return 0

    if args.command == "upsert":
        from sagemaker.mlops.workflow import ParallelismConfiguration

        from eta_train.pipeline import tags

        pipeline = _pipeline(config, False, args.code_version)
        # The DAG is linear: one step at a time, so one execution holds one instance of a shared quota.
        response = pipeline.upsert(role_arn=config["pipeline_role_arn"], description=f"eta-train, code {args.code_version}",
                                   tags=tags(config, "pipeline"),
                                   parallelism_config=ParallelismConfiguration(max_parallel_execution_steps=1))
        print(json.dumps({"pipeline_arn": response["PipelineArn"], "code_version": args.code_version}))
        return 0

    if args.command == "start":
        import boto3

        values = dict(p.split("=", 1) for p in args.params)
        display = values.pop("DisplayName", "manual")
        response = start(boto3.client("sagemaker", region_name=config["region"]), PipelineName=config["pipeline_name"],
                         PipelineExecutionDisplayName=display,
                         PipelineParameters=[{"Name": k, "Value": v} for k, v in values.items()])
        print(json.dumps({"execution_arn": response["PipelineExecutionArn"], "parameters": values}))
        return 0

    import boto3

    sagemaker = boto3.client("sagemaker", region_name=config["region"])
    s3 = boto3.client("s3", region_name=config["region"])
    if args.command == "v1-config":
        endpoint = config.get("endpoint_name") or f"{config['name_prefix']}-eta"
        config.update(registry.v1_config(sagemaker, s3, config["model_package_group"], endpoint))
        save(args.config, config)
        print(json.dumps({k: config[k] for k in ("v1_package_arn", "mae_threshold", "inference_image_uri")}))
        return 0

    if not args.package_arn:
        parser.error("compare-v1 needs --package-arn of the new version")
    report = registry.compare_with_v1(sagemaker, s3, config, args.package_arn)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    checks = ("same_months", "same_test_window", "same_test_rows", "mae_within_tolerance")
    return 0 if all(report[key] for key in checks) else 1


def start(sagemaker, attempts=10, wait_s=60, sleep=None, **request):
    """StartPipelineExecution that waits while the account is busy: the cohort shares one quota
    of concurrent executions, and ResourceLimitExceeded clears when other executions end."""
    import time

    from botocore.exceptions import ClientError

    for attempt in range(1, attempts + 1):
        try:
            return sagemaker.start_pipeline_execution(**request)
        except ClientError as e:
            if e.response["Error"]["Code"] not in ("ResourceLimitExceeded", "ThrottlingException") or attempt == attempts:
                raise
            print(json.dumps({"busy": e.response["Error"]["Code"], "attempt": attempt, "retry_in_s": wait_s}), flush=True)
            (sleep or time.sleep)(wait_s)


def _names(steps):
    names = []
    for step in steps:
        names.append(step["Name"])
        for branch in ("IfSteps", "ElseSteps"):
            names += _names(step.get("Arguments", {}).get(branch, []))
    return names


if __name__ == "__main__":
    sys.exit(main())
