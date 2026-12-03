"""Shared helpers of the homework 5 scripts: the AWS CLI and the outputs of Terraform.

Every AWS call goes through the AWS CLI (`aws … --output json`), as in Topics 2-3, so the
course repository needs no boto3. Tests replace `aws` and `tf_output`.
"""
import csv
import json
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
EVIDENCE = HERE / "evidence"


def aws(*args):
    """Run `aws <args> --output json` and return the parsed answer ({} for an empty one)."""
    out = subprocess.run(["aws", *args, "--output", "json"], check=True, capture_output=True, text=True).stdout
    return json.loads(out) if out.strip() else {}


def tf_output(name, chdir="govern"):
    """One output of a Terraform stack of this folder, parsed from JSON."""
    raw = subprocess.run(["terraform", f"-chdir={HERE / chdir}", "output", "-json", name],
                         check=True, capture_output=True, text=True).stdout
    return json.loads(raw)


def rag_output(name):
    """One output of the rag stack of Topic 9 (it exists before govern is applied)."""
    return tf_output(name, chdir="../t09-llm-infra/rag")


def name_prefix():
    """TLC_NAME_PREFIX, else name_prefix of govern/terraform.tfvars, else «tlc» (own account)."""
    import os
    import re
    if os.environ.get("TLC_NAME_PREFIX"):
        return os.environ["TLC_NAME_PREFIX"]
    tfvars = HERE / "govern" / "terraform.tfvars"
    if tfvars.exists():
        m = re.search(r'^name_prefix\s*=\s*"([^"]+)"', tfvars.read_text(encoding="utf-8"), flags=re.M)
        if m:
            return m.group(1)
    return "tlc"


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows, fields):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
