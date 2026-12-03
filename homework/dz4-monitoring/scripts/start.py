"""make start: leave your account with what homework 4 builds on, whether or not you did the practicums.

    python3 scripts/start.py [--check] [--chain]

It makes nothing that costs money by itself: no endpoint, no training, no processing job. In order:

 1. who you are: nick, prefix and boundary from core/terraform.tfvars, then the shell, then the platform;
 2. what the earlier homework left: the stacks core, ingest, serve in the state bucket, and the endpoint InService.
    Missing: it prints the exact command that makes it (`--chain` runs it for you) and stops;
 3. the stack pipeline (the CD Lambda, the rules, the roles, the topic): if its state exists it is only read,
    never applied. Otherwise it is created here, with the same state key, so the practicum of Topic 7 would see the same stack;
 4. a stub pipeline eta-train (description dz4-stub): the target of the retrain rule. A real eta-train is never touched;
 5. the baseline train_stats.json, then monitor.env.

A second run changes nothing. `--check` does steps 1-3 as reads and prints the table.
"""
import argparse
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import dz4lib as lib  # noqa: E402
import make_env  # noqa: E402

ROOT = HERE.parent
VERSION = "0.3.0"
STUB = "dz4-stub"
MARKER = "out/created-pipeline-stack"


class Layout:
    """Every path this script touches: this folder, the core of homework 1, the neighbours that may fix a gap."""

    def __init__(self, root=ROOT):
        self.root = Path(root)
        homework = self.root.parent
        self.core = homework / "dz1-iac-containers" / "core"
        self.tlc_prep = homework / "dz1-iac-containers" / "tlc-prep"
        self.dz2 = homework / "dz2-sagemaker-training"
        self.dz3 = homework / "dz3-deployment-inference"
        self.platform_value = homework.parent / "scripts" / "platform_value.sh"
        self.pipeline = self.root / "pipeline"
        self.out = self.root / "out"


def fix_command(layout, what, owner):
    """The command that makes `what`, or a sentence when no command exists for it."""
    if what == "core":
        return None, "finish homework 1 first: its core stack and backend.hcl (see ../dz1-iac-containers/README.md)"
    if what == "ingest":
        folder = layout.dz2
        if lib.has_target(folder / "Makefile", "start"):
            return f"make -C {os.path.relpath(folder, layout.root)} start", None
        return None, "the ingest stack is missing: finish homework 2 (see ../dz2-sagemaker-training/README.md)"
    folder = layout.dz3
    if lib.has_target(folder / "Makefile", "start"):
        return f"make -C {os.path.relpath(folder, layout.root)} start", None
    return (f"make -C {os.path.relpath(folder, layout.root)} restore-checkpoint OWNER={owner} REPLAY_END=<YYYY-MM-DD>T23:59:00Z", None)


def look(layout, aws, bucket):
    """What the earlier homework left: ({stack: outputs}, [missing stack names])."""
    found, missing = {}, []
    for name in ("core", "ingest", "serve"):
        outputs, _ = lib.read_state(aws.s3, bucket, lib.STATE_KEYS[name])
        if outputs:
            found[name] = outputs
        else:
            missing.append(name)
    if "serve" in found:
        endpoint = found["serve"]["endpoint"]["name"]
        try:
            status = aws.sagemaker.describe_endpoint(EndpointName=endpoint)["EndpointStatus"]
        except Exception as exc:
            if lib.error_code(exc) != "ValidationException":
                raise
            status = "missing"
        if status != "InService":
            missing.append("endpoint")
    return found, missing


def need(layout, aws, bucket, owner, run, chain, say):
    found, missing = look(layout, aws, bucket)
    if missing:
        commands = {}
        for what in missing:
            command, sentence = fix_command(layout, "serve" if what == "endpoint" else what, owner)
            commands.setdefault(command or sentence, command)
        say("Missing from the earlier homework: " + ", ".join(missing))
        for text, command in commands.items():
            say(("  run: " if command else "  ") + text)
        runnable = [c for c in commands.values() if c and "<" not in c]
        if not chain or not runnable or len(runnable) != len(commands):
            raise lib.Stop("start again after that" + ("; CHAIN=1 make start runs the command for you" if runnable else ""))
        for command in runnable:
            run(shlex.split(command))
        found, missing = look(layout, aws, bucket)
        if missing:
            raise lib.Stop("still missing after the command: " + ", ".join(missing))
    return found


def write_tfvars(layout, owner, prefix, bucket, boundary):
    path = layout.pipeline / "terraform.tfvars"
    if path.exists():
        return "kept"
    sample = layout.root / "spec" / "sample.json"
    rows = [("owner", f'"{owner}"'), ("state_bucket", f'"{bucket}"'), ("name_prefix", f'"{prefix}"'), ("alert_email", '""')]
    if boundary:
        rows += [("permissions_boundary_arn", f'"{boundary}"'), ("manage_account_level", "false")]
    if sample.is_file():
        rows.append(("smoke_payload", json.dumps(json.dumps(json.loads(sample.read_text(encoding="utf-8"))))))
    width = max(len(k) for k, _ in rows)
    path.write_text("".join(f"{k.ljust(width)} = {v}\n" for k, v in rows), encoding="utf-8")
    return "written"


def write_backend(layout):
    text = (layout.core / "backend.hcl").read_text(encoding="utf-8")
    text = re.sub(r'^key\s*=.*$', 'key    = "pipeline/terraform.tfstate"', text, flags=re.M)
    (layout.pipeline / "backend.hcl").write_text(text, encoding="utf-8")


def images(layout, aws, core_outputs, run, say):
    """pipeline/image.auto.tfvars: both images by digest; a tag that exists is reused (tags are immutable)."""
    url = core_outputs["ecr_repository_url"]
    repository = url.rsplit("/", 1)[-1]
    digests = {}
    for target in ("lambda", "processing"):
        tag = f"{target}-{VERSION}"
        digest = lib.image_digest(aws.ecr, repository, tag)
        if digest is None:
            say(f"  building {url}:{tag} from {os.path.relpath(layout.tlc_prep, layout.root)}")
            host = url.split("/")[0]
            run(["bash", "-c", f"aws ecr get-login-password --region {lib.REGION} | docker login --username AWS --password-stdin {host}"])
            run(["docker", "buildx", "build", "--platform", "linux/amd64", "--provenance=false", "--target", target,
                 "-t", f"{url}:{tag}", "--push", str(layout.tlc_prep)])
            digest = lib.image_digest(aws.ecr, repository, tag)
            if digest is None:
                raise lib.Stop(f"{tag} is not in ECR after the build")
        digests[target] = f"{url}@{digest}"
    (layout.pipeline / "image.auto.tfvars").write_text(
        f'lambda_image_uri     = "{digests["lambda"]}"\nprocessing_image_uri = "{digests["processing"]}"\n', encoding="utf-8")
    return digests


def pipeline_stack(layout, aws, bucket, owner, prefix, boundary, found, run, say):
    """(outputs of the stack pipeline, 'found' or 'created'). An existing stack is never applied."""
    outputs, resources = lib.read_state(aws.s3, bucket, lib.STATE_KEYS["pipeline"])
    if outputs:
        return outputs, "found"
    if resources and not (layout.pipeline / "terraform.tfvars").exists():
        raise lib.Stop("the state pipeline/terraform.tfstate has resources but no outputs, and it was not made here: "
                       "finish or remove that stack in the folder that made it, then run make start")
    layout.pipeline.mkdir(exist_ok=True)
    layout.out.mkdir(exist_ok=True)
    say(f"  tfvars {write_tfvars(layout, owner, prefix, bucket, boundary)}")
    write_backend(layout)
    images(layout, aws, found["core"], run, say)
    tf = ["terraform", f"-chdir={layout.pipeline}"]
    run(tf + ["init", "-backend-config=backend.hcl", "-input=false"])
    run(tf + ["plan", "-out=tfplan", "-input=false"])
    run(tf + ["apply", "-input=false", "tfplan"])
    (layout.root / MARKER).write_text("created by make start\n", encoding="utf-8")
    outputs, _ = lib.read_state(aws.s3, bucket, lib.STATE_KEYS["pipeline"])
    if not outputs:
        raise lib.Stop("the apply finished but the state pipeline has no outputs")
    return outputs, "created"


def write_config(layout, pipeline_outputs):
    layout.out.mkdir(exist_ok=True)
    config = dict(pipeline_outputs["pipeline_config"])
    config["jobs_dir"] = "pipeline_jobs"
    (layout.out / "config.json").write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return config


def stub_pipeline(layout, aws, config, run):
    """'found real', 'found stub' or 'created stub'. The stub only gives the retrain rule a target."""
    name = config["pipeline_name"]
    try:
        description = aws.sagemaker.describe_pipeline(PipelineName=name).get("PipelineDescription", "")
        return "found stub" if STUB in description else "found real"
    except Exception as exc:
        if lib.error_code(exc) != "ResourceNotFound":
            raise
    run([sys.executable, "-m", "eta_train", "upsert", "--config", str(layout.out / "config.json"), "--code-version", STUB], cwd=layout.root)
    return "created stub"


def table(rows, say):
    width = max(len(a) for a, _, _ in rows)
    for what, state, note in rows:
        say(f"  {what.ljust(width)}  {state.ljust(14)}  {note}")


def start(layout, aws, run, env, chain=False, check=False, say=print):
    owner, prefix = lib.owner_and_prefix(layout.core, env)
    boundary = lib.boundary_arn(layout.core, env, lib.platform_value_runner(layout.platform_value))
    bucket = lib.state_bucket(layout.core)
    say(f"owner {owner}, prefix {prefix}, boundary {'set' if boundary else 'none (own account)'}, state bucket {bucket}")
    found = need(layout, aws, bucket, owner, run, chain, say)
    rows = [(n, "found", f"s3://{bucket}/{lib.STATE_KEYS[n]}") for n in ("core", "ingest", "serve")]
    rows.append(("endpoint", "InService", found["serve"]["endpoint"]["name"]))
    state, resources = lib.read_state(aws.s3, bucket, lib.STATE_KEYS["pipeline"])
    if check:
        rows.append(("pipeline stack", "found" if state else ("partial" if resources else "would create"), "read only: --check changes nothing"))
        table(rows, say)
        return rows
    outputs, how = pipeline_stack(layout, aws, bucket, owner, prefix, boundary, found, run, say)
    rows.append(("pipeline stack", how, "an existing stack is only read" if how == "found" else "made here: make down removes it"))
    config = write_config(layout, outputs)
    rows.append(("eta-train", stub_pipeline(layout, aws, config, run), config["pipeline_name"]))
    uri_env = {**env}
    make_env.main(["--out", str(layout.root / "monitor.env")], aws=aws, env=uri_env, core=layout.core)
    rows.append(("monitor.env", "written", "source monitor.env"))
    table(rows, say)
    return rows


def main(argv=None, aws=None, run=None, env=None, layout=None, say=print):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--check", action="store_true", help="read only: the table of what is there and what is missing")
    p.add_argument("--chain", action="store_true", default=None, help="run the command of homework 2 or 3 that makes what is missing")
    a = p.parse_args(argv)
    env = dict(os.environ if env is None else env)
    chain = a.chain if a.chain is not None else env.get("CHAIN") == "1"
    run = run or (lambda cmd, cwd=None: subprocess.run(cmd, cwd=cwd, check=True))
    return start(layout or Layout(), aws or lib.Aws(), run, env, chain=chain, check=a.check, say=say)


if __name__ == "__main__":
    main()
