"""make start, the parts that need Python: the source of homework 2, the versions of the group, a plan guard.

    python -m steps.start hw2               evidence/hw2_jobs.json from your own homework 2, or exit 3 (no complete run)
    python -m steps.start versions          bring the group to «one Approved version and one more»; safe to repeat
    python -m steps.start guard-plan FILE   refuse a Terraform plan (JSON) that deletes the model package group

What `versions` does, by what the group has now (versions that are Rejected do not count):

    an Approved version and two or more versions    nothing (your Topic 5 is there)
    an Approved version and no other                the candidate is added (package, register), status PendingManualApproval
    versions but none Approved                      the oldest is approved by the approver role, then the candidate if needed
    no version                                      «current» is packaged, registered and approved, then the candidate

«current» is your homework 2 run (or the course's reference run when homework 2 has no complete run). The
candidate is the pre-trained trial of the course's reference set: Topic 5's tuning takes hours of Spot
quota that the whole cohort shares, and homework 3 needs a candidate to compare, not to train.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

from steps.common import (EVIDENCE, HW2_FILE, JOBS_FILE, REFERENCE_FILE, TOPIC, completed_run, latest, load_jobs, save_jobs,
                          terraform_outputs)
from steps.approve import versions as list_versions


def decide(found):
    """The actions that bring the versions [(arn, number, status), ...] to «one Approved, one more»."""
    live = [v for v in found if v[2] != "Rejected"]
    actions, count = [], len(live)
    if not any(v[2] == "Approved" for v in live):
        waiting = [v for v in live if v[2] == "PendingManualApproval"]
        if waiting:
            actions.append(("approve", waiting[0][0]))
        else:
            actions += [("create", "current"), ("approve-new", "current")]
            count += 1
    if count < 2:
        actions.append(("create", "candidate"))
    return actions


def hw2_complete(jobs):
    """Does the jobs.json have a completed run1 or run2 with its features and its evaluation job?"""
    current = completed_run(jobs)
    return bool(current
                and any(f.get("features_version") == current.get("features_version") for f in jobs.get("features", []))
                and any(e.get("run") == current["run"] for e in jobs.get("evaluation", [])))


def choose_hw2(own, hw2=HW2_FILE):
    """Copy your own homework 2 evidence to hw2 when it is complete. 0: done, 3: use the reference set."""
    if own.exists() and hw2_complete(json.loads(own.read_text(encoding="utf-8"))):
        EVIDENCE.mkdir(exist_ok=True)
        if not hw2.exists() or hw2.read_bytes() != own.read_bytes():
            shutil.copyfile(own, hw2)
        print(f"homework 2: your own run {completed_run(load_jobs(hw2))['run']} ({own.name} of ../dz2-sagemaker-training)")
        return 0
    if hw2.exists() and hw2_complete(json.loads(hw2.read_text(encoding="utf-8"))):
        print("homework 2: the reference run of the course (evidence/hw2_jobs.json)")
        return 0
    print("homework 2: no complete run of yours (a completed run1 or run2, its features and its evaluation job)")
    return 3


def seed_candidate(reference=REFERENCE_FILE, jobs_file=JOBS_FILE):
    """Copy the reference candidate (its tuning entry and its evaluation) into evidence/jobs.json, once."""
    ref = json.loads(reference.read_text(encoding="utf-8")) if reference.exists() else {}
    tuning = next((t for t in reversed(ref.get("tuning", [])) if t.get("checkpoint")), None)
    if tuning is None:
        sys.exit("the course's reference set has no candidate trial (evidence/reference_jobs.json has no tuning with "
                 "checkpoint: true): ask the teacher, the course team builds it")
    best = tuning["best"]
    evaluation = next((e for e in reversed(ref.get("evaluation", [])) if e.get("trial") == best), None)
    if evaluation is None:
        sys.exit(f"the reference set has no evaluation of the candidate {best}: ask the teacher")
    jobs = load_jobs(jobs_file)
    if not any(t.get("best") == best for t in jobs.get("tuning", [])):
        jobs.setdefault("tuning", []).append(tuning)
    if not any(e.get("trial") == best for e in jobs.get("evaluation", [])):
        jobs.setdefault("evaluation", []).append(evaluation)
    save_jobs(jobs, jobs_file)
    return best


def run_step(module, *args):
    subprocess.run([sys.executable, "-m", f"steps.{module}", *args], cwd=TOPIC, check=True)


def prepare(which, restore=None):
    """Make sure the inputs of package and register for `which` are here."""
    restore = restore or (lambda hw2: subprocess.run(["scripts/restore_reference.sh"], cwd=TOPIC, check=True,
                                                     env={**os.environ, "HW2": "1" if hw2 else ""}))
    if which == "current":
        own = TOPIC.parent / "dz2-sagemaker-training" / "evidence" / "jobs.json"
        if choose_hw2(own) == 3:
            restore(True)
            if choose_hw2(own) != 0:
                sys.exit("the reference set has no complete homework 2 run: ask the teacher")
    else:
        restore(False)
        seed_candidate()


def run_versions(sagemaker, group, step=run_step, prep=prepare, created_arn=None, say=print):
    """The state machine of `versions`. step and prep are injected by the tests."""
    created_arn = created_arn or (lambda which: latest("registry", which=which)["model_package_arn"])
    actions = decide(list_versions(sagemaker, group))
    if not actions:
        say(f"{group}: an Approved version and more: nothing to do")
    for action, arg in actions:
        if action == "approve":
            say(f"approving {arg}")
            step("approve", "--which", "current", "--arn", arg, "--note", "the first version of the group, approved by make start")
        elif action == "approve-new":
            step("approve", "--which", "current", "--arn", created_arn(arg), "--note", "homework 2 run, approved by make start")
        else:
            say(f"creating «{arg}»: package, register")
            prep(arg)
            step("package", "--which", arg)
            step("register", "--which", arg)
    found = list_versions(sagemaker, group)
    live = [v for v in found if v[2] != "Rejected"]
    for arn, number, status in found:
        say(f"  version {number}: {status}")
    if not any(v[2] == "Approved" for v in live) or len(live) < 2:
        sys.exit(f"{group} still has no Approved version plus one more: see the output above")
    return actions


def plan_destroys_group(plan):
    """Does the Terraform plan (show -json) delete or replace the model package group?"""
    return [c["address"] for c in plan.get("resource_changes", [])
            if c["type"] == "aws_sagemaker_model_package_group" and "delete" in c["change"]["actions"]]


def main(argv=None, sagemaker=None):
    p = argparse.ArgumentParser(prog="python -m steps.start")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("hw2")
    sub.add_parser("versions")
    g = sub.add_parser("guard-plan")
    g.add_argument("plan_json")
    a = p.parse_args(argv)
    if a.cmd == "hw2":
        return choose_hw2(TOPIC.parent / "dz2-sagemaker-training" / "evidence" / "jobs.json")
    if a.cmd == "guard-plan":
        found = plan_destroys_group(json.loads(open(a.plan_json, encoding="utf-8").read()))
        if found:
            print(f"the plan of ./registry deletes {found}: your versions would be lost. Stop and ask the teacher; "
                  "the settings of registry/terraform.tfvars differ from the ones that made the group")
            return 1
        return 0
    if sagemaker is None:
        import boto3
        sagemaker = boto3.client("sagemaker")
    run_versions(sagemaker, terraform_outputs()["model_package_group"]["name"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
