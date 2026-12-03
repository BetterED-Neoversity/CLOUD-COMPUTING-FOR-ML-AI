"""Backup path of homework 5 without AWS: a local check of the IAM policies of the course,
in place of IAM Access Analyzer.

    python scripts/policy_lint.py

Reads the policy files of Topics 2-9 in this repository (policies/*.json and *.json.tftpl, with
Terraform placeholders filled by dummy values) and reports, per statement:
- WILDCARD_ACTION: "*" or "<service>:*" in Action;
- WILDCARD_RESOURCE: "*" in Resource for an action that is not a read or a list;
- TRUST_WITHOUT_SOURCE: a service principal in a trust policy without aws:SourceAccount or aws:SourceArn.
Writes evidence/policy-lint.json. It is a substitute: Access Analyzer knows far more checks.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVIDENCE, HERE  # noqa: E402

READ_PREFIXES = ("Get", "List", "Describe", "Head", "Lookup", "Search", "Retrieve", "Validate")


def render(text):
    """Fill a Terraform template with dummy values: a placeholder outside a JSON string becomes "x"
    (a list for *_arns), one inside a string becomes x; %{ if } bodies are kept."""
    text = re.sub(r"%\{[^}]*\}", "", text)

    def fill(match):
        inside = text[:match.start()].count('"') % 2 == 1
        if inside:
            return "x"
        return '["x"]' if match.group(1).endswith("arns") else '"x"'

    return re.sub(r"\$\{([a-z_]+)\}", fill, text)


def as_list(value):
    return value if isinstance(value, list) else [value]


def lint(document):
    findings = []
    for statement in document.get("Statement", []):
        sid = statement.get("Sid", "")
        actions = as_list(statement.get("Action", []))
        if any(a == "*" or a.endswith(":*") for a in actions):
            findings.append({"sid": sid, "code": "WILDCARD_ACTION", "actions": actions})
        if "*" in as_list(statement.get("Resource", [])) and \
                any(not a.split(":")[-1].startswith(READ_PREFIXES) for a in actions if ":" in a):
            findings.append({"sid": sid, "code": "WILDCARD_RESOURCE", "actions": actions})
        principal = statement.get("Principal", {})
        if isinstance(principal, dict) and "Service" in principal and "sts:AssumeRole" in actions:
            condition = json.dumps(statement.get("Condition", {}))
            if "aws:SourceAccount" not in condition and "aws:SourceArn" not in condition:
                findings.append({"sid": sid, "code": "TRUST_WITHOUT_SOURCE", "principal": principal["Service"]})
    return findings


def main():
    report = {}
    for path in sorted(HERE.parent.glob("t0*/**/policies/*")):
        if path.suffix not in (".json", ".tftpl"):
            continue
        try:
            document = json.loads(render(path.read_text(encoding="utf-8")))
        except json.JSONDecodeError:
            report[str(path.relative_to(HERE.parent))] = [{"code": "NOT_PARSED"}]
            continue
        report[str(path.relative_to(HERE.parent))] = lint(document)
    EVIDENCE.mkdir(exist_ok=True)
    (EVIDENCE / "policy-lint.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    total = sum(len(v) for v in report.values())
    print(f"{len(report)} policies, {total} findings → evidence/policy-lint.json")


if __name__ == "__main__":
    main()
