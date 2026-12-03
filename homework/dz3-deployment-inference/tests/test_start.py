"""The logic of make start without AWS: which versions the group needs, where homework 2 and the candidate
come from, the guard of the registry plan, the checkpoint flag of the package."""
import json

import pytest

from steps import package, start

ARN = "arn:aws:sagemaker:us-east-1:111122223333:model-package/tlc-eta/{}"


def version(number, status):
    return (ARN.format(number), number, status)


class FakeSageMaker:
    """list_model_packages with a list of (arn, number, status) that the tests change."""

    def __init__(self, found):
        self.found = list(found)

    def get_paginator(self, name):
        assert name == "list_model_packages"
        return self

    def paginate(self, ModelPackageGroupName):
        yield {"ModelPackageSummaryList": [{"ModelPackageArn": a, "ModelApprovalStatus": s} for a, _, s in self.found]}


def drive(found):
    """Run the state machine; the steps change the fake group as the real ones do."""
    sm, calls = FakeSageMaker(found), []

    def step(module, *args):
        calls.append((module, *args))
        if module == "register":
            number = len(sm.found) + 1
            sm.found.append(version(number, "PendingManualApproval"))
        if module == "approve":
            arn = args[args.index("--arn") + 1]
            sm.found = [(a, n, "Approved" if a == arn else s) for a, n, s in sm.found]

    start.run_versions(sm, "tlc-eta", step=step, prep=lambda which: calls.append(("prep", which)),
                       created_arn=lambda which: sm.found[-1][0], say=lambda text: None)
    return sm.found, calls


def test_a_ready_group_is_left_alone():
    found, calls = drive([version(1, "Approved"), version(2, "PendingManualApproval")])
    assert calls == [] and [v[2] for v in found] == ["Approved", "PendingManualApproval"]


def test_an_empty_group_gets_two_versions_and_one_approval():
    found, calls = drive([])
    assert [v[2] for v in found] == ["Approved", "PendingManualApproval"]
    assert [c for c in calls if c[0] in ("package", "register")] == [
        ("package", "--which", "current"), ("register", "--which", "current"),
        ("package", "--which", "candidate"), ("register", "--which", "candidate")]


def test_a_pending_version_is_approved_and_the_candidate_added():
    found, calls = drive([version(1, "PendingManualApproval")])
    assert [v[2] for v in found] == ["Approved", "PendingManualApproval"]
    assert [c[0] for c in calls] == ["approve", "prep", "package", "register"]


def test_rejected_versions_do_not_count():
    assert start.decide([version(1, "Approved"), version(2, "Rejected")]) == [("create", "candidate")]
    assert start.decide([version(1, "Rejected")]) == [("create", "current"), ("approve-new", "current"), ("create", "candidate")]


def test_two_versions_without_approval_approve_the_oldest():
    assert start.decide([version(1, "PendingManualApproval"), version(2, "PendingManualApproval")]) == [
        ("approve", ARN.format(1))]


def hw2_jobs(complete=True):
    jobs = {"training": [{"run": "run2", "status": "Completed", "model_uri": "s3://m/run2/model.tar.gz",
                          "features_version": "v1"}],
            "features": [{"features_version": "v1"}], "evaluation": [{"run": "run2"}] if complete else []}
    return jobs


def test_your_own_homework_2_wins(tmp_path):
    own, target = tmp_path / "jobs.json", tmp_path / "hw2_jobs.json"
    own.write_text(json.dumps(hw2_jobs()), encoding="utf-8")
    assert start.choose_hw2(own, target) == 0 and target.read_bytes() == own.read_bytes()


def test_an_incomplete_homework_2_falls_back_to_the_reference(tmp_path):
    own, target = tmp_path / "jobs.json", tmp_path / "hw2_jobs.json"
    own.write_text(json.dumps(hw2_jobs(complete=False)), encoding="utf-8")
    assert start.choose_hw2(own, target) == 3
    target.write_text(json.dumps(hw2_jobs()), encoding="utf-8")
    assert start.choose_hw2(own, target) == 0


def reference(checkpoint=True):
    tuning = {"best": "trial-2", "trials": [{"job_name": "trial-2", "model_tar_sha256": "ab" * 32}], "checkpoint": checkpoint}
    return {"tuning": [tuning], "evaluation": [{"trial": "trial-2", "verdict": "pass"}]}


def test_the_reference_candidate_is_seeded_once(tmp_path):
    ref, jobs = tmp_path / "reference_jobs.json", tmp_path / "jobs.json"
    ref.write_text(json.dumps(reference()), encoding="utf-8")
    assert start.seed_candidate(ref, jobs) == "trial-2"
    start.seed_candidate(ref, jobs)
    saved = json.loads(jobs.read_text(encoding="utf-8"))
    assert len(saved["tuning"]) == 1 and len(saved["evaluation"]) == 1


def test_a_reference_set_without_a_candidate_stops(tmp_path):
    ref = tmp_path / "reference_jobs.json"
    ref.write_text(json.dumps(reference(checkpoint=False)), encoding="utf-8")
    with pytest.raises(SystemExit, match="ask the teacher"):
        start.seed_candidate(ref, tmp_path / "jobs.json")


def test_the_plan_guard_names_a_deleted_group():
    change = lambda actions: {"address": "aws_sagemaker_model_package_group.eta", "type": "aws_sagemaker_model_package_group",
                              "change": {"actions": actions}}
    assert start.plan_destroys_group({"resource_changes": [change(["delete", "create"])]}) == ["aws_sagemaker_model_package_group.eta"]
    assert start.plan_destroys_group({"resource_changes": [change(["update"]), change(["no-op"])]}) == []


def test_a_checkpoint_package_is_checked_against_the_set_sha(monkeypatch):
    tuning = reference()["tuning"][0]
    tuning.update(static={"seed": 42}, image="img@sha256:00")
    tuning["trials"][0].update(model_uri="s3://m/c/model.tar.gz", hyperparameters={"learning-rate": "0.1"})
    monkeypatch.setattr(package, "latest", lambda kind, **match: tuning)
    assert package.source("candidate")["checkpoint_sha256"] == "ab" * 32
    tuning["checkpoint"] = False
    assert package.source("candidate")["checkpoint_sha256"] is None
