"""What Topic 3 takes from homework 1 (stack core of Topic 2), checked before make up.

    python scripts/preflight.py

Every line ends with «ok» or «CHECK: …». A CHECK here becomes an AccessDenied or
`version_id: null` in the validator later, so fix core first. The name prefix comes
from the role of core (`<prefix>-lambda-validator`), so the check needs no
ingest/terraform.tfvars yet and prints the prefix to write there.
"""
import argparse
import json
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
CORE = HERE.parent.parent / "homework" / "dz1-iac-containers" / "core"


def aws(*args):
    done = subprocess.run(["aws", *args, "--output", "json"], capture_output=True, text=True)
    if done.returncode != 0:
        print(f"CHECK: cannot read ({args[0]} {args[1]}): {done.stderr.strip().splitlines()[-1] if done.stderr.strip() else 'no answer'}"
              " — AccessDenied for your role or an expired login (aws login --profile course-login, or aws login in your own account)?")
        return None
    return json.loads(done.stdout) if done.stdout.strip() else None


def role_grants(documents, bucket):
    """(reads raw/, writes validated/ and quarantine/) from the inline policy documents of the role."""
    reads, writes = False, set()
    for doc in documents:
        for st in doc.get("Statement", []):
            actions = st["Action"] if isinstance(st["Action"], list) else [st["Action"]]
            resources = st["Resource"] if isinstance(st["Resource"], list) else [st["Resource"]]
            if st.get("Effect") != "Allow":
                continue
            for r in resources:
                if "s3:GetObject" in actions and r == f"arn:aws:s3:::{bucket}/raw/*":
                    reads = True
                if "s3:PutObject" in actions and r in (f"arn:aws:s3:::{bucket}/validated/*", f"arn:aws:s3:::{bucket}/quarantine/*"):
                    writes.add(r.rsplit("/", 2)[-2])
    return reads, writes == {"validated", "quarantine"}


def main():
    argparse.ArgumentParser(description=__doc__.splitlines()[0]).parse_args()
    out = json.loads(subprocess.run(["terraform", f"-chdir={CORE}", "output", "-json"], check=True,
                                    capture_output=True, text=True).stdout)
    bucket = out["buckets"]["value"]["data"]
    role = out["roles"]["value"]["lambda_validator"].rsplit("/", 1)[-1]
    prefix = role.removesuffix("-lambda-validator")
    print(f"name_prefix of core: {prefix}")

    names = (aws("iam", "list-role-policies", "--role-name", role) or {}).get("PolicyNames", [])
    docs = [(aws("iam", "get-role-policy", "--role-name", role, "--policy-name", n) or {}).get("PolicyDocument", {}) for n in names]
    reads, writes = role_grants(docs, bucket)
    print(f"role {role} reads raw/: {'ok' if reads else 'CHECK: finish the S3 part of its policy (homework 1)'}")
    print(f"role {role} writes validated/ and quarantine/: {'ok' if writes else 'CHECK: finish the S3 part of its policy (homework 1)'}")

    status = (aws("s3api", "get-bucket-versioning", "--bucket", bucket) or {}).get("Status")
    print(f"versioning of {bucket}: {status} — {'ok' if status == 'Enabled' else 'CHECK: manifests need VersionId'}")

    group = f"/aws/lambda/{prefix}-validator"
    found = aws("logs", "describe-log-groups", "--log-group-name-prefix", group, "--query", "logGroups[0].retentionInDays")
    print(f"log group {group}: {'ok, ' + str(found) + ' days' if found else 'CHECK: missing — finish the log groups of core (homework 1)'}")


if __name__ == "__main__":
    main()
