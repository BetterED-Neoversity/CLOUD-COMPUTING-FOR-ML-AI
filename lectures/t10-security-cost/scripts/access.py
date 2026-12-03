"""IAM Access Analyzer as evidence for the line «доступи» of the threat model.

    python scripts/access.py findings     # active findings of the external access analyzer
    python scripts/access.py validate     # validate-policy for the policies of core and ingest

Both are free. `findings` reads ANALYZER_ARN (make access sets it to the platform's analyzer in the
course account) or the analyzer of govern (own account). Writes evidence/access-analyzer-findings.json
and evidence/validate-policy.json.
"""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVIDENCE, HERE, aws, name_prefix, tf_output  # noqa: E402

TRUST_TYPE = "AWS::IAM::AssumeRolePolicyDocument"


def own_analyzer():
    """The analyzer of govern. With manage_account_level = false Terraform keeps no such output."""
    try:
        return tf_output("access_analyzer_arn")
    except subprocess.CalledProcessError:
        return None


def findings():
    analyzer = os.environ.get("ANALYZER_ARN") or own_analyzer()
    if not analyzer:
        sys.exit("no analyzer: run make access (course account), or apply govern with manage_account_level = true")
    answer = aws("accessanalyzer", "list-findings-v2", "--analyzer-arn", analyzer,
                 "--filter", json.dumps({"status": {"eq": ["ACTIVE"]}}))
    prefix = name_prefix()
    # In the course account the platform's analyzer reports the whole account: keep your resources only.
    items = [{k: f.get(k) for k in ("resourceType", "resource", "findingType", "status", "updatedAt")}
             for f in answer.get("findings", []) if prefix in (f.get("resource") or "")]
    path = EVIDENCE / "access-analyzer-findings.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps({"analyzer": analyzer, "prefix": prefix, "findings": items}, indent=2) + "\n", encoding="utf-8")
    print(f"{len(items)} active findings on resources with «{prefix}» → {path.relative_to(HERE)}")


def validate_args(name, path):
    args = ["accessanalyzer", "validate-policy", "--policy-document", f"file://{path}"]
    if name.endswith("-trust"):
        return args + ["--policy-type", "RESOURCE_POLICY", "--validate-policy-resource-type", TRUST_TYPE]
    if name.startswith("sqs-"):
        # A queue policy. SQS is not among the resource types, so the checks of every resource policy run.
        return args + ["--policy-type", "RESOURCE_POLICY"]
    return args + ["--policy-type", "IDENTITY_POLICY"]


def validate():
    documents = tf_output("policy_documents")
    folder = EVIDENCE / "policies"
    folder.mkdir(parents=True, exist_ok=True)
    report = {}
    for name, document in sorted(documents.items()):
        path = folder / f"{name}.json"
        path.write_text(json.dumps(json.loads(document), indent=2) + "\n", encoding="utf-8")
        found = aws(*validate_args(name, path))["findings"]
        report[name] = [{k: f[k] for k in ("findingType", "issueCode", "findingDetails")} for f in found]
        print(f"{name}: {len(found)} findings")
    (EVIDENCE / "validate-policy.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n",
                                                   encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["findings", "validate"])
    args = parser.parse_args(argv)
    findings() if args.command == "findings" else validate()


if __name__ == "__main__":
    main()
