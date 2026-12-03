"""make start: the state homework 2 starts from, created or recognised, safe to repeat.

    make start OWNER=<nick> ALERT_EMAIL=<e-mail you read>
    make ingest-image LAMBDA_VERSION=0.2.1

Every step prints `do:` or `skip:`; the result is evidence/start-state.json.
It never deletes anything and never applies over a stack that differs from the files of this folder.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
MONTHS = ["2024-10", "2024-11", "2024-12"]
JANUARY = "2025-01"
DATASET_VERSION = "green-2024q4-start"
TLC_URL = "https://d37ci6vzurychx.cloudfront.net/trip-data"
THROTTLED = re.compile(r"Throttl|TooManyRequests|Rate exceeded|SlowDown")
NOT_FOUND = re.compile(r"404|Not Found|NoSuchKey|NoSuchBucket|ImageNotFoundException")


def run(args, cwd=None, stream=False, text_in=None):
    """(status, stdout, stderr) of a command; stream=True lets its output through to the terminal."""
    if stream:
        done = subprocess.run(args, cwd=cwd, input=text_in, text=True)
        return done.returncode, "", ""
    done = subprocess.run(args, cwd=cwd, input=text_in, capture_output=True, text=True)
    return done.returncode, done.stdout, done.stderr


def die(message):
    sys.exit(f"start: {message}")


def last_line(text):
    lines = [line for line in (text or "").strip().splitlines() if line.strip()]
    return lines[-1] if lines else "no answer"


class Start:
    def __init__(self, args, sh=run, sleep=time.sleep, root=HERE):
        self.a, self.sh, self.sleep, self.root = args, sh, sleep, Path(root)
        self.core = (self.root / args.core).resolve() if not Path(args.core).is_absolute() else Path(args.core)
        self.ingest = self.root / "ingest"
        self.state = {}

    # ---------------------------------------------------------------- small helpers
    def say(self, kind, text):
        print(f"{kind + ':':7} {text}", flush=True)

    def aws(self, *args, ok_not_found=False):
        rc, out, err = self.sh(["aws", *args])
        if rc == 0:
            return out
        if ok_not_found and NOT_FOUND.search(err):
            return None
        die(f"aws {args[0]} {args[1]} failed: {last_line(err)}")

    def terraform(self, *args, stream=False):
        return self.sh(["terraform", f"-chdir={self.ingest}", *args], stream=stream)

    def head(self, bucket, key):
        out = self.aws("s3api", "head-object", "--bucket", bucket, "--key", key, "--output", "json", ok_not_found=True)
        return None if out is None else json.loads(out or "{}")

    def put_new(self, bucket, key, path):
        """Upload only when the key is free (If-None-Match). True when this call wrote it."""
        rc, _, err = self.sh(["aws", "s3api", "put-object", "--bucket", bucket, "--key", key, "--body", str(path),
                              "--if-none-match", "*", "--output", "json"])
        if rc == 0:
            return True
        if "PreconditionFailed" in err or "(412)" in err:
            return False
        die(f"aws s3api put-object {key} failed: {last_line(err)}")

    def retry_throttled(self, cmd, what):
        for attempt in range(5):
            rc, out, err = self.sh(cmd)
            if rc == 0:
                return out
            if not THROTTLED.search(out + err) or attempt == 4:
                die(f"{what} failed: {last_line(err or out)}")
            wait = 15 * 2 ** attempt
            self.say("wait", f"{what}: AWS says too many requests, again in {wait} s")
            self.sleep(wait)

    # ---------------------------------------------------------------- 1. guards
    def guards(self):
        a = self.a
        if not re.fullmatch(r"[a-z0-9]+", a.owner or ""):
            die("set your nick (lowercase letters and digits): make start OWNER=<nick>")
        if os.environ.get("AWS_REGION", "us-east-1") != "us-east-1":
            die(f"AWS_REGION is {os.environ['AWS_REGION']}: the course works in us-east-1 only")
        rc, out, err = self.sh(["terraform", f"-chdir={self.core}", "output", "-json"])
        values = json.loads(out) if rc == 0 and out.strip() else {}
        if not {"buckets", "roles", "ecr_repository_url"} <= set(values):
            die("homework 1 is not finished (core has no outputs): run make up in ../dz1-iac-containers, then make start again")
        self.core_out = {k: v["value"] for k, v in values.items()}
        role = self.core_out["roles"]["lambda_validator"].rsplit("/", 1)[-1]
        self.core_prefix = role.removesuffix("-lambda-validator")
        self.ecr_url = self.core_out["ecr_repository_url"]
        rc, out, err = self.sh(["aws", "sts", "get-caller-identity", "--query", "Account", "--output", "text"])
        if rc != 0 or not out.strip():
            die("no AWS session: aws login --profile course-login, make aws-profile OWNER=<nick> in the repository root, export AWS_PROFILE=course")
        self.account = out.strip()
        rc, out, err = self.sh([sys.executable, str(self.root / "scripts" / "preflight.py")])
        checks = [line for line in out.splitlines() if "CHECK:" in line]
        if rc != 0 or checks:
            die("core of homework 1 is not ready for the validator: " + "; ".join(checks or [last_line(err)]))
        self.boundary = self.a.boundary_arn
        if not self.boundary:
            rc, out, err = self.sh([self.a.platform_value, "boundary"])
            if rc != 0:
                die(f"scripts/platform_value.sh boundary failed: {last_line(err)}")
            self.boundary = out.strip()
        self.prefix = self.a.name_prefix or self.core_prefix
        if self.prefix != self.core_prefix:
            die(f"name prefix {self.prefix} is not the prefix of core ({self.core_prefix}): the validator role belongs to core")
        masked = re.sub(r"\d", "*", self.account)
        self.say("ok", f"owner {a.owner}, prefix {self.prefix}, account {masked}, boundary {'set' if self.boundary else 'none'}")

    # ---------------------------------------------------------------- 2. data
    def download(self):
        raw = self.root / "data" / "raw"
        raw.mkdir(parents=True, exist_ok=True)
        for month in MONTHS + [JANUARY]:
            path = raw / f"green_tripdata_{month}.parquet"
            if path.exists() and path.stat().st_size > 0:
                self.say("skip", f"data/raw/{path.name}")
                continue
            tmp = path.with_suffix(".part")
            rc, _, err = self.sh(["curl", "-sSfL", "-o", str(tmp), f"{TLC_URL}/{path.name}"])
            if rc != 0:
                die(f"download of {path.name} failed: {last_line(err)}")
            tmp.replace(path)
            self.say("do", f"data/raw/{path.name}")

    # ---------------------------------------------------------------- 3-4. backend, case
    def init(self):
        text = (self.core / "backend.hcl").read_text(encoding="utf-8")
        new = re.sub(r"(?m)^key\s*=.*$", 'key    = "ingest/terraform.tfstate"', text)
        self.state_bucket = (re.search(r'(?m)^bucket\s*=\s*"([^"]+)"', text) or die("core/backend.hcl has no bucket line")).group(1)
        backend = self.ingest / "backend.hcl"
        if not backend.exists() or backend.read_text(encoding="utf-8") != new:
            backend.write_text(new, encoding="utf-8")
            self.say("do", "ingest/backend.hcl")
        else:
            self.say("skip", "ingest/backend.hcl")
        rc, out, err = self.terraform("init", "-backend-config=backend.hcl", "-input=false", "-reconfigure", "-no-color")
        if rc != 0:
            die(f"terraform init of ingest failed: {last_line(err or out)}")
        rc, out, err = self.terraform("output", "-json")
        if rc != 0:
            die(f"cannot read the state of ingest: {last_line(err)}")
        self.outputs = {k: v["value"] for k, v in json.loads(out or "{}").items()}
        self.case = "A" if "validator" in self.outputs else "B"
        self.say("ok", "case A: the stack ingest exists, it is kept as it is" if self.case == "A"
                 else "case B: no stack ingest yet, it is created")

    # ---------------------------------------------------------------- 5. tfvars
    def alert_email(self):
        if self.a.alert_email:
            return self.a.alert_email
        if self.case == "A":
            topic = self.outputs["alerts"]["topic_arn"]
            out = self.aws("sns", "list-subscriptions-by-topic", "--topic-arn", topic, "--query",
                           "Subscriptions[?Protocol=='email'].Endpoint | [0]", "--output", "text")
            found = out.strip()
            return "" if found in ("", "None") else found
        die("set the e-mail the alarm letter goes to: make start OWNER=<nick> ALERT_EMAIL=<e-mail you read>")

    def tfvars(self):
        path = self.ingest / "terraform.tfvars"
        if path.exists() and path.read_text(encoding="utf-8").strip():
            self.say("skip", "ingest/terraform.tfvars (yours stays as it is)")
            return
        rows = [("owner", f'"{self.a.owner}"'), ("state_bucket", f'"{self.state_bucket}"'),
                ("alert_email", f'"{self.alert_email()}"'), ("name_prefix", f'"{self.prefix}"')]
        if self.boundary:
            rows += [("permissions_boundary_arn", f'"{self.boundary}"'), ("manage_account_level", "false")]
        width = max(len(k) for k, _ in rows)
        path.write_text("".join(f"{k.ljust(width)} = {v}\n" for k, v in rows), encoding="utf-8")
        self.say("do", "ingest/terraform.tfvars")

    # ---------------------------------------------------------------- 6. image
    def source_tag(self):
        """lambda-dz2-<12 hex of the content of tlc-prep that goes into the image>."""
        base = self.root / "tlc-prep"
        files = [base / "Dockerfile", base / "pyproject.toml", *base.glob("requirements*.txt"), *(base / "src").rglob("*")]
        digest = hashlib.sha256()
        for p in sorted(f for f in files if f.is_file() and "__pycache__" not in f.parts and f.suffix != ".pyc"):
            digest.update(p.relative_to(base).as_posix().encode() + b"\0" + p.read_bytes() + b"\0")
        return "lambda-dz2-" + digest.hexdigest()[:12]

    def digest_of(self, tag):
        out = self.aws("ecr", "describe-images", "--repository-name", self.ecr_url.split("/", 1)[1], "--image-ids",
                       f"imageTag={tag}", "--query", "imageDetails[0].imageDigest", "--output", "text", ok_not_found=True)
        found = (out or "").strip()
        return None if found in ("", "None") else found

    def ensure_image(self, tag, reuse):
        """The image URI by digest; builds and pushes only when the tag is not in ECR."""
        digest = self.digest_of(tag)
        if digest:
            if not reuse:
                die(f"{tag} is in ECR already and tags are immutable: use a new LAMBDA_VERSION")
            self.say("skip", f"image {tag} is in ECR")
        else:
            self.say("do", f"build and push {tag} (the first build takes a few minutes)")
            local = f"tlc-prep:{tag}"
            host = self.ecr_url.split("/", 1)[0]
            build = ["docker", "buildx", "build", "--platform", "linux/amd64", "--provenance=false", "--target", "lambda",
                     "-t", local, "--load", str(self.root / "tlc-prep")]
            if self.sh(build, stream=True)[0] != 0:
                die("docker buildx build failed: is Docker running?")
            rc, password, err = self.sh(["aws", "ecr", "get-login-password"])
            if rc != 0:
                die(f"aws ecr get-login-password failed: {last_line(err)}")
            if self.sh(["docker", "login", "--username", "AWS", "--password-stdin", host], text_in=password)[0] != 0:
                die("docker login to ECR failed")
            if self.sh(["docker", "tag", local, f"{self.ecr_url}:{tag}"])[0] != 0:
                die("docker tag failed")
            if self.sh(["docker", "push", f"{self.ecr_url}:{tag}"], stream=True)[0] != 0:
                # another run pushed the same content a moment ago: its digest is what we need
                if not self.digest_of(tag):
                    die(f"docker push of {tag} failed")
            digest = self.digest_of(tag)
            if not digest:
                die(f"{tag} is not in ECR after the push")
        return f"{self.ecr_url}@{digest}"

    def write_image_vars(self, uri):
        path = self.ingest / "image.auto.tfvars"
        text = f'lambda_image_uri = "{uri}"\n'
        if path.exists() and path.read_text(encoding="utf-8") == text:
            self.say("skip", "ingest/image.auto.tfvars")
        else:
            path.write_text(text, encoding="utf-8")
            self.say("do", "ingest/image.auto.tfvars")

    def image(self):
        if self.case == "A":
            uri = self.outputs["validator"]["image_uri"]
            if not re.search(r"@sha256:[0-9a-f]{64}$", uri):
                die("the running validator uses an image by tag, not by digest: ask the mentor")
            self.say("skip", "image: the function keeps its digest, nothing is built")
        else:
            uri = self.ensure_image(self.source_tag(), reuse=True)
        self.image_uri = uri
        self.write_image_vars(uri)

    # ---------------------------------------------------------------- 7. plan / apply
    def plan(self):
        rc, out, err = self.terraform("plan", "-input=false", "-detailed-exitcode", "-no-color", "-out=tfplan")
        if rc == 1:
            die(f"terraform plan of ingest failed: {last_line(err or out)}")
        plan = self.ingest / "tfplan"
        if rc == 0:
            self.say("skip", "terraform plan: no changes")
        elif self.case == "A":
            shown = self.terraform("show", "-no-color", "tfplan")[1]
            lines = [l.strip() for l in shown.splitlines() if l.startswith("  # ") or l.startswith("Plan:")]
            plan.unlink(missing_ok=True)
            die("the stack ingest differs from the files in ingest/ (a hand-edited queue.tf or lambda.tf, another schema_version "
                "or a changed tfvars). Nothing was applied. The plan wants:\n  " + "\n  ".join(lines[:12]) +
                "\nread them: if they are your own work of the homework, go on with it; if not, copy ingest/ back from the repository")
        else:
            self.say("do", "terraform apply of ingest (about 3 minutes)")
            if self.terraform("apply", "-input=false", "tfplan", stream=True)[0] != 0:
                die("terraform apply of ingest failed: read its message above, then make start again (it continues)")
            rc, out, err = self.terraform("output", "-json")
            self.outputs = {k: v["value"] for k, v in json.loads(out or "{}").items()}
            if self.a.alert_email:
                self.say("ok", f"AWS sent a confirmation letter to {self.a.alert_email}: click «Confirm subscription» in it")
        plan.unlink(missing_ok=True)

    # ---------------------------------------------------------------- 8. raw and validated
    def manifest_key(self, month):
        return f"validated/manifests/green/{month}.json"

    def raw_months(self):
        bucket = self.outputs["data_bucket"]
        self.bucket = bucket
        self.raw = {}
        for month in MONTHS:
            key = f"raw/green_tripdata_{month}.parquet"
            path = self.root / "data" / "raw" / f"green_tripdata_{month}.parquet"
            if self.head(bucket, key):
                self.raw[month] = "was there"
                self.say("skip", f"s3://…/{key}")
            elif self.put_new(bucket, key, path):
                self.raw[month] = "uploaded"
                self.say("do", f"s3://…/{key}")
            else:
                self.raw[month] = "was there"
                self.say("skip", f"s3://…/{key}")
        pending = [m for m in MONTHS if not self.head(bucket, self.manifest_key(m))]
        for _ in range(self.a.wait_seconds // 10):
            if not pending:
                break
            self.say("wait", f"the validator works on {', '.join(pending)} (the queue takes a few seconds per file)")
            self.sleep(10)
            pending = [m for m in pending if not self.head(bucket, self.manifest_key(m))]
        if pending:
            self.say("do", f"no manifest of {', '.join(pending)} yet: the same validator runs on your laptop (scripts/checkpoint.py)")
            rc = self.sh([sys.executable, str(self.root / "scripts" / "checkpoint.py"), "--core", str(self.core),
                          "--months", *pending], stream=True)[0]
            if rc != 0:
                die("scripts/checkpoint.py failed: read its message above")
            pending = [m for m in pending if not self.head(bucket, self.manifest_key(m))]
        if pending:
            die(f"no monthly manifest of {', '.join(pending)}: the files are quarantined or the validator is failing; "
                "read validated/ and quarantine/ in the bucket and the log group of the validator")
        self.say("ok", "monthly manifests of October-December are there")

    # ---------------------------------------------------------------- 9. dataset version
    def covering_manifest(self):
        listed = self.aws("s3api", "list-objects-v2", "--bucket", self.bucket, "--prefix", "curated/manifests/green/",
                          "--query", "Contents[].Key", "--output", "json")
        keys = sorted(json.loads(listed or "null") or [])
        found = []
        for key in keys:
            body = self.aws("s3", "cp", f"s3://{self.bucket}/{key}", "-")
            manifest = json.loads(body)
            if {m["month"] for m in manifest.get("months", [])} == set(MONTHS):
                found.append((manifest.get("dataset_version", key), key))
        for version, key in found:
            if version == DATASET_VERSION:
                return version, key
        return found[-1] if found else (None, None)

    def dataset(self):
        version, key = self.covering_manifest()
        if version:
            self.say("skip", f"dataset version {version}")
        else:
            version, key = DATASET_VERSION, f"curated/manifests/green/{DATASET_VERSION}.json"
            lake = [sys.executable, str(self.root / "scripts" / "lake.py")]
            months = ["--months", *MONTHS, "--version", version]
            self.say("do", f"CTAS of October-December into curated/green/{version}/")
            self.retry_throttled([*lake, "curate", *months], "make curate")
            self.say("do", f"dataset manifest {key}")
            self.retry_throttled([*lake, "dataset-version", *months], "make dataset-version")
        self.dataset_version, self.dataset_key = version, key

    # ---------------------------------------------------------------- 10. January
    def january(self):
        key = f"raw/green_tripdata_{JANUARY}.parquet"
        if self.head(self.bucket, key):
            self.january_state = "was there"
            self.say("skip", f"s3://…/{key}")
        else:
            path = self.root / "data" / "raw" / f"green_tripdata_{JANUARY}.parquet"
            if self.put_new(self.bucket, key, path):
                self.january_state = "uploaded"
                self.say("do", f"s3://…/{key} (the validator quarantines it at schema v1)")
            else:
                self.january_state = "was there"
                self.say("skip", f"s3://…/{key}")

    # ---------------------------------------------------------------- 11. state
    def write_state(self):
        evidence = self.root / "evidence"
        evidence.mkdir(exist_ok=True)
        state = {"case": self.case, "owner": self.a.owner, "name_prefix": self.prefix, "data_bucket": self.bucket,
                 "validator": self.outputs.get("validator"), "queue": self.outputs.get("queue"),
                 "athena": self.outputs.get("athena"), "lambda_image_uri": self.image_uri,
                 "dataset_version": self.dataset_version, "dataset_manifest_key": self.dataset_key,
                 "raw": {**self.raw, JANUARY: self.january_state}}
        (evidence / "start-state.json").write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
        masked = re.sub(r"\d{12}", "************", json.dumps(state, indent=2))
        print("\nevidence/start-state.json:\n" + masked)
        print("\nCost (розрахунок, not a bill line): the stack costs about $0.2 a month while it stays "
              "(alarm $0.10, queue polling up to $0.10, ECR storage cents); the validator and Athena runs of this start are under $0.01.")

    def go(self):
        self.guards()
        self.download()
        self.init()
        self.tfvars()
        self.image()
        self.plan()
        self.raw_months()
        self.dataset()
        self.january()
        self.write_state()

    def image_only(self):
        self.guards_core_only()
        self.write_image_vars(self.ensure_image(self.a.tag, reuse=False))

    def guards_core_only(self):
        rc, out, err = self.sh(["terraform", f"-chdir={self.core}", "output", "-raw", "ecr_repository_url"])
        if rc != 0 or not out.strip():
            die("homework 1 is not finished (core has no ecr_repository_url): run make up in ../dz1-iac-containers")
        self.ecr_url = out.strip()
        if not self.a.tag or not re.fullmatch(r"lambda-[A-Za-z0-9._-]+", self.a.tag):
            die("the tag has the form lambda-<version>, e.g. make ingest-image LAMBDA_VERSION=0.2.1")


def parse(argv):
    p = argparse.ArgumentParser(prog="python scripts/start.py", description=__doc__.splitlines()[0])
    p.add_argument("command", nargs="?", choices=["start", "image"], default="start",
                   help="start (default): the whole state; image: only build and push one Lambda image tag")
    p.add_argument("--owner", default=os.environ.get("OWNER", ""), help="your nick (lowercase letters and digits)")
    p.add_argument("--core", default="../dz1-iac-containers/core", help="the stack core of homework 1")
    p.add_argument("--platform-value", default="../../scripts/platform_value.sh")
    p.add_argument("--alert-email", default="", help="where the alarm letter goes (needed when the stack does not exist yet)")
    p.add_argument("--name-prefix", default="", help="only the prefix of core is possible; here for the same interface as the other stacks")
    p.add_argument("--boundary-arn", default="", help="permissions boundary; by default scripts/platform_value.sh boundary")
    p.add_argument("--tag", default="", help="image: the tag, lambda-<version>")
    p.add_argument("--wait-seconds", type=int, default=300, help="how long to wait for the Lambda before the laptop validates")
    return p.parse_args(argv)


def main(argv=None, sh=run, sleep=time.sleep, root=HERE):
    os.environ.setdefault("AWS_RETRY_MODE", "adaptive")  # many students start in the same minute
    os.environ.setdefault("AWS_MAX_ATTEMPTS", "10")
    args = parse(argv)
    start = Start(args, sh=sh, sleep=sleep, root=root)
    start.image_only() if args.command == "image" else start.go()


if __name__ == "__main__":
    main()
