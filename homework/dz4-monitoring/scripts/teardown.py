"""The end of homework 4 for the stack pipeline and the stub eta-train, and what is left of them.

    python3 scripts/teardown.py --prefix tlc-<nick>            delete what `make start` made
    python3 scripts/teardown.py --prefix tlc-<nick> --leftovers   print gone / EXISTS lines for them

`make start` marks what it made: the stub pipeline has dz4-stub in its description, the stack pipeline has the file
out/created-pipeline-stack. A real eta-train and a stack pipeline of Topic 7 are never deleted here: remove them
where you made them (`make down CONFIRM=yes` of Topic 7). Run it after `make down` of the observe stack.
"""
import argparse
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import dz4lib as lib  # noqa: E402
from start import MARKER, STUB, Layout  # noqa: E402


def teardown(layout, aws, run, prefix, say=print):
    name = f"{prefix}-eta-train"
    try:
        description = aws.sagemaker.describe_pipeline(PipelineName=name).get("PipelineDescription", "")
        if STUB in description:
            aws.sagemaker.delete_pipeline(PipelineName=name)
            say(f"pipeline {name}: deleted (the stub of make start)")
        else:
            say(f"pipeline {name}: kept (it is not the stub: delete it where you made it)")
    except Exception as exc:
        if lib.error_code(exc) != "ResourceNotFound":
            raise
        say(f"pipeline {name}: already gone")
    marker = layout.root / MARKER
    if marker.exists():
        run(["terraform", f"-chdir={layout.pipeline}", "destroy", "-input=false", "-auto-approve"])
        marker.unlink()
        say("stack pipeline: destroyed (the images stay in ECR: tags are immutable)")
    else:
        say("stack pipeline: kept (make start did not create it: in Topic 7, make down CONFIRM=yes)")


def leftovers(prefix, sagemaker, events, lam, sns):
    lines = []

    def line(what, count):
        lines.append(f"{what}: {'gone' if count == 0 else 'EXISTS (' + str(count) + ')'}")

    line(f"pipeline {prefix}-eta-train", len(sagemaker.list_pipelines(PipelineNamePrefix=f"{prefix}-eta-train").get("PipelineSummaries", [])))
    rules = [r for r in events.list_rules(NamePrefix=f"{prefix}-eta-").get("Rules", []) if not r["Name"].startswith(f"{prefix}-eta-retrain")]
    line(f"rules {prefix}-eta-new-month, -approved, -pipeline-failed", len(rules))
    # every page: one account holds the functions and topics of the whole cohort
    functions = [f for page in lam.get_paginator("list_functions").paginate() for f in page.get("Functions", [])
                 if f["FunctionName"] == f"{prefix}-eta-deploy"]
    line(f"function {prefix}-eta-deploy", len(functions))
    topics = [t for page in sns.get_paginator("list_topics").paginate() for t in page.get("Topics", [])
              if t["TopicArn"].endswith(f":{prefix}-pipeline-alerts")]
    line(f"topic {prefix}-pipeline-alerts", len(topics))
    return lines


def main(argv=None, aws=None, run=None, layout=None, clients=None, say=print):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--prefix", required=True)
    p.add_argument("--leftovers", action="store_true")
    a = p.parse_args(argv)
    if a.leftovers:
        if clients is None:
            import boto3

            clients = [boto3.client(s, region_name=lib.REGION) for s in ("sagemaker", "events", "lambda", "sns")]
        lines = leftovers(a.prefix, *clients)
        say("\n".join(lines))
        return lines
    run = run or (lambda cmd, cwd=None: subprocess.run(cmd, cwd=cwd, check=True))
    return teardown(layout or Layout(), aws or lib.Aws(), run, a.prefix, say)


if __name__ == "__main__":
    main()
