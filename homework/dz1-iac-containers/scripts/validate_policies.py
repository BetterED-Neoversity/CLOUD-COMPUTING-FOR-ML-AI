"""Validate every IAM policy of core with IAM Access Analyzer (free).

Reads `terraform output -json policy_documents`, writes each policy into
evidence/policies/<name>.json and the findings into evidence/access-analyzer.json.
Exits with 1 if any finding is ERROR or SECURITY_WARNING.
"""
import json
import subprocess
import sys
from pathlib import Path

EVIDENCE = Path("evidence")
TRUST_TYPE = "AWS::IAM::AssumeRolePolicyDocument"


def aws(*args):
    return json.loads(subprocess.run(["aws", *args, "--output", "json"], check=True, capture_output=True, text=True).stdout)


def main():
    raw = subprocess.run(["terraform", "-chdir=core", "output", "-json", "policy_documents"],
                         check=True, capture_output=True, text=True).stdout
    documents = json.loads(raw)
    (EVIDENCE / "policies").mkdir(parents=True, exist_ok=True)

    report, blocking = {}, 0
    for name, document in sorted(documents.items()):
        path = EVIDENCE / "policies" / f"{name}.json"
        path.write_text(json.dumps(json.loads(document), indent=2) + "\n", encoding="utf-8")
        args = ["accessanalyzer", "validate-policy", "--policy-document", f"file://{path}"]
        if name.endswith("-trust"):
            args += ["--policy-type", "RESOURCE_POLICY", "--validate-policy-resource-type", TRUST_TYPE]
        else:
            args += ["--policy-type", "IDENTITY_POLICY"]
        findings = aws(*args)["findings"]
        report[name] = [{k: f[k] for k in ("findingType", "issueCode", "findingDetails")} for f in findings]
        bad = [f for f in findings if f["findingType"] in ("ERROR", "SECURITY_WARNING")]
        blocking += len(bad)
        print(f"{name}: {len(findings)} findings, {len(bad)} ERROR or SECURITY_WARNING")

    (EVIDENCE / "access-analyzer.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 1 if blocking else 0


if __name__ == "__main__":
    sys.exit(main())
