"""make start, make env and the teardown with fake AWS clients: no account, no network, no terraform."""
import io
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import dz4lib as lib  # noqa: E402
import make_env  # noqa: E402
import start  # noqa: E402
import teardown  # noqa: E402

ACCOUNT = "111122223333"
DATA, MODELS, STATE = "tlc-data-ann", "tlc-models-ann", "tlc-tfstate-ann"
REPO = f"{ACCOUNT}.dkr.ecr.us-east-1.amazonaws.com/tlc-ann-prep"
BOUNDARY = f"arn:aws:iam::{ACCOUNT}:policy/tlc-platform-student-boundary"
STATS = {"numeric": {"pair_median_distance": {"q50": 1.9}}}


class ClientError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


def state(outputs, resources=1):
    return json.dumps({"outputs": {k: {"value": v} for k, v in outputs.items()}, "resources": [{}] * resources}).encode()


CORE = {"buckets": {"data": DATA, "models": MODELS}, "roles": {"sagemaker_job": f"arn:aws:iam::{ACCOUNT}:role/tlc-ann-job"},
        "ecr_repository_url": REPO}
INGEST = {"athena": {"workgroup": "wg", "database": "db", "tables": {"validated_green": "trips"}}}
SERVE = {"endpoint": {"name": "tlc-ann-eta", "variant_name": "AllTraffic"}, "front": {"log_group": "/aws/lambda/front"},
         "prediction_log": {"s3_prefix": "/predictions/", "table": "pred"}, "replay": {"parameter_name": "/tlc-ann/replay"}}
CONFIG = {"region": "us-east-1", "owner": "ann", "name_prefix": "tlc-ann", "pipeline_name": "tlc-ann-eta-train",
          "pipeline_role_arn": "arn:aws:iam::x:role/p", "job_role_arn": CORE["roles"]["sagemaker_job"], "data_bucket": DATA,
          "models_bucket": MODELS, "processing_image_uri": f"{REPO}@sha256:{'b' * 64}", "model_package_group": "tlc-ann-eta"}
PIPELINE = {"pipeline": {"name": "tlc-ann-eta-train", "arn": "arn"}, "cd": {"function_name": "tlc-ann-eta-deploy", "rollback_parameter": "/p"},
            "pipeline_config": CONFIG}


class FakeS3:
    def __init__(self):
        self.objects = {}
        self.copied = []

    def put(self, bucket, key, body):
        self.objects[(bucket, key)] = body

    def get_object(self, Bucket, Key):
        if (Bucket, Key) not in self.objects:
            raise ClientError("NoSuchKey")
        return {"Body": io.BytesIO(self.objects[(Bucket, Key)])}

    def head_object(self, Bucket, Key):
        if (Bucket, Key) not in self.objects:
            raise ClientError("404")

    def list_objects_v2(self, Bucket, Prefix, Delimiter):
        found = sorted({k[len(Prefix):].split("/")[0] for b, k in self.objects if b == Bucket and k.startswith(Prefix)})
        return {"CommonPrefixes": [{"Prefix": f"{Prefix}{v}/"} for v in found]}

    def copy_object(self, Bucket, Key, CopySource):
        self.copied.append((CopySource["Bucket"], CopySource["Key"], Bucket, Key))
        self.objects[(Bucket, Key)] = self.objects[(CopySource["Bucket"], CopySource["Key"])]


class FakeEcr:
    def __init__(self):
        self.images = {}

    def add(self, tag, digest):
        self.images[tag] = digest

    def describe_images(self, repositoryName, imageIds):
        tag = imageIds[0]["imageTag"]
        if tag not in self.images:
            raise ClientError("ImageNotFoundException")
        return {"imageDetails": [{"imageDigest": self.images[tag]}]}

    def get_paginator(self, name):
        details = [{"imageTags": [t], "imageDigest": d, "imagePushedAt": datetime(2026, 1, i + 1, tzinfo=timezone.utc)}
                   for i, (t, d) in enumerate(self.images.items())]
        return mock.Mock(paginate=lambda repositoryName: [{"imageDetails": details}])


class FakeSageMaker:
    def __init__(self, endpoint="InService"):
        self.endpoint, self.pipelines = endpoint, {}

    def describe_endpoint(self, EndpointName):
        if self.endpoint is None:
            raise ClientError("ValidationException")
        return {"EndpointStatus": self.endpoint}

    def describe_pipeline(self, PipelineName):
        if PipelineName not in self.pipelines:
            raise ClientError("ResourceNotFound")
        return {"PipelineDescription": self.pipelines[PipelineName]}

    def delete_pipeline(self, PipelineName):
        del self.pipelines[PipelineName]


class FakeAws:
    def __init__(self):
        self.s3, self.ecr, self.sagemaker = FakeS3(), FakeEcr(), FakeSageMaker()
        self.sts = mock.Mock(get_caller_identity=lambda: {"Account": ACCOUNT})
        for name, outputs in (("core", CORE), ("ingest", INGEST), ("serve", SERVE)):
            self.s3.put(STATE, lib.STATE_KEYS[name], state(outputs))
        self.s3.put(DATA, "features/v7/train_stats.json", json.dumps(STATS).encode())
        self.s3.put(f"tlc-platform-mlflow-{ACCOUNT}", "reference/t05/data/features/v7/train_stats.json", json.dumps(STATS).encode())


class Runner:
    """Records every command and does what the command would do to the fake account."""

    def __init__(self, aws, layout):
        self.aws, self.layout, self.commands = aws, layout, []

    def __call__(self, cmd, cwd=None):
        self.commands.append(list(cmd))
        if "apply" in cmd:
            self.aws.s3.put(STATE, lib.STATE_KEYS["pipeline"], state(PIPELINE, resources=8))
        if cmd[:2] == ["docker", "buildx"]:
            tag = cmd[cmd.index("-t") + 1].split(":")[-1]
            self.aws.ecr.add(tag, f"sha256:{'a' * 64}")
        if "upsert" in cmd:
            self.aws.sagemaker.pipelines[CONFIG["pipeline_name"]] = "eta-train, code dz4-stub"

    def words(self):
        return [" ".join(c) for c in self.commands]


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        home = Path(self._tmp.name) / "homework"
        for d in ("dz1-iac-containers/core", "dz1-iac-containers/tlc-prep", "dz2-sagemaker-training/evidence", "dz3-deployment-inference", "dz4-monitoring/spec"):
            (home / d).mkdir(parents=True)
        (home / "dz1-iac-containers/core/terraform.tfvars").write_text(
            f'owner = "ann"\ndata_bucket = "{DATA}"\nname_prefix = "tlc-ann"\npermissions_boundary_arn = "{BOUNDARY}"\n')
        (home / "dz1-iac-containers/core/backend.hcl").write_text(f'bucket = "{STATE}"\nkey    = "core/terraform.tfstate"\nregion = "us-east-1"\n')
        (home / "dz3-deployment-inference/Makefile").write_text("start:\n\t@echo start\n")
        (home / "dz4-monitoring/spec/sample.json").write_text('{"a": 1}')
        for d in ("pipeline", "out"):
            (home / "dz4-monitoring" / d).mkdir()
        self.layout = start.Layout(home / "dz4-monitoring")
        self.aws = FakeAws()
        self.run = Runner(self.aws, self.layout)
        self.said = []

    def go(self, **kw):
        with mock.patch("sys.stdout", new=io.StringIO()):
            return start.start(self.layout, self.aws, self.run, kw.pop("env", {}), say=self.said.append, **kw)


class TestIdentity(Base):
    def test_core_first_then_shell_then_default(self):
        core = self.layout.core
        self.assertEqual(lib.owner_and_prefix(core, {"TLC_OWNER": "bob"}), ("ann", "tlc-ann"))
        (core / "terraform.tfvars").write_text('data_bucket = "x"\n')
        self.assertEqual(lib.owner_and_prefix(core, {"OWNER": "bob"}), ("bob", "tlc-bob"))
        self.assertEqual(lib.owner_and_prefix(core, {"TLC_OWNER": "bob", "TLC_NAME_PREFIX": "p"}), ("bob", "p"))
        with self.assertRaises(SystemExit):
            lib.owner_and_prefix(core, {})

    def test_boundary_order(self):
        core = self.layout.core
        self.assertEqual(lib.boundary_arn(core, {}, lambda: "never"), BOUNDARY)
        (core / "terraform.tfvars").write_text('owner = "ann"\n')
        self.assertEqual(lib.boundary_arn(core, {"PERMISSIONS_BOUNDARY_ARN": "env"}, lambda: "never"), "env")
        self.assertEqual(lib.boundary_arn(core, {}, lambda: "platform"), "platform")


class TestMakeEnv(Base):
    def test_variables_from_injected_reader_and_no_subprocess(self):
        outputs = {"core": CORE, "ingest": INGEST, "serve": SERVE, "pipeline": PIPELINE}
        with mock.patch.object(subprocess, "run", side_effect=AssertionError("no subprocess")), mock.patch("sys.stdout", new=io.StringIO()) as out:
            values = make_env.main([], read=outputs.__getitem__, env={}, core=self.layout.core)
        self.assertEqual(values["TLC_NAME_PREFIX"], "tlc-ann")
        self.assertEqual(values["TLC_OWNER"], "ann")
        self.assertEqual(values["PREDICTION_LOG_PREFIX"], "predictions")
        self.assertEqual(values["MONITOR_PIPELINE"], "tlc-ann-eta-monitor")
        self.assertEqual(values["CD_FUNCTION"], "tlc-ann-eta-deploy")
        self.assertIn("export DATA_BUCKET=tlc-data-ann\n", out.getvalue())

    def test_reads_state_in_s3(self):
        self.aws.s3.put(STATE, lib.STATE_KEYS["pipeline"], state(PIPELINE))
        self.aws.ecr.add("processing-0.3.0", "sha256:" + "c" * 64)
        self.aws.s3.put(DATA, "features/v7/train_stats.json", json.dumps(STATS).encode())
        out = self.layout.root / "monitor.env"
        make_env.main(["--out", str(out)], aws=self.aws, env={}, core=self.layout.core)
        text = out.read_text()
        self.assertIn(f"export PROCESSING_IMAGE_URI={REPO}@sha256:{'c' * 64}", text)
        self.assertIn("export TRAIN_STATS_URI=", text)


class TestTrainStats(Base):
    def uri(self, env="", jobs=None):
        path = self.layout.dz2 / "evidence" / "jobs.json"
        if jobs:
            path.write_text(json.dumps(jobs))
        return lib.train_stats_uri(self.aws, DATA, {}, path, env)

    def test_explicit_wins_and_is_checked(self):
        good = f"s3://{DATA}/features/v7/train_stats.json"
        self.assertEqual(self.uri(good), good)
        with self.assertRaises(SystemExit):
            self.uri("s3://other/features/v7/train_stats.json")

    def test_jobs_json_of_homework_2(self):
        jobs = {"features": [{"features_uri": f"s3://{DATA}/features/v9/"}, {"features_uri": f"s3://{DATA}/features/v7"}]}
        self.assertEqual(self.uri(jobs=jobs), f"s3://{DATA}/features/v7/train_stats.json")
        self.assertEqual(self.aws.s3.copied, [])

    def test_reference_set_is_copied_once(self):
        del self.aws.s3.objects[(DATA, "features/v7/train_stats.json")]
        self.aws.s3.put(f"tlc-platform-mlflow-{ACCOUNT}", "reference/t05/data/features/v7/train_stats.json", json.dumps(STATS).encode())
        self.assertEqual(self.uri(), f"s3://{DATA}/features/v7/train_stats.json")
        self.assertEqual(self.uri(), f"s3://{DATA}/features/v7/train_stats.json")
        self.assertEqual(len(self.aws.s3.copied), 1)

    def test_wrong_baseline_is_refused(self):
        self.aws.s3.put(DATA, "features/v8/train_stats.json", b'{"numeric": {}}')
        with self.assertRaises(SystemExit):
            lib.check_train_stats(self.aws.s3, f"s3://{DATA}/features/v8/train_stats.json")


class TestStart(Base):
    def test_skipped_topic_7_creates_the_stack_and_the_stub(self):
        rows = dict((a, b) for a, b, _ in self.go())
        self.assertEqual(rows["pipeline stack"], "created")
        self.assertEqual(rows["eta-train"], "created stub")
        words = self.run.words()
        self.assertTrue(any("docker buildx build" in w and "--target lambda" in w for w in words))
        order = [i for i, w in enumerate(words) if " init " in f" {w} " or " plan " in f" {w} " or " apply " in f" {w} " or "upsert" in w]
        self.assertEqual(len(order), 4)
        self.assertEqual(order, sorted(order))
        tfvars = (self.layout.pipeline / "terraform.tfvars").read_text()
        self.assertIn('owner                    = "ann"', tfvars)
        self.assertIn(f'permissions_boundary_arn = "{BOUNDARY}"', tfvars)
        self.assertIn("manage_account_level     = false", tfvars)
        self.assertIn('smoke_payload', tfvars)
        self.assertIn('key    = "pipeline/terraform.tfstate"', (self.layout.pipeline / "backend.hcl").read_text())
        images = (self.layout.pipeline / "image.auto.tfvars").read_text()
        self.assertIn(f"@sha256:{'a' * 64}", images)
        config = json.loads((self.layout.out / "config.json").read_text())
        self.assertEqual(config["jobs_dir"], "pipeline_jobs")
        self.assertTrue((self.layout.root / start.MARKER).exists())
        env = (self.layout.root / "monitor.env").read_text()
        self.assertIn(f"export TRAIN_STATS_URI=s3://{DATA}/features/v7/train_stats.json", env)

    def test_second_run_changes_nothing(self):
        self.go()
        self.run.commands.clear()
        rows = dict((a, b) for a, b, _ in self.go())
        self.assertEqual(rows["pipeline stack"], "found")
        self.assertEqual(rows["eta-train"], "found stub")
        self.assertEqual(self.run.commands, [])

    def test_done_topic_7_is_only_read(self):
        self.aws.s3.put(STATE, lib.STATE_KEYS["pipeline"], state(PIPELINE, resources=20))
        self.aws.ecr.add("processing-0.3.0", "sha256:" + "c" * 64)
        self.aws.sagemaker.pipelines[CONFIG["pipeline_name"]] = "eta-train, code 1a2b3c"
        rows = dict((a, b) for a, b, _ in self.go())
        self.assertEqual(rows["pipeline stack"], "found")
        self.assertEqual(rows["eta-train"], "found real")
        self.assertEqual(self.run.commands, [])
        self.assertFalse((self.layout.root / start.MARKER).exists())
        self.assertFalse((self.layout.pipeline / "terraform.tfvars").exists())

    def test_existing_image_tags_are_reused(self):
        self.aws.ecr.add("lambda-0.3.0", "sha256:" + "d" * 64)
        self.aws.ecr.add("processing-0.3.0", "sha256:" + "e" * 64)
        self.go()
        self.assertFalse(any(w.startswith("docker") or "ecr get-login" in w for w in self.run.words()))
        self.assertIn("e" * 64, (self.layout.pipeline / "image.auto.tfvars").read_text())

    def test_foreign_partial_state_stops(self):
        self.aws.s3.put(STATE, lib.STATE_KEYS["pipeline"], state({}, resources=5))
        with self.assertRaises(SystemExit) as stop:
            self.go()
        self.assertIn("not made here", str(stop.exception))
        self.assertEqual(self.run.commands, [])

    def test_check_changes_nothing(self):
        rows = dict((a, b) for a, b, _ in self.go(check=True))
        self.assertEqual(rows["pipeline stack"], "would create")
        self.assertEqual(self.run.commands, [])
        self.assertFalse((self.layout.pipeline / "terraform.tfvars").exists())


class TestMissing(Base):
    def test_missing_serve_prints_the_command_and_stops(self):
        del self.aws.s3.objects[(STATE, lib.STATE_KEYS["serve"])]
        with self.assertRaises(SystemExit) as stop:
            self.go()
        said = "\n".join(self.said)
        self.assertIn("run: make -C ../dz3-deployment-inference start", said)
        self.assertIn("CHAIN=1", str(stop.exception))
        self.assertEqual(self.run.commands, [])

    def test_chain_runs_the_command_then_goes_on(self):
        del self.aws.s3.objects[(STATE, lib.STATE_KEYS["serve"])]
        original = self.run.__call__

        def run(cmd, cwd=None):
            original(cmd, cwd)
            if cmd[:2] == ["make", "-C"]:
                self.aws.s3.put(STATE, lib.STATE_KEYS["serve"], state(SERVE))

        self.run = run
        self.go(chain=True)
        self.assertEqual(original.__self__.commands[0], ["make", "-C", "../dz3-deployment-inference", "start"])

    def test_endpoint_not_in_service(self):
        self.aws.sagemaker.endpoint = "Failed"
        with self.assertRaises(SystemExit):
            self.go()
        self.assertIn("Missing from the earlier homework: endpoint", self.said)

    def test_dz3_without_start_gets_the_restore_line(self):
        (self.layout.dz3 / "Makefile").write_text("restore-checkpoint:\n\t@true\n")
        del self.aws.s3.objects[(STATE, lib.STATE_KEYS["serve"])]
        with self.assertRaises(SystemExit):
            self.go(chain=True)
        self.assertTrue(any("restore-checkpoint OWNER=ann REPLAY_END=" in s for s in self.said))
        self.assertEqual(self.run.commands, [])

    def test_missing_ingest_without_a_start_target_is_a_sentence(self):
        del self.aws.s3.objects[(STATE, lib.STATE_KEYS["ingest"])]
        with self.assertRaises(SystemExit):
            self.go()
        self.assertTrue(any("finish homework 2" in s for s in self.said))


class TestTeardown(Base):
    def test_stub_and_own_stack_are_removed(self):
        self.go()
        self.run.commands.clear()
        teardown.teardown(self.layout, self.aws, self.run, "tlc-ann", say=self.said.append)
        self.assertNotIn(CONFIG["pipeline_name"], self.aws.sagemaker.pipelines)
        self.assertTrue(any("destroy" in w for w in self.run.words()))
        self.assertFalse((self.layout.root / start.MARKER).exists())

    def test_real_pipeline_and_topic_7_stack_are_kept(self):
        self.aws.s3.put(STATE, lib.STATE_KEYS["pipeline"], state(PIPELINE))
        self.aws.sagemaker.pipelines[CONFIG["pipeline_name"]] = "eta-train, code 1a2b3c"
        teardown.teardown(self.layout, self.aws, self.run, "tlc-ann", say=self.said.append)
        self.assertIn(CONFIG["pipeline_name"], self.aws.sagemaker.pipelines)
        self.assertEqual(self.run.commands, [])

    def test_leftover_lines(self):
        sm = mock.Mock(list_pipelines=lambda **k: {"PipelineSummaries": [{}]})
        events = mock.Mock(list_rules=lambda **k: {"Rules": [{"Name": "tlc-ann-eta-approved"}, {"Name": "tlc-ann-eta-retrain"}]})
        pages = lambda key, items: mock.Mock(paginate=lambda: iter([{key: []}, {key: items}]))
        lam = mock.Mock(get_paginator=lambda n: pages("Functions", [{"FunctionName": "tlc-bob-eta-deploy"}]))
        sns = mock.Mock(get_paginator=lambda n: pages("Topics", [{"TopicArn": "arn:aws:sns:us-east-1:111122223333:tlc-ann-pipeline-alerts"}]))
        lines = teardown.leftovers("tlc-ann", sm, events, lam, sns)
        self.assertEqual([l.rsplit(": ", 1)[1] for l in lines], ["EXISTS (1)", "EXISTS (1)", "gone", "EXISTS (1)"])


if __name__ == "__main__":
    unittest.main()
