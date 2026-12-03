"""What is left of govern and of homework 5, as evidence. Only your resources are checked:
everything is filtered by your name prefix (TLC_NAME_PREFIX or name_prefix of
govern/terraform.tfvars; «tlc» in your own account), because the course account holds the
resources of the whole group.

    python scripts/leftovers.py            # every line ends with «gone» or «EXISTS»
    python scripts/leftovers.py retention  # your log groups without a retention, as JSON: must be []

After `make down` of homework 5 and of Topic 9 only core, ingest and registry stay; explain
every EXISTS line of another stack in README.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import aws, name_prefix, tf_output  # noqa: E402


def no_retention(prefix):
    """Log groups whose name contains the prefix and that have no retention."""
    groups = aws("logs", "describe-log-groups", "--query",
                 f"logGroups[?contains(logGroupName, '{prefix}') && !retentionInDays].logGroupName") or []
    return sorted(groups)


def injected_docs():
    """Objects left under docs/redteam/ of the bucket data (core of Topic 2)."""
    bucket = tf_output("buckets", chdir="../../homework/dz1-iac-containers/core")["data"]
    answer = aws("s3api", "list-objects-v2", "--bucket", bucket, "--prefix", "docs/redteam/", "--max-items", "10")
    return [o["Key"] for o in answer.get("Contents", [])]


def checks(prefix):
    """(label, list of names found) for every kind of resource homework 5 creates or must remove."""
    guardrails = [g["name"] for g in aws("bedrock", "list-guardrails").get("guardrails", [])
                  if g["name"].startswith(f"{prefix}-rag-")]
    trails = [t["Name"] for t in aws("cloudtrail", "describe-trails").get("trailList", [])
              if t["Name"] == f"{prefix}-data-events"]
    analyzers = [a["name"] for a in aws("accessanalyzer", "list-analyzers").get("analyzers", [])
                 if a["name"] == f"{prefix}-external-access"]
    database = f"{prefix.replace('-', '_')}_audit"
    databases = [d["Name"] for d in aws("glue", "get-databases").get("DatabaseList", []) if d["Name"] == database]
    knowledge_bases = [k["name"] for k in aws("bedrock-agent", "list-knowledge-bases").get("knowledgeBaseSummaries", [])
                       if k["name"].startswith(f"{prefix}-")]
    endpoints = [e["EndpointName"] for e in
                 aws("sagemaker", "list-endpoints", "--name-contains", prefix).get("Endpoints", [])]
    return [("guardrails", guardrails), ("data-events trail", trails), ("external access analyzer", analyzers),
            ("audit database", databases), ("knowledge bases (rag)", knowledge_bases),
            ("SageMaker endpoints", endpoints), ("injected documents docs/redteam/", injected_docs()),
            ("log groups without retention", no_retention(prefix))]


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    prefix = name_prefix()
    if argv[:1] == ["retention"]:
        print(json.dumps(no_retention(prefix)))
        return
    print(f"prefix: {prefix}")
    for label, names in checks(prefix):
        print(f"{label}: {', '.join(names) + ' EXISTS' if names else 'gone'}")


if __name__ == "__main__":
    main()
