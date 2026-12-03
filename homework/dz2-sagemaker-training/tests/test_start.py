"""make start without AWS: scripts/start.py against a fake runner of terraform, aws, docker and curl."""
import json
import re
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import start  # noqa: E402

ACCOUNT = "111122223333"
ECR = f"{ACCOUNT}.dkr.ecr.us-east-1.amazonaws.com/tlc-prep"
DIGEST = "sha256:" + "a" * 64
CORE_OUT = {
    "buckets": {"value": {"data": "tlc-data"}},
    "roles": {"value": {"lambda_validator": f"arn:aws:iam::{ACCOUNT}:role/tlc-ann-lambda-validator"}},
    "ecr_repository_url": {"value": ECR},
}
INGEST_OUT = {
    "data_bucket": "tlc-data",
    "validator": {"function_name": "tlc-ann-validator", "image_uri": f"{ECR}@{DIGEST}"},
    "queue": {"url": "q"},
    "alerts": {"topic_arn": f"arn:aws:sns:us-east-1:{ACCOUNT}:tlc-ann-alerts", "alarm_name": "a"},
    "athena": {"workgroup": "w", "database": "d", "tables": {}},
}


class Fake:
    """The world of one student: S3 keys, ECR tags and the state of the stack ingest."""

    def __init__(self, tmp, ingest_exists=False, lambda_works=True, plan_rc=None, email="ann@example.com"):
        self.tmp, self.calls = tmp, []
        self.ingest_out = dict(INGEST_OUT) if ingest_exists else {}
        self.s3, self.manifests, self.ecr = set(), {}, {}
        self.lambda_works, self.email = lambda_works, email
        self.plan_rc = plan_rc if plan_rc is not None else (0 if ingest_exists else 2)
        self.core_out = CORE_OUT

    def names(self):
        return [" ".join(c[:3]) for c in self.calls]

    def count(self, text):
        return sum(text in " ".join(c) for c in self.calls)

    def validate(self, month):
        self.s3.add(f"validated/manifests/green/{month}.json")

    def __call__(self, args, cwd=None, stream=False, text_in=None):
        self.calls.append([str(a) for a in args])
        a = [str(x) for x in args]
        if a[0] == "terraform":
            return self.terraform(a)
        if a[0] == "aws":
            return self.aws(a)
        if a[0] == "docker":
            if a[1] == "push":
                self.ecr[a[2].rsplit(":", 1)[1]] = DIGEST
            return 0, "", ""
        if a[0] == "curl":
            Path(a[a.index("-o") + 1]).write_bytes(b"parquet")
            return 0, "", ""
        if a[0].endswith("platform_value.sh"):
            return 0, f"arn:aws:iam::{ACCOUNT}:policy/boundary\n", ""
        if a[0] == sys.executable:
            return self.script(a)
        raise AssertionError(f"unexpected command {a}")

    def terraform(self, a):
        if a[1].endswith("core"):
            return 0, json.dumps(self.core_out), ""
        verb = a[2]
        if verb == "output":
            return 0, json.dumps({k: {"value": v} for k, v in self.ingest_out.items()}), ""
        if verb == "plan":
            return self.plan_rc, "", ""
        if verb == "show":
            return 0, "  # aws_sqs_queue.x will be updated in-place\nPlan: 0 to add, 1 to change, 0 to destroy.\n", ""
        if verb == "apply":
            self.ingest_out = dict(INGEST_OUT)
            return 0, "", ""
        return 0, "", ""  # init

    def aws(self, a):
        service, verb = a[1], a[2]
        if service == "sts":
            return 0, ACCOUNT + "\n", ""
        if service == "ecr" and verb == "get-login-password":
            return 0, "password", ""
        if service == "ecr":
            tag = a[a.index("--image-ids") + 1].split("=")[1]
            if tag in self.ecr:
                return 0, self.ecr[tag] + "\n", ""
            # what AWS CLI v2 prints for a tag that is not in the repository
            return 254, "", (f"aws: [ERROR]: An error occurred (ImageNotFoundException) when calling the DescribeImages "
                             f"operation: The image with imageId {{imageDigest:'null', imageTag:'{tag}'}} does not exist "
                             f"within the repository with name 'tlc-prep' in the registry with id '{ACCOUNT}'\n")
        if service == "sns":
            return 0, (self.email or "None") + "\n", ""
        key = a[a.index("--key") + 1] if "--key" in a else None
        if verb == "head-object":
            return (0, '{"ContentLength": 1}', "") if key in self.s3 else (254, "", "An error occurred (404) when calling the HeadObject operation: Not Found")
        if verb == "put-object":
            if key in self.s3:
                return 254, "", "An error occurred (PreconditionFailed) (412)"
            self.s3.add(key)
            if self.lambda_works and key.startswith("raw/") and "2025-01" not in key:
                self.validate(key.split("_")[-1].removesuffix(".parquet"))
            return 0, "{}", ""
        if verb == "list-objects-v2":
            return 0, json.dumps(sorted(self.manifests) or None), ""
        if (service, verb) == ("s3", "cp"):
            return 0, json.dumps(self.manifests[a[3].split("/", 3)[3]]), ""
        raise AssertionError(f"unexpected aws call {a}")

    def script(self, a):
        name = Path(a[1]).name
        if name == "preflight.py":
            return 0, "", ""
        if name == "checkpoint.py":
            for month in a[a.index("--months") + 1:]:
                self.validate(month)
        if name == "lake.py" and a[2] == "dataset-version":
            version = a[a.index("--version") + 1]
            months = a[a.index("--months") + 1:a.index("--version")]
            self.manifests[f"curated/manifests/green/{version}.json"] = {"dataset_version": version, "months": [{"month": m} for m in months]}
        return 0, "", ""


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "ingest").mkdir()
    (tmp_path / "core").mkdir()
    (tmp_path / "core" / "backend.hcl").write_text('bucket = "state-bucket"\nkey    = "core/terraform.tfstate"\nregion = "us-east-1"\n')
    lib = tmp_path / "tlc-prep"
    (lib / "src" / "tlc_prep").mkdir(parents=True)
    (lib / "Dockerfile").write_text("FROM scratch\n")
    (lib / "pyproject.toml").write_text("[project]\nname='x'\n")
    (lib / "src" / "tlc_prep" / "a.py").write_text("A = 1\n")
    return tmp_path


def run(folder, fake, *extra):
    argv = ["--owner", "ann", "--core", str(folder / "core"), "--platform-value", "platform_value.sh", "--wait-seconds", "30", *extra]
    start.main(argv, sh=fake, sleep=lambda s: None, root=folder)


def test_case_b_creates_the_stack_with_a_content_tag(folder, capsys):
    fake = Fake(folder, lambda_works=True)
    run(folder, fake, "--alert-email", "ann@example.com")
    tag = start.Start(start.parse(["--owner", "ann"]), root=folder).source_tag()
    assert tag.startswith("lambda-dz2-") and len(tag) == len("lambda-dz2-") + 12
    assert fake.count("docker buildx build") == 1 and fake.count("docker push") == 1
    assert fake.count("terraform -chdir=" + str(folder / "ingest") + " apply") == 1
    assert f'lambda_image_uri = "{ECR}@{DIGEST}"' in (folder / "ingest" / "image.auto.tfvars").read_text()
    assert re.search(r'alert_email\s+= "ann@example.com"', (folder / "ingest" / "terraform.tfvars").read_text())
    assert 'key    = "ingest/terraform.tfstate"' in (folder / "ingest" / "backend.hcl").read_text()
    assert {"raw/green_tripdata_2024-10.parquet", "raw/green_tripdata_2025-01.parquet"} <= fake.s3
    state = json.loads((folder / "evidence" / "start-state.json").read_text())
    assert state["case"] == "B" and state["raw"]["2025-01"] == "uploaded"
    assert ACCOUNT not in capsys.readouterr().out


def test_a_second_start_changes_nothing(folder):
    fake = Fake(folder, lambda_works=True)
    run(folder, fake, "--alert-email", "ann@example.com")
    again = Fake(folder, ingest_exists=True, lambda_works=True)
    again.s3, again.manifests, again.ecr = fake.s3, fake.manifests, fake.ecr
    run(folder, again)
    assert again.count("docker") == 0 and again.count("apply") == 0 and again.count("put-object") == 0
    assert again.count("lake.py") == 0
    assert json.loads((folder / "evidence" / "start-state.json").read_text())["case"] == "A"


def test_case_a_keeps_the_digest_and_takes_the_email_from_the_alarm_topic(folder):
    fake = Fake(folder, ingest_exists=True)
    run(folder, fake)
    assert fake.count("docker") == 0
    assert f'"{ECR}@{DIGEST}"' in (folder / "ingest" / "image.auto.tfvars").read_text()
    assert re.search(r'alert_email\s+= "ann@example.com"', (folder / "ingest" / "terraform.tfvars").read_text())


def test_case_a_stops_when_the_plan_differs_and_applies_nothing(folder):
    fake = Fake(folder, ingest_exists=True, plan_rc=2)
    with pytest.raises(SystemExit) as stop:
        run(folder, fake)
    assert "Nothing was applied" in str(stop.value) and "aws_sqs_queue.x" in str(stop.value)
    assert fake.count("apply") == 0 and not (folder / "ingest" / "tfplan").exists()


def test_a_slow_lambda_is_replaced_by_the_same_validator_on_the_laptop(folder):
    fake = Fake(folder, lambda_works=False)
    run(folder, fake, "--alert-email", "ann@example.com")
    assert fake.count("checkpoint.py") == 1
    assert {f"validated/manifests/green/2024-{m}.json" for m in (10, 11, 12)} <= fake.s3


def test_case_b_needs_an_email(folder):
    with pytest.raises(SystemExit) as stop:
        run(folder, Fake(folder))
    assert "ALERT_EMAIL" in str(stop.value)


def test_an_unfinished_core_is_one_line(folder):
    fake = Fake(folder)
    fake.core_out = {}
    with pytest.raises(SystemExit) as stop:
        run(folder, fake, "--alert-email", "ann@example.com")
    assert "homework 1 is not finished" in str(stop.value) and "\n" not in str(stop.value)


def test_the_tag_follows_the_content_of_the_library(folder):
    args = start.parse(["--owner", "ann"])
    before = start.Start(args, root=folder).source_tag()
    assert before == start.Start(args, root=folder).source_tag()
    (folder / "tlc-prep" / "src" / "tlc_prep" / "a.py").write_text("A = 2\n")
    assert start.Start(args, root=folder).source_tag() != before


def test_ingest_image_refuses_an_existing_tag(folder):
    fake = Fake(folder)
    fake.ecr["lambda-0.2.1"] = DIGEST
    fake.core_out = CORE_OUT
    fake_sh = fake

    def sh(args, **kw):
        if args[:2] == ["terraform", f"-chdir={folder / 'core'}"] and "-raw" in args:
            return 0, ECR + "\n", ""
        return fake_sh(args, **kw)

    with pytest.raises(SystemExit) as stop:
        start.main(["image", "--core", str(folder / "core"), "--tag", "lambda-0.2.1"], sh=sh, sleep=lambda s: None, root=folder)
    assert "immutable" in str(stop.value) and fake.count("docker") == 0
